import sqlite3
from contextlib import closing
import tempfile
import unittest
from pathlib import Path

from server.store import Store


class LocalRetentionTests(unittest.TestCase):
    def test_partially_migrated_columns(self):
        for existing in ('engine TEXT', 'user_archived INTEGER DEFAULT 0'):
            with self.subTest(existing=existing), tempfile.TemporaryDirectory() as directory:
                path = Path(directory)
                with closing(sqlite3.connect(path / 'rooms.sqlite3')) as db, db:
                    db.execute(f'CREATE TABLE rooms (id TEXT PRIMARY KEY, topic, phase, snapshot, archived, {existing})')
                    db.execute('INSERT INTO rooms (id,topic,phase,snapshot,archived) VALUES (?,?,?,?,1)',
                               ('saved', 'test', 'open', '{"mode":"chat"}'))
                store = Store(path)
                try:
                    self.assertEqual(store.get('saved')['archived'], existing.startswith('user_archived'))
                    self.assertIsNone(store.engine('saved'))
                finally:
                    store.close()

    def test_cleanup_on_exit_and_crash_recovery_preserves_other_history(self):
        with tempfile.TemporaryDirectory() as directory:
            for clean_exit in (True, False):
                store = Store(Path(directory))
                store.mark_temporary('temporary')
                for key in ('temporary', 'saved' + str(clean_exit)):
                    store.put({'id': key, 'topic': 'test', 'phase': 'open'})
                if clean_exit:
                    store.close()
                else:
                    store._lease.close()  # Simulate process exit before cleanup.
                recovered = Store(Path(directory))
                try:
                    self.assertIsNone(recovered.get('temporary'))
                    self.assertTrue(recovered.get('saved' + str(clean_exit))['archived'])
                finally:
                    recovered.close()
