import asyncio
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase

from aiohttp import CookieJar
from aiohttp.test_utils import TestClient, TestServer

from server.local import create_app


class DraftTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)

    async def start(self):
        authority = '127.0.0.1:9000'
        app = create_app(authority, 'bootstrap', self.directory)
        client = TestClient(TestServer(app), cookie_jar=CookieJar(unsafe=True),
                            headers={'Host': authority, 'Origin': f'http://{authority}'})
        await client.start_server()
        self.addAsyncCleanup(client.close)
        return client

    async def login(self, client):
        self.assertEqual((await client.post('/api/session', json={'token': 'bootstrap'})).status, 200)

    async def test_owner_drafts_are_separated_and_clearable(self):
        client = await self.start()
        first = 'work:' + '1' * 32 + ':new'
        second = 'work:' + '2' * 32 + ':new'
        draft = {'text': 'A draft with 文件', 'files': ['notes/example.md']}
        self.assertEqual((await client.get('/api/drafts', params={'key': first})).status, 401)
        await self.login(client)
        response = await client.put('/api/drafts', json={'key': first, **draft})
        self.assertEqual(response.status, 200, await response.text())
        self.assertEqual(await response.json(), draft)
        response = await client.get('/api/drafts', params={'key': second})
        self.assertEqual(await response.json(), {'text': '', 'files': []})
        saved = await client.get('/api/drafts', params={'key': first})
        self.assertEqual(await saved.json(), draft)
        updated = await client.patch('/api/drafts', json={'key': first, 'text': 'Edited during reload'})
        self.assertEqual(await updated.json(), {**draft, 'text': 'Edited during reload'})
        self.assertEqual((await client.put('/api/drafts', json={'key': first, 'text': ''})).status, 400)
        self.assertEqual((await client.put('/api/drafts', json={'key': first, 'text': '', 'files': []})).status, 200)
        self.assertEqual(await (await client.get('/api/drafts', params={'key': first})).json(), {'text': '', 'files': []})
        self.assertEqual((await client.put('/api/drafts', json={'key': '../x', **draft})).status, 400)
        self.assertEqual((await client.put('/api/drafts', json={'key': first, 'text': 'x', 'files': ['../x']})).status, 400)
        self.assertEqual((await client.put('/api/drafts', json={'key': first, **draft},
                                           headers={'Origin': 'https://example.invalid'})).status, 403)

    async def test_desktop_restart_and_temporary_chat(self):
        client = await self.start()
        await self.login(client)
        work_key = 'work:' + '1' * 32 + ':' + '2' * 32
        chat_key = 'chat:new'
        work = {'text': 'draft in a normal workspace', 'files': ['a.md']}
        private = {'text': 'temporary draft should disappear', 'files': []}
        self.assertEqual((await client.patch('/api/preferences', json={'temporaryChats': True})).status, 200)
        replies = await asyncio.gather(client.put('/api/drafts', json={'key': work_key, **work}),
                                       client.put('/api/drafts', json={'key': chat_key, **private}))
        self.assertEqual([reply.status for reply in replies], [200, 200])
        self.assertEqual(await (await client.get('/api/drafts', params={'key': chat_key})).json(), private)
        if os.name == 'nt':
            stored = (self.directory / 'drafts.dpapi').read_bytes()
            self.assertNotIn(work['text'].encode(), stored)
            self.assertNotIn(private['text'].encode(), stored)
        await client.close()
        restarted = await self.start()
        await self.login(restarted)
        self.assertEqual(await (await restarted.get('/api/drafts', params={'key': chat_key})).json(),
                         {'text': '', 'files': []})
        expected = work if os.name == 'nt' else {'text': '', 'files': []}
        self.assertEqual(await (await restarted.get('/api/drafts', params={'key': work_key})).json(), expected)
