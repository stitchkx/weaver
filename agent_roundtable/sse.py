"""Standard-library Server-Sent Events (SSE) parser and provider delta extractors."""
from __future__ import annotations

import json
import time


def iter_sse_events(readline_fn, *, max_line: int = 1024 * 1024, max_total: int = 16 * 1024 * 1024,
                    deadline: float | None = None):
    """Yield (event_name, data_str) tuples from an SSE byte/str stream.

    - Ignores comment/heartbeat lines beginning with ':'.
    - Joins multiple 'data:' lines in one event with '\\n'.
    - Stops cleanly on '[DONE]' or EOF.
    """
    event_name = ''
    data_lines: list[str] = []
    total = 0

    while True:
        if deadline is not None and time.monotonic() >= deadline:
            raise TimeoutError('SSE stream timed out')
        raw = readline_fn(max_line + 1)
        if not raw:
            if data_lines:
                payload = '\n'.join(data_lines)
                data_lines.clear()
                if payload != '[DONE]':
                    yield (event_name, payload)
            return
        if isinstance(raw, bytes):
            total += len(raw)
            if len(raw) > max_line or total > max_total:
                raise ValueError('SSE stream exceeded size limit')
            line = raw.decode('utf-8', errors='replace')
        else:
            encoded_len = len(raw.encode('utf-8', errors='replace'))
            total += encoded_len
            if encoded_len > max_line or total > max_total:
                raise ValueError('SSE stream exceeded size limit')
            line = raw

        stripped = line.rstrip('\r\n')
        if not stripped:
            if data_lines:
                payload = '\n'.join(data_lines)
                ev = event_name
                data_lines.clear()
                event_name = ''
                if payload == '[DONE]':
                    return
                yield (ev, payload)
            else:
                event_name = ''
            continue
        if stripped.startswith(':'):
            continue
        field, sep, value = stripped.partition(':')
        if sep and value.startswith(' '):
            value = value[1:]
        if field == 'event':
            event_name = value
        elif field == 'data':
            data_lines.append(value)


def extract_openai_delta(obj: dict) -> tuple[str, str, tuple[int, int] | None]:
    """Extract (text_delta, thinking_delta, usage_tuple_or_None) from an OpenAI Chat Completions chunk."""
    text_delta = ''
    thinking_delta = ''
    usage = None
    choices = obj.get('choices')
    if isinstance(choices, list) and choices:
        first = choices[0]
        if isinstance(first, dict):
            delta = first.get('delta')
            if isinstance(delta, dict):
                c = delta.get('content')
                if isinstance(c, str):
                    text_delta = c
                r = delta.get('reasoning_content')
                if not isinstance(r, str):
                    r = delta.get('reasoning')
                if isinstance(r, str):
                    thinking_delta = r
    u = obj.get('usage')
    if isinstance(u, dict):
        pi, po = u.get('prompt_tokens'), u.get('completion_tokens')
        if type(pi) is int and pi >= 0 and type(po) is int and po >= 0:
            usage = (pi, po)
    return text_delta, thinking_delta, usage


def extract_anthropic_delta(event_name: str, obj: dict) -> tuple[str, str, int | None, int | None]:
    """Extract (text_delta, thinking_delta, input_tokens_or_None, output_tokens_or_None) from Anthropic SSE."""
    text_delta = ''
    thinking_delta = ''
    in_tok = None
    out_tok = None
    etype = obj.get('type') or event_name
    if etype == 'content_block_delta':
        delta = obj.get('delta')
        if isinstance(delta, dict):
            dtype = delta.get('type')
            if dtype == 'text_delta' and isinstance(delta.get('text'), str):
                text_delta = delta['text']
            elif dtype == 'thinking_delta' and isinstance(delta.get('thinking'), str):
                thinking_delta = delta['thinking']
    elif etype == 'message_start':
        msg = obj.get('message')
        if isinstance(msg, dict) and isinstance(msg.get('usage'), dict):
            val = msg['usage'].get('input_tokens')
            if type(val) is int and val >= 0:
                in_tok = val
    elif etype == 'message_delta':
        u = obj.get('usage')
        if isinstance(u, dict):
            val = u.get('output_tokens')
            if type(val) is int and val >= 0:
                out_tok = val
    return text_delta, thinking_delta, in_tok, out_tok


def extract_responses_delta(obj: dict) -> tuple[str, str, tuple[int, int] | None, str | None]:
    """Extract (text_delta, thinking_delta, usage_tuple_or_None, terminal_state) from OpenAI Responses SSE."""
    kind = obj.get('type')
    if kind == 'response.output_text.delta' and isinstance(obj.get('delta'), str):
        return obj['delta'], '', None, None
    if kind in ('response.reasoning_summary_text.delta', 'response.reasoning_text.delta') and isinstance(obj.get('delta'), str):
        return '', obj['delta'], None, None
    if kind == 'response.completed':
        resp = obj.get('response') if isinstance(obj.get('response'), dict) else {}
        u = resp.get('usage') if isinstance(resp.get('usage'), dict) else {}
        pi, po = u.get('input_tokens'), u.get('output_tokens')
        usage = (pi, po) if (type(pi) is int and pi >= 0 and type(po) is int and po >= 0) else None
        return '', '', usage, 'completed'
    if kind in ('response.failed', 'error', 'response.incomplete'):
        return '', '', None, 'failed'
    return '', '', None, None


def extract_partial_json_summary(raw: str) -> str:
    """Best-effort incremental extractor for the JSON string value of "summary" while streaming."""
    if not raw:
        return ''
    idx = raw.find('"summary"')
    if idx < 0:
        return ''
    colon = raw.find(':', idx + 9)
    if colon < 0:
        return ''
    i = colon + 1
    n = len(raw)
    while i < n and raw[i] in ' \t\r\n':
        i += 1
    if i >= n or raw[i] != '"':
        return ''
    i += 1
    out: list[str] = []
    esc = False
    while i < n:
        ch = raw[i]
        if esc:
            if ch == 'n':
                out.append('\n')
            elif ch == 'r':
                out.append('\r')
            elif ch == 't':
                out.append('\t')
            elif ch in ('"', '\\', '/'):
                out.append(ch)
            elif ch == 'u' and i + 4 < n:
                hex_part = raw[i + 1:i + 5]
                try:
                    out.append(chr(int(hex_part, 16)))
                    i += 4
                except ValueError:
                    break
            else:
                out.append(ch)
            esc = False
        elif ch == '\\':
            esc = True
        elif ch == '"':
            break
        else:
            out.append(ch)
        i += 1
    return ''.join(out)
