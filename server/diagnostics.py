"""Bounded process-local metadata for model calls. Never retain request bodies."""
from collections import deque
from dataclasses import replace as dc_replace
from datetime import datetime, timezone
from itertools import count
from threading import Lock
from time import monotonic

from agent_roundtable.seats import SeatError
from .redaction import StreamRestorer, redact, restore


class RecentCalls:
    def __init__(self, ledger=None, *, redaction_rules=None, redaction_stats=None):
        self.ledger = ledger
        self.redaction_rules = redaction_rules
        self.redaction_stats = redaction_stats
        self._rows = deque(maxlen=50)
        self._active = {}
        self._ids = count(1)
        self._lock = Lock()

    def call_messages(self, kind, model, messages, send_fn, *, room_id=None, seat_id=None, provider_id=None, on_delta=None):
        rules = None
        if callable(self.redaction_rules):
            try:
                rules = self.redaction_rules()
            except Exception as exc:
                raise SeatError('脱敏出错，未发送。') from exc
        mapping = {}
        counts = {}
        outbound = messages
        if isinstance(rules, dict) and rules.get('enabled') is True:
            try:
                outbound, mapping, counts = redact(messages, rules)
            except Exception as exc:
                raise SeatError('脱敏出错，未发送。') from exc
        if callable(on_delta):
            text_restorer = StreamRestorer(mapping)
            think_restorer = StreamRestorer(mapping)

            def wrapped_delta(text_chunk='', thinking_chunk=''):
                t_out = text_restorer.feed(text_chunk) if text_chunk else ''
                th_out = think_restorer.feed(thinking_chunk) if thinking_chunk else ''
                if t_out or th_out:
                    on_delta(t_out, th_out)

            reply = self.call(kind, model, lambda ob: send_fn(ob, wrapped_delta), outbound,
                              room_id=room_id, seat_id=seat_id, provider_id=provider_id)
            tail_t = text_restorer.flush()
            tail_th = think_restorer.flush()
            if tail_t or tail_th:
                on_delta(tail_t, tail_th)
        else:
            reply = self.call(kind, model, send_fn, outbound, room_id=room_id, seat_id=seat_id, provider_id=provider_id)
        if counts and self.redaction_stats is not None:
            prov_label = provider_id or kind
            self.redaction_stats.record(prov_label, counts)
        if mapping and reply is not None:
            updates = {}
            if isinstance(getattr(reply, 'text', None), str):
                restored = restore(reply.text, mapping)
                if restored != reply.text:
                    updates['text'] = restored
            if isinstance(getattr(reply, 'thinking', None), str) and reply.thinking:
                restored_th = restore(reply.thinking, mapping)
                if restored_th != reply.thinking:
                    updates['thinking'] = restored_th
            if updates:
                reply = dc_replace(reply, **updates)
        return reply

    def call(self, kind, model, operation, *args, room_id=None, seat_id=None, provider_id=None, **kwargs):
        started = monotonic()
        with self._lock:
            key = next(self._ids)
            row = dict(id=key, model=None if '//' in model else model, pathKind=kind,
                       providerId=provider_id, roomId=room_id, seatId=seat_id)
            self._active[key] = row
        reply = None
        try:
            reply = operation(*args, **kwargs)
            return reply
        finally:
            usage = None
            if reply is not None and not reply.estimated:
                usage = {'inputTokens': reply.tokens_in, 'outputTokens': reply.tokens_out}
            with self._lock:
                del self._active[key]
                completed = dict(row, timestamp=datetime.now(timezone.utc).isoformat(),
                                 durationMs=int((monotonic() - started) * 1000), success=reply is not None, usage=usage)
                self._rows.appendleft(completed)
            if self.ledger is not None:
                self.ledger.record(completed)

    def snapshot(self):
        with self._lock:
            fields = ('timestamp', 'model', 'pathKind', 'durationMs', 'success', 'usage')
            return [{key: row[key] for key in fields} for row in self._rows]

    def activity(self):
        with self._lock:
            return dict(recentCalls=list(self._rows), activeCalls=list(self._active.values()))
