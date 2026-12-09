import asyncio
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server.local import Problem
from server.work_files import WorkspaceFiles
from server.work_mode import WorkMode


class WorkLargeTreeAndRevealTests(unittest.IsolatedAsyncioTestCase):
    def test_15000_files_list_dir_and_bounded_do_not_raise(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / 'bigws'
            root.mkdir()
            # Create 15,000 files split across 15 subdirectories (1,000 each) + 2,100 in root
            for i in range(2100):
                (root / f'r_{i:04d}.txt').write_bytes(b'x')
            for d in range(13):
                sub = root / f'sub_{d:02d}'
                sub.mkdir()
                for j in range(1000):
                    (sub / f'f_{j:04d}.txt').write_bytes(b'y')
            # Ignored dirs should be skipped by default
            nm = root / 'node_modules'
            nm.mkdir()
            (nm / 'ignored.js').write_bytes(b'z')

            wf = WorkspaceFiles(root)
            # list_dir returns one layer, capped at 2000 with truncated=True, no exception
            res_root = wf.list_dir('')
            self.assertTrue(res_root['truncated'])
            self.assertEqual(len(res_root['entries']), 2000)
            names = {e['name'] for e in res_root['entries']}
            self.assertNotIn('node_modules', names)

            # Subdir listing returns all 1000 files without truncation
            res_sub = wf.list_dir('sub_00')
            self.assertFalse(res_sub['truncated'])
            self.assertEqual(len(res_sub['entries']), 1000)

            # list_files_bounded stops cleanly at limit with truncated=True
            bounded = wf.list_files_bounded(limit=500)
            self.assertTrue(bounded['truncated'])
            self.assertLessEqual(len(bounded['files']), 500)
            self.assertTrue(all('node_modules' not in p for p in bounded['files']))

            # Traversal & invalid paths rejected
            with self.assertRaises(ValueError):
                wf.list_dir('../outside')
            with self.assertRaises(ValueError):
                wf.list_dir('.git')

    def test_symlink_rejected_in_list_dir_and_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / 'ws'
            root.mkdir()
            outside = Path(tmp).resolve() / 'outside_dir'
            outside.mkdir()
            (outside / 'secret.txt').write_text('secret', encoding='utf-8')
            (root / 'ok.txt').write_text('ok', encoding='utf-8')

            if os.name == 'nt':
                junc = root / 'junc'
                res = subprocess.run(['cmd', '/c', 'mklink', '/J', str(junc), str(outside)], capture_output=True)
                self.assertEqual(res.returncode, 0)
                try:
                    wf = WorkspaceFiles(root)
                    listing = wf.list_dir('')
                    self.assertEqual([e['name'] for e in listing['entries']], ['ok.txt'])
                    with self.assertRaises(ValueError):
                        wf.list_dir('junc')
                    bounded = wf.list_files_bounded()
                    self.assertEqual(bounded['files'], ['ok.txt'])
                finally:
                    subprocess.run(['cmd', '/c', 'rmdir', str(junc)], capture_output=True)
            else:
                os.symlink(outside, root / 'linkdir')
                wf = WorkspaceFiles(root)
                listing = wf.list_dir('')
                self.assertEqual([e['name'] for e in listing['entries']], ['ok.txt'])
                with self.assertRaises(ValueError):
                    wf.list_dir('linkdir')

    def test_reveal_and_open_security_with_mocked_subprocess(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / 'ws'
            root.mkdir()
            (root / 'doc.txt').write_text('hello', encoding='utf-8')
            (root / 'script.ps1').write_text('Write-Host hi', encoding='utf-8')
            (root / 'app.js').write_text('console.log(1)', encoding='utf-8')
            (root / 'run.py').write_text('print(1)', encoding='utf-8')
            (root / 'tool.rb').write_text('puts 1', encoding='utf-8')
            (root / 'page.php').write_text('<?php echo 1;', encoding='utf-8')
            (root / 'index.html').write_text('<script>alert(1)</script>', encoding='utf-8')
            (root / 'report.docx').write_bytes(b'PK\x03\x04')
            (root / 'manual.pdf').write_bytes(b'%PDF-1.4')
            (root / 'pic.png').write_bytes(b'\x89PNG\r\n\x1a\n')
            (root / 'evil.exe').write_bytes(b'MZ')
            (root / 'run.bat').write_text('@echo off', encoding='utf-8')
            (root / 'shortcut.lnk').write_bytes(b'L\x00\x00\x00')
            (root / 'macro.vbs').write_text('MsgBox 1', encoding='utf-8')

            mode = WorkMode(lambda: None, None, lambda: [], Problem)
            mode.files = WorkspaceFiles(root)
            mode.workspace = {'id': 'w1', 'project_id': 'p1', 'name': 'ws'}

            with patch('server.work_mode.subprocess.Popen') as mock_popen:
                # Executable / batch / shortcut / vbs rejected with 403 and Popen never called
                for bad in ('evil.exe', 'run.bat', 'shortcut.lnk', 'macro.vbs'):
                    with self.assertRaises(Problem) as ctx:
                        mode.reveal_or_open({'workspace_id': 'w1', 'path': bad, 'action': 'open'})
                    self.assertEqual(ctx.exception.status, 403)
                self.assertEqual(mock_popen.call_count, 0)

                # Traversal rejected with 400
                with self.assertRaises(Problem) as ctx:
                    mode.reveal_or_open({'workspace_id': 'w1', 'path': '../escape.txt', 'action': 'open'})
                self.assertEqual(ctx.exception.status, 400)

                # All TEXT files (.py, .rb, .php, .html, .js, .ps1, .txt) MUST open in notepad.exe on Windows, never shell=True
                text_files = ('run.py', 'tool.rb', 'page.php', 'index.html', 'app.js', 'script.ps1', 'doc.txt')
                for name in text_files:
                    mode.reveal_or_open({'workspace_id': 'w1', 'path': name, 'action': 'open'})
                self.assertEqual(mock_popen.call_count, len(text_files))
                for call_args in mock_popen.call_args_list:
                    cmd = call_args.args[0]
                    self.assertIsInstance(cmd, list)
                    self.assertFalse(call_args.kwargs.get('shell', False))
                    if os.name == 'nt':
                        self.assertEqual(cmd[0], 'notepad.exe')

                # Only Office / PDF / image files open via explorer (default app) on Windows
                mock_popen.reset_mock()
                default_app_files = ('report.docx', 'manual.pdf', 'pic.png')
                for name in default_app_files:
                    mode.reveal_or_open({'workspace_id': 'w1', 'path': name, 'action': 'open'})
                self.assertEqual(mock_popen.call_count, len(default_app_files))
                for call_args in mock_popen.call_args_list:
                    cmd = call_args.args[0]
                    self.assertIsInstance(cmd, list)
                    self.assertFalse(call_args.kwargs.get('shell', False))
                    if os.name == 'nt':
                        self.assertEqual(cmd[0], 'explorer')

                # reveal uses separate ['/select,', path] args on Windows so paths with commas work safely
                (root / 'a, b.txt').write_text('comma', encoding='utf-8')
                mock_popen.reset_mock()
                mode.reveal_or_open({'workspace_id': 'w1', 'path': 'doc.txt', 'action': 'reveal'})
                mode.reveal_or_open({'workspace_id': 'w1', 'path': 'a, b.txt', 'action': 'reveal'})
                self.assertEqual(mock_popen.call_count, 2)
                if os.name == 'nt':
                    self.assertEqual(mock_popen.call_args_list[0].args[0], ['explorer', '/select,', str(root / 'doc.txt')])
                    self.assertEqual(mock_popen.call_args_list[1].args[0], ['explorer', '/select,', str(root / 'a, b.txt')])
                    self.assertFalse(mock_popen.call_args_list[1].kwargs.get('shell', False))

                # Browser preview returns 403
                mode.browser_preview = True
                with self.assertRaises(Problem) as ctx:
                    mode.reveal_or_open({'workspace_id': 'w1', 'path': 'doc.txt', 'action': 'reveal'})
                self.assertEqual(ctx.exception.status, 403)

    def test_context_limit_preferences_default_64k_and_ceiling_128k(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefs_path = Path(tmp) / 'appearance.json'

            class DummyStore:
                path = Path(tmp) / 'local.sqlite3'

            class DummySvc:
                store = DummyStore()

            mode = WorkMode(lambda: DummySvc(), None, lambda: [], Problem)
            # Default is 64000
            self.assertEqual(mode.max_input(), 64000)
            prefs_path.write_text(json.dumps({'workContextTokens': 128000}), encoding='utf-8')
            self.assertEqual(mode.max_input(), 128000)
            # Invalid or over-ceiling falls back to 64000
            prefs_path.write_text(json.dumps({'workContextTokens': 256000}), encoding='utf-8')
            self.assertEqual(mode.max_input(), 64000)
            prefs_path.write_text(json.dumps({'workContextTokens': 32000}), encoding='utf-8')
            self.assertEqual(mode.max_input(), 32000)

    def test_list_dir_oserror_returns_value_error_and_api_returns_400(self):
        import asyncio
        import socket
        import aiohttp
        from aiohttp import web
        from server.local import create_app

        async def run():
            with tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp).resolve()
                ws = base / 'ws'
                ws.mkdir()
                (ws / 'plain.txt').write_text('not a dir', encoding='utf-8')

                # 1. Direct list_dir: OSError (e.g. NotADirectoryError on POSIX symlink/file) -> ValueError('Invalid workspace path')
                wf = WorkspaceFiles(ws)
                with patch.object(wf, '_parent', side_effect=NotADirectoryError(20, 'Not a directory', 'linkdir')):
                    with self.assertRaisesRegex(ValueError, 'Invalid workspace path'):
                        wf.list_dir('linkdir')

                # 2. HTTP GET /api/work/dir on non-directory path returns 400 (NOT 500)
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.bind(('127.0.0.1', 0))
                sock.listen(16)
                port = sock.getsockname()[1]
                authority = f'127.0.0.1:{port}'
                app = create_app(authority, 'fixture', base / 'data', startup_workspace=WorkspaceFiles(ws))
                runner = web.AppRunner(app)
                await runner.setup()
                await web.SockSite(runner, sock).start()
                origin = f'http://{authority}'
                try:
                    async with aiohttp.ClientSession(base_url=origin, cookie_jar=aiohttp.CookieJar(unsafe=True)) as client:
                        hdrs = {'Origin': origin}
                        r_sess = await client.post('/api/session', json={'token': 'fixture'}, headers=hdrs)
                        self.assertEqual(r_sess.status, 200)
                        st = await (await client.get('/api/work/status', headers=hdrs)).json()
                        ws_id = st['workspace']['id']
                        r_dir = await client.get(f'/api/work/dir?workspace_id={ws_id}&path=plain.txt', headers=hdrs)
                        self.assertEqual(r_dir.status, 400)
                finally:
                    await runner.cleanup()

        asyncio.run(run())


if __name__ == '__main__':
    unittest.main()
