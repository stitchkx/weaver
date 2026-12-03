import asyncio
import tempfile
import unittest
from pathlib import Path

from aiohttp import CookieJar
from aiohttp.test_utils import TestClient, TestServer

from server.local import create_app
from server.store import Store


class ArtifactTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        store = Store(self.directory)
        for room in ('aa11aa11aa11aa11aa11aa11aa11aa11', 'other'):
            store.put({'id':room, 'topic':'Room', 'phase':'closed', 'messages':[
                {'kind':'human', 'text':'hello'}, {'kind':'ai', 'text':'# Plan\n```html\n<h1>Title</h1>\n```\n~~~python\nprint(1)\n~~~'}]})
        store.close()
        app = create_app('127.0.0.1:9000', 'bootstrap', self.directory)
        self.client = TestClient(TestServer(app), cookie_jar=CookieJar(unsafe=True),
            headers={'Host':'127.0.0.1:9000', 'Origin':'http://127.0.0.1:9000'})
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.payload = dict(room='aa11aa11aa11aa11aa11aa11aa11aa11', message_index=1, title='Plan', part=0)

    async def auth(self):
        self.assertEqual((await self.client.post('/api/session', json={'token':'bootstrap'})).status, 200)

    async def test_versioning_and_retention(self):
        url = '/api/artifacts'
        self.assertEqual((await self.client.get(url)).status, 401)
        await self.auth()
        self.assertEqual((await self.client.post(url, json=self.payload, headers={'Origin':'https://example.org'})).status, 403)
        self.assertEqual(await (await self.client.get('/api/artifact-parts/aa11aa11aa11aa11aa11aa11aa11aa11/1')).json(), ['markdown','html','python'])
        saved = await (await self.client.post(url, json=self.payload)).json()
        identifier = saved['id']
        revisions = await asyncio.gather(*(self.client.post(url, json=dict(self.payload, id=identifier, part=i)) for i in (1,2)))
        self.assertEqual(sorted([(await response.json())['version'] for response in revisions]), [2,3])
        for number in (1,2,3):
            version = await (await self.client.get(f'{url}/{identifier}/{number}')).json()
            self.assertEqual(version['message_index'], 1)
            if version['language'] == 'html': self.assertEqual(version['static_html'], '<h1>Title</h1>\n')
        self.assertEqual((await self.client.post(url, json=dict(self.payload, room='other', id=identifier))).status, 404)
        self.assertEqual((await self.client.post(url, json=dict(self.payload, message_index=0))).status, 404)
        self.assertEqual((await self.client.delete('/api/rooms/aa11aa11aa11aa11aa11aa11aa11aa11')).status, 200)
        self.assertEqual(await (await self.client.get(url)).json(), [])
        self.assertEqual((await self.client.get(f'{url}/{identifier}/1')).status, 404)

    async def test_imported_assistant_to_artifact(self):
        await self.auth()
        payload = {'source':'ChatGPT','filename':'chat.json','title':'Imported', 'messages':[
            {'role':'assistant','author':'AI','text':'```html\n<style>p{color:red}</style><h1>Report</h1><script>demo()</script>\n```'}]}
        imported = await self.client.post('/api/imports', json=payload)
        self.assertEqual(imported.status, 201)
        room = (await imported.json())['id']
        saved = await (await self.client.post('/api/artifacts', json=dict(self.payload, room=room, message_index=0, part=1))).json()
        detail = await (await self.client.get(f"/api/artifacts/{saved['id']}/1")).json()
        self.assertEqual(detail['static_html'], '<h1>Report</h1>\n')
        self.assertIn('<style>', detail['content'])
        self.assertEqual(detail['room'], room)

    async def test_temporary_origin_and_delete(self):
        import sqlite3
        from contextlib import closing
        await self.auth()
        with closing(sqlite3.connect(self.directory / 'rooms.sqlite3')) as db, db:
            db.execute("INSERT INTO temporary_rooms VALUES ('aa11aa11aa11aa11aa11aa11aa11aa11')")
        self.assertEqual((await self.client.post('/api/artifacts', json=self.payload)).status, 403)
        result = await (await self.client.post('/api/artifacts', json=dict(self.payload, room='other'))).json()
        self.assertEqual((await self.client.delete('/api/artifacts/' + result['id'])).status, 200)
        self.assertEqual(await (await self.client.get('/api/artifacts')).json(), [])
