from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from server.preferences import register_preferences


class PreferenceTabs(IsolatedAsyncioTestCase):
    async def test_independent_tab_changes_and_nested_removal(self):
        with TemporaryDirectory() as directory:
            app = web.Application()
            register_preferences(app, Path(directory))
            async with TestClient(TestServer(app)) as client:
                url = '/api/preferences'
                await client.put(url, json={'theme': 'dark', 'seats': {'s1': {'emoji': '🐋', 'name': 'A'}}})
                first = await client.patch(url, json={'theme': 'light'})
                self.assertEqual(first.status, 200)
                await client.patch(url, json={'seats': {'s1': {'emoji': None}}})
                self.assertEqual(await (await client.get(url)).json(), {'theme': 'light', 'seats': {'s1': {'name': 'A'}}})
                self.assertEqual((await client.patch(url, json={'nested': {'api_key': 'test'}})).status, 400)
