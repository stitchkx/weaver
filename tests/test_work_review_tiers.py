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
        proposals = {'response': None}

        async def fake_models(_request):
            return web.json_response({'data': [{'id': 'deepseek/deepseek-chat'}]})

        async def fake_chat(request):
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
            root = Path(tmp)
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
                    'files': ['existing.txt'], 'auto_files': True,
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
                r_bp = await client2.post('/api/work/run', json={
                    'workspace_id': st2['workspace']['id'], 'client_id': uuid.uuid4().hex,
                    'models': ['deepseek/deepseek-chat'], 'task': 'bp test',
                    'files': [], 'permission': 'auto_all',
                }, headers=hdr2)
                self.assertEqual(r_bp.status, 200)
                j_bp = await r_bp.json()
                self.assertEqual(j_bp['permission'], 'read_only')
                self.assertFalse((proj / 'bp.txt').exists())
            finally:
                await client2.close()
                await gw_runner.cleanup()


if __name__ == '__main__':
    unittest.main()
