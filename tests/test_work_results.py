import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from server import work_results
from server.work_files import WorkspaceFiles


class WorkDeliveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_delivery_distinguishes_a_later_write_from_an_external_edit(self):
        with TemporaryDirectory() as tmp:
            files = WorkspaceFiles(Path(tmp).resolve())
            app = web.Application()

            def selected(workspace_id):
                self.assertEqual(workspace_id, 'workspace')

            def problem(status, message):
                return web.HTTPConflict(text=message) if status == 409 else web.HTTPNotFound(text=message)

            def deliver(turn_id, text, expected=None):
                digest = files.apply('note.md', text, expected)['sha256']
                return dict(id=turn_id, changes=[dict(id='change', path='note.md', applied=True, applied_sha256=digest)])

            old = deliver('old', 'First delivery')
            mode = SimpleNamespace(lock=asyncio.Lock(), selected=selected, files=files, job=old)
            work_results.register(app, mode, problem)
            async with TestClient(TestServer(app)) as client:
                old_url = '/api/work/results/old/change?workspace_id=workspace'
                new_url = '/api/work/results/new/change?workspace_id=workspace'
                async with client.get(old_url + '&view=text') as response:
                    self.assertEqual((await response.json())['text'], 'First delivery')

                mode.job = dict(deliver('new', 'Second delivery', old['changes'][0]['applied_sha256']), turns=[old])
                for view in ('', '&view=text'):
                    with self.subTest(view=view):
                        async with client.get(old_url + view) as response:
                            self.assertEqual(response.status, 409)
                            self.assertEqual(await response.json(), {
                                'error': '文件已被后续交付覆盖。', 'code': 'delivery_superseded',
                                'superseded_by': {'job_id': 'new', 'change_id': 'change'},
                            })
                async with client.get(new_url) as response:
                    self.assertEqual(await response.read(), b'Second delivery')

                for text, url in ((b'First delivery', new_url), (b'external edit', old_url)):
                    (Path(tmp) / 'note.md').write_bytes(text)
                    async with client.get(url) as response:
                        self.assertEqual(response.status, 409)
                        self.assertEqual(await response.text(), '文件已被修改（可能是织雀的其他对话或外部程序）。')
