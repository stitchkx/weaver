"""Text inference over the public ChatGPT plan HTTP contract."""
import http.client
import json
import time
from contextlib import contextmanager, nullcontext

from agent_roundtable.seats import Reply, SeatError
from agent_roundtable.tokens import estimate, estimate_messages
from .providers import valid_model
from .chatgpt_transport import connection


@contextmanager
def _response(access_token, path, payload=None, *, active_http=None):
    conn = connection('api.openai.com', timeout=90)
    headers = {'Authorization': 'Bearer ' + access_token, 'Accept': 'application/json'}
    body = None
    if payload is not None:
        body = json.dumps(payload).encode('utf-8')
        headers.update({'Content-Type': 'application/json', 'Accept': 'text/event-stream'})
    try:
        with (active_http.track(conn) if active_http is not None else nullcontext(conn)):
            conn.request('POST' if body else 'GET', path, body, headers)
            with conn.getresponse() as response:
                if response.status != 200:
                    if response.status == 429:
                        raise SeatError('ChatGPT 套餐暂时达到用量限制。')
                    raise SeatError(f'ChatGPT 请求失败（HTTP {response.status}）。')
                yield response
    except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, RecursionError):
        raise SeatError('ChatGPT 连接中断或返回的数据格式无效。') from None
    finally:
        conn.close()


def models(access_token):
    with _response(access_token, '/v1/models') as response:
        raw = response.read(2**20 + 1)
        if len(raw) > 2**20:
            raise ValueError
        catalog = json.loads(raw)['models']
        if not isinstance(catalog, list):
            raise ValueError
        return list(dict.fromkeys(row['slug'] for row in catalog if isinstance(row, dict)
                                  and row.get('visibility') == 'list' and valid_model(row.get('slug'))
                                  and access_token not in row['slug']))


def _events(response):
    deadline = time.monotonic() + 180
    lines = []
    total = 0
    while time.monotonic() < deadline:
        line = response.readline(2**20 + 1)
        total += len(line)
        if len(line) > 2**20 or total > 16 * 2**20:
            raise SeatError('ChatGPT 回复超过本地接收上限。')
        stripped = line.rstrip(b'\r\n')
        if stripped.startswith(b'data:'):
            lines.append(stripped[5:].lstrip(b' '))
        elif not stripped and lines:
            data = b'\n'.join(lines)
            lines.clear()
            if data == b'[DONE]':
                return
            event = json.loads(data)
            if not isinstance(event, dict):
                raise ValueError
            yield event
        if not line:
            return
    raise SeatError('等待 ChatGPT 套餐回复超时。')


def reply(access_token, model, messages, limit, *, active_http=None, on_delta=None):
    instructions = [m['content'] for m in messages if m['role'] == 'system']
    instructions.append(f'Keep the response within {limit} tokens.')
    payload = dict(model=model, instructions='\n\n'.join(instructions), store=False, stream=True,
                   input=[{'role': m['role'], 'content': m['content']} for m in messages if m['role'] in ('user', 'assistant')])
    chunks = []
    thinking_chunks = []
    with _response(access_token, '/v1/responses', payload, active_http=active_http) as response:
        for event in _events(response):
            kind = event.get('type')
            if kind == 'response.output_text.delta':
                delta = event['delta']
                chunks.append(delta)
                if callable(on_delta) and delta:
                    on_delta(delta, '')
            elif kind in ('response.reasoning_summary_text.delta', 'response.reasoning_text.delta'):
                tdelta = event.get('delta', '')
                if isinstance(tdelta, str) and tdelta:
                    thinking_chunks.append(tdelta)
                    if callable(on_delta):
                        on_delta('', tdelta)
            elif kind in ('response.failed', 'error', 'response.incomplete'):
                raise SeatError('ChatGPT 套餐请求未完成，请检查账户用量后重试。')
            elif kind == 'response.completed':
                text = ''.join(chunks)
                thinking = ''.join(thinking_chunks)
                if access_token in text or access_token in thinking:
                    raise ValueError
                usage = event.get('response', {}).get('usage') or {}
                counts = usage.get('input_tokens'), usage.get('output_tokens')
                if all(type(n) is int and n >= 0 for n in counts):
                    return Reply(text or '模型未返回可见正文，本次用量已计入对话。', *counts, False, model, thinking=thinking)
                if text.strip():
                    return Reply(text, estimate_messages(messages), estimate(text), True, model, thinking=thinking)
                raise ValueError
    raise SeatError('ChatGPT 回复流提前结束。')


_DEFAULT_REPLY = reply
