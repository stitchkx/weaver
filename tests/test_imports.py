import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aiohttp import CookieJar
from aiohttp.test_utils import TestClient, TestServer

from server.local import create_app
from server.store import Store


class ArchiveTests(unittest.IsolatedAsyncioTestCase):
    async def test_import_contract(self):
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            authority = '127.0.0.1:9000'
            app = create_app(authority, 'bootstrap', data_dir)
            client = TestClient(TestServer(app), cookie_jar=CookieJar(unsafe=True),
                                headers={'Host': authority, 'Origin': 'http://' + authority})
            record = dict(title='Archive', source='Hermes', filename='history.json',
                          messages=[dict(role='assistant', author='Hermes', text='A' * 40000)] * 2)
            with patch('server.local.gateway_json') as gateway:
                async with client:
                    async def send(body, **kwargs):
                        return await client.post('/api/imports', json=body, **kwargs)
                    self.assertEqual((await send(record)).status, 401)
                    await client.post('/api/session', json={'token':'bootstrap'})
                    self.assertEqual((await send(record, headers={'Origin':'http://wrong'})).status, 403)
                    for changes in ({'filename':'../bad'}, {'messages':[]}, {'source':{}}, {'title':'\ud800'}):
                        self.assertEqual((await send({**record, **changes})).status, 400)
                    self.assertEqual((await send({**record, 'title':'x' * (1024 * 1024)})).status, 413)
                    self.assertEqual(await (await client.get('/api/rooms')).json(), {'rooms':[]})
                    created = await send(record)
                    self.assertEqual(created.status, 201, await created.text())
                    rid = (await created.json())['id']
                    path = '/api/rooms/' + rid
                    archive = await (await client.get(path)).json()
                    self.assertTrue(archive['archived'])
                    self.assertEqual(archive['import_file'], record['filename'])
                    document = await (await client.get(path + '/export')).text()
                    self.assertIn('Hermes · history.json', document)
                    self.assertIn('A' * 40000, document)
                    self.assertEqual((await client.post(path + '/post', json={'text':'reply'})).status, 409)
                gateway.assert_not_called()
            store = Store(data_dir)
            try:
                self.assertTrue(store.get(rid)['archived'])
                self.assertEqual(len(store.get(rid)['messages']), 2)
            finally:
                store.close()
