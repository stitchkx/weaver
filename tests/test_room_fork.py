import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server.local import create_app


class RoomForkUnitTests(unittest.IsolatedAsyncioTestCase):
    async def test_fork_readonly_roundtable_imported_dedup_400_and_409(self):
        from aiohttp.test_utils import TestClient, TestServer
        import socket

        with tempfile.TemporaryDirectory() as tmp:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.bind(('127.0.0.1', 0))
            sock.listen(16)
            port = sock.getsockname()[1]
            sock.close()
            authority = f'127.0.0.1:{port}'
            catalog_models = {'deepseek/deepseek-chat', 'google/gemini-2.5-pro'}
            from server.store import Store
            rt_id = 'a' * 32
            seed_store = Store(Path(tmp))
            seed_store.put({
                'id': rt_id, 'topic': '旧圆桌', 'phase': 'closed', 'mode': 'roundtable',
                'spent': 100, 'limit': 5000, 'converge_at': 0.8,
                'seats': [{'id': 's1', 'label': 'DeepSeek', 'model': 'deepseek/deepseek-chat', 'spent': 100, 'cap': 5000, 'muted': False}],
                'messages': [{'kind': 'human', 'author': '用户', 'text': '圆桌遗留内容', 'tag': ''}],
                'archived': True, 'user_archived': False,
            }, None)
            seed_store.archive(rt_id)
            seed_store.close()
            with patch('server.local.catalog', return_value=catalog_models):
                app = create_app(authority, 'tok-fork', Path(tmp))
                server = TestServer(app, host='127.0.0.1', port=port)
                client = TestClient(server)
                await client.start_server()
                try:
                    hdr = {'Origin': f'http://{authority}'}
                    res = await client.post('/api/session', json={'token': 'tok-fork'}, headers=hdr)
                    self.assertEqual(res.status, 200)

                    # 1. Imported record
                    imp = await client.post('/api/imports', json={
                        'source': 'ChatGPT',
                        'filename': 'old.json',
                        'title': '导入的旧讨论',
                        'messages': [
                            {'role': 'user', 'author': '用户', 'text': '第一条导入问题'},
                            {'role': 'assistant', 'author': 'DeepSeek', 'text': '第一条导入回答'},
                        ],
                    }, headers=hdr)
                    self.assertEqual(imp.status, 201)
                    imp_id = (await imp.json())['id']
                    before_imp = copy.deepcopy(await (await client.get(f'/api/rooms/{imp_id}')).json())

                    # Fork imported record with client_id
                    f1 = await client.post(f'/api/rooms/{imp_id}/fork', json={
                        'models': ['google/gemini-2.5-pro'],
                        'client_id': 'fork-dedup-1',
                    }, headers=hdr)
                    self.assertEqual(f1.status, 201)
                    new_id = (await f1.json())['id']
                    self.assertNotEqual(new_id, imp_id)

                    # Duplicate client_id returns same id and does not create another room
                    f1_dup = await client.post(f'/api/rooms/{imp_id}/fork', json={
                        'models': ['google/gemini-2.5-pro'],
                        'client_id': 'fork-dedup-1',
                    }, headers=hdr)
                    self.assertEqual(f1_dup.status, 201)
                    self.assertEqual((await f1_dup.json())['id'], new_id)

                    # Verify forked room has notice + carried messages
                    forked = await (await client.get(f'/api/rooms/{new_id}')).json()
                    texts = [m['text'] for m in forked['messages']]
                    self.assertTrue(any('接续自：导入的旧讨论' in t for t in texts), texts)
                    self.assertIn('第一条导入问题', texts)
                    self.assertIn('第一条导入回答', texts)

                    # Verify source record is field-for-field unchanged
                    after_imp = await (await client.get(f'/api/rooms/{imp_id}')).json()
                    self.assertEqual(before_imp, after_imp)

                    # 2. Invalid model returns 400
                    bad = await client.post(f'/api/rooms/{imp_id}/fork', json={'models': ['invalid/nonexistent']}, headers=hdr)
                    self.assertEqual(bad.status, 400)

                    # 3. Roundtable / read-only stored record (seeded before server start)
                    before_rt = copy.deepcopy(await (await client.get(f'/api/rooms/{rt_id}')).json())
                    f_rt = await client.post(f'/api/rooms/{rt_id}/fork', json={'models': ['deepseek/deepseek-chat']}, headers=hdr)
                    self.assertEqual(f_rt.status, 201)
                    rt_fork = await (await client.get(f'/api/rooms/{(await f_rt.json())["id"]}')).json()
                    self.assertTrue(any('接续自：旧圆桌' in m['text'] for m in rt_fork['messages']))
                    self.assertTrue(any('圆桌遗留内容' in m['text'] for m in rt_fork['messages']))
                    self.assertEqual(before_rt, await (await client.get(f'/api/rooms/{rt_id}')).json())
                finally:
                    await client.close()

    def test_fork_thinking_room_returns_409(self):
        import asyncio
        from server.local import Service, Problem
        from server.store import Store
        from server.diagnostics import RecentCalls
        from server.usage import UsageLedger

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = Store(root)
            loop = asyncio.new_event_loop()
            svc = Service(store, loop, lambda _rid=None: None)
            try:
                with patch.object(svc, 'gateway_catalog', return_value={'deepseek/deepseek-chat'}):
                    rid = svc.create({
                        'topic': '忙碌房间', 'mode': 'chat', 'models': ['deepseek/deepseek-chat'],
                        'context_tokens': 4000, 'reply_tokens': 600, 'room_tokens': 50000,
                        'max_rounds': 4, 'converge_at': 0.8, 'blind': False,
                    })
                    svc.rooms[rid].thinking = 'DeepSeek'
                    with self.assertRaises(Problem) as ctx:
                        svc.fork_room(rid, ['deepseek/deepseek-chat'])
                    self.assertEqual(ctx.exception.status, 409)
            finally:
                svc.shutdown()
                store.close()
                loop.close()


if __name__ == '__main__':
    unittest.main()
