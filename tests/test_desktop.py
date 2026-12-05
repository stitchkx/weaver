"""桌面版后台服务：同一记录目录只能有一个实例；启动失败时不留下监听端口。窗口部分（pywebview）不在此测试。"""
import sqlite3
import tempfile
import unittest
import urllib.request
from pathlib import Path

from unittest.mock import Mock, patch
from aiohttp import ClientSession, CookieJar

from server.desktop import Server, _verify_preview_window, main


class DesktopServerTests(unittest.TestCase):
    def test_preview_smoke_closes_window_without_passing_an_error(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / 'smoke.log'
            window = Mock()
            window.run_js.side_effect = ['ready', None, 'failed']
            logger = 'pywebview'
            with self.assertLogs(logger, level='ERROR'):
                _verify_preview_window(window, log)
            window.destroy.assert_called_once_with()
            self.assertFalse(log.with_name('desktop-ready').exists())

    def test_verified_preview_writes_marker_and_closes(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / 'smoke.log'
            window = Mock()
            window.run_js.side_effect = ['ready', None, 'passed']
            _verify_preview_window(window, log)
            window.destroy.assert_called_once_with()
            self.assertEqual(log.with_name('desktop-ready').read_text(), 'ready')

    def test_corrupt_database_reports_recovery_guidance(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'rooms.sqlite3'
            path.write_bytes(b'damaged sqlite file')
            with patch.dict('sys.modules', webview=object()), patch('server.desktop._alert') as alert:
                self.assertEqual(main(['--data-dir', directory]), 1)
            message, = alert.call_args.args
            self.assertIn(directory, message)
            self.assertIn('备份', message)
            self.assertIn('not a database', message)
            self.assertNotIn('正在使用', message)
            self.assertEqual(path.read_bytes(), b'damaged sqlite file')

    def test_second_instance_refused_and_port_released(self):
        with tempfile.TemporaryDirectory() as directory:
            first = Server(Path(directory))
            self.assertTrue(first.start())
            try:
                base = first.url.split('/#')[0]
                with urllib.request.urlopen(base + '/', timeout=5) as response:
                    html = response.read().decode('utf-8')
                    self.assertIn('<title>织雀 Weaver · 对话工作台</title>', html)
                    self.assertIn('src="/weaver.svg"', html)
                for route, signature in [('/weaver.svg', b'<svg'), ('/favicon.ico', b'\x00\x00\x01\x00')]:
                    with urllib.request.urlopen(base + route, timeout=5) as response:
                        self.assertTrue(response.read().startswith(signature))
                self.assertTrue(first.url.startswith('http://127.0.0.1:'))

                second = Server(Path(directory))
                self.assertFalse(second.start())
                self.assertIsInstance(second.error, sqlite3.Error)
                self.assertTrue(second.loop.is_closed())
                self.assertEqual(second.url, '')
                self.assertEqual(second.listener.fileno(), -1, '启动失败的实例必须关闭监听端口')
            finally:
                first.stop()
            # 第一个关闭后，同一目录可以再次打开
            third = Server(Path(directory))
            self.assertTrue(third.start())
            third.stop()


class DesktopPreviewTests(unittest.IsolatedAsyncioTestCase):
    async def test_preview_can_select_a_directory_but_cannot_write(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            project = root / 'project'
            project.mkdir()
            (project / 'sample.txt').write_text('Sample', encoding='utf-8')
            server = Server(root / 'data', read_only=True)
            self.assertTrue(server.start(), server.error)
            try:
                origin = server.url.split('/#', 1)[0]
                async with ClientSession(cookie_jar=CookieJar(unsafe=True), headers={'Origin': origin}) as client:
                    async with client.post(origin + '/api/work/pick', json={}) as response:
                        self.assertEqual(response.status, 401)
                    async with client.post(origin + '/api/session', json={'token': server.token}) as response:
                        self.assertEqual(response.status, 200)
                    with patch('server.work_picker.pick_directory', return_value=str(project)):
                        async with client.post(origin + '/api/work/pick', json={}) as response:
                            self.assertEqual(response.status, 200, await response.text())
                            work = await response.json()
                    self.assertTrue(work['read_only'])
                    self.assertFalse(work.get('browser_preview', False))
                    self.assertEqual(work['workspace']['name'], 'project')
                    async with client.get(origin + '/api/work/read', params={'path': 'sample.txt'}) as response:
                        self.assertEqual((await response.json())['text'], 'Sample')
                    payload = dict(workspace_id=work['workspace']['id'], client_id='desktop-preview-test',
                                   models=['codex/gpt-test'], task='Read.', files=[], permission='confirm_write')
                    async with client.post(origin + '/api/work/run', json=payload) as response:
                        self.assertEqual(response.status, 403, await response.text())
                    async with client.post(origin + '/api/work/apply', json={
                        'workspace_id': work['workspace']['id'], 'job_id': 'fake', 'change_id': 'fake',
                    }) as response:
                        self.assertEqual(response.status, 403, await response.text())
            finally:
                server.stop()


if __name__ == '__main__':
    unittest.main()
