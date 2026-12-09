import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from server.store import Store
from server.usage import UsageLedger


class UsageBreakdownTests(unittest.TestCase):
    def test_legacy_db_compatibility_and_v016_positional_insert(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = Store(root)
            try:
                # Seed legacy v0.1.6 row (no usage_hourly_ext table yet)
                now_hour = datetime.now().strftime('%Y-%m-%dT%H')
                with store.connection() as db:
                    db.execute("""CREATE TABLE IF NOT EXISTS usage_hourly (
                        hour TEXT, kind TEXT, provider TEXT, model TEXT, calls INTEGER,
                        reported INTEGER, input INTEGER, output INTEGER, elapsed INTEGER,
                        PRIMARY KEY(hour, kind, provider, model))""")
                    db.execute(
                        "INSERT INTO usage_hourly VALUES (?,?,?,?,?,?,?,?,?)",
                        (now_hour, 'magpie', '', 'deepseek/deepseek-chat', 3, 2, 100, 50, 1200),
                    )
                ledger = UsageLedger(store)
                data = ledger.read(7)
                self.assertEqual(len(data['rows']), 1)
                self.assertEqual(data['rows'][0]['calls'], 3)
                self.assertIsNone(data['rows'][0]['succeeded'])

                # Verify v0.1.6 positional 9-column insert still succeeds on upgraded DB
                with store.connection() as db:
                    db.execute(
                        "INSERT INTO usage_hourly VALUES (?,?,?,?,?,?,?,?,?)",
                        (now_hour, 'direct', 'p1', 'gpt-4o', 1, 1, 10, 20, 300),
                    )
            finally:
                store.close()

    def test_record_tracks_success_rate_and_ranges(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp))
            try:
                ledger = UsageLedger(store)
                ts = datetime.now(timezone.utc).isoformat()
                ledger.record({
                    'timestamp': ts, 'pathKind': 'direct', 'providerId': 'prov-a',
                    'model': 'claude-3-5-sonnet', 'durationMs': 400, 'success': True,
                    'usage': {'inputTokens': 100, 'outputTokens': 50},
                })
                ledger.record({
                    'timestamp': ts, 'pathKind': 'direct', 'providerId': 'prov-a',
                    'model': 'claude-3-5-sonnet', 'durationMs': 200, 'success': False,
                    'usage': None,
                })
                for rng in (1, '24h', 7, 30, 'all'):
                    out = ledger.read(rng)
                    self.assertEqual(len(out['rows']), 1, rng)
                    row = out['rows'][0]
                    self.assertEqual(row['calls'], 2)
                    self.assertEqual(row['succeeded'], 1)
                    self.assertEqual(row['provider'], 'prov-a')
            finally:
                store.close()


if __name__ == '__main__':
    unittest.main()
