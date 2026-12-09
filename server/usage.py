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
            db.execute("""CREATE TABLE IF NOT EXISTS usage_hourly_ext (
                hour TEXT, kind TEXT, provider TEXT, model TEXT,
                succeeded INTEGER DEFAULT 0,
                PRIMARY KEY(hour, kind, provider, model))""")

    def record(self, row):
        usage = row['usage']
        hour = datetime.fromisoformat(row['timestamp']).astimezone().strftime('%Y-%m-%dT%H')
        succeeded = 1 if row.get('success', True) else 0
        key = (hour, row['pathKind'], row['providerId'] or '', row['model'] or '')
        try:
            with self.store.connection() as db:
                db.execute("""INSERT INTO usage_hourly VALUES (?,?,?,?,1,?,?,?,?)
                    ON CONFLICT(hour,kind,provider,model) DO UPDATE SET calls=calls+1,
                    reported=reported+excluded.reported, input=input+excluded.input,
                    output=output+excluded.output, elapsed=elapsed+excluded.elapsed""",
                    (*key, int(usage is not None), usage['inputTokens'] if usage else 0,
                     usage['outputTokens'] if usage else 0, row['durationMs']))
                db.execute("""INSERT INTO usage_hourly_ext (hour, kind, provider, model, succeeded)
                    VALUES (?,?,?,?,?)
                    ON CONFLICT(hour,kind,provider,model) DO UPDATE SET
                    succeeded=succeeded+excluded.succeeded""",
                    (*key, succeeded))
        except (sqlite3.Error, OverflowError):
            # A telemetry write failure must never turn a completed reply into a retry.
            self.incomplete = True

    def read(self, days):
        now = datetime.now()
        today = now.date()
        query_base = """SELECT u.hour, u.kind, u.provider, u.model, u.calls,
                        u.reported, u.input, u.output, u.elapsed, e.succeeded
                        FROM usage_hourly u
                        LEFT JOIN usage_hourly_ext e
                          ON u.hour = e.hour AND u.kind = e.kind
                         AND u.provider = e.provider AND u.model = e.model"""
        with self.store.connection() as db:
            db.row_factory = sqlite3.Row
            if days == 'all':
                rows = db.execute(f"{query_base} ORDER BY u.hour, u.kind, u.provider, u.model").fetchall()
                start_str = rows[0]['hour'][:10] if rows else today.isoformat()
                end_str = rows[-1]['hour'][:10] if rows else today.isoformat()
            elif days == '24h':
                start_dt = now - timedelta(hours=23)
                start_hour = start_dt.strftime('%Y-%m-%dT%H')
                end_hour = (now + timedelta(hours=1)).strftime('%Y-%m-%dT%H')
                rows = db.execute(f"{query_base} WHERE u.hour >= ? AND u.hour < ? ORDER BY u.hour, u.kind, u.provider, u.model",
                                  (start_hour, end_hour)).fetchall()
                start_str = start_dt.date().isoformat()
                end_str = today.isoformat()
            else:
                n = int(days)
                start = today - timedelta(days=n - 1)
                rows = db.execute(f"{query_base} WHERE u.hour >= ? AND u.hour < ? ORDER BY u.hour, u.kind, u.provider, u.model",
                                  (start.isoformat(), (today + timedelta(days=1)).isoformat())).fetchall()
                start_str = start.isoformat()
                end_str = today.isoformat()
            return dict(start=start_str, end=end_str, rows=[dict(r) for r in rows],
                        incomplete=self.incomplete)
