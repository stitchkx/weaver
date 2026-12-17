"""仅监听 IPv4 回环地址的 M2 服务。"""

from __future__ import annotations

import asyncio
import hmac
import http.client
import json
import re
import secrets
import sqlite3
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import dataclass, field
from dataclasses import asdict
from datetime import datetime, timezone
from functools import partial
from pathlib import Path

from aiohttp import WSMsgType, web

from agent_roundtable.budget import BudgetConfig
from agent_roundtable.chat import ChatRoom, ChatTurn
from agent_roundtable.room import Message, OPEN, Room, RoomConfig
from agent_roundtable.seats import GatewaySeat, Reply, SeatError, UpstreamError
from agent_roundtable.sse import extract_openai_delta, iter_sse_events
from agent_roundtable.tokens import estimate, estimate_messages
from web import asset

from .intent_assist import register as register_intent_assist
from .artifacts import register_artifacts
from .work_mode import register as register_work_mode
from . import web_research
from .error_log import ErrorLog
from .inflight_http import ActiveConnections, ShutdownAborted
from .diagnostics import RecentCalls
from .usage import UsageLedger
from .redaction import RedactionStats
from .direct import DirectSeat, discover, probe
from .providers import Providers, ProviderError, discover_draft
from .chatgpt import register as register_chatgpt

from .imports import save_archive
from .store import Store
from .chat_history import checkpoint, restore
from .updates import check_latest
from .drafts import register_drafts
from .preferences import Preferences, register_preferences
from .names import model_names, present
from .magpie import DEFAULT_PORT, ENV_PORT, LOOPBACK, MagpieSettings, valid_port

OWNER = 'owner'
COOKIE = 'roundtable_session'
SESSION_USER = web.RequestKey('session_user', str)
GATEWAY = (LOOPBACK, DEFAULT_PORT)
# Magpie owns the catalog. Reserve Weaver's direct routes and the unaudited
# Claude CLI namespace. Nested model paths and context suffixes stay intact.
MODEL = re.compile(
    r'(?=.{1,255}\Z)(?!(?i:direct|claude|claude-cli|claude-code)/)'
    r'[A-Za-z0-9_][A-Za-z0-9_.-]*(?:/(?!\.{1,2}(?:/|\Z))[A-Za-z0-9_.:@+-]+)+',
    re.ASCII,
)
ROOM_ID = re.compile(r'[0-9a-f]{32}', re.ASCII)
MAX_ROOM = 1_000_000
MAX_GATEWAY_BODY = 2 * 1024 * 1024
ASSETS = {'/': ('index.html', 'text/html'), '/index.html': ('index.html', 'text/html'),
          '/weaver.svg': ('weaver.svg', 'image/svg+xml'), '/favicon.ico': ('weaver.ico', 'image/x-icon'),
          '/navigation.css': ('navigation.css', 'text/css'),
          '/mentions.js': ('mentions.js', 'text/javascript'), '/mentions.css': ('mentions.css', 'text/css'),
          '/work.js': ('work.js', 'text/javascript'), '/work.css': ('work.css', 'text/css'),
          '/intent-assist.js': ('intent-assist.js', 'text/javascript'),
          '/imports.js': ('imports.js', 'text/javascript'),
          '/artifacts.js': ('artifacts.js', 'text/javascript'),
          '/activity.js': ('activity.js', 'text/javascript'), '/activity.css': ('activity.css', 'text/css'),
          '/diagnostics.js': ('diagnostics.js', 'text/javascript'),
          '/backup.js': ('backup.js', 'text/javascript'), '/avatar.js': ('avatar.js', 'text/javascript'), '/rules.js': ('rules.js', 'text/javascript'),
          '/i18n.js': ('i18n.js', 'text/javascript'),
          '/work-results.js': ('work-results.js', 'text/javascript'),
          '/work-search.js': ('work-search.js', 'text/javascript'),
          '/work-discuss.js': ('work-discuss.js', 'text/javascript'),
          '/katex.min.js': ('katex.min.js', 'text/javascript'),
          '/markdown.js': ('markdown.js', 'text/javascript'), '/library.js': ('library.js', 'text/javascript'),
          '/step-timeline.js': ('step-timeline.js', 'text/javascript'),
          '/plans.js': ('plans.js', 'text/javascript'), '/chatgpt.js': ('chatgpt.js', 'text/javascript'),
          '/codex-preview.mjs': ('codex-preview.mjs', 'text/javascript'),
          '/providers.css': ('providers.css', 'text/css'),
          '/smol-toml.mjs': ('smol-toml.mjs', 'text/javascript'),
          '/providers.js': ('providers.js', 'text/javascript'), '/themes.js': ('themes.js', 'text/javascript'), '/ai-avatars.js': ('ai-avatars.js', 'text/javascript'),
          '/model-picker.js': ('model-picker.js', 'text/javascript'), '/model-picker.css': ('model-picker.css', 'text/css'),
          '/app.js': ('app.js', 'text/javascript'), '/style.css': ('style.css', 'text/css')}
RANGES = {'room_tokens': (1, MAX_ROOM), 'reply_tokens': (1, 8192),
          'context_tokens': (1, 65536), 'max_rounds': (1, 100)}
FIELDS = set(RANGES) | {'topic', 'models', 'converge_at', 'blind'}
LIMIT_NOTE = '调用前按估算输入和回复上限校验预算。网关实际用量可能与估算有差异，终答也受剩余额度和上下文限制。'


class Problem(Exception):
    def __init__(self, status: int, message: str, *, code: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code


def reject_constant(value: str):
    raise ValueError('JSON 数字必须有限')


def decode_json(data: bytes):
    return json.loads(data.decode('utf-8'), parse_constant=reject_constant)


class GatewayOffline(UpstreamError):
    pass


SHUTDOWN_GRACE_SECONDS = 1.5


def gateway_json(method: str, path: str, payload: dict | None = None, *, port: int | None = None,
                 active_http: ActiveConnections | None = None) -> dict:
    connection = http.client.HTTPConnection(LOOPBACK, GATEWAY[1] if port is None else port,
                                           timeout=10 if method == 'GET' else 120)
    headers = {'Authorization': 'Bearer magpie', 'Accept': 'application/json'}
    body = None
    if payload is not None:
        headers['Content-Type'] = 'application/json'
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    received_headers = False
    try:
        with (active_http.track(connection) if active_http is not None else nullcontext(connection)):
            connection.request(method, path, body=body, headers=headers)
            with connection.getresponse() as response:
                connection._response = response
                received_headers = True
                if not 200 <= response.status < 300:
                    raise UpstreamError.http('Magpie 本机网关', response.status, response.getheader('Retry-After'))
                raw = response.read(MAX_GATEWAY_BODY + 1)
        if len(raw) > MAX_GATEWAY_BODY:
            raise UpstreamError('Magpie 本机网关响应超出接收上限，请缩短请求后重试。', 'invalid_response')
        result = decode_json(raw)
        if not isinstance(result, dict):
            raise ValueError()
        return result
    except TimeoutError:
        failure = UpstreamError if received_headers else GatewayOffline
        raise failure('等待 Magpie 本机网关响应超时，请检查网关状态后重试。', 'timeout') from None
    except (OSError, http.client.HTTPException):
        if active_http is not None and active_http.aborted:
            raise ShutdownAborted('Application is shutting down') from None
        if not received_headers:
            raise GatewayOffline('无法连接 Magpie 本机网关，请检查 Magpie 是否运行。', 'upstream_unavailable') from None
        raise UpstreamError('Magpie 本机网关响应中断，请检查网关状态后重试。', 'upstream_unavailable') from None
    except (ValueError, RecursionError):
        if active_http is not None and active_http.aborted:
            raise ShutdownAborted('Application is shutting down') from None
        raise UpstreamError('Magpie 本机网关返回无效数据，请检查网关和模型设置。', 'invalid_response') from None
    finally:
        connection.close()


def gateway_stream(path: str, payload: dict, *, port: int | None = None,
                   active_http: ActiveConnections | None = None, on_delta=None) -> tuple[str, str, tuple[int, int] | None] | dict:
    """Stream /v1/chat/completions from local Magpie gateway.

    Returns either (text, thinking, usage_tuple_or_None) for SSE, or a parsed dict if the gateway
    returned a non-streaming application/json response.
    """
    connection = http.client.HTTPConnection(LOOPBACK, GATEWAY[1] if port is None else port, timeout=120)
    headers = {'Authorization': 'Bearer magpie', 'Accept': 'text/event-stream, application/json',
               'Content-Type': 'application/json'}
    stream_payload = dict(payload, stream=True, stream_options={'include_usage': True})
    body = json.dumps(stream_payload, ensure_ascii=False).encode('utf-8')
    received_headers = False
    chunks: list[str] = []
    thinking_chunks: list[str] = []
    usage_pair: tuple[int, int] | None = None
    try:
        with (active_http.track(connection) if active_http is not None else nullcontext(connection)):
            connection.request('POST', path, body=body, headers=headers)
            with connection.getresponse() as response:
                connection._response = response
                received_headers = True
                if not 200 <= response.status < 300:
                    raise UpstreamError.http('Magpie 本机网关', response.status, response.getheader('Retry-After'))
                ctype = (response.getheader('Content-Type') or '').split(';', 1)[0].strip().lower()
                if ctype != 'text/event-stream':
                    raw = response.read(MAX_GATEWAY_BODY + 1)
                    if len(raw) > MAX_GATEWAY_BODY:
                        raise UpstreamError('Magpie 本机网关响应超出接收上限，请缩短请求后重试。', 'invalid_response')
                    result = decode_json(raw)
                    if not isinstance(result, dict):
                        raise ValueError()
                    return result
                for _ev, data_str in iter_sse_events(response.readline):
                    try:
                        obj = json.loads(data_str)
                    except ValueError:
                        continue
                    if not isinstance(obj, dict):
                        continue
                    td, thd, u = extract_openai_delta(obj)
                    if u is not None:
                        usage_pair = u
                    if td:
                        chunks.append(td)
                    if thd:
                        thinking_chunks.append(thd)
                    if (td or thd) and callable(on_delta):
                        on_delta(td, thd)
        return ''.join(chunks), ''.join(thinking_chunks), usage_pair
    except (UpstreamError, ShutdownAborted):
        raise
    except TimeoutError:
        failure = UpstreamError if received_headers else GatewayOffline
        raise failure('等待 Magpie 本机网关响应超时，请检查网关状态后重试。', 'timeout') from None
    except (OSError, http.client.HTTPException):
        if active_http is not None and active_http.aborted:
            raise ShutdownAborted('Application is shutting down') from None
        if not received_headers:
            raise GatewayOffline('无法连接 Magpie 本机网关，请检查 Magpie 是否运行。', 'upstream_unavailable') from None
        raise UpstreamError('Magpie 本机网关响应中断，请检查网关状态后重试。', 'upstream_unavailable') from None
    except (ValueError, RecursionError):
        if active_http is not None and active_http.aborted:
            raise ShutdownAborted('Application is shutting down') from None
        raise UpstreamError('Magpie 本机网关返回无效数据，请检查网关和模型设置。', 'invalid_response') from None
    finally:
        connection.close()


_DEFAULT_GATEWAY_JSON = gateway_json


def gateway_request(port, active_http=None):
    kwargs = {}
    if port is not None:
        kwargs['port'] = port
    if active_http is not None and gateway_json is _DEFAULT_GATEWAY_JSON:
        kwargs['active_http'] = active_http
    return partial(gateway_json, **kwargs) if kwargs else gateway_json


def read_catalog(port=None) -> list[str]:
    entries = gateway_request(port)('GET', '/v1/models').get('data')
    if not isinstance(entries, list):
        raise SeatError('模型目录格式无效。')
    return sorted({entry['id'] for entry in entries if isinstance(entry, dict)
                   and isinstance(entry.get('id'), str) and MODEL.fullmatch(entry['id'])})


def catalog(port=None) -> list[str]:
    try:
        return read_catalog(port)
    except SeatError:
        raise Problem(502, '无法读取本机模型目录。') from None


def gateway_status(port=None):
    models = []
    try:
        models = read_catalog(port)
        status = 'ready' if models else 'empty'
    except GatewayOffline:
        status = 'offline'
    except SeatError:
        status = 'unavailable'
    return {'address': f'http://{LOOPBACK}:{GATEWAY[1] if port is None else port}/v1', 'reachable': status != 'offline',
            'catalogStatus': status, 'models': models}


@dataclass
class LocalSeat(GatewaySeat):
    room_id: str | None = field(default=None, repr=False, compare=False, kw_only=True)
    calls: RecentCalls = field(default_factory=RecentCalls, repr=False, compare=False, kw_only=True)
    magpie: MagpieSettings | None = field(default=None, repr=False, compare=False, kw_only=True)
    active_http: ActiveConnections | None = field(default=None, repr=False, compare=False, kw_only=True)

    def reply(self, messages, max_tokens, *, on_delta=None):
        if callable(on_delta) and gateway_json is _DEFAULT_GATEWAY_JSON:
            return self.calls.call_messages(
                'magpie', self.model, messages,
                lambda outbound, cb: self._reply_stream(outbound, max_tokens, cb),
                on_delta=on_delta, room_id=self.room_id, seat_id=self.id,
            )
        return self.calls.call_messages(
            'magpie', self.model, messages,
            lambda outbound: super(LocalSeat, self).reply(outbound, max_tokens),
            room_id=self.room_id, seat_id=self.id,
        )

    def _reply_stream(self, messages, max_tokens, on_delta):
        if MODEL.fullmatch(self.model) is None:
            raise SeatError('请选择目录中已开放的纯聊天路由。')
        port = self.magpie.selection()[0] if self.magpie is not None else None
        payload = {
            'model': self.model, 'messages': messages,
            self.max_tokens_param: max_tokens, 'temperature': self.temperature, 'tool_choice': 'none',
        }
        emitted = False

        def _track_delta(td, thd):
            nonlocal emitted
            if td or thd:
                emitted = True
            on_delta(td, thd)

        try:
            res = gateway_stream('/v1/chat/completions', payload, port=port,
                                 active_http=self.active_http, on_delta=_track_delta)
        except ShutdownAborted:
            raise
        except SeatError as exc:
            if emitted or getattr(exc, 'status', None) not in (400, 422, 501):
                raise
            reply = super(LocalSeat, self).reply(messages, max_tokens)
            on_delta(reply.text, getattr(reply, 'thinking', ''))
            return reply

        if isinstance(res, dict):
            choices = res.get('choices')
            first = choices[0] if isinstance(choices, list) and choices else None
            message = first.get('message') if isinstance(first, dict) else None
            if (not isinstance(message, dict) or not isinstance(message.get('content'), str)
                    or not message['content'].strip() or message.get('tool_calls') or message.get('function_call')):
                raise UpstreamError('Magpie 本机网关未返回纯文本回复，请检查所选模型。', 'invalid_response')
            text = message['content']
            thinking = message.get('reasoning_content') if isinstance(message.get('reasoning_content'), str) else ''
            on_delta(text, thinking)
            usage = res.get('usage')
            if (isinstance(usage, dict) and all(type(usage.get(k)) is int and usage[k] >= 0
                                                for k in ('prompt_tokens', 'completion_tokens'))):
                return Reply(text, usage['prompt_tokens'], usage['completion_tokens'], False, self.model, thinking=thinking)
            return Reply(text, estimate_messages(messages), estimate(text), True, self.model, thinking=thinking)

        text, thinking, usage_pair = res
        if not text.strip():
            if not emitted:
                reply = super(LocalSeat, self).reply(messages, max_tokens)
                on_delta(reply.text, getattr(reply, 'thinking', ''))
                return reply
            raise UpstreamError('Magpie 本机网关未返回纯文本回复，请检查所选模型。', 'invalid_response')
        if usage_pair is not None:
            return Reply(text, usage_pair[0], usage_pair[1], False, self.model, thinking=thinking)
        return Reply(text, estimate_messages(messages), estimate(text), True, self.model, thinking=thinking)

    def quota(self):
        return None  # Room status displays room accounting, not private subscription data.

    def _post(self, path: str, payload: dict) -> dict:
        if MODEL.fullmatch(self.model) is None:
            raise SeatError('请选择目录中已开放的纯聊天路由。')
        port = self.magpie.selection()[0] if self.magpie is not None else None
        data = gateway_request(port, self.active_http)('POST', '/v1' + path, payload)
        choices = data.get('choices')
        first = choices[0] if isinstance(choices, list) and choices else None
        message = first.get('message') if isinstance(first, dict) else None
        if (not isinstance(message, dict) or not isinstance(message.get('content'), str)
                or not message['content'].strip() or message.get('tool_calls') or message.get('function_call')):
            raise UpstreamError('Magpie 本机网关未返回纯文本回复，请检查所选模型。', 'invalid_response')
        try:
            message['content'].encode('utf-8')
        except UnicodeError:
            raise UpstreamError('Magpie 本机网关返回的文本无效，请稍后重试。', 'invalid_response') from None
        usage = data.get('usage')
        if not isinstance(usage, dict) or not all(type(usage.get(k)) is int and usage[k] >= 0
                                                  for k in ('prompt_tokens', 'completion_tokens')):
            data.pop('usage', None)
        return data


class LocalRoom(Room):

    def _call(self, seat, msgs, est_in, kind):
        reply = super()._call(seat, msgs, est_in, kind)
        if kind == 'blind' and reply is not None:
            # 盲答内容仍由引擎统一公布，已完成调用的用量可以先保存。
            self._emit('blind_usage')
        return reply


def validated_text(value, name: str, maximum: int) -> str:
    if not isinstance(value, str):
        raise Problem(400, f'{name}必须是文本。')
    value = value.strip()
    try:
        value.encode('utf-8')
    except UnicodeError:
        raise Problem(400, f'{name}包含无效字符。') from None
    if not 1 <= len(value) <= maximum or '\x00' in value:
        raise Problem(400, f'{name}须为 1 至 {maximum} 个字符。')
    return value


def local_seat(fields, direct, providers, magpie=None):
    if direct:
        return DirectSeat(**fields, providers=providers)
    limit = 'max_completion_tokens' if fields['model'].startswith('codex/gpt-') else 'max_tokens'
    return LocalSeat(**fields, max_tokens_param=limit, magpie=magpie,
                     active_http=getattr(providers, 'active_http', None))


def prepare_room(data: dict, room_id: str, providers: Providers | None = None,
                 calls: RecentCalls | None = None, magpie: MagpieSettings | None = None) -> Room:
    mode = data.get('mode', 'round' if data.get('blind') is True else 'chat')
    if mode not in ('round', 'mention', 'chat'):
        raise Problem(400, '未知房间模式。')
    if data.keys() - {'mode', 'discussion_rounds', 'lead_writer'} != FIELDS:
        raise Problem(400, '房间设置字段缺失或包含未知字段。')
    discussion_rounds = data.get('discussion_rounds', 1)
    if type(discussion_rounds) is not int or not 1 <= discussion_rounds <= 5:
        raise Problem(400, 'discussion_rounds 必须为 1 至 5 的整数。')
    lead_writer = data.get('lead_writer', None)
    if lead_writer is not None and (not isinstance(lead_writer, str) or not re.fullmatch(r's[1-8]', lead_writer)):
        raise Problem(400, 'lead_writer 必须为有效席位标识或为空。')
    topic = validated_text(data['topic'], '话题', 4000)
    models = data['models']
    if not isinstance(models, list) or not 1 <= len(models) <= 8:
        raise Problem(400, '请选择 1 至 8 个模型席位。')
    direct = set(providers.routes()) if providers else set()
    for model in models:
        if not isinstance(model, str) or model not in direct and MODEL.fullmatch(model) is None:
            raise Problem(400, '请选择目录中已开放的纯聊天路由。')

    values = {}
    for name, (minimum, maximum) in RANGES.items():
        value = data[name]
        if type(value) is not int:
            raise Problem(400, f'{name} 必须为整数。')
        values[name] = max(minimum, min(value, maximum))
    ratio = data['converge_at']
    if type(ratio) not in (int, float):
        raise Problem(400, 'converge_at 必须为有限数字。')
    if type(ratio) is float and not -float('inf') < ratio < float('inf'):
        raise Problem(400, 'converge_at 必须为有限数字。')
    blind = data['blind']
    if type(blind) is not bool:
        raise Problem(400, 'blind 必须为布尔值。')
    budget = BudgetConfig(**values, converge_at=float(max(0.05, min(ratio, 0.95))))
    if blind and mode == 'chat':
        raise Problem(400, '盲答需要轮次模式。')
    task = None
    if blind:
        task = {'task_id': room_id, 'question': topic, 'schema_json': {
            'type': 'object', 'properties': {'answer': {'type': 'string'}}, 'required': ['answer'],
        }}
    seats = []
    for index, (model, name) in enumerate(zip(models, model_names(models)), 1):
        fields = dict(id=f's{index}', owner=OWNER, label=name, model=model, room_id=room_id)
        if calls is not None:
            fields['calls'] = calls
        seats.append(local_seat(fields, model in direct, providers, magpie))
    try:
        engine = ChatRoom if mode == 'chat' else LocalRoom
        room = engine(RoomConfig(room_id=room_id, topic=topic, budget=budget, owner=OWNER,
                                 mode=mode, rounds_per_trigger=discussion_rounds,
                                 lead_writer=lead_writer if mode == 'chat' else None,
                                 max_admins=0, task=task), seats)
    except ValueError as exc:
        raise Problem(400, str(exc)) from None
    if blind and any(estimate_messages(room._blind_messages(seat)) > budget.context_tokens for seat in seats):
        raise Problem(400, '盲答题面超过上下文上限。请缩短话题或增加上下文额度。')
    return room


def snapshot(room: Room) -> dict:
    budget = room.budget
    messages = []
    for event in room.events:
        kind = event['type']
        if kind == 'history_notice':
            messages.append(event['entry'])
            continue
        if kind == 'message':
            message = event['message']
            entry = {key: message[key] for key in ('kind', 'author', 'text', 'tag')}
            entry.update(message_id=message['id'], pinned=message['id'] in room.pinned)
            if message.get('seat_id'):
                entry['seat_id'] = message['seat_id']
            if message.get('thinking'):
                entry['thinking'] = message['thinking']
            messages.append(entry)
            continue
        if kind == 'hint':
            text = event['text']
        elif kind == 'mute':
            label = next(s.label for s in room.seats if s.id == event['seat'])
            text = f'{label} 已静音，直到解除静音。' if event['muted'] else f'{label} 已恢复发言。'
        elif kind == 'denied':
            text = event['reason']
        elif kind == 'error':
            label = next(s.label for s in room.seats if s.id == event['seat'])
            text = f'{label} 本次未能回复。'
        elif kind == 'renew':
            text = f'房间已续加 {event["extra"]} token，总额度为 {event["new_limit"]} token。'
        elif kind == 'status':
            text = f'阶段 {event["phase"]}，第 {event["round"]} 轮，已用 {event["budget"]["spent"]} / {event["budget"]["limit"]} token。'
        else:
            continue
        messages.append({'kind': 'system', 'author': '房间', 'text': text, 'tag': kind})
    return {'id': room.cfg.room_id, 'topic': room.cfg.topic, 'phase': room.phase,
            'mode': room.cfg.mode, 'thinking': getattr(room, 'thinking', ''),
            **({'temporary': True} if getattr(room, 'temporary', False) else {}),
            **({'can_retry': room.failed_turn is not None, 'chat_roles': dict(room.chat_roles), 'chat_rule': room.chat_rule,
                'failed_reply_model': (room.failed_turn.seat.model if room.failed_turn and not room.failed_turn.summary_sources else None),
                'chat_paused': room.chat_paused, 'chat_mode': room.chat_mode, 'chat_style': room.chat_style,
                'chat_pace': room.chat_pace, 'chat_rounds': room.chat_rounds,
                'lead_writer': room.lead_writer} if isinstance(room, ChatRoom) else {}),
            'spent': budget.spent, 'limit': budget.limit, 'converge_at': budget.cfg.converge_at,
            'seats': [{'id': seat.id, 'label': seat.label, 'model': seat.model, 'spent': budget.by_seat[seat.id],
                       'cap': budget.seat_limit[seat.id], 'muted': seat.id in room.muted} for seat in room.seats],
            'messages': messages,
            **({'steps': list(getattr(room, '_steps', ()))} if getattr(room, '_steps', None) else {}),
            **({'web_research': dict(getattr(room, '_web_meta', None))} if getattr(room, '_web_meta', None) else {}),
            'archived': False, 'user_archived': False}


def validate_command_input(room: Room, text: str) -> None:
    parts = text.split()
    command, args = parts[0], parts[1:]
    identity_commands = {'/admin', '/设管理员', '/unadmin', '/撤管理员', '/transfer', '/转让'}
    if command in identity_commands and len(args) == 1 and args[0].lstrip('@') != OWNER:
        raise Problem(400, '该身份在此本机服务中不存在。')
    if command in ('/renew', '/续') and len(args) == 1:
        operand, limit = args[0], max(0, MAX_ROOM - room.budget.limit)
    elif command in ('/seatcap', '/席位额度') and len(args) == 2:
        operand, limit = args[1], MAX_ROOM
    else:
        return
    if operand.isdecimal():
        # 长度先行，避免解析超大整数。具体命令与权限仍由 Room.post 处理。
        if len(operand) > 10 or int(operand) > limit:
            raise Problem(400, f'此额度最多可输入 {limit} token。')


class Service:
    def __init__(self, store: Store, loop: asyncio.AbstractEventLoop, invalidate, emit_live=None):
        self.store = store
        self.active_http = ActiveConnections()
        self.ledger = UsageLedger(store)
        self.redaction_stats = RedactionStats(store)
        self.calls = RecentCalls(
            self.ledger,
            redaction_rules=lambda: Preferences(store.path.parent).read().get('redaction'),
            redaction_stats=self.redaction_stats,
        )
        self.providers = Providers(store.path.parent, active_http=self.active_http)
        self.web_search = web_research.WebSearchStore(store.path.parent)
        self.magpie = MagpieSettings(store.path.parent)
        self.loop = loop
        self.invalidate = invalidate
        self.emit_live = emit_live or (lambda _rid, _ev: None)
        self.quarantined: set[str] = set()
        self.rooms: dict[str, Room] = {}
        self.accepted_posts: dict[str, dict[str, str]] = {}
        self.accepted_forks: dict[tuple[str, str], str] = {}
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix='roundtable')
        self.gateway_workers = ThreadPoolExecutor(max_workers=4, thread_name_prefix='chat-gateway')
        self.stopping = False
        self._workers_closed = False
        self.intent_busy = set()

    def validate_group_routes(self, members):
        # Templates may outlive a gateway outage. Only execution needs its live catalog.
        if not isinstance(members, list):
            raise Problem(400, '群组需要 1–5 位成员。')
        direct = set(self.providers.routes())
        for member in members:
            model = member.get('model') if isinstance(member, dict) else None
            if not isinstance(model, str) or not (
                model in direct if model.startswith('direct/') else MODEL.fullmatch(model)
            ):
                raise Problem(400, '群组成员的模型无效。')

    def gateway_catalog(self):
        port, _ = self.magpie.selection()
        return catalog(port)

    def load_chat(self, state, engine):
        seats = []
        for row in state['seats']:
            model = row['model']
            fields = dict(id=row['id'], label=row['label'], owner=OWNER, model=model, calls=self.calls, room_id=state['id'])
            direct = model.startswith('direct/') and len(model.split('/', 2)) == 3
            if not direct and not MODEL.fullmatch(model):
                raise ValueError('无效的历史席位路由。')
            seats.append(local_seat(fields, direct, self.providers, self.magpie))
        room = restore(state, engine, seats)
        if engine:
            self.accepted_posts[state['id']] = engine.get('accepted', {})
        return room

    def set_lead_writer(self, rid, lw):
        room = self.rooms.get(rid)
        if not isinstance(room, ChatRoom) or room.phase != 'open':
            raise Problem(409, '只能修改进行中的群聊主笔。')
        if lw is not None and lw not in room.by_id:
            raise Problem(400, '该席位不在当前对话中。')
        room.lead_writer = lw
        state = snapshot(room)
        self.save_room(room, state)
        self.loop.call_soon_threadsafe(self.invalidate, rid)
        return state

    def switch_route(self, rid, seat_id, previous, model):
        room = self.rooms.get(rid)
        if not isinstance(room, ChatRoom) or room.phase != 'open':
            raise Problem(409, '只能切换进行中的群聊席位。')
        if room.thinking or rid in self.intent_busy:
            raise Problem(409, '请等待当前调用结束。')
        seat = room.by_id.get(seat_id)
        if not seat or seat.model != previous:
            raise Problem(409, '席位配置已更新，请重新选择。')
        fields = dict(id=seat.id, owner=seat.owner, label=seat.label, model=model, calls=self.calls, room_id=rid)
        direct = model in self.providers.routes()
        if not direct and (not MODEL.fullmatch(model) or model not in self.gateway_catalog()):
            raise Problem(400, '请选择目录中可用的模型。')
        next_seat = local_seat(fields, direct, self.providers, self.magpie)
        state = snapshot(room)
        index = room.seats.index(seat)
        state['seats'][index]['model'] = model
        if room.failed_turn and room.failed_turn.seat is seat and not room.failed_turn.summary_sources:
            state['failed_reply_model'] = model
        self.save_room(room, state)
        room.seats[index] = room.by_id[seat_id] = next_seat
        room.pending = [next_seat if s is seat else s for s in room.pending]
        for turn in room.failures:
            if turn.seat is seat:
                turn.seat = next_seat
        room.intent_quote = None
        self.loop.call_soon_threadsafe(self.invalidate, rid)
        return state

    def recover(self):
        for row in self.store.list():
            if row['archived']:
                continue
            rid = row['id']
            try:
                engine = self.store.engine(rid)
                state = self.store.get(rid)
                if not state or state.get('id') != rid:
                    raise ValueError('房间标识与记录不一致。')
                room = self.load_chat(state, engine)
                if engine is None or engine.get('reservation'):
                    self.save_room(room)
            except (AttributeError, TypeError, ValueError, KeyError, IndexError, RecursionError, OverflowError):
                self.accepted_posts.pop(rid, None)
                self.store.archive(rid)
                continue
            self.rooms[rid] = room

    def save_room(self, room, state=None):
        if state is None:
            state = snapshot(room)
        engine = None
        if isinstance(room, ChatRoom):
            engine = checkpoint(room, self.accepted_posts.get(room.cfg.room_id, {}),
                                getattr(room, 'reservation', None))
        self.store.put(state, engine)
        return state

    async def command(self, method, *args):
        return await self.loop.run_in_executor(self.worker, method, *args)

    def create(self, data: dict) -> str:
        room_id = secrets.token_hex(16)
        room = prepare_room(data, room_id, self.providers, self.calls, self.magpie)
        gateway_models = {seat.model for seat in room.seats if isinstance(seat, LocalSeat)}
        if gateway_models and not gateway_models.issubset(self.gateway_catalog()):
            raise Problem(400, '所选模型不在本机模型目录中。')
        saved = None

        def save(_event=None):
            nonlocal saved
            current = snapshot(room)
            if current != saved:
                self.save_room(room, current)
                saved = current
                self.loop.call_soon_threadsafe(self.invalidate, room_id)

        if not isinstance(room, ChatRoom):
            room.on_event = save
        if Preferences(self.store.path.parent).read().get('temporaryChats') is True:
            self.store.mark_temporary(room_id)
            room.temporary = True
        try:
            save()
            room.start()
            save()
        except Exception:
            self.archive(room_id)
            raise
        self.rooms[room_id] = room
        return room_id

    def fork_room(self, source_id: str, models_list: list[str], client_id: str | None = None) -> str:
        if client_id:
            existing = self.accepted_forks.get((source_id, client_id))
            if existing and (existing in self.rooms or self.store.get(existing) is not None):
                return existing
        active = self.rooms.get(source_id)
        if active is not None and getattr(active, 'thinking', ''):
            raise Problem(409, '原对话正在回复，请稍候再接续。')
        source_state = snapshot(active) if active is not None else self.store.get(source_id)
        if not source_state:
            raise Problem(404, '未找到要接续的对话。')

        orig_topic = str(source_state.get('topic') or '未命名对话').strip() or '未命名对话'
        fork_topic = f'{orig_topic}（接续）'[:200]
        prefs = Preferences(self.store.path.parent).read()
        limits = prefs.get('newChatLimits') if isinstance(prefs.get('newChatLimits'), dict) else {}
        ctx_tokens = limits.get('context_tokens') if isinstance(limits.get('context_tokens'), int) and 1 <= limits.get('context_tokens') <= 65536 else 12000
        rep_tokens = limits.get('reply_tokens') if isinstance(limits.get('reply_tokens'), int) and 1 <= limits.get('reply_tokens') <= 8192 else 1200
        if ctx_tokens + rep_tokens > 150000:
            ctx_tokens, rep_tokens = 12000, 1200
        discussion_rounds = prefs.get('chatDiscussionRounds')
        if not isinstance(discussion_rounds, int) or not (1 <= discussion_rounds <= 5):
            discussion_rounds = 3

        data = {
            'topic': fork_topic,
            'mode': 'chat',
            'models': models_list,
            'context_tokens': ctx_tokens,
            'reply_tokens': rep_tokens,
            'room_tokens': 150000,
            'max_rounds': 4,
            'converge_at': 0.8,
            'blind': False,
            'discussion_rounds': discussion_rounds,
        }
        room_id = secrets.token_hex(16)
        room = prepare_room(data, room_id, self.providers, self.calls, self.magpie)
        gateway_models = {seat.model for seat in room.seats if isinstance(seat, LocalSeat)}
        if gateway_models and not gateway_models.issubset(self.gateway_catalog()):
            raise Problem(400, '所选模型不在本机模型目录中。')
        if prefs.get('temporaryChats') is True:
            self.store.mark_temporary(room_id)
            room.temporary = True

        room.start()
        room.events.append({
            'type': 'history_notice',
            'entry': {'kind': 'system', 'author': '房间', 'text': f'接续自：{orig_topic}', 'tag': 'fork'},
        })
        now = datetime.now(timezone.utc).isoformat(timespec='seconds')
        for idx, item in enumerate(source_state.get('messages') or [], 1):
            if not isinstance(item, dict):
                continue
            kind = item.get('kind')
            text = str(item.get('text') or '').strip()
            if kind not in ('human', 'ai') or not text:
                continue
            msg = Message(
                id=f'fork-{idx}',
                ts=now,
                kind=kind,
                author=str(item.get('author') or ('用户' if kind == 'human' else '成员')),
                text=text,
                seat_id=item.get('seat_id') if isinstance(item.get('seat_id'), str) else None,
                tag=str(item.get('tag') or ''),
            )
            room.messages.append(msg)
            room.events.append({'type': 'message', 'message': asdict(msg)})

        self.save_room(room)
        self.rooms[room_id] = room
        if client_id:
            self.accepted_forks[(source_id, client_id)] = room_id
        self.loop.call_soon_threadsafe(self.invalidate, room_id)
        return room_id

    def _record_step(self, room: ChatRoom, step_id: str, text: str, state: str = 'running',
                     *, started_mono: float | None = None) -> dict:
        steps = getattr(room, '_steps', None)
        if steps is None:
            steps = []
            room._steps = steps
        now_iso = datetime.now(timezone.utc).isoformat(timespec='seconds')
        elapsed_ms = int((time.monotonic() - started_mono) * 1000) if started_mono is not None else 0
        existing = next((s for s in steps if s['id'] == step_id), None)
        if existing is not None:
            existing.update(text=text, state=state, elapsed_ms=elapsed_ms)
            ev = dict(existing)
        else:
            ev = {'type': 'step', 'id': step_id, 'text': text, 'state': state,
                  'started_at': now_iso, 'elapsed_ms': elapsed_ms}
            steps.append(ev)
            if len(steps) > 40:
                del steps[:-40]
        self.loop.call_soon_threadsafe(self.emit_live, room.cfg.room_id, {'step': ev})
        return ev

    def advance_chat(self, room: ChatRoom) -> dict:
        turn = None if self.stopping else room.next_turn()
        step_id = None
        started_mono = None
        if turn:
            room.reservation = dict(seat=turn.seat.id, input=turn.context.est_tokens, output=room.budget.cfg.reply_tokens)
            started_mono = time.monotonic()
            step_id = f'turn-{room.revision}-{turn.seat.id}-{len(room.messages)}'
            step_text = (f'主笔 {turn.seat.label} 正在汇总…' if turn.lead_summary
                         else f'第 {room.discussion_round} 轮 · {turn.seat.label} 正在发言…')
            self._record_step(room, step_id, step_text, 'running')
        state = self.save_room(room)
        self.loop.call_soon_threadsafe(self.invalidate, room.cfg.room_id)
        if turn:
            rid = room.cfg.room_id
            seat = turn.seat
            limit = room.budget.cfg.reply_tokens

            def _make_delta_handler():
                flt = web_research.FollowupMarkerFilter()

                def _cb(td, thd):
                    clean_td = flt.feed(td) if td else ''
                    if clean_td or thd:
                        self.loop.call_soon_threadsafe(
                            self.emit_live, rid,
                            {'stream': {'seat_id': seat.id, 'label': seat.label, 'delta': clean_td, 'thinking_delta': thd}},
                        )

                def _flush():
                    rem = flt.flush()
                    if rem:
                        self.loop.call_soon_threadsafe(
                            self.emit_live, rid,
                            {'stream': {'seat_id': seat.id, 'label': seat.label, 'delta': rem, 'thinking_delta': ''}},
                        )

                return _cb, _flush

            def _run_reply():
                cb1, flush1 = _make_delta_handler()
                if isinstance(seat, (LocalSeat, DirectSeat)):
                    first_reply = seat.reply(turn.context.messages, limit, on_delta=cb1)
                else:
                    first_reply = seat.reply(turn.context.messages, limit)
                flush1()
                if first_reply is None or not isinstance(first_reply.text, str):
                    return first_reply
                if self.stopping or self.rooms.get(rid) is not room:
                    cleaned_stop = web_research.strip_followup_markers(first_reply.text)
                    return Reply(cleaned_stop, first_reply.tokens_in, first_reply.tokens_out,
                                 first_reply.estimated, first_reply.model, thinking=getattr(first_reply, 'thinking', ''))
                followup_qs = web_research.extract_followup_queries(first_reply.text)
                done_set = getattr(room, '_web_followup_done', None)
                if (followup_qs and getattr(room, '_web_enabled', False)
                        and isinstance(done_set, set) and seat.id not in done_set):
                    done_set.add(seat.id)
                    # Check remaining room budget before follow-up re-answer
                    if room.budget.spent + first_reply.tokens_in + first_reply.tokens_out + limit <= room.budget.limit:
                        self.loop.call_soon_threadsafe(
                            self.emit_live, rid,
                            {'stream': {'seat_id': seat.id, 'label': seat.label, 'reset': True, 'note': '正在补充查询…'}},
                        )
                        prov, api_key = self.web_search.resolve_default()
                        prefs = Preferences(self.store.path.parent).read()
                        red_rules = prefs.get('redaction') if isinstance(prefs.get('redaction'), dict) else None
                        fq_res = web_research.run_followup_queries_sync(
                            followup_qs,
                            search_provider=prov,
                            search_api_key=api_key,
                            redaction_rules=red_rules,
                            active_http=self.active_http,
                            on_step=lambda ev: self.loop.call_soon_threadsafe(self.emit_live, rid, {'step': ev}),
                        )
                        if self.stopping or self.rooms.get(rid) is not room:
                            cleaned_stop = web_research.strip_followup_markers(first_reply.text)
                            return Reply(cleaned_stop, first_reply.tokens_in, first_reply.tokens_out,
                                         first_reply.estimated, first_reply.model, thinking=getattr(first_reply, 'thinking', ''))
                        fq_notice = fq_res.get('system_notice') or ''
                        fq_data = fq_res.get('web_data') or ''
                        if fq_notice or fq_data:
                            from agent_roundtable.context import inject_web_context
                            msgs2 = list(turn.context.messages)
                            msgs2.append({'role': 'user', 'content': '请结合以上补充查到的资料重新完整回答，不要再输出【需要查询】标记。'})
                            msgs2 = inject_web_context(msgs2, system_notice=fq_notice, web_data=fq_data)
                            cb2, flush2 = _make_delta_handler()
                            second_reply = (seat.reply(msgs2, limit, on_delta=cb2)
                                            if isinstance(seat, (LocalSeat, DirectSeat)) else seat.reply(msgs2, limit))
                            flush2()
                            if second_reply is not None:
                                cleaned = web_research.strip_followup_markers(second_reply.text)
                                return Reply(
                                    cleaned,
                                    first_reply.tokens_in + second_reply.tokens_in,
                                    first_reply.tokens_out + second_reply.tokens_out,
                                    first_reply.estimated or second_reply.estimated,
                                    second_reply.model or first_reply.model,
                                    thinking=getattr(second_reply, 'thinking', ''),
                                )
                cleaned_first = web_research.strip_followup_markers(first_reply.text)
                if cleaned_first != first_reply.text:
                    return Reply(cleaned_first, first_reply.tokens_in, first_reply.tokens_out,
                                 first_reply.estimated, first_reply.model, thinking=getattr(first_reply, 'thinking', ''))
                return first_reply

            future = self.gateway_workers.submit(_run_reply)
            future.add_done_callback(
                lambda done: self.worker.submit(self.finish_chat, room, turn, done, step_id, started_mono)
            )
        return state

    def finish_chat(self, room: ChatRoom, turn: ChatTurn, future, step_id: str | None = None,
                    started_mono: float | None = None):
        if self.rooms.get(room.cfg.room_id) is not room:
            return
        try:
            try:
                reply = future.result()
            except SeatError:
                reply = None
            if step_id is not None:
                done_text = (f'主笔 {turn.seat.label} 完成汇总' if turn.lead_summary
                             else f'第 {room.discussion_round} 轮 · {turn.seat.label} 完成发言')
                self._record_step(room, step_id, done_text if reply is not None else f'{turn.seat.label} 未能回复',
                                  'done' if reply is not None else 'failed', started_mono=started_mono)
            self.loop.call_soon_threadsafe(
                self.emit_live, room.cfg.room_id, {'stream': {'seat_id': turn.seat.id, 'done': True}}
            )
            room.reservation = None
            room.finish_turn(turn, reply)
            self.advance_chat(room)
        except Exception:
            self.archive(room.cfg.room_id)

    def begin_shutdown(self):
        self.stopping = True

    def drain_gateway_workers(self):
        self.gateway_workers.shutdown(wait=True)

    def wait_main_worker_idle(self):
        self.worker.submit(lambda: None).result()

    def shutdown(self):
        self.stopping = True
        if not self._workers_closed:
            self._workers_closed = True
            self.gateway_workers.shutdown(wait=True)
            self.worker.shutdown(wait=True)

    def remove_history(self, room_id, user, drafts):
        if room_id in self.intent_busy:
            raise Problem(409, '正在识别草稿，请在用量记账后删除。')
        active = self.rooms.get(room_id)
        if active:
            active.roles.require(user, 'stop')
        try:
            deleted = drafts.delete_chat(room_id, self.store.delete)
        except (OSError, ValueError):
            raise Problem(500, '无法删除本机草稿，请检查记录目录后重试。') from None
        if not deleted:
            raise Problem(404, '对话不存在。')
        self.rooms.pop(room_id, None)
        self.accepted_posts.pop(room_id, None)
        self.quarantined.discard(room_id)
        self.loop.call_soon_threadsafe(self.invalidate, room_id)

    def pin_message(self, room_id, user, key, pinned):
        room = self.rooms.get(room_id)
        if not room:
            raise Problem(409, '归档对话仅可查看。')
        room.roles.require(user, 'converge')
        if not any(m.id == key and m.kind in ('human', 'ai') for m in room.messages):
            raise Problem(404, '未找到这条发言。')
        original = room.pinned.copy()
        if pinned:
            room.pinned.add(key)
        else:
            room.pinned.discard(key)
        try:
            self.save_room(room)
        except Exception:
            room.pinned = original
            raise
        self.loop.call_soon_threadsafe(self.invalidate, room_id)

    def set_archive(self, rid, user, archived):
        state = self.store.get(rid)
        if state is None:
            raise Problem(404, '房间不存在。')
        if state.get('temporary'):
            raise Problem(409, '临时聊天将在退出时清除，无法归档。')
        read_only = (state.get('mode') != 'chat' or state['phase'] != OPEN or rid in self.quarantined
                     or state.get('system_archived') or (state['archived'] and not state['user_archived']))
        if read_only:
            if not archived and not state['user_archived']:
                raise Problem(409, '这份历史记录仅可查看。')
            if state['user_archived'] != archived:
                self.store.set_user_archived(rid, archived, keep_archived=True)
                self.loop.call_soon_threadsafe(self.invalidate, rid)
            return self.store.get(rid)
        if state['user_archived'] != archived:
            room = self.rooms[rid] if archived else self.load_chat(state, self.store.engine(rid))
            room.roles.require(user, 'stop')
            if room.thinking or rid in self.intent_busy:
                raise Problem(409, '模型正在回复，请在用量记账后归档。')
            self.store.set_user_archived(rid, archived)
            if archived:
                self.rooms.pop(rid)
                self.accepted_posts.pop(rid, None)
            else:
                self.rooms[rid] = room
            self.loop.call_soon_threadsafe(self.invalidate, rid)
        return self.store.get(rid)

    def archive(self, room_id: str) -> None:
        self.quarantined.add(room_id)
        self.rooms.pop(room_id, None)
        self.accepted_posts.pop(room_id, None)
        try:
            self.store.archive(room_id)
        except sqlite3.Error:
            pass
        else:
            self.quarantined.discard(room_id)
        self.loop.call_soon_threadsafe(self.invalidate, room_id)

    def prepare_web_research(self, room_id: str, text: str, client_id: str | None = None) -> dict:
        if room_id in self.intent_busy:
            raise Problem(409, '正在识别草稿，请稍后发送。')
        room = self.rooms.get(room_id)
        if room is None:
            return {'action': 'skip'}
        if client_id is not None:
            accepted = self.accepted_posts.get(room_id, {})
            if client_id in accepted:
                if accepted[client_id] != text:
                    raise Problem(409, 'client_id 已用于另一条消息。')
                return {'action': 'duplicate', 'state': snapshot(room)}
        if not isinstance(room, ChatRoom) or not room.seats or text.lstrip().startswith('/'):
            return {'action': 'skip'}
        planner = room.by_id.get(room.lead_writer) if room.lead_writer else None
        planner = planner or room.seats[0]
        est_in = estimate_messages([
            {'role': 'system', 'content': web_research.RESEARCH_SYSTEM_PROMPT},
            {'role': 'user', 'content': str(text or '')[:2000]},
        ])
        if room.budget.spent + est_in + 400 > room.budget.limit:
            return {'action': 'budget_exhausted'}
        return {'action': 'run', 'planner': planner}

    def post(self, room_id: str, user: str, text: str, client_id: str | None = None,
             web_context: str = '', web_hint: str = '',
             web_charge: tuple[str, int, int, bool] | None = None,
             web_meta: dict | None = None, web_enabled: bool = False,
             web_system_notice: str = '') -> dict:
        if room_id in self.intent_busy:
            raise Problem(409, '正在识别草稿，请稍后发送。')
        room = self.rooms.get(room_id)
        if room is None:
            if self.store.get(room_id) is None:
                raise Problem(404, '房间不存在。')
            raise Problem(409, '历史房间只能查看和导出。')
        if client_id is not None:
            accepted = self.accepted_posts.setdefault(room_id, {})
            if client_id in accepted:
                if accepted[client_id] != text:
                    raise Problem(409, 'client_id 已用于另一条消息。')
                return snapshot(room)
        validate_command_input(room, text)
        try:
            if web_charge is not None and isinstance(room, ChatRoom):
                seat_id, tin, tout, est = web_charge
                room.budget.charge(seat_id, tin, tout, est)
            room.post(user, text)
            if isinstance(room, ChatRoom):
                room._steps = []
                room._web_enabled = bool(web_enabled)
                room._web_followup_done = set()
                room._web_meta = web_meta
                if web_context:
                    room._web_context = web_context
                if web_system_notice:
                    room._web_system_notice = web_system_notice
                if web_hint:
                    room._emit('hint', text=web_hint)
            if client_id is not None:
                accepted[client_id] = text
            return self.advance_chat(room) if isinstance(room, ChatRoom) else snapshot(room)
        except Exception:
            self.archive(room_id)
            raise


def fenced(text: str) -> str:
    longest = max((len(run) for run in re.findall(r'`+', text)), default=0)
    fence = '`' * max(3, longest + 1)
    return f'{fence}\n{text}\n{fence}\n'


def markdown(room: dict) -> str:
    if room.get('mode') == 'import':
        lines = ['# 导入记录', fenced(room['topic']), fenced(f"来源：{room['import_source']} · {room['import_file']}")]
        lines.extend(fenced(f"{m['author']}\n{m['text']}") for m in room['messages'])
        return '\n'.join(lines)
    room = present(room)
    lines = ['# 圆桌记录\n', fenced(room['topic']),
             f'阶段 `{room["phase"]}`，已用 {room["spent"]} / {room["limit"]} token。\n',
             '历史房间。\n' if room['archived'] else '本次运行的房间。\n',
             LIMIT_NOTE + '\n', '## 席位\n']
    seats = [f'{seat["display_name"]} · 已用 {seat["spent"]} token' for seat in room['seats']]
    lines.extend([fenced('\n'.join(seats)), '## 发言\n'])
    for message in room['messages']:
        tag = f' [{message["tag"]}]' if message['tag'] else ''
        lines.append(fenced(f'{message["display_author"]}{tag}\n{message["display_text"]}'))
    return '\n'.join(lines)


def create_app(authority: str, bootstrap_token: str, data_dir: Path, *,
               browser_preview=False, startup_workspace=None) -> web.Application:
    origin = f'http://{authority}'
    port = authority.rpartition(':')[2]
    cookie_name = f'{COOKIE}_{port}'
    error_log = ErrorLog(data_dir)
    bootstrap = bootstrap_token
    session = None
    peers: dict[web.WebSocketResponse, tuple[asyncio.Event, set[str]]] = {}
    service: Service | None = None
    intent_drain = None
    work_mode = None

    def key_matches(candidate: str | None, expected: str | None) -> bool:
        return (isinstance(candidate, str) and candidate.isascii() and expected is not None
                and hmac.compare_digest(candidate, expected))

    @web.middleware
    async def guard(request, handler):
        try:
            if request.headers.getall('Host', []) != [authority]:
                raise Problem(403, '请求的主机无效。')
            if request.method not in ('GET', 'HEAD', 'OPTIONS') or request.path == '/ws':
                if request.headers.getall('Origin', []) != [origin]:
                    raise Problem(403, '请求来源无效。')
            if (request.path not in ASSETS and not request.path.startswith('/avatars/ai-girls/')
                    and not request.path.startswith('/brands/')
                    and (request.method, request.path) != ('POST', '/api/session')):
                if not key_matches(request.cookies.get(cookie_name), session):
                    raise Problem(401, '请通过启动链接建立本机会话。')
                request[SESSION_USER] = OWNER
            return await handler(request)
        except (Problem, ProviderError) as exc:
            body = {'error': str(exc)}
            if getattr(exc, 'code', None):
                body['code'] = exc.code
            return web.json_response(body, status=exc.status)
        except web.HTTPException as exc:
            headers = {'Allow': exc.headers['Allow']} if 'Allow' in exc.headers else None
            return web.json_response({'error': '请求无法处理。'}, status=exc.status, headers=headers)
        except sqlite3.Error as exc:
            await asyncio.to_thread(error_log, 'local-storage', exc)
            return web.json_response({'error': '本机记录暂时无法读写。'}, status=503)
        except Exception as exc:
            await asyncio.to_thread(error_log, 'local-request', exc)
            return web.json_response({'error': '本机服务处理请求失败。'}, status=500)

    async def headers(request, response):
        response.headers['Cache-Control'] = 'no-store'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Content-Security-Policy'] = (
            "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            f"connect-src 'self' ws://{authority}; base-uri 'none'; frame-src 'self'; frame-ancestors 'none'; form-action 'self'"
        )

    async def object_body(request):
        if request.content_type != 'application/json':
            raise Problem(415, '请发送 application/json。')
        try:
            data = decode_json(await request.read())
        except (ValueError, RecursionError):
            raise Problem(400, 'JSON 格式无效。') from None
        if not isinstance(data, dict):
            raise Problem(400, '请求正文必须是 JSON 对象。')
        return data

    def invalidate(room_id: str) -> None:
        for ready, pending, _events in peers.values():
            pending.add(room_id)
            ready.set()

    def emit_live(room_id: str, payload: dict) -> None:
        ev = {'id': room_id, **payload}
        for ready, _pending, events in peers.values():
            events.append(ev)
            ready.set()

    async def resources(app):
        nonlocal service
        store = await asyncio.to_thread(Store, data_dir)
        try:
            service = Service(store, asyncio.get_running_loop(), invalidate, emit_live)
            try:
                await service.command(service.recover)
                yield
            finally:
                await asyncio.to_thread(service.shutdown)
        finally:
            await asyncio.to_thread(store.close)

    async def shutdown(app):
        await asyncio.gather(*(ws.close(code=1001) for ws in tuple(peers)), return_exceptions=True)
        if service is not None:
            service.begin_shutdown()
        if work_mode is not None:
            await work_mode.begin_close()

        drains = []
        if work_mode is not None:
            drains.append(asyncio.create_task(work_mode.drain_runners()))
        if intent_drain is not None:
            drains.append(asyncio.create_task(intent_drain()))
        if service is not None:
            drains.append(asyncio.create_task(asyncio.to_thread(service.drain_gateway_workers)))
            drains.append(asyncio.create_task(asyncio.to_thread(service.wait_main_worker_idle)))

        if drains:
            pending_all = asyncio.gather(*drains, return_exceptions=True)
            done, _ = await asyncio.wait({pending_all}, timeout=SHUTDOWN_GRACE_SECONDS)
            if not done and service is not None:
                service.active_http.abort_all()
            await pending_all

        if work_mode is not None:
            await work_mode.close_pool()
        if service is not None:
            await asyncio.to_thread(service.shutdown)

    async def static(request):
        name, mime = ASSETS[request.path]
        return web.Response(body=asset(name), content_type=mime, charset='utf-8')

    async def avatar_asset(request):
        name = request.match_info.get('name', '')
        if not re.fullmatch(r'(?:[a-z0-9-]+-(?:128|256)\.webp|CREDITS\.md)', name):
            raise Problem(404, '未找到头像资源。')
        try:
            raw = asset(f'avatars/ai-girls/{name}')
        except FileNotFoundError:
            raise Problem(404, '未找到头像资源。') from None
        if name.endswith('.webp'):
            return web.Response(body=raw, content_type='image/webp')
        return web.Response(body=raw, content_type='text/markdown', charset='utf-8')

    async def brand_asset(request):
        name = request.match_info.get('name', '')
        if not re.fullmatch(r'(?:[a-z0-9-]+\.svg|CREDITS\.md)', name):
            raise Problem(404, '未找到品牌图标资源。')
        try:
            raw = asset(f'brands/{name}')
        except FileNotFoundError:
            raise Problem(404, '未找到品牌图标资源。') from None
        if name.endswith('.svg'):
            return web.Response(
                body=raw,
                content_type='image/svg+xml',
                headers={'Content-Security-Policy': "default-src 'none'; sandbox"},
            )
        return web.Response(body=raw, content_type='text/markdown', charset='utf-8')

    async def authenticate(request):
        nonlocal bootstrap, session
        data = await object_body(request)
        if data.keys() != {'token'} or not key_matches(data['token'], bootstrap):
            raise Problem(401, '启动令牌无效或已使用。')
        session = secrets.token_urlsafe(32)
        bootstrap = None
        result = web.json_response({'ok': True})
        result.set_cookie(cookie_name, session, path='/', httponly=True, samesite='Strict')
        return result

    async def switch_lead_writer(request):
        data = await object_body(request)
        if data.keys() != {'lead_writer'}:
            raise Problem(400, '主笔参数无效。')
        lw = data['lead_writer']
        if lw is not None and (not isinstance(lw, str) or not re.fullmatch(r's[1-8]', lw)):
            raise Problem(400, '主笔席位标识无效。')
        result = await service.command(service.set_lead_writer, room_id(request), lw)
        return web.json_response(present(result))

    async def switch_route(request):
        data = await object_body(request)
        if set(data) != {'seat', 'previous', 'model'} or not all(isinstance(v, str) for v in data.values()):
            raise Problem(400, '席位路由配置无效。')
        result = await service.command(service.switch_route, room_id(request), data['seat'], data['previous'], data['model'])
        return web.json_response(present(result))

    async def usage(request):
        days = request.query.get('days', '7')
        if days not in ('1', '24h', '7', '30', 'all'):
            raise Problem(400, '请选择有效的时间范围。')
        arg = days if days in ('24h', 'all') else int(days)
        return web.json_response(await asyncio.to_thread(service.ledger.read, arg))

    async def redaction_stats(request):
        days = request.query.get('days', '7')
        if days not in ('7', '30'):
            raise Problem(400, '请选择 7 天或 30 天。')
        return web.json_response(await asyncio.to_thread(service.redaction_stats.read, int(days)))

    async def activity(request):
        return web.json_response(service.calls.activity())

    async def diagnostics(request):
        port, _ = service.magpie.selection()
        gateway = await asyncio.to_thread(gateway_status, port)
        return web.json_response({'gateway': gateway, 'recentCalls': service.calls.snapshot()})

    async def magpie(request):
        port, source = service.magpie.selection()
        gateway = await asyncio.to_thread(gateway_status, port)
        return web.json_response({'port': DEFAULT_PORT if port is None else port, 'portSource': source,
                                  'defaultPort': DEFAULT_PORT, 'gateway': gateway,
                                  'models': gateway['models'] + service.providers.routes()})

    async def save_magpie(request):
        data = await object_body(request)
        if data.keys() != {'port'} or (data['port'] is not None and not valid_port(data['port'])):
            raise Problem(400, 'Magpie 端口必须是 1 至 65535 的整数。')
        if service.magpie.environment is not None:
            raise Problem(409, f'当前端口由 {ENV_PORT} 指定。要在织雀中修改端口，请移除此环境变量后重启织雀。')
        try:
            await asyncio.to_thread(service.magpie.save, data['port'])
        except OSError:
            raise Problem(503, '无法保存 Magpie 端口设置。') from None
        return web.json_response({'ok': True})

    async def models(request):
        direct = service.providers.routes()
        try:
            gateway = await asyncio.to_thread(service.gateway_catalog)
        except Problem:
            if not direct:
                raise
            gateway = []
        return web.json_response({'models': gateway + direct})

    async def providers(request):
        return web.json_response(service.providers.listing())


    async def save_provider(request):
        data = await object_body(request)
        row = await service.command(service.providers.save, data, request.match_info.get('id'))
        return web.json_response({'provider': row})

    async def delete_provider(request):
        return web.json_response(await service.command(service.providers.delete, request.match_info['id']))

    async def discover_provider(request):
        return web.json_response(await asyncio.to_thread(discover, service.providers, request.match_info['id']))

    async def discover_new_provider(request):
        data = await object_body(request)
        return web.json_response(await asyncio.to_thread(discover_draft, data))

    async def test_provider(request):
        return web.json_response(await asyncio.to_thread(probe, service.providers, request.match_info['id'], service.calls))

    update_lock = asyncio.Lock()
    next_check = 0.0
    notice = None

    async def updates(request):
        nonlocal next_check, notice
        async with update_lock:
            now = asyncio.get_running_loop().time()
            if now >= next_check:
                try:
                    notice = await asyncio.to_thread(check_latest)
                    next_check = now + 3600
                except (OSError, ValueError, http.client.HTTPException):
                    notice = None
                    next_check = now + 300
        return web.json_response({'update': notice})

    async def rooms(request):
        return web.json_response({'rooms': await asyncio.to_thread(service.store.list)})

    async def preview(request):
        room = prepare_room(await object_body(request), 'preview', service.providers)
        cfg = room.budget.cfg
        return web.json_response({'room_tokens': cfg.room_tokens, 'seat_count': len(room.seats),
                                  'converge_at': cfg.converge_at, 'reply_tokens': cfg.reply_tokens,
                                  'context_tokens': cfg.context_tokens, 'max_rounds': cfg.max_rounds,
                                  'note': LIMIT_NOTE})

    async def create(request):
        data = await object_body(request)
        return web.json_response({'id': await service.command(service.create, data)})

    async def import_archive(request):
        data = await object_body(request.clone(client_max_size=1024 * 1024))
        try:
            rid = await asyncio.to_thread(save_archive, service.store, data)
        except ValueError as exc:
            raise Problem(400, str(exc)) from None
        invalidate(rid)
        return web.json_response({'id': rid}, status=201)

    def room_id(request):
        value = request.match_info['id']
        if ROOM_ID.fullmatch(value) is None:
            raise Problem(404, '房间不存在。')
        return value

    async def get_snapshot(request):
        rid = room_id(request)
        if rid in service.quarantined:
            await service.command(service.archive, rid)
        result = await asyncio.to_thread(service.store.get, rid)
        if result and rid in service.quarantined:
            result['archived'] = True
        if result is None:
            raise Problem(404, '房间不存在。')
        return result

    async def detail(request):
        return web.json_response(present(await get_snapshot(request)))

    async def remove_history(request):
        rid = room_id(request)
        await service.command(service.remove_history, rid, request[SESSION_USER], drafts)
        return web.json_response({'ok': True})

    async def pin(request):
        data = await object_body(request)
        if set(data) != {'message_id', 'pinned'} or not isinstance(data['message_id'], str) or type(data['pinned']) is not bool:
            raise Problem(400, '消息标识或置顶状态无效。')
        await service.command(service.pin_message, room_id(request), request[SESSION_USER], data['message_id'], data['pinned'])
        return web.json_response({'ok': True})

    async def archive_chat(request):
        data = await object_body(request)
        if set(data) != {'archived'} or type(data['archived']) is not bool:
            raise Problem(400, 'archived 必须为布尔值。')
        state = await service.command(service.set_archive, room_id(request), request[SESSION_USER], data['archived'])
        return web.json_response(present(state))

    async def fork_chat(request):
        data = await object_body(request)
        if not set(data).issubset({'models', 'client_id'}) or 'models' not in data:
            raise Problem(400, '接续参数无效。')
        models_list = data.get('models')
        if not isinstance(models_list, list) or not 1 <= len(models_list) <= 8 or not all(isinstance(m, str) for m in models_list):
            raise Problem(400, '请选择 1 至 8 个有效模型。')
        client_id = data.get('client_id')
        if client_id is not None and (not isinstance(client_id, str) or not client_id.strip() or len(client_id) > 120):
            raise Problem(400, '请求标识无效。')
        new_id = await service.command(service.fork_room, room_id(request), models_list, client_id.strip() if client_id else None)
        return web.json_response({'id': new_id}, status=201)

    async def post(request):
        rid = room_id(request)
        data = await object_body(request)
        if data.keys() - {'client_id', 'web_search'} != {'text'}:
            raise Problem(400, '发言请求需要 text，可附 client_id 或 web_search。')
        client_id = data.get('client_id')
        if 'client_id' in data:
            if not isinstance(client_id, str) or not re.fullmatch(r'[0-9a-fA-F]{32}', client_id):
                raise Problem(400, 'client_id 必须为 32 位十六进制字符串。')
            client_id = client_id.lower()
        want_web = bool(data.get('web_search', False))
        if 'web_search' in data and type(data['web_search']) is not bool:
            raise Problem(400, 'web_search 必须为布尔值。')
        text = validated_text(data['text'], '发言', 8000)
        web_context = ''
        web_system_notice = ''
        web_hint = ''
        web_charge = None
        web_meta = None
        if want_web:
            prep = await service.command(service.prepare_web_research, rid, text, client_id)
            if prep['action'] == 'duplicate':
                return web.json_response(present(prep['state']))
            if prep['action'] == 'budget_exhausted':
                web_hint = '额度不足，未联网'
            elif prep['action'] == 'run':
                planner = prep['planner']
                prov, api_key = service.web_search.resolve_default()
                recorded_charge: list[tuple[str, int, int, bool]] = []

                def _plan_once(msgs):
                    r = planner.reply(msgs, 400)
                    if r is not None:
                        recorded_charge.append((planner.id, r.tokens_in, r.tokens_out, r.estimated))
                        return r.text
                    return ''

                try:
                    research_res = await asyncio.to_thread(
                        web_research.run_web_research_sync,
                        text,
                        _plan_once,
                        search_provider=prov,
                        search_api_key=api_key,
                        active_http=service.active_http,
                        on_step=lambda ev: service.loop.call_soon_threadsafe(service.emit_live, rid, {'step': ev}),
                    )
                except Exception:
                    research_res = None
                if recorded_charge:
                    web_charge = recorded_charge[0]
                if research_res:
                    web_context = research_res.get('web_data') or ''
                    web_system_notice = research_res.get('system_notice') or ''
                    q_cnt = len(research_res.get('queries') or [])
                    s_list = list(research_res.get('sources') or [])
                    summary_lbl = research_res.get('summary_label') or ''
                    web_meta = {
                        'queries': list(research_res.get('queries') or []),
                        'sources': s_list,
                        'notice': research_res.get('notice') or '',
                        'summary_label': summary_lbl,
                    }
                    if summary_lbl:
                        web_hint = summary_lbl
                    elif q_cnt:
                        web_hint = f"已联网查询：搜索词 ×{q_cnt}、网页 ×{len(s_list)}"
                    elif research_res.get('notice'):
                        web_hint = research_res['notice']
        state = await service.command(
            service.post, rid, request[SESSION_USER], text, client_id,
            web_context, web_hint, web_charge, web_meta, want_web, web_system_notice,
        )
        return web.json_response(present(state))

    async def export(request):
        room = await get_snapshot(request)
        document = await asyncio.to_thread(markdown, room)
        return web.Response(text=document, content_type='text/markdown', charset='utf-8',
                            headers={'Content-Disposition': f'attachment; filename="weaver-{room["id"]}.md"'})

    async def websocket(request):
        ws = web.WebSocketResponse(heartbeat=30, max_msg_size=1024)
        await ws.prepare(request)
        ready = asyncio.Event()
        pending: set[str] = set()
        events: deque[dict] = deque(maxlen=256)
        peers[ws] = (ready, pending, events)

        async def send():
            try:
                while True:
                    await ready.wait()
                    ready.clear()
                    changes = tuple(pending)
                    pending.clear()
                    for rid in changes:
                        await ws.send_json({'id': rid})
                    while events:
                        await ws.send_json(events.popleft())
            except (OSError, RuntimeError):
                await ws.close()

        writer = asyncio.create_task(send())
        try:
            async for message in ws:
                if message.type in (WSMsgType.TEXT, WSMsgType.BINARY):
                    await ws.close(code=1008)
                    break
        finally:
            peers.pop(ws, None)
            writer.cancel()
            await asyncio.gather(writer, return_exceptions=True)
        return ws

    app = web.Application(middlewares=[guard], client_max_size=64 * 1024)
    app.cleanup_ctx.append(resources)
    app.on_response_prepare.append(headers)
    app.on_shutdown.append(shutdown)
    intent_drain = register_intent_assist(app, lambda: service, room_id, object_body, Problem,
                                          validated_text, snapshot, auto_shutdown=False)
    work_mode = register_work_mode(app, lambda: service, object_body, Problem,
                                   lambda fields, direct, providers: local_seat(fields, direct, providers, service.magpie),
                                   lambda: service.gateway_catalog(), browser_preview=browser_preview,
                                   startup_workspace=startup_workspace, error_log=error_log, auto_shutdown=False)
    register_preferences(app, data_dir)
    drafts = register_drafts(app, data_dir, lambda: service.store, object_body, Problem)
    register_chatgpt(app, lambda: service.providers.chatgpt)
    register_artifacts(app, lambda: service.store, object_body, Problem)
    web_research.register_web_search_routes(app, lambda: service.web_search, object_body, Problem)
    for path in ASSETS:
        app.router.add_get(path, static)
    app.router.add_get('/avatars/ai-girls/{name}', avatar_asset)
    app.router.add_get('/brands/{name}', brand_asset)
    app.router.add_routes([
        web.post('/api/imports', import_archive),
        web.post('/api/rooms/{id}/archive', archive_chat),
        web.post('/api/rooms/{id}/fork', fork_chat),
        web.delete('/api/rooms/{id}', remove_history), web.post('/api/rooms/{id}/pin', pin),
        web.put('/api/rooms/{id}/route', switch_route),
        web.put('/api/rooms/{id}/lead', switch_lead_writer),
        web.get('/api/activity', activity, allow_head=False), web.get('/api/usage', usage, allow_head=False),
        web.get('/api/redaction/stats', redaction_stats, allow_head=False),
        web.get('/api/updates', updates), web.get('/api/diagnostics', diagnostics, allow_head=False),
        web.get('/api/magpie', magpie, allow_head=False), web.put('/api/magpie', save_magpie),
        web.get('/api/providers', providers), web.post('/api/providers', save_provider),

        web.put('/api/providers/{id}', save_provider), web.delete('/api/providers/{id}', delete_provider),
        web.post('/api/providers/{id}/test', test_provider),
        web.post('/api/providers/discover', discover_new_provider),
        web.post('/api/providers/{id}/discover', discover_provider),
        web.post('/api/session', authenticate), web.get('/api/models', models),
        web.get('/api/rooms', rooms), web.post('/api/rooms', create), web.post('/api/preview', preview),
        web.get('/api/rooms/{id}', detail), web.post('/api/rooms/{id}/post', post),
        web.get('/api/rooms/{id}/export', export), web.get('/ws', websocket, allow_head=False),
    ])
    return app
