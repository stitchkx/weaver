"""Bounded process-local metadata for model calls. Never retain request bodies."""
from collections import deque
from datetime import datetime, timezone
from itertools import count
from threading import Lock
from time import monotonic


class RecentCalls:
    def __init__(self, ledger=None):
        self.ledger = ledger
        self._rows = deque(maxlen=50)
        self._active = {}
        self._ids = count(1)
        self._lock = Lock()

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
