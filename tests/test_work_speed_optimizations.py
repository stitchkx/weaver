import asyncio
import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import aiohttp
from aiohttp import web

from server.local import Problem, create_app
from server.work_files import WorkspaceFiles
from server.work_mode import WorkMode


class WorkSpeedOptimizationTests(unittest.IsolatedAsyncioTestCase):
    async def test_merged_prep_reuse_new_file_reselect_and_small_project_skip(self):
        prep_calls = {'n': 0}

        def fake_fetch(url, **_kw):
            return {
                'url': url, 'status': 200, 'content_type': 'application/json',
                'raw_text': json.dumps({'results': [{'name': '北京', 'latitude': 39.9, 'longitude': 116.4}],
                                        'daily': {'time': ['2026-12-08'], 'weather_code': [0],
                                                  'temperature_2m_min': [-2], 'temperature_2m_max': [6],
                                                  'precipitation_sum': [0]}}),
                'text': '', 'truncated': False, 'fetched_at': '2026-12-09T00:00:00+00:00',
            }

        async def fake_models(_req):
            return web.json_response({'data': [{'id': 'deepseek/deepseek-chat'}]})

        async def fake_chat(req):
            body = await req.json()
            sys_msg = body['messages'][0]['content']
            user_msg = body['messages'][-1]['content']
            if '"files": [' in user_msg or ('weather' in sys_msg and 'queries' in sys_msg):
                prep_calls['n'] += 1
                task_str = json.loads(user_msg).get('task', '') if user_msg.startswith('{') else user_msg
                chosen = ['b.py'] if 'b.py' in task_str else ['a.py']
                return web.json_response({
                    'choices': [{'message': {'content': json.dumps({
                        'files': chosen,
                        'weather': [{'place': '北京', 'start': '2026-12-08', 'end': '2026-12-08'}],
                        'queries': [],
                    })}}],
                    'usage': {'prompt_tokens': 30, 'completion_tokens': 20},
                })
            return web.json_response({
                'choices': [{'message': {'content': json.dumps({'summary': '完成。', 'changes': []})}}],
                'usage': {'prompt_tokens': 40, 'completion_tokens': 10},
            })

        gw_app = web.Application()
        gw_app.router.add_get('/v1/models', fake_models)
        gw_app.router.add_post('/v1/chat/completions', fake_chat)
        gw_runner = web.AppRunner(gw_app)
        await gw_runner.setup()
        gw_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        gw_sock.bind(('127.0.0.1', 0))
        gw_sock.listen(16)
        gw_port = gw_sock.getsockname()[1]
        await web.SockSite(gw_runner, gw_sock).start()
        try:
            with tempfile.TemporaryDirectory() as tmp, \
                    patch('server.local.GATEWAY', ('127.0.0.1', gw_port)), \
                    patch('server.web_research.safe_fetch', side_effect=fake_fetch):
                # Medium workspace (>30% of 64k*3 bytes) so small-project skip doesn't trigger
                ws_med = Path(tmp).resolve() / 'med'
                ws_med.mkdir()
                (ws_med / 'a.py').write_text('x = 1\n', encoding='utf-8')
                (ws_med / 'b.py').write_text('y = 2\n', encoding='utf-8')
                for i in range(15):
                    (ws_med / f'pad_{i}.txt').write_text('z' * 6000, encoding='utf-8')

                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.bind(('127.0.0.1', 0))
                sock.listen(16)
                port = sock.getsockname()[1]
                authority = f'127.0.0.1:{port}'
                app = create_app(authority, 'fixture', Path(tmp) / 'data', startup_workspace=WorkspaceFiles(ws_med))
                runner = web.AppRunner(app)
                await runner.setup()
                await web.SockSite(runner, sock).start()
                origin = f'http://{authority}'
                try:
                    async with aiohttp.ClientSession(base_url=origin, cookie_jar=aiohttp.CookieJar(unsafe=True)) as client:
                        hdrs = {'Origin': origin}
                        await client.post('/api/session', json={'token': 'fixture'}, headers=hdrs)
                        st = await (await client.get('/api/work/status', headers=hdrs)).json()
                        ws_id = st['workspace']['id']

                        # 1) Merged prep: auto_files + web_search -> ONLY 1 prep model call
                        j1 = await (await client.post('/api/work/run', json={
                            'workspace_id': ws_id, 'client_id': 'a' * 20, 'models': ['deepseek/deepseek-chat'],
                            'task': '分析 a.py 和北京天气', 'files': [], 'auto_files': True, 'web_search': True,
                        }, headers=hdrs)).json()
                        while j1['status'] == 'running':
                            await asyncio.sleep(0.02)
                            j1 = await (await client.get(f"/api/work/jobs/{j1['id']}", headers=hdrs)).json()
                        self.assertEqual(prep_calls['n'], 1)
                        self.assertEqual(j1['auto_selected_files'], ['a.py'])

                        # 2) Follow-up without mentioning new file -> reuses ['a.py'] with 0 prep calls
                        j2 = await (await client.post('/api/work/run', json={
                            'workspace_id': ws_id, 'client_id': 'b' * 20, 'models': ['deepseek/deepseek-chat'],
                            'task': '继续补充说明', 'files': [], 'auto_files': True, 'web_search': False,
                        }, headers=hdrs)).json()
                        while j2['status'] == 'running':
                            await asyncio.sleep(0.02)
                            j2 = await (await client.get(f"/api/work/jobs/{j2['id']}", headers=hdrs)).json()
                        self.assertEqual(prep_calls['n'], 1)
                        self.assertEqual(j2['auto_selected_files'], ['a.py'])

                        # 3) Follow-up mentioning new filename 'b.py' -> re-selects via model
                        j3 = await (await client.post('/api/work/run', json={
                            'workspace_id': ws_id, 'client_id': 'c' * 20, 'models': ['deepseek/deepseek-chat'],
                            'task': '再看看 b.py 的实现', 'files': [], 'auto_files': True, 'web_search': False,
                        }, headers=hdrs)).json()
                        while j3['status'] == 'running':
                            await asyncio.sleep(0.02)
                            j3 = await (await client.get(f"/api/work/jobs/{j3['id']}", headers=hdrs)).json()
                        self.assertEqual(prep_calls['n'], 2)
                        self.assertEqual(j3['auto_selected_files'], ['b.py'])
                finally:
                    await runner.cleanup()

                # 4) Small project skips model selection completely (0 prep calls)
                ws_small = Path(tmp).resolve() / 'small'
                ws_small.mkdir()
                (ws_small / 'one.py').write_text('print(1)\n', encoding='utf-8')
                (ws_small / 'two.md').write_text('# hi\n', encoding='utf-8')
                prep_before_small = prep_calls['n']
                sock2 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock2.bind(('127.0.0.1', 0))
                sock2.listen(16)
                port2 = sock2.getsockname()[1]
                app2 = create_app(f'127.0.0.1:{port2}', 'fixture', Path(tmp) / 'data2', startup_workspace=WorkspaceFiles(ws_small))
                runner2 = web.AppRunner(app2)
                await runner2.setup()
                await web.SockSite(runner2, sock2).start()
                origin2 = f'http://127.0.0.1:{port2}'
                try:
                    async with aiohttp.ClientSession(base_url=origin2, cookie_jar=aiohttp.CookieJar(unsafe=True)) as client2:
                        hdrs2 = {'Origin': origin2}
                        await client2.post('/api/session', json={'token': 'fixture'}, headers=hdrs2)
                        st2 = await (await client2.get('/api/work/status', headers=hdrs2)).json()
                        j_small = await (await client2.post('/api/work/run', json={
                            'workspace_id': st2['workspace']['id'], 'client_id': 'd' * 20,
                            'models': ['deepseek/deepseek-chat'], 'task': '总结项目', 'files': [], 'auto_files': True,
                        }, headers=hdrs2)).json()
                        while j_small['status'] == 'running':
                            await asyncio.sleep(0.02)
                            j_small = await (await client2.get(f"/api/work/jobs/{j_small['id']}", headers=hdrs2)).json()
                        self.assertEqual(prep_calls['n'], prep_before_small)
                        self.assertEqual(set(j_small['auto_selected_files']), {'one.py', 'two.md'})
                finally:
                    await runner2.cleanup()
        finally:
            await gw_runner.cleanup()

    def test_recent_conversation_keeps_3_full_turns_and_compresses_older_to_conclusion(self):
        wm = WorkMode(lambda: None, None, lambda: [], Problem)
        turns = []
        for idx in range(6):
            turns.append({
                'id': f'{idx:032x}',
                'task': f'任务 {idx + 1}',
                'calls': [{'model': 'deepseek/deepseek-chat', 'summary': f'详细提案 {idx + 1}'}],
                'changes': [{'path': 'a.py', 'applied': True, 'model': 'deepseek/deepseek-chat',
                             'phase': 'synthesis', 'text': f'content {idx + 1}'}],
                'conclusion': {'model': 'deepseek/deepseek-chat', 'text': f'共同结论 {idx + 1}'},
            })
        ctx = {'task': '第 7 轮', 'files': {'a.py': 'latest'}}
        recent = wm.recent_conversation(ctx, turns)
        self.assertEqual(len(recent), 6)
        # First 3 (older turns 1..3): conclusion only, no replies/changes
        for i in range(3):
            self.assertIn('conclusion', recent[i])
            self.assertEqual(recent[i]['conclusion'], f'共同结论 {i + 1}')
            self.assertNotIn('replies', recent[i])
            self.assertNotIn('changes', recent[i])
        # Last 3 (recent turns 4..6): full replies and changes
        for i in range(3, 6):
            self.assertIn('replies', recent[i])
            self.assertIn('changes', recent[i])


if __name__ == '__main__':
    unittest.main()
