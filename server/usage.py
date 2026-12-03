"""Local hourly call aggregates. No per-call, account, seat or conversation identifiers."""
from datetime import datetime, timedelta
import sqlite3


class UsageLedger:
    def __init__(self, store):
        self.store = store
        self.incomplete = False
        with store.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS usage_hourly (
                hour TEXT, kind TEXT, provider TEXT, model TEXT, calls INTEGER,
                reported INTEGER, input INTEGER, output INTEGER, elapsed INTEGER,
                PRIMARY KEY(hour, kind, provider, model))""")

    def record(self, row):
        usage = row['usage']
        hour = datetime.fromisoformat(row['timestamp']).astimezone().strftime('%Y-%m-%dT%H')
        try:
            with self.store.connection() as db:
                db.execute("""INSERT INTO usage_hourly VALUES (?,?,?,?,1,?,?,?,?)
                    ON CONFLICT(hour,kind,provider,model) DO UPDATE SET calls=calls+1,
                    reported=reported+excluded.reported, input=input+excluded.input,
                    output=output+excluded.output, elapsed=elapsed+excluded.elapsed""",
                    (hour, row['pathKind'], row['providerId'] or '', row['model'] or '',
                     int(usage is not None), usage['inputTokens'] if usage else 0,
                     usage['outputTokens'] if usage else 0, row['durationMs']))
        except (sqlite3.Error, OverflowError):
            # A telemetry write failure must never turn a completed reply into a retry.
            self.incomplete = True

    def read(self, days):
        today = datetime.now().date()
        start = today - timedelta(days=days - 1)
        with self.store.connection() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("""SELECT * FROM usage_hourly WHERE hour >= ? AND hour < ?
                                 ORDER BY hour, kind, provider, model""",
                              (start.isoformat(), (today + timedelta(days=1)).isoformat()))
            return dict(start=start.isoformat(), end=today.isoformat(), rows=[dict(r) for r in rows],
                        incomplete=self.incomplete)
