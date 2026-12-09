import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

from server.local import Problem
from server.preferences import Preferences
from server.work_files import WorkspaceFiles
from server.work_history import WorkProjects, workspace_binding
from server.work_mode import WorkMode


def _snapshot_tree(root: Path) -> dict[str, tuple[str, int]]:
    snap = {}
    for p in sorted(root.rglob('*')):
        if p.is_file():
            st = p.stat()
            snap[p.relative_to(root).as_posix()] = (hashlib.sha256(p.read_bytes()).hexdigest(), st.st_mtime_ns)
    return snap


class WorkProjectManagementTests(unittest.IsolatedAsyncioTestCase):
    async def test_rename_archive_restore_remove_and_disk_intact(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / 'data'
            data_dir.mkdir()
            ws1 = Path(tmp).resolve() / 'proj_alpha'
            ws1.mkdir()
            (ws1 / 'a.txt').write_text('alpha content', encoding='utf-8')
            (ws1 / 'sub').mkdir()
            (ws1 / 'sub' / 'b.md').write_text('# notes', encoding='utf-8')
            ws2 = Path(tmp).resolve() / 'proj_beta'
            ws2.mkdir()
            (ws2 / 'c.txt').write_text('beta content', encoding='utf-8')

            before_snap = _snapshot_tree(ws1)

            class DummyStore:
                path = data_dir / 'local.sqlite3'

            class DummySvc:
                store = DummyStore()

            mode = WorkMode(lambda: DummySvc(), None, lambda: [], Problem)
            s1 = mode.activate_directory(WorkspaceFiles(ws1))
            pid1 = s1['workspace']['project_id']
            # Save a thread in project 1
            mode.job = {'id': '1' * 32, 'thread_id': '1' * 32, 'workspace_id': s1['workspace']['id'],
                        'task': 'first task', 'status': 'completed', 'turns': [], 'calls': [], 'changes': []}
            mode.history.remember(mode.job)
            mode.history.save(mode.job)

            # Set default project to pid1 and seed preferences for pid1 & pid2
            await mode.set_default_project({'project_id': pid1})
            s2 = mode.activate_directory(WorkspaceFiles(ws2))
            pid2 = s2['workspace']['project_id']

            prefs = Preferences(data_dir)
            prefs.save(json.dumps({
                'trustedWorkProjects': {pid1: True, pid2: True},
                'workExpandedDirs': {pid1: ['sub'], pid2: ['src']},
                'workPermissions': {pid1: 'auto_new', pid2: 'confirm'},
                'uiScale': 110,
            }).encode('utf-8'))

            # 1) Rename project 1 (folder name on disk unchanged)
            plist = await mode.rename_project({'project_id': pid1, 'name': '我的项目一'})
            p1_row = next(p for p in plist['projects'] if p['id'] == pid1)
            self.assertEqual(p1_row['name'], '我的项目一')
            self.assertTrue(ws1.is_dir())

            # 2) Archive project 1 -> blocks new thread when active, allows opening existing thread
            await mode.select_project({'project_id': pid1})
            plist = await mode.archive_project({'project_id': pid1, 'archived': True})
            self.assertTrue(next(p for p in plist['projects'] if p['id'] == pid1)['archived'])
            self.assertTrue(mode.workspace['archived'])
            with self.assertRaises(Problem) as ctx:
                await mode.switch_thread({'workspace_id': mode.workspace['id']}, False)
            self.assertEqual(ctx.exception.status, 409)
            # Viewing existing thread still works
            opened = await mode.switch_thread({'workspace_id': mode.workspace['id'], 'thread_id': '1' * 32}, True)
            self.assertEqual(opened['job']['id'], '1' * 32)
            # Restore project 1 -> new thread allowed again
            plist = await mode.archive_project({'project_id': pid1, 'archived': False})
            self.assertFalse(bool(next(p for p in plist['projects'] if p['id'] == pid1).get('archived')))
            await mode.switch_thread({'workspace_id': mode.workspace['id']}, False)

            # 3) Running job blocks removal with 409
            mode.job = {'id': '2' * 32, 'thread_id': '2' * 32, 'workspace_id': mode.workspace['id'],
                        'task': 'running', 'status': 'running', 'turns': [], 'calls': [], 'changes': []}
            with self.assertRaises(Problem) as ctx:
                await mode.remove_project({'project_id': pid1})
            self.assertEqual(ctx.exception.status, 409)
            mode.job['status'] = 'completed'

            # 4) Remove project 1 -> cleans history, registry, default project, and preferences; disk untouched
            res = await mode.remove_project({'project_id': pid1})
            self.assertEqual(res['removed'], pid1)
            self.assertNotIn(pid1, [p['id'] for p in res['projects']])
            self.assertIsNone(res['default_project_id'])
            self.assertIsNone(mode.workspace)
            cleaned_prefs = prefs.read()
            self.assertNotIn(pid1, cleaned_prefs.get('trustedWorkProjects', {}))
            self.assertNotIn(pid1, cleaned_prefs.get('workExpandedDirs', {}))
            self.assertNotIn(pid1, cleaned_prefs.get('workPermissions', {}))
            # Other project preferences & unrelated keys intact
            self.assertTrue(cleaned_prefs['trustedWorkProjects'][pid2])
            self.assertEqual(cleaned_prefs['workExpandedDirs'][pid2], ['src'])
            self.assertEqual(cleaned_prefs['workPermissions'][pid2], 'confirm')
            self.assertEqual(cleaned_prefs['uiScale'], 110)
            # Project directory files SHA-256 and mtime_ns 100% unchanged!
            self.assertEqual(_snapshot_tree(ws1), before_snap)

    def test_legacy_project_record_without_archived_field_reads_as_not_archived(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / 'data'
            data_dir.mkdir()
            ws = Path(tmp).resolve() / 'legacy_ws'
            ws.mkdir()
            (ws / 'note.txt').write_text('hi', encoding='utf-8')
            wp = WorkProjects(data_dir)
            pid = 'a' * 32
            binding = workspace_binding(ws.resolve(), ws.stat()).hex()
            # Write legacy format record (no 'archived' key)
            wp._write(wp.file, {pid: {'root': str(ws.resolve()), 'name': 'legacy_ws', 'binding': binding, 'pins': []}})
            recs = wp.records()
            self.assertNotIn('archived', recs[pid])

            class DummyStore:
                path = data_dir / 'local.sqlite3'

            class DummySvc:
                store = DummyStore()

            mode = WorkMode(lambda: DummySvc(), None, lambda: [], Problem)
            if os.name != 'nt':
                # Non-Windows uses per-instance in-memory storage; a new instance does not see wp's memory.
                self.assertEqual(WorkProjects(data_dir).records(), {})
                mode.projects = wp
            plist = mode.project_list()
            self.assertEqual(len(plist['projects']), 1)
            self.assertFalse(bool(plist['projects'][0].get('archived')))
            # Reading project_list must NOT rewrite legacy record on disk
            self.assertNotIn('archived', wp.records()[pid])


if __name__ == '__main__':
    unittest.main()
