import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from server.work_history import WorkHistory


class WorkArchiveTests(unittest.TestCase):
    def test_pinned_thread_stays_openable_after_archive_pruning(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            history = WorkHistory(root / 'data', root)
            pinned = 'a' * 32
            history.remember(dict(id=pinned, task='Keep this thread', status='completed'))
            for index in range(25):
                history.remember(dict(id=f'{index:032x}', task=f'Thread {index}', status='completed'),
                                 pins={pinned})
            rows = {row['id']: row for row in history.threads()}
            self.assertEqual(rows[pinned]['title'], 'Keep this thread')
            self.assertEqual(history.load('workspace', pinned)['id'], pinned)
            self.assertIsNone(history.load('workspace', '0' * 32))

    def test_legacy_index_archive_quota_and_delete_thread(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            history = WorkHistory(root / 'data', root)
            legacy_a = 'a' * 32
            legacy_b = 'b' * 32
            # Synthesize legacy index.dpapi without the new 'archived' field.
            history._write(history.archive / (legacy_a + '.dpapi'), dict(id=legacy_a, task='Legacy A', status='completed', calls=[], changes=[]))
            history._write(history.archive / (legacy_b + '.dpapi'), dict(id=legacy_b, task='Legacy B', status='completed', calls=[], changes=[]))
            history._write(history.archive / 'index.dpapi', [dict(id=legacy_a, title='Legacy A'), dict(id=legacy_b, title='Legacy B')])
            # Old format loads cleanly with archived defaulting to False.
            self.assertEqual([r['id'] for r in history.threads()], [legacy_a, legacy_b])
            self.assertFalse(any(r.get('archived') for r in history.threads()))
            # Archive both legacy threads and add 25 new threads; archived must not consume the 24 recent slots.
            self.assertTrue(history.set_archived(legacy_a, True))
            self.assertTrue(history.set_archived(legacy_b, True))
            for index in range(25):
                history.remember(dict(id=f'{index:032x}', task=f'Thread {index}', status='completed', calls=[], changes=[]))
            rows = {row['id']: row for row in history.threads()}
            self.assertTrue(rows[legacy_a].get('archived'))
            self.assertTrue(rows[legacy_b].get('archived'))
            active = [r for r in history.threads() if not r.get('archived')]
            self.assertEqual(len(active), 24)
            self.assertIsNotNone(history.load('workspace', legacy_a))
            # Delete one archived thread and current file.
            history.save(dict(id=legacy_a, task='Legacy A', status='completed', calls=[], changes=[]))
            history.delete_thread(legacy_a, clear_current=True)
            self.assertNotIn(legacy_a, {r['id'] for r in history.threads()})
            self.assertIsNone(history.load('workspace', legacy_a))
            self.assertIsNone(history.load('workspace'))


@unittest.skipUnless(os.name == 'nt', 'Windows DPAPI')
class WorkHistoryTests(unittest.TestCase):
    def test_restart_recovers_only_selected_directory_and_does_not_restart_calls(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / 'work'
            target.mkdir()
            other = root / 'other'
            other.mkdir()
            history = WorkHistory(root / 'data', target)
            job = dict(task='private synthetic document', status='running', calls=[dict(status='completed'), dict(status='running')], changes=[dict(path='example.md', applied=False)])
            self.assertTrue(history.save(job))
            self.assertNotIn(job['task'].encode(), history.file.read_bytes())
            restored = WorkHistory(root / 'data', target).load('new-id')
            self.assertEqual(restored['status'], 'interrupted')
            self.assertEqual(restored['workspace_id'], 'new-id')
            self.assertEqual([c['status'] for c in restored['calls']], ['completed','interrupted'])
            self.assertEqual(restored['changes'], job['changes'])
            self.assertIsNone(WorkHistory(root / 'data', other).load('elsewhere'))

    def test_drops_stale_decision_from_interrupted_review(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            history = WorkHistory(root / 'data', root)
            decision = dict(id='old-decision', reason='rounds', questions=[], remaining=3)
            job = dict(id='a' * 32, task='Review', status='running', phase='review',
                       decision=decision, calls=[dict(status='running')], changes=[])
            for status in ('running', 'cancelling', 'completed'):
                with self.subTest(status=status):
                    history.save(dict(job, status=status))
                    restored = WorkHistory(root / 'data', root).load('new-id')
                    if status == 'completed':
                        self.assertEqual(restored['decision'], decision)
                    else:
                        self.assertEqual(restored['status'], 'interrupted')
                        self.assertIsNone(restored['decision'])
