import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aiohttp import CookieJar
from aiohttp.test_utils import TestClient, TestServer
from server.local import create_app


class ErrorLogTests(unittest.IsolatedAsyncioTestCase):
    async def test_internal_error_logs_type_not_exception_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            host = '127.0.0.1:9876'
            app = create_app(host, 'fixture', root)
            headers = {'Host': host, 'Origin': 'http://' + host}
            async with TestClient(TestServer(app), cookie_jar=CookieJar(unsafe=True)) as client:
                self.assertEqual((await client.post('/api/session', json={'token': 'fixture'}, headers=headers)).status, 200)
                with patch('server.store.Store.list', side_effect=RuntimeError('sensitive-fixture')):
                    response = await client.get('/api/rooms', headers=headers)
                    self.assertEqual(response.status, 500)
                    self.assertNotIn('sensitive-fixture', await response.text())
                log = root / 'errors.log'
                self.assertTrue(log.exists())
                recorded = log.read_text(encoding='utf-8')
                self.assertIn('RuntimeError', recorded)
                self.assertNotIn('sensitive-fixture', recorded)
