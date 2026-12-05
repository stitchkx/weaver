"""桌面版后台服务：同一记录目录只能有一个实例；启动失败时不留下监听端口。窗口部分（pywebview）不在此测试。"""
import sqlite3
import tempfile
import unittest
import urllib.request
from pathlib import Path

from unittest.mock import patch

from server.desktop import Server, main


class DesktopServerTests(unittest.TestCase):
    def test_stop_waits_for_server_cleanup_without_a_join_deadline(self):
        with tempfile.TemporaryDirectory() as directory:
            server = Server(Path(directory))
            self.assertTrue(server.start())
            with patch.object(server.thread, 'join', wraps=server.thread.join) as join:
                server.stop()
                join.assert_called_once_with()
            self.assertTrue(server.loop.is_closed())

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


if __name__ == '__main__':
    unittest.main()
