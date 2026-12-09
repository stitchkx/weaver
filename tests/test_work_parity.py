"""Unit tests for Weaver v0.1.7 Round 4 Requirement 3: Chat vs Work parity & 1-5 work members."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import tempfile
import unittest
import uuid
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from server.local import create_app


class WorkParityUnitTests(unittest.TestCase):
    async def _start_env(self, tmp_path: Path, model_ids: list[str], usage_by_model: dict[str, tuple[int, int]] | None = None):
        usage_by_model = usage_by_model or {}
        gw_calls = []

        async def gw_models(_request):
            return web.json_response({'data': [{'id': m} for m in model_ids]})

        async def gw_chat(request):
            body = await request.json()
            model = body.get('model', model_ids[0])
            gw_calls.append(model)
            u_in, u_out = usage_by_model.get(model, (120, 45))
            msgs = body.get('messages') or []
            sys_txt = str(msgs[0].get('content', '')) if msgs else ''
            if 'synthesis' in sys_txt.lower() or '汇总' in sys_txt or 'shared conclusion' in sys_txt.lower():
                content = json.dumps({'summary': f'共同结论 from {model}', 'changes': []}, ensure_ascii=False)
            else:
                content = json.dumps({
                    'summary': f'【总结】{model} 完成分析，建议更新说明。【/总结】',
                    'changes': [{'path': 'notes.md', 'text': f'updated by {model}\n'}],
                }, ensure_ascii=False)
            return web.json_response({
                'choices': [{'message': {'content': content}}],
                'usage': {'prompt_tokens': u_in, 'completion_tokens': u_out},
            })

        gw_app = web.Application()
        gw_app.router.add_get('/v1/models', gw_models)
        gw_app.router.add_post('/v1/chat/completions', gw_chat)
        gw_server = TestServer(gw_app)
        await gw_server.start_server()

        data_dir = tmp_path / 'data'
        data_dir.mkdir(exist_ok=True)
        import os, socket
        env_patch = patch.dict(os.environ, {'ROUNDTABLE_MAGPIE_PORT': str(gw_server.port)})
        env_patch.start()
        self.addCleanup(env_patch.stop)
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
        sock.close()
        authority = f'127.0.0.1:{port}'
        app = create_app(authority, 'fixture', data_dir)
        client = TestClient(TestServer(app, port=port))
        await client.start_server()
        headers = {'Origin': f'http://{authority}'}
        rb = await client.post('/api/session', json={'token': 'fixture'}, headers=headers)
        if rb.status != 200:
            await client.close()
            await gw_server.close()
            raise AssertionError(f'session bootstrap failed: {rb.status} {await rb.text()}')
        return client, gw_server, headers, gw_calls

    async def _wait_job(self, client: TestClient, headers: dict, jid: str) -> dict:
        for _ in range(120):
            r = await client.get(f'/api/work/jobs/{jid}', headers=headers)
            data = await r.json()
            if data.get('status') not in ('running', 'cancelling'):
                return data
            await asyncio.sleep(0.03)
        raise AssertionError('job timed out')

    def test_five_members_succeed_and_six_members_return_400(self):
        async def run():
            routes = [f'codex/gpt-{i}' for i in range(1, 7)]
            with tempfile.TemporaryDirectory() as td:
                tmp = Path(td).resolve()
                proj = tmp / 'proj'
                proj.mkdir()
                (proj / 'notes.md').write_text('SECRET_FULL_BODY_NEVER_IN_EXPORT\n', encoding='utf-8')
                client, gw, headers, _ = await self._start_env(tmp, routes)
                try:
                    with patch('server.work_picker.pick_directory', return_value=str(proj)):
                        rp = await client.post('/api/work/pick', json={}, headers=headers)
                        self.assertEqual(rp.status, 200)
                        ws_id = (await rp.json())['workspace']['id']

                    # 6 members -> 400
                    r6 = await client.post('/api/work/run', json={
                        'workspace_id': ws_id, 'client_id': uuid.uuid4().hex,
                        'task': 'Test six members', 'models': routes[:6], 'files': ['notes.md'],
                    }, headers=headers)
                    self.assertEqual(r6.status, 400)
                    err = await r6.json()
                    self.assertIn('5', err.get('error', ''))

                    # 5 members -> 200 and completes with 5 proposal calls
                    r5 = await client.post('/api/work/run', json={
                        'workspace_id': ws_id, 'client_id': uuid.uuid4().hex,
                        'task': 'Test five members', 'models': routes[:5], 'files': ['notes.md'],
                        'auto_summary': False,
                    }, headers=headers)
                    self.assertEqual(r5.status, 200, await r5.text())
                    jid = (await r5.json())['id']
                    done = await self._wait_job(client, headers, jid)
                    self.assertEqual(done['status'], 'completed')
                    proposals = [c for c in done['calls'] if c['phase'] == 'proposal' and c['status'] == 'completed']
                    self.assertEqual(len(proposals), 5)
                    self.assertEqual(done['thread_usage']['calls'], 5)
                    self.assertEqual(done['thread_usage']['input'], 5 * 120)
                    self.assertEqual(done['thread_usage']['output'], 5 * 45)
                finally:
                    await client.close()
                    await gw.close()

        asyncio.run(run())

    def test_c7_thread_usage_across_project_switches_mentions_export_fork_search_pin_and_artifact(self):
        async def run():
            routes = ['codex/gpt-a', 'codex/gpt-b', 'codex/gpt-c']
            usage_map = {'codex/gpt-a': (100, 30), 'codex/gpt-b': (200, 60), 'codex/gpt-c': (300, 90)}
            with tempfile.TemporaryDirectory() as td:
                tmp = Path(td).resolve()
                proj_a = tmp / 'proj_a'
                proj_b = tmp / 'proj_b'
                proj_a.mkdir()
                proj_b.mkdir()
                (proj_a / 'notes.md').write_text('FULL_FILE_CONTENT_SHOULD_NOT_EXPORT_12345\n', encoding='utf-8')
                (proj_b / 'other.md').write_text('Project B body\n', encoding='utf-8')
                client, gw, headers, gw_calls = await self._start_env(tmp, routes, usage_map)
                try:
                    # Open Project A
                    with patch('server.work_picker.pick_directory', return_value=str(proj_a)):
                        rpa = await client.post('/api/work/pick', json={}, headers=headers)
                        ws_a = (await rpa.json())['workspace']

                    # Turn 1 in Project A with 2 models (100+200 in, 30+60 out, 2 calls)
                    r1 = await client.post('/api/work/run', json={
                        'workspace_id': ws_a['id'], 'client_id': uuid.uuid4().hex,
                        'task': 'Project A turn one', 'models': routes[:2], 'files': ['notes.md'],
                        'auto_summary': False,
                    }, headers=headers)
                    self.assertEqual(r1.status, 200)
                    j1 = await self._wait_job(client, headers, (await r1.json())['id'])
                    self.assertEqual(j1['thread_usage'], {'input': 300, 'output': 90, 'calls': 2, 'estimated': False})

                    # Turn 2 in Project A using @gpt-b targeting -> only calls codex/gpt-b!
                    gw_calls.clear()
                    r2 = await client.post('/api/work/run', json={
                        'workspace_id': ws_a['id'], 'client_id': uuid.uuid4().hex,
                        'task': '@gpt-b 请单独检查这一段', 'models': routes[:3], 'files': ['notes.md'],
                        'auto_summary': False,
                    }, headers=headers)
                    self.assertEqual(r2.status, 200)
                    j2 = await self._wait_job(client, headers, (await r2.json())['id'])
                    self.assertEqual(gw_calls, ['codex/gpt-b'])
                    # Cumulative across Turn 1 + Turn 2: (300+200) in, (90+60) out, 3 calls
                    self.assertEqual(j2['thread_usage'], {'input': 500, 'output': 150, 'calls': 3, 'estimated': False})

                    # Export Markdown: includes task, member reply, change list; excludes full file content
                    rexp = await client.get(f'/api/work/export?workspace_id={ws_a["id"]}', headers=headers)
                    self.assertEqual(rexp.status, 200)
                    md = await rexp.text()
                    self.assertIn('Project A turn one', md)
                    self.assertIn('codex/gpt-b', md)
                    self.assertIn('notes.md', md)
                    self.assertNotIn('FULL_FILE_CONTENT_SHOULD_NOT_EXPORT_12345', md)

                    # Pin a member reply & save work artifact
                    rpin = await client.post('/api/work/pin-message', json={
                        'workspace_id': ws_a['id'], 'key': f'{j2["id"]}:s1:proposal:0', 'pinned': True,
                    }, headers=headers)
                    self.assertEqual(rpin.status, 200)
                    self.assertIn(f'{j2["id"]}:s1:proposal:0', (await rpin.json())['pinned_messages'])

                    rart = await client.post('/api/artifacts/work', json={
                        'thread_id': j2['thread_id'], 'title': 'Work Note', 'text': 'Hello ```python\nprint(1)\n```', 'part': 0,
                    }, headers=headers)
                    self.assertEqual(rart.status, 200)
                    self.assertEqual((await rart.json())['version'], 1)

                    # History search finds member reply text
                    rsearch = await client.get(f'/api/work/history/search?workspace_id={ws_a["id"]}&q=建议更新说明', headers=headers)
                    self.assertEqual(rsearch.status, 200)
                    matches = (await rsearch.json())['matches']
                    self.assertTrue(any(m['id'] == j2['thread_id'] and m['match_in'] == 'member' for m in matches))

                    # Switch to Project B and run 1 model (300 in, 90 out, 1 call)
                    with patch('server.work_picker.pick_directory', return_value=str(proj_b)):
                        rpb = await client.post('/api/work/pick', json={}, headers=headers)
                        ws_b = (await rpb.json())['workspace']
                    rb = await client.post('/api/work/run', json={
                        'workspace_id': ws_b['id'], 'client_id': uuid.uuid4().hex,
                        'task': 'Project B task', 'models': ['codex/gpt-c'], 'files': ['other.md'],
                        'auto_summary': False,
                    }, headers=headers)
                    jb = await self._wait_job(client, headers, (await rb.json())['id'])
                    self.assertEqual(jb['thread_usage'], {'input': 300, 'output': 90, 'calls': 1, 'estimated': False})

                    # Switch back to Project A -> C7 thread_usage is STILL exact (500/150/3)!
                    rback = await client.post('/api/work/project', json={'project_id': ws_a['project_id']}, headers=headers)
                    self.assertEqual(rback.status, 200)
                    back_state = await rback.json()
                    self.assertEqual(back_state['job']['thread_usage'], {'input': 500, 'output': 150, 'calls': 3, 'estimated': False})

                    # Fork work thread with another model
                    ws_a_new_id = back_state['workspace']['id']
                    rfork = await client.post('/api/work/fork', json={
                        'workspace_id': ws_a_new_id, 'models': ['codex/gpt-c'],
                    }, headers=headers)
                    self.assertEqual(rfork.status, 200)
                    forked = await rfork.json()
                    self.assertTrue(forked['task'].startswith('接续自：'))
                    self.assertEqual(forked['models'], ['codex/gpt-c'])
                    self.assertIn('notes.md', forked['fork_files'])
                    self.assertNotEqual(forked['thread_id'], j2['thread_id'])
                finally:
                    await client.close()
                    await gw.close()

        asyncio.run(run())


if __name__ == '__main__':
    unittest.main()
