"""Text-only model calls through the provider selected by the local owner."""
import http.client
import json
from contextlib import nullcontext
from dataclasses import dataclass, field
from uuid import NAMESPACE_URL, uuid4, uuid5

from agent_roundtable import __version__
from agent_roundtable.seats import Reply, Seat, SeatError, UpstreamError
from agent_roundtable.tokens import estimate, estimate_messages
from .diagnostics import RecentCalls
from .providers import ProviderError, Providers, endpoint, valid_model


@dataclass
class DirectSeat(Seat):
    room_id: str | None = field(default=None, repr=False, compare=False, kw_only=True)
    calls: RecentCalls = field(default_factory=RecentCalls, repr=False, compare=False, kw_only=True)
    providers: Providers = field(kw_only=True, repr=False)
    kind = 'direct'

    def reply(self, messages, max_tokens):
        _, pid, model = self.model.split('/', 2)
        context = dict(room_id=self.room_id, seat_id=self.id, provider_id=pid)
        if pid == 'chatgpt':
            profile_id, separator, slug = model.partition('/')
            if not separator:
                raise SeatError('请重新选择已授权的 ChatGPT 席位。')
            return self.calls.call_messages(
                'chatgpt', slug, messages,
                lambda outbound: self.providers.chatgpt.reply(profile_id, slug, outbound, max_tokens),
                **context,
            )

        def execute(outbound):
            try:
                target = self.providers.resolve(pid, model)
            except ProviderError as exc:
                raise SeatError(str(exc)) from None
            conversation = (pid, self.room_id) if self.room_id else None
            active_http = getattr(self.providers, 'active_http', None)
            if active_http is not None and complete is _DEFAULT_COMPLETE:
                return complete(target, outbound, max_tokens, conversation=conversation, active_http=active_http)
            return complete(target, outbound, max_tokens, conversation=conversation)

        return self.calls.call_messages('direct', model, messages, execute, **context)


def _opencode_go(url):
    return (url.scheme == 'https' and url.hostname.rstrip('.') == 'opencode.ai'
            and url.port in (None, 443) and url.path.rstrip('/') == '/inference/go/openai/v1')


def request_json(target, method, suffix, payload=None, timeout=120, *, conversation=None, active_http=None):
    protocol, address, _, key = target
    url = endpoint(address)
    path = url.path.rstrip('/') + suffix
    headers = {'Accept': 'application/json'}
    if method == 'POST' and _opencode_go(url):
        session = uuid5(NAMESPACE_URL, 'Weaver/OpenCode/' + '/'.join(conversation)) if conversation else uuid4()
        headers['x-opencode-session'] = 'ses_' + session.hex
        headers['User-Agent'] = f'Weaver/{__version__}'
    if protocol == 'anthropic':
        headers['anthropic-version'] = '2023-06-01'
        if address.rstrip('/') == 'https://api.synthetic.new/anthropic/v1':
            headers['Authorization'] = 'Bearer ' + key
        else:
            headers['x-api-key'] = key
    else:
        headers['Authorization'] = 'Bearer ' + key
    body = None
    if payload is not None:
        body = json.dumps(payload).encode()
        headers['Content-Type'] = 'application/json'
    if url.scheme == 'https':
        conn = http.client.HTTPSConnection(url.hostname, url.port, timeout=timeout)
    else:
        host = '127.0.0.1' if url.hostname == 'localhost' else url.hostname
        conn = http.client.HTTPConnection(host, url.port, timeout=timeout)
    try:
        with (active_http.track(conn) if active_http is not None else nullcontext(conn)):
            conn.request(method, path, body, headers)
            with conn.getresponse() as response:
                if not 200 <= response.status < 300:
                    raise UpstreamError.http('直连服务商', response.status, response.getheader('Retry-After'))
                raw = response.read(2 * 1024 * 1024 + 1)
        if len(raw) > 2 * 1024 * 1024:
            raise ValueError
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError
        return data
    except TimeoutError:
        raise UpstreamError('等待直连服务商响应超时，请稍后重试。', 'timeout') from None
    except OSError:
        raise UpstreamError('无法连接直连服务商，请检查网络或服务地址后重试。', 'upstream_unavailable') from None
    except (http.client.HTTPException, ValueError, RecursionError):
        raise UpstreamError('直连服务商返回无效数据，请检查服务地址和协议设置。', 'invalid_response') from None
    finally:
        conn.close()


def complete(target, messages, max_tokens, timeout=120, *, conversation=None, active_http=None):
    protocol, address, model, key = target
    payload = {'model': model}
    if protocol == 'anthropic':
        suffix = '/messages'
        system = '\n\n'.join(m['content'] for m in messages if m['role'] == 'system')
        if system:
            payload['system'] = system
        payload.update(max_tokens=max_tokens, messages=[m for m in messages if m['role'] != 'system'])
    elif protocol == 'responses':
        suffix = '/responses'
        payload.update(input=messages, max_output_tokens=max_tokens, store=False)
    else:
        suffix = '/chat/completions'
        modern = model.startswith(('gpt-5', 'o1', 'o3', 'o4')) or (
            endpoint(address).hostname == 'api.openai.com' and model.startswith('gpt-'))
        limit_field = 'max_completion_tokens' if modern else 'max_tokens'
        payload.update(messages=messages, **{limit_field: max_tokens})
    if active_http is not None and request_json is _DEFAULT_REQUEST_JSON:
        data = request_json(target, 'POST', suffix, payload, timeout, conversation=conversation, active_http=active_http)
    else:
        data = request_json(target, 'POST', suffix, payload, timeout, conversation=conversation)
    try:
        usage = data.get('usage') or {}
        if protocol == 'anthropic':
            blocks = data['content']
            if not isinstance(blocks, list) or any(b['type'] not in ('text', 'thinking', 'redacted_thinking') for b in blocks):
                raise ValueError
            text = ''.join(b['text'] for b in blocks if b['type'] == 'text')
            inputs = [usage.get('input_tokens'), usage.get('cache_creation_input_tokens', 0),
                      usage.get('cache_read_input_tokens', 0)]
            total_in = sum(inputs) if all(type(n) is int and n >= 0 for n in inputs) else None
            counts = total_in, usage.get('output_tokens')
        elif protocol == 'responses':
            if data.get('status') not in ('completed', 'incomplete'):
                raise ValueError
            parts = []
            for item in data['output']:
                if item['type'] == 'reasoning':
                    continue
                if item['type'] != 'message' or item['role'] != 'assistant':
                    raise ValueError
                for block in item['content']:
                    if block['type'] != 'output_text':
                        raise ValueError
                    parts.append(block['text'])
            text = ''.join(parts)
            counts = usage.get('input_tokens'), usage.get('output_tokens')
            if not text.strip() and all(type(n) is int and n >= 0 for n in counts):
                text = '模型未返回可见正文，本次用量已计入对话。'
        else:
            choice = data['choices'][0]['message']
            if choice.get('tool_calls') or choice.get('function_call'):
                raise ValueError
            text = choice['content']
            counts = usage.get('prompt_tokens'), usage.get('completion_tokens')
        if not isinstance(text, str) or not text.strip() or key in text:
            raise ValueError
        text.encode('utf-8')
        if all(type(count) is int and count >= 0 for count in counts):
            return Reply(text, *counts, False, model)
        return Reply(text, estimate_messages(messages), estimate(text), True, model)
    except (OSError, http.client.HTTPException, ValueError, KeyError, AttributeError, TypeError, IndexError, RecursionError):
        raise UpstreamError('直连服务商未返回有效的纯文本回复，请检查模型和协议设置。', 'invalid_response') from None


_DEFAULT_REQUEST_JSON = request_json
_DEFAULT_COMPLETE = complete


def discovered_models(target):
    entries = request_json(target, 'GET', '/models', timeout=15).get('data')
    if not isinstance(entries, list):
        raise SeatError('服务商未返回模型目录。')
    models = []
    opencode_go = _opencode_go(endpoint(target[1]))
    for entry in entries:
        if not isinstance(entry, dict) or not valid_model(entry.get('id')) or target[3] in entry['id']:
            continue
        if opencode_go:
            go = entry.get('go')
            free = isinstance(go, dict) and go.get('monthly_usage', {}) is None
            if entry.get('type') not in (None, 'chat') or free:
                continue
        models.append(entry['id'])
    return list(dict.fromkeys(models))


def discover(providers, pid):
    target = providers.resolve(pid, probe=True)
    try:
        return {'models': discovered_models(target)}
    except SeatError:
        raise ProviderError('无法读取模型目录，可手动输入模型 ID。', 502) from None


def probe(providers, pid, calls):
    try:
        target = providers.resolve(pid, probe=True)
        if target[2] is None:
            discovered_models(target)
            return {'ok': True, 'message': '已连接模型目录。'}
        calls.call('direct', target[2], complete, target, [{'role': 'user', 'content': 'Reply OK.'}],
                   32, timeout=15, provider_id=pid)
    except (ProviderError, SeatError) as exc:
        return {'ok': False, 'message': str(exc)}
    return {'ok': True, 'message': '已收到模型回复。'}
