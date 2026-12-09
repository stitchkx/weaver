import asyncio
import json
import socket
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from server.local import create_app
from server.work_files import WorkspaceFiles
from server.work_mode import auto_write_block_reason


class WorkReviewTiersUnitTests(unittest.IsolatedAsyncioTestCase):
    def test_never_auto_write_guards(self):
        # 1. Delete
        self.assertIsNotNone(auto_write_block_reason({'path': 'a.txt', 'text': None}))
        self.assertIsNotNone(auto_write_block_reason({'path': 'a.txt', 'text': '', 'delete': True}))
        # 2. Outside project
        self.assertIsNotNone(auto_write_block_reason({'path': '../escape.txt', 'text': 'x'}))
        # 3. .git/
        self.assertIsNotNone(auto_write_block_reason({'path': '.git/config', 'text': 'x'}))
        # 4. Sensitive secret files
        for p in ('.env', '.env.local', 'certs/server.pem', 'keys/app.key', 'id_rsa', 'id_ed25519.pub'):
            self.assertIsNotNone(auto_write_block_reason({'path': p, 'text': 'x'}), p)
        # 5. > 1 MB file
        big = 'a' * (1024 * 1024 + 10)
        self.assertIsNotNone(auto_write_block_reason({'path': 'big.txt', 'text': big}))
        self.assertIsNotNone(auto_write_block_reason({'path': 'big.txt', 'text': 'small', 'original': big}))
        # 6. Residual redaction placeholder
        self.assertIsNotNone(auto_write_block_reason({'path': 'note.md', 'text': 'hello ⟦邮箱1⟧'}))
        self.assertIsNotNone(auto_write_block_reason({'path': 'note.md', 'text': 'ok', 'needs_manual_review': True}))
        # Safe change passes
        self.assertIsNone(auto_write_block_reason({'path': 'src/app.py', 'text': 'print(1)\n', 'original': 'print(0)\n'}))

    async def test_tiers_browser_preview_undo_conflict_and_auto_files(self):
        proposals = {'response': None, 'calls': 0}

        async def fake_models(_request):
            return web.json_response({'data': [{'id': 'deepseek/deepseek-chat'}]})

        async def fake_chat(request):
            proposals['calls'] += 1
            body = await request.json()
            sys_msg = body['messages'][0]['content']
            if 'Select up to' in sys_msg:
                # Auto file selection call
                return web.json_response({
                    'choices': [{'message': {'content': proposals['auto_select']}}],
                    'usage': {'prompt_tokens': 10, 'completion_tokens': 10},
                })
            return web.json_response({
                'choices': [{'message': {'content': json.dumps(proposals['response'], ensure_ascii=False)}}],
                'usage': {'prompt_tokens': 10, 'completion_tokens': 10},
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

        with tempfile.TemporaryDirectory() as tmp, patch('server.local.GATEWAY', ('127.0.0.1', gw_port)):
            root = Path(tmp).resolve()
            proj = root / 'proj'
            proj.mkdir()
            (proj / 'existing.txt').write_text('before', encoding='utf-8')
            for i in range(15):
                (proj / f'f{i:02d}.txt').write_text(f'content-{i}', encoding='utf-8')

            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.bind(('127.0.0.1', 0))
            sock.listen(16)
            port = sock.getsockname()[1]
            sock.close()
            authority = f'127.0.0.1:{port}'
            app = create_app(authority, 'tok-r3', root / 'data', startup_workspace=WorkspaceFiles(proj))
            server = TestServer(app, host='127.0.0.1', port=port)
            client = TestClient(server)
            await client.start_server()
            try:
                hdr = {'Origin': f'http://{authority}'}
                await client.post('/api/session', json={'token': 'tok-r3'}, headers=hdr)
                st = await (await client.get('/api/work/status')).json()
                wid = st['workspace']['id']

                async def wait_done(jid):
                    for _ in range(100):
                        j = await (await client.get(f'/api/work/jobs/{jid}')).json()
                        if j['status'] not in ('running', 'cancelling'):
                            return j
                        await asyncio.sleep(0.05)
                    raise AssertionError('job timed out')

                # 1. Invalid permission -> 400
                bad = await client.post('/api/work/run', json={
                    'workspace_id': wid, 'client_id': uuid.uuid4().hex,
                    'models': ['deepseek/deepseek-chat'], 'task': 't', 'files': [], 'permission': 'unrestricted',
                }, headers=hdr)
                self.assertEqual(bad.status, 400)

                # 2. auto_new: creates new file automatically, leaves existing file pending, blocks residual placeholder
                proposals['response'] = {
                    'summary': 'done',
                    'changes': [
                        {'path': 'brand_new.txt', 'text': 'hello new'},
                        {'path': 'existing.txt', 'text': 'edited'},
                        {'path': 'placeholder.txt', 'text': 'hello ⟦邮箱1⟧'},
                    ],
                }
                r_new = await client.post('/api/work/run', json={
                    'workspace_id': wid, 'client_id': uuid.uuid4().hex,
                    'models': ['deepseek/deepseek-chat'], 'task': 'create and edit',
                    'files': ['existing.txt'], 'permission': 'auto_new',
                }, headers=hdr)
                self.assertEqual(r_new.status, 200)
                job_new = await wait_done((await r_new.json())['id'])
                self.assertEqual((proj / 'brand_new.txt').read_text(encoding='utf-8'), 'hello new')
                self.assertEqual((proj / 'existing.txt').read_text(encoding='utf-8'), 'before')
                self.assertFalse((proj / 'placeholder.txt').exists())
                ph_change = next(c for c in job_new['changes'] if c['path'] == 'placeholder.txt')
                self.assertTrue(ph_change.get('auto_blocked_reason'))

                # 3. auto_all: edits existing.txt automatically, then undo restores it; external edit triggers 409
                proposals['response'] = {
                    'summary': 'done2',
                    'changes': [{'path': 'existing.txt', 'text': 'auto edited'}],
                }
                r_all = await client.post('/api/work/run', json={
                    'workspace_id': wid, 'client_id': uuid.uuid4().hex,
                    'models': ['deepseek/deepseek-chat'], 'task': 'edit existing',
                    'files': ['existing.txt'], 'permission': 'auto_all',
                }, headers=hdr)
                job_all = await wait_done((await r_all.json())['id'])
                self.assertEqual((proj / 'existing.txt').read_text(encoding='utf-8'), 'auto edited')
                ch = job_all['changes'][0]
                self.assertTrue(ch['applied'] and ch.get('auto_applied'))

                # Undo succeeds
                u = await client.post('/api/work/undo', json={
                    'workspace_id': wid, 'job_id': job_all['id'], 'change_id': ch['id'],
                }, headers=hdr)
                self.assertEqual(u.status, 200)
                self.assertEqual((proj / 'existing.txt').read_text(encoding='utf-8'), 'before')

                # Run auto_all again, then externally edit file -> undo must return 409 without overwriting
                r_all2 = await client.post('/api/work/run', json={
                    'workspace_id': wid, 'client_id': uuid.uuid4().hex,
                    'models': ['deepseek/deepseek-chat'], 'task': 'edit again',
                    'files': ['existing.txt'], 'permission': 'auto_all',
                }, headers=hdr)
                job_all2 = await wait_done((await r_all2.json())['id'])
                (proj / 'existing.txt').write_text('external user edit', encoding='utf-8')
                u_conflict = await client.post('/api/work/undo', json={
                    'workspace_id': wid, 'job_id': job_all2['id'], 'change_id': job_all2['changes'][0]['id'],
                }, headers=hdr)
                self.assertEqual(u_conflict.status, 409)
                self.assertEqual((proj / 'existing.txt').read_text(encoding='utf-8'), 'external user edit')

                # 4. Auto file selection: rejects out-of-bounds, caps at 12, handles invalid JSON gracefully
                proposals['auto_select'] = json.dumps({'files': ['../escape.txt'] + [f'f{i:02d}.txt' for i in range(15)]})
                proposals['response'] = {'summary': 'auto files ok', 'changes': []}
                r_af = await client.post('/api/work/run', json={
                    'workspace_id': wid, 'client_id': uuid.uuid4().hex,
                    'models': ['deepseek/deepseek-chat'], 'task': 'inspect files',
                    'files': ['existing.txt'], 'auto_files': True,
                }, headers=hdr)
                job_af = await wait_done((await r_af.json())['id'])
                self.assertEqual(len(job_af['auto_selected_files']), 11)  # 1 pinned + 11 auto = 12 max
                self.assertNotIn('../escape.txt', job_af['auto_selected_files'])

                # Invalid JSON in auto_select falls back cleanly to pinned files only
                proposals['auto_select'] = 'not valid json {'
                r_af_bad = await client.post('/api/work/run', json={
                    'workspace_id': wid, 'client_id': uuid.uuid4().hex,
                    'models': ['deepseek/deepseek-chat'], 'task': 'fallback test',
                    'files': ['existing.txt'], 'auto_files': True, 'reselect_files': True,
                }, headers=hdr)
                job_af_bad = await wait_done((await r_af_bad.json())['id'])
                self.assertEqual(job_af_bad['auto_selected_files'], [])
                self.assertEqual(job_af_bad['status'], 'completed')
            finally:
                await client.close()

            # 5. Browser preview forces read_only even when auto_all is sent
            sock2 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock2.bind(('127.0.0.1', 0))
            sock2.listen(16)
            port2 = sock2.getsockname()[1]
            sock2.close()
            auth2 = f'127.0.0.1:{port2}'
            app2 = create_app(auth2, 'tok-bp', root / 'data-bp', browser_preview=True, startup_workspace=WorkspaceFiles(proj))
            client2 = TestClient(TestServer(app2, host='127.0.0.1', port=port2))
            await client2.start_server()
            try:
                hdr2 = {'Origin': f'http://{auth2}'}
                await client2.post('/api/session', json={'token': 'tok-bp'}, headers=hdr2)
                st2 = await (await client2.get('/api/work/status')).json()
                proposals['response'] = {'summary': 'bp', 'changes': [{'path': 'bp.txt', 'text': 'nope'}]}
                calls_before = proposals['calls']
                for forbidden_perm in ('confirm_write', 'auto_new', 'auto_all'):
                    r_bp = await client2.post('/api/work/run', json={
                        'workspace_id': st2['workspace']['id'], 'client_id': uuid.uuid4().hex,
                        'models': ['deepseek/deepseek-chat'], 'task': f'bp {forbidden_perm}',
                        'files': [], 'permission': forbidden_perm,
                    }, headers=hdr2)
                    self.assertEqual(r_bp.status, 403, forbidden_perm)
                    self.assertFalse((proj / 'bp.txt').exists())
                    self.assertEqual(proposals['calls'], calls_before)
                for extra in ({'permission': 'read_only'}, {}):
                    payload = {
                        'workspace_id': st2['workspace']['id'], 'client_id': uuid.uuid4().hex,
                        'models': ['deepseek/deepseek-chat'], 'task': 'bp read only',
                        'files': [], **extra,
                    }
                    r_ok = await client2.post('/api/work/run', json=payload, headers=hdr2)
                    self.assertEqual(r_ok.status, 200, extra)
                    j_ok = await r_ok.json()
                    for _ in range(100):
                        j_ok = await (await client2.get(f'/api/work/jobs/{j_ok["id"]}')).json()
                        if j_ok['status'] not in ('queued', 'running'):
                            break
                        await asyncio.sleep(0.02)
                    self.assertEqual(j_ok['status'], 'completed')
                    self.assertEqual(j_ok['permission'], 'read_only')
                    self.assertEqual(j_ok['changes'], [])
                    self.assertFalse((proj / 'bp.txt').exists())
            finally:
                await client2.close()
                await gw_runner.cleanup()

    async def test_f1_multi_member_auto_write_rules(self):
        state = {'mode': 'proposal_only', 'synth_started': asyncio.Event(), 'release_synth': asyncio.Event()}
        models = ['deepseek/deepseek-chat', 'google/gemini-2.5-pro', 'qwen-cn/qwen-max']

        async def fake_models(_request):
            return web.json_response({'data': [{'id': m} for m in models]})

        async def fake_chat(request):
            body = await request.json()
            model = body['model']
            sys_msg = body['messages'][0]['content']
            is_synth = 'Write ONE self-contained team conclusion' in sys_msg
            if is_synth:
                state['synth_started'].set()
                if state['mode'] == 'cancel_before_synth':
                    await asyncio.wait_for(state['release_synth'].wait(), timeout=10)
                payload = {
                    'summary': '团队汇总结论',
                    'changes': [{'path': 'target.txt', 'text': 'synthesis-version'}],
                }
            elif state['mode'] == 'single_question':
                payload = {
                    'summary': '需要确认',
                    'question': '请问要覆盖吗？',
                    'changes': [{'path': 'target.txt', 'text': 'should-not-write'}],
                }
            else:
                payload = {
                    'summary': f'proposal by {model}',
                    'changes': [{'path': 'target.txt', 'text': f'proposal-{model}'}],
                }
            return web.json_response({
                'choices': [{'message': {'content': json.dumps(payload, ensure_ascii=False)}}],
                'usage': {'prompt_tokens': 10, 'completion_tokens': 10},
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

        with tempfile.TemporaryDirectory() as tmp, patch('server.local.GATEWAY', ('127.0.0.1', gw_port)):
            root = Path(tmp).resolve()
            proj = root / 'proj'
            proj.mkdir()
            target = proj / 'target.txt'
            target.write_text('original-bytes', encoding='utf-8')

            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.bind(('127.0.0.1', 0))
            sock.listen(16)
            port = sock.getsockname()[1]
            sock.close()
            authority = f'127.0.0.1:{port}'
            app = create_app(authority, 'tok-f1', root / 'data', startup_workspace=WorkspaceFiles(proj))
            client = TestClient(TestServer(app, host='127.0.0.1', port=port))
            await client.start_server()
            try:
                hdr = {'Origin': f'http://{authority}'}
                await client.post('/api/session', json={'token': 'tok-f1'}, headers=hdr)
                wid = (await (await client.get('/api/work/status')).json())['workspace']['id']

                async def wait_done(jid):
                    for _ in range(100):
                        j = await (await client.get(f'/api/work/jobs/{jid}')).json()
                        if j['status'] not in ('running', 'cancelling'):
                            return j
                        await asyncio.sleep(0.05)
                    raise AssertionError('job timed out')

                # 1. 3 members, auto_all, auto_summary=False: file untouched, decision waits for user
                state['mode'] = 'proposal_only'
                r1 = await client.post('/api/work/run', json={
                    'workspace_id': wid, 'client_id': uuid.uuid4().hex,
                    'models': models, 'task': 't1', 'files': ['target.txt'],
                    'permission': 'auto_all', 'auto_summary': False,
                }, headers=hdr)
                j1 = await wait_done((await r1.json())['id'])
                self.assertEqual(target.read_text(encoding='utf-8'), 'original-bytes')
                self.assertIsNotNone(j1.get('decision'))
                self.assertFalse(any(c.get('applied') for c in j1['changes']))

                # 2. 3 members, auto_all, auto_summary=True: ONLY synthesis change is written
                await client.post('/api/work/new', json={'workspace_id': wid}, headers=hdr)
                r2 = await client.post('/api/work/run', json={
                    'workspace_id': wid, 'client_id': uuid.uuid4().hex,
                    'models': models, 'task': 't2', 'files': ['target.txt'],
                    'permission': 'auto_all', 'auto_summary': True, 'auto_rounds': 0,
                }, headers=hdr)
                j2 = await wait_done((await r2.json())['id'])
                self.assertEqual(target.read_text(encoding='utf-8'), 'synthesis-version')
                applied = [c for c in j2['changes'] if c.get('applied')]
                self.assertEqual(len(applied), 1)
                self.assertEqual(applied[0]['phase'], 'synthesis')

                # 3. 1 member, auto_all, member asks a question: NOT written
                target.write_text('original-bytes', encoding='utf-8')
                await client.post('/api/work/new', json={'workspace_id': wid}, headers=hdr)
                state['mode'] = 'single_question'
                r3 = await client.post('/api/work/run', json={
                    'workspace_id': wid, 'client_id': uuid.uuid4().hex,
                    'models': [models[0]], 'task': 't3', 'files': ['target.txt'],
                    'permission': 'auto_all',
                }, headers=hdr)
                j3 = await wait_done((await r3.json())['id'])
                self.assertEqual(target.read_text(encoding='utf-8'), 'original-bytes')
                self.assertIsNotNone(j3.get('decision'))

                # 4. 1 member, auto_all, normal completion: written
                await client.post('/api/work/new', json={'workspace_id': wid}, headers=hdr)
                state['mode'] = 'proposal_only'
                r4 = await client.post('/api/work/run', json={
                    'workspace_id': wid, 'client_id': uuid.uuid4().hex,
                    'models': [models[0]], 'task': 't4', 'files': ['target.txt'],
                    'permission': 'auto_all',
                }, headers=hdr)
                await wait_done((await r4.json())['id'])
                self.assertEqual(target.read_text(encoding='utf-8'), f'proposal-{models[0]}')

                # 5. 3 members, auto_all, auto_summary=True, stopped during synthesis: NOT written
                target.write_text('original-bytes', encoding='utf-8')
                await client.post('/api/work/new', json={'workspace_id': wid}, headers=hdr)
                state['mode'] = 'cancel_before_synth'
                state['synth_started'].clear()
                state['release_synth'].clear()
                r5 = await client.post('/api/work/run', json={
                    'workspace_id': wid, 'client_id': uuid.uuid4().hex,
                    'models': models, 'task': 't5', 'files': ['target.txt'],
                    'permission': 'auto_all', 'auto_summary': True, 'auto_rounds': 0,
                }, headers=hdr)
                jid5 = (await r5.json())['id']
                await asyncio.wait_for(state['synth_started'].wait(), timeout=10)
                await client.post(f'/api/work/jobs/{jid5}/cancel', json={}, headers=hdr)
                state['release_synth'].set()
                j5 = await wait_done(jid5)
                self.assertEqual(j5['status'], 'cancelled')
                self.assertEqual(target.read_text(encoding='utf-8'), 'original-bytes')
            finally:
                await client.close()
                await gw_runner.cleanup()

    async def test_f2_auto_select_unlocked_inflight_dedup_and_fast_close(self):
        import time
        from server.work_mode import WorkMode
        from server.local import Problem, Service, local_seat
        from server.store import Store

        started_ev = asyncio.Event()
        release_ev = asyncio.Event()

        async def fake_models(_request):
            return web.json_response({'data': [{'id': 'deepseek/deepseek-chat'}]})

        async def fake_chat(request):
            body = await request.json()
            if 'Select up to' in body['messages'][0]['content']:
                started_ev.set()
                await asyncio.wait_for(release_ev.wait(), timeout=15)
                return web.json_response({
                    'choices': [{'message': {'content': json.dumps({'files': ['a.txt']})}}],
                    'usage': {'prompt_tokens': 5, 'completion_tokens': 5},
                })
            return web.json_response({
                'choices': [{'message': {'content': json.dumps({'summary': 'done', 'changes': []})}}],
                'usage': {'prompt_tokens': 5, 'completion_tokens': 5},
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

        with tempfile.TemporaryDirectory() as tmp, patch('server.local.GATEWAY', ('127.0.0.1', gw_port)):
            root = Path(tmp).resolve()
            proj = root / 'proj'
            proj.mkdir()
            (proj / 'a.txt').write_text('hello', encoding='utf-8')
            for i in range(15):
                (proj / f'pad_{i}.txt').write_text('p' * 5000, encoding='utf-8')
            store = Store(root / 'data')
            loop = asyncio.get_running_loop()
            svc = Service(store, loop, lambda _rid=None: None)

            def make_seat(fields, is_direct, providers):
                return local_seat(fields, is_direct, providers, svc.magpie)

            mode = WorkMode(lambda: svc, make_seat, lambda: {'deepseek/deepseek-chat'}, Problem)
            mode.activate_directory(WorkspaceFiles(proj))
            wid = mode.workspace['id']
            try:
                # 1. Duplicate client_id + inflight_calls tracking
                cid = uuid.uuid4().hex
                payload = {
                    'workspace_id': wid, 'client_id': cid,
                    'models': ['deepseek/deepseek-chat'], 'task': 'dedup test',
                    'files': [], 'auto_files': True,
                }
                t1 = asyncio.create_task(mode.start(payload))
                await asyncio.wait_for(started_ev.wait(), timeout=5)
                self.assertEqual(mode.inflight_calls, 1)

                # Second concurrent call with same client_id awaits the first without creating a second job
                t2 = asyncio.create_task(mode.start(payload))
                await asyncio.sleep(0.05)
                self.assertEqual(mode.inflight_calls, 1)
                release_ev.set()
                j1, j2 = await asyncio.gather(t1, t2)
                self.assertEqual(j1['id'], j2['id'])
                await mode.drain_runners()
                self.assertEqual(mode.inflight_calls, 0)

                # 2. Hanging auto-select -> begin_close() returns within 1s and creates no new job
                started_ev.clear()
                release_ev.clear()
                prev_job_id = mode.job['id']
                t3 = asyncio.create_task(mode.start({
                    'workspace_id': wid, 'client_id': uuid.uuid4().hex,
                    'models': ['deepseek/deepseek-chat'], 'task': 'close test',
                    'files': [], 'auto_files': True, 'reselect_files': True,
                }))
                await asyncio.wait_for(started_ev.wait(), timeout=5)
                t0 = time.monotonic()
                await mode.begin_close()
                elapsed = time.monotonic() - t0
                self.assertLess(elapsed, 1.0, f'begin_close took {elapsed:.2f}s')
                svc.active_http.abort_all()
                release_ev.set()
                with self.assertRaises(Problem) as ctx:
                    await t3
                self.assertEqual(ctx.exception.status, 409)
                self.assertEqual(mode.job['id'], prev_job_id)
                self.assertEqual(mode.inflight_calls, 0)
            finally:
                await mode.close(None)
                svc.shutdown()
                store.close()
                await gw_runner.cleanup()

    async def test_f3_remove_created_security_and_async_auto_apply(self):
        import hashlib
        import os
        import subprocess
        import threading
        from server.work_mode import AUTO_NEW

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / 'ws'
            root.mkdir()
            outside = Path(tmp).resolve() / 'outside.txt'
            outside.write_text('secret outside\n', encoding='utf-8')
            outside_sha = hashlib.sha256(outside.read_bytes()).hexdigest()

            wf = WorkspaceFiles(root)
            created = wf.apply('created.txt', 'hello created\n', None)
            self.assertTrue((root / 'created.txt').exists())

            # 1. Mismatched sha256 is rejected and file stays intact
            with self.assertRaises(ValueError):
                wf.remove_created('created.txt', '0' * 64)
            self.assertTrue((root / 'created.txt').exists())

            # 2. Invalid sha256 format is rejected
            with self.assertRaises(ValueError):
                wf.remove_created('created.txt', 'not-a-sha')
            self.assertTrue((root / 'created.txt').exists())

            # 3. Normal delete succeeds when sha256 matches
            wf.remove_created('created.txt', created['sha256'])
            self.assertFalse((root / 'created.txt').exists())

            # 4. Symlink replacement is rejected without touching target
            link_path = root / 'link.txt'
            symlink_created = False
            try:
                os.symlink(outside, link_path)
                symlink_created = True
            except OSError:
                symlink_created = False
            if symlink_created:
                with self.assertRaises((ValueError, OSError)):
                    wf.remove_created('link.txt', outside_sha)
                self.assertTrue(outside.exists())
                self.assertEqual(outside.read_text(encoding='utf-8'), 'secret outside\n')
                link_path.unlink()
            elif os.name == 'nt':
                # Fallback on Windows without symlink privilege: directory junction inside workspace
                outside_dir = Path(tmp).resolve() / 'outside_dir'
                outside_dir.mkdir()
                outside_child = outside_dir / 'nested.txt'
                outside_child.write_text('secret nested\n', encoding='utf-8')
                outside_child_sha = hashlib.sha256(outside_child.read_bytes()).hexdigest()
                junc = root / 'junc'
                res = subprocess.run(['cmd', '/c', 'mklink', '/J', str(junc), str(outside_dir)],
                                     capture_output=True, text=True)
                self.assertEqual(res.returncode, 0, res.stderr)
                try:
                    with self.assertRaises((ValueError, OSError)):
                        wf.remove_created('junc/nested.txt', outside_child_sha)
                    self.assertTrue(outside_child.exists())
                    self.assertEqual(outside_child.read_text(encoding='utf-8'), 'secret nested\n')
                finally:
                    subprocess.run(['cmd', '/c', 'rmdir', str(junc)], capture_output=True)

            # 5. auto_apply_changes runs files.apply off the event loop thread
            from server.local import Problem
            from server.work_mode import WorkMode

            mode = WorkMode(lambda: None, None, lambda: [], Problem)
            mode.files = WorkspaceFiles(root)
            mode.checkpoint = lambda: None
            main_thread_id = threading.get_ident()
            apply_thread_ids = []
            orig_apply = mode.files.apply

            def tracked_apply(path, text, expected_sha256):
                apply_thread_ids.append(threading.get_ident())
                return orig_apply(path, text, expected_sha256)

            mode.files.apply = tracked_apply
            job = {
                'id': 'job1', 'status': 'completed', 'phase': 'synthesis',
                'permission': AUTO_NEW, 'decision': None,
                'models': ['m1', 'm2'],
                'calls': [{'phase': 'synthesis', 'status': 'completed', 'model': 'm1'}],
                'changes': [{
                    'id': 'c1', 'phase': 'synthesis', 'path': 'offloop.txt',
                    'text': 'written off loop\n', 'original': None,
                    'expected_sha256': None, 'applied': False, 'conflict': False,
                }],
            }
            mode.job = job
            try:
                await mode.auto_apply_changes(job)
                self.assertEqual(len(apply_thread_ids), 1)
                self.assertNotEqual(apply_thread_ids[0], main_thread_id)
                self.assertTrue(job['changes'][0]['applied'])
                self.assertTrue((root / 'offloop.txt').exists())
            finally:
                await mode.close(None)

    async def test_browser_preview_smoke_contract(self):
        """Reproduce scripts/smoke_browser.py lines 115-135 /api/work/* contract in CI."""
        model = 'codex/gpt-platform-test'
        calls = []

        async def fake_models(_request):
            return web.json_response({'data': [{'id': model}]})

        async def fake_chat(request):
            body = await request.json()
            self.assertEqual(body['model'], model)
            self.assertNotIn('tools', body)
            context = json.loads(body['messages'][-1]['content'])
            self.assertEqual(context['files'], {'sample.txt': 'Original\n'})
            calls.append(body)
            result = json.dumps({'summary': 'Reviewed', 'changes': [{'path': 'sample.txt', 'text': 'Changed'}]})
            return web.json_response({
                'choices': [{'message': {'content': result}}],
                'usage': {'prompt_tokens': 5, 'completion_tokens': 5},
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

        with tempfile.TemporaryDirectory() as tmp, patch('server.local.GATEWAY', ('127.0.0.1', gw_port)):
            root = Path(tmp).resolve()
            project = root / 'project'
            project.mkdir()
            sample = project / 'sample.txt'
            sample.write_bytes(b'Original\n')
            (project / 'token.txt').write_text('fake, never sent', encoding='utf-8')

            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
            sock.close()
            auth = f'127.0.0.1:{port}'
            app = create_app(auth, 'smoke-tok', root / 'data', browser_preview=True, startup_workspace=WorkspaceFiles(project))
            client = TestClient(TestServer(app, host='127.0.0.1', port=port))
            await client.start_server()
            try:
                hdr = {'Origin': f'http://{auth}'}
                # Unauthenticated work status -> 401
                self.assertEqual((await client.get('/api/work/status')).status, 401)
                # Authenticate
                sess = await client.post('/api/session', json={'token': 'smoke-tok'}, headers=hdr)
                self.assertEqual(sess.status, 200)
                self.assertEqual((await (await client.get('/api/rooms')).json()), {'rooms': []})
                self.assertEqual((await (await client.get('/api/models')).json()), {'models': [model]})
                # /api/work/status
                work = await (await client.get('/api/work/status')).json()
                self.assertTrue(work['browser_preview'])
                self.assertIsNone(work['job'])
                self.assertEqual(len(calls), 0)
                wid = work['workspace']['id']
                # /api/work/read allowed & sensitive blocked
                r_read = await client.get(f'/api/work/read?workspace_id={wid}&path=sample.txt')
                self.assertEqual(r_read.status, 200)
                self.assertEqual((await r_read.json())['text'], 'Original\n')
                r_tok = await client.get(f'/api/work/read?workspace_id={wid}&path=token.txt')
                self.assertEqual(r_tok.status, 400)
                # /api/work/pick -> 403
                self.assertEqual((await client.post('/api/work/pick', json={}, headers=hdr)).status, 403)
                # /api/work/run with confirm_write -> 403
                body = dict(workspace_id=wid, client_id='platform-smoke-test', task='Review sample.', models=[model], files=['sample.txt'])
                self.assertEqual((await client.post('/api/work/run', json=dict(body, permission='confirm_write'), headers=hdr)).status, 403)
                # /api/work/run without permission -> 200, read_only, changes == []
                r_run = await client.post('/api/work/run', json=body, headers=hdr)
                self.assertEqual(r_run.status, 200)
                job = await r_run.json()
                for _ in range(200):
                    if job['status'] not in {'queued', 'running'}:
                        break
                    await asyncio.sleep(0.02)
                    job = await (await client.get(f'/api/work/jobs/{job["id"]}')).json()
                self.assertEqual(job['status'], 'completed')
                self.assertEqual(job['permission'], 'read_only')
                self.assertEqual(job['changes'], [])
                # /api/work/apply -> 403
                self.assertEqual((await client.post('/api/work/apply', json=dict(workspace_id=wid, job_id=job['id'], change_id='fake'), headers=hdr)).status, 403)
                self.assertEqual(sample.read_bytes(), b'Original\n')
                self.assertEqual(len(calls), 1)
            finally:
                await client.close()
                await gw_runner.cleanup()


if __name__ == '__main__':
    unittest.main()
