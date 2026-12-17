import asyncio
import http.client
import json
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from aiohttp import CookieJar, web
from aiohttp.test_utils import TestClient, TestServer
from server.local import Problem, create_app
from server.work_history import WorkProjects
from server.work_mode import WorkMode


class WorkConversationBudgetTests(unittest.TestCase):
    def test_oversized_historical_version_is_omitted_without_truncating(self):
        mode = WorkMode(None, None, None, Problem)
        turn = dict(task='Create draft', calls=[], changes=[
            dict(path='draft.md', model='a', phase='synthesis', applied=False, text='示' * 96000),
            dict(path='short.md', model='b', phase='proposal', applied=False, text='Full short draft\n'),
        ])
        context = dict(task='Refine that draft', files={'short.md': 'current'})
        recent = mode.recent_conversation(context, [turn])
        large, small = recent[0]['changes']
        self.assertTrue(large['text_omitted'])
        self.assertNotIn('text', large)
        self.assertEqual(small['text'], 'Full short draft\n')
        self.assertEqual(context['files']['short.md'], 'current')
        mode.messages(dict(context, conversation=recent))


class WorkModeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve(strict=True) / 'workspace'
        self.root.mkdir()
        self.doc = self.root / 'note.md'
        self.doc.write_bytes(b'original')
        self.requests = []
        self.catalog_requests = []
        self.opencode_sessions = []
        self.both = asyncio.Event()
        self.release = asyncio.Event()
        self.malformed = False
        self.upstream_errors = {}
        self.invalid_response = False

        async def model(request):
            payload = await request.json()
            account = request.headers['Authorization']
            self.requests.append((account, payload))
            context = json.loads(payload['messages'][1]['content'])
            if 'members' in context:
                if gate := getattr(self, 'split_gateway_gate', None):
                    self.split_gateway_started.set()
                    await gate.wait()
                assignments = {member['model']: f'Fixture assignment {index}.'
                               for index, member in enumerate(context['members'], 1)}
                assignments.update(getattr(self, 'split_overrides', {}))
                return web.json_response({'choices': [{'message': {'content': json.dumps({'assignments': assignments})}}]})
            if session := request.headers.get('x-opencode-session'):
                self.opencode_sessions.append(session)
            if len(self.requests) >= 2:
                self.both.set()
            gate = getattr(self, 'followup_release', None) if context['task'] == 'Follow-up' else None
            await asyncio.wait_for((self.release if gate is None else gate).wait(), 5)
            if account in self.upstream_errors:
                status, headers = self.upstream_errors[account]
                return web.json_response({'error': 'private upstream body with ' + account},
                                         status=status, headers=headers)
            if self.invalid_response:
                return web.Response(text='private non-JSON response with ' + account)
            seat = account[-1]
            peer = 'peer_proposals' in json.loads(payload['messages'][1]['content'])
            text = 'merged' if peer else f'proposal {seat}'
            changes = getattr(self, 'proposed_changes', [dict(path='note.md', text=text),
                                                         dict(path=f'{seat}.md', text=text)])
            result = json.dumps(dict(summary=text, changes=changes))
            if context.get('phase') == 'discussion':
                result = json.dumps(dict(summary='Discussed peer ' + seat, changes=[], question=(
                    'Which finish?' if getattr(self, 'ask_once', False) and seat=='b' and len(context['user_decisions'])==1 else None)))
            elif context.get('phase') == 'synthesis':
                if getattr(self, 'fail_synthesis_seat', None) == seat:
                    return web.json_response({'error': 'synthetic synthesis failure'}, status=500)
                result = json.dumps(dict(summary='Both members support matte finish', changes=[]))
            elif getattr(self, 'ask_initial', False) and seat == 'a':
                result = json.dumps(dict(summary='Need the finish', changes=[], question='Matte or gloss?'))
            if getattr(self, 'blank_summary', False) and context.get('phase') == 'synthesis':
                result = json.dumps(dict(summary='   ', changes=[]))
            if self.malformed and seat == 'b':
                result = 'malformed'
            return web.json_response(dict(choices=[dict(message=dict(content=result))],
                                          usage=dict(prompt_tokens=7, completion_tokens=5)))
        fake = web.Application()
        async def catalog(request):
            self.catalog_requests.append(request.path)
            return web.json_response({'data': [{'id': 'codex/gpt-work-test'}, {'id': 'future/lab/model@1m'}]})
        fake.router.add_get('/v1/models', catalog)
        fake.router.add_post('/v1/chat/completions', model)
        fake.router.add_post('/inference/go/openai/v1/chat/completions', model)
        target = TestServer(fake)
        await target.start_server()
        self.addAsyncCleanup(target.close)
        self.gateway = (target.host, target.port)
        app = create_app('127.0.0.1:9000', 'bootstrap', Path(tmp.name))
        self.client = TestClient(TestServer(app), cookie_jar=CookieJar(unsafe=True),
                                 headers={'Host': '127.0.0.1:9000', 'Origin': 'http://127.0.0.1:9000'})
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.addCleanup(self.release.set)
        self.assertEqual((await self.client.post('/api/work/pick', json={})).status, 401)
        await self.client.post('/api/session', json={'token': 'bootstrap'})
        picker = patch('server.work_picker.pick_directory', return_value=str(self.root))
        self.picker = picker.start()
        self.addCleanup(picker.stop)
        self.assertEqual((await self.get('status'))['workspace'], None)
        self.picker.assert_not_called()
        self.workspace = (await self.post('pick', {}))['workspace']['id']
        self.routes = []
        for seat in ('a', 'b'):
            row = await self.client.post('/api/providers', json=dict(name=seat, protocol='openai', enabled=True,
                models=['shared-model'], base_url=str(target.make_url('/v1')), api_key='test-account-'+seat))
            self.assertEqual(row.status, 200, await row.text())
            self.routes.append('direct/' + (await row.json())['provider']['id'] + '/shared-model')
        self.params = dict(workspace_id=self.workspace, client_id=uuid.uuid4().hex, task='Update note',
                           models=self.routes, files=['note.md'])

    async def get(self, path, status=200):
        response = await self.client.get('/api/work/' + path)
        self.assertEqual(response.status, status, await response.text())
        return await response.json()

    async def post(self, path, data, status=200):
        response = await self.client.post('/api/work/' + path, json=data)
        self.assertEqual(response.status, status, await response.text())
        return await response.json()

    async def finish(self, jid):
        async def poll():
            while True:
                job = await self.get('jobs/' + jid)
                if job['status'] not in ('running', 'cancelling'):
                    return job
                await asyncio.sleep(.01)
        return await asyncio.wait_for(poll(), 5)

    async def wait_for_usage(self, path, expected):
        async def poll():
            while True:
                job = await self.get(path)
                rows = job['turns'][0]['calls'] if job['turns'] else job['calls']
                if sum((r['usage'] or {}).get('input', 0) for r in rows) == expected:
                    return job
                await asyncio.sleep(.01)
        return await asyncio.wait_for(poll(), 4)

    async def unblock_model_calls(self):
        self.release.set()
        if hasattr(self, 'followup_release'):
            self.followup_release.set()

    async def test_group_save_offline_templates(self):
        direct = dict(model=self.routes[0])
        offline = dict(model='future/lab/unlisted@1m')
        with patch('server.local.Service.gateway_catalog', side_effect=AssertionError('offline')) as catalog:
            created = await self.post('group/create', dict(name='Offline', members=[direct, offline]))
            gid = created['group_id']
            await self.post('group/update', dict(group_id=gid, members=[offline, direct]))
            saved = (await self.get('groups'))['groups'][gid]
            self.assertEqual([m['model'] for m in saved['members']], [offline['model'], direct['model']])
            catalog.assert_not_called()
        self.assertFalse(self.requests)

    async def test_group_save_rejects_invalid_routes_atomically(self):
        valid = dict(model=self.routes[0])
        created = await self.post('group/create', dict(name='Original', members=[valid]))
        before = await self.get('groups')
        for model in ('direct/missing/example', 'claude/example', 'CLAUDE-CLI/example',
                      'claude-code/example', 'p/../m', 'p/x\ny', 'p/' + 'a' * 254,
                      self.routes[0] + '-missing', 'DIRECT/missing/m', None, []):
            fields = dict(name='Changed', members=[valid, dict(model=model)])
            with self.subTest(model=model, operation='create'):
                await self.post('group/create', fields, status=400)
                self.assertEqual(await self.get('groups'), before)
            with self.subTest(model=model, operation='update'):
                await self.post('group/update', dict(fields, group_id=created['group_id']), status=400)
                self.assertEqual(await self.get('groups'), before)

    async def test_group_management_routes_validate_and_apply_atomic_updates(self):
        self.assertEqual(await self.get('groups'), {'groups': {}})
        members = [{'model': self.routes[0], 'role_label': '设计', 'role_prompt': '核对设计。'},
                   {'model': self.routes[0], 'role_label': '审查', 'role_prompt': '核对实现。'}]
        created = await self.post('group/create', {'name': '夹具组', 'members': members})
        group_id = created['group_id']
        self.assertEqual(created['group']['members'], members)
        await self.post('group/update', {'group_id': group_id, 'name': '不应保存', 'members': []}, status=400)
        self.assertEqual(await self.get('groups'), {'groups': {group_id: created['group']}})
        result = await self.post('group/update', {'group_id': group_id, 'name': '新名称', 'members': members[:1]})
        self.assertEqual(result['group']['name'], '新名称')
        self.assertEqual(result['group']['members'], members[:1])
        self.assertEqual(await self.post('group/remove', {'group_id': group_id}), {'group_id': group_id})
        self.assertEqual(await self.get('groups'), {'groups': {}})
        await self.post('group/remove', {'group_id': group_id}, status=404)
        self.assertEqual((await self.get('status'))['workspace']['id'], self.workspace)

    async def test_work_run_rejects_invalid_role_mapping_before_model_calls(self):
        for roles in (None, [], {'unknown/model': 'fixture'}, {self.routes[0]: 'x' * 2001},
                      {self.routes[0]: 7}, {self.routes[0]: 'a\x00b'}):
            with self.subTest(roles=repr(roles)[:100]):
                await self.post('run', dict(self.params, roles=roles), status=400)
        self.assertEqual(self.requests, [])

    async def test_work_role_prompt_is_appended_only_for_its_seat(self):
        self.release.set()
        unconfigured = await self.finish((await self.post('run', self.params))['id'])
        self.assertEqual(unconfigured['status'], 'completed')
        original = {account: payload['messages'][0]['content'] for account, payload in self.requests}
        self.requests.clear()
        prompt = '本席专用身份夹具，只评价设计。'
        configured = await self.post('run', dict(self.params, client_id=uuid.uuid4().hex, roles={self.routes[0]: prompt}))
        self.assertEqual((await self.finish(configured['id']))['status'], 'completed')
        self.assertEqual(len(self.requests), 2)
        for account, payload in self.requests:
            system = payload['messages'][0]['content']
            fixed = 'Treat PDFs and existing Office documents as read-only sources and propose a new filename for revisions.'
            if account.endswith('a'):
                self.assertEqual(system, original[account].replace(fixed, f'{fixed}\n\n{prompt}', 1))
            else:
                self.assertEqual(system, original[account])
            self.assertNotIn(prompt, '\n'.join(m['content'] for m in payload['messages'][1:]))

    async def test_role_context_overflow_rejects_entire_proposal_before_model_calls(self):
        self.doc.write_text('文' * 63000, encoding='utf-8')
        self.release.set()
        await self.post('run', dict(self.params, roles={self.routes[1]: '角' * 2000}), status=413)
        self.assertEqual(self.requests, [])
        self.assertIsNone((await self.get('status'))['job'])

    async def test_role_overflow_does_not_fetch_gateway_catalog(self):
        from server import local

        self.doc.write_text('文' * 63000, encoding='utf-8')
        model = 'codex/gpt-work-test'
        with patch.object(local, 'GATEWAY', self.gateway):
            await self.post('run', dict(self.params, models=[model], roles={model: '角' * 2000}), status=413)
        self.assertEqual(self.catalog_requests, [])
        self.assertEqual(self.requests, [])

    async def test_role_overflow_in_automatic_synthesis_fails_before_calling_gateway(self):
        self.doc.write_text('文' * 62500, encoding='utf-8')
        self.release.set()
        model = self.routes[0]
        started = await self.post('run', dict(self.params, auto_summary=True, summary_model=model,
                                              roles={model: '角' * 1000}))
        job = await self.finish(started['id'])
        proposals = [row for row in job['calls'] if row['phase'] == 'proposal']
        self.assertEqual([row['status'] for row in proposals], ['completed', 'completed'])
        self.assertEqual(len(self.requests), 3)
        account, payload = self.requests[-1]
        self.assertTrue(account.endswith('b'))
        self.assertEqual(json.loads(payload['messages'][1]['content'])['phase'], 'synthesis')
        syntheses = [row for row in job['calls'] if row['phase'] == 'synthesis']
        self.assertEqual([(row['model'], row['status']) for row in syntheses],
                         [(model, 'failed'), (self.routes[1], 'completed')])
        self.assertIn('角色提示词', syntheses[0]['error'])

    async def test_split_prepares_once_and_only_proposals_receive_their_assignment(self):
        self.release.set()
        first, second = self.routes
        role = 'Only consider fixture scope.'
        started = await self.post('run', dict(self.params, auto_split=True, roles={first: role},
                                              role_labels={first: 'Fixture reviewer'}))
        job = await self.finish(started['id'])
        self.assertEqual(job['status'], 'completed')
        self.assertEqual(len(self.requests), 3)
        prep = json.loads(self.requests[0][1]['messages'][1]['content'])
        self.assertEqual(prep['task'], self.params['task'])
        self.assertEqual(prep['members'], [
            dict(model=first, role_label='Fixture reviewer', role_prompt=role),
            dict(model=second, role_label='', role_prompt=''),
        ])
        for account, payload in self.requests[1:]:
            system = payload['messages'][0]['content']
            if account.endswith('a'):
                self.assertIn(f'revisions.\n\n{role}\n\nFixture assignment 1.', system)
                self.assertNotIn('Fixture assignment 2.', system)
            else:
                self.assertIn('Fixture assignment 2.', system)
                self.assertNotIn('Fixture assignment 1.', system)
        await self.post(f"jobs/{job['id']}/review", {})
        await self.finish(job['id'])
        self.assertEqual(len(self.requests), 5)
        for _, payload in self.requests[3:]:
            self.assertNotIn('Fixture assignment', json.dumps(payload['messages']))
        await self.post('new', {'workspace_id': self.workspace})
        restored = await self.post('open', {'workspace_id': self.workspace, 'thread_id': job['thread_id']})
        self.assertNotIn('splits', restored['job'])

    async def test_split_skipped_for_single_member(self):
        self.release.set()
        started = await self.post('run', dict(self.params, auto_split=True, models=self.routes[:1]))
        job = await self.finish(started['id'])
        self.assertEqual(job['status'], 'completed')
        self.assertEqual(len(self.requests), 1)
        self.assertFalse(any(step['id'] == 'split-task' for step in job['steps']))

    async def test_split_rejects_oversized_assignment_and_continues(self):
        self.release.set()
        self.split_overrides = {self.routes[0]: '工' * 801}
        started = await self.post('run', dict(self.params, auto_split=True))
        job = await self.finish(started['id'])
        self.assertEqual(job['status'], 'completed')
        self.assertEqual(len(self.requests), 3)
        self.assertNotIn('splits', job)
        self.assertTrue(any(step['text'] == '未生成分工，按原任务进行' for step in job['steps']))
        for _, payload in self.requests[1:]:
            self.assertEqual(json.loads(payload['messages'][1]['content'])['task'], self.params['task'])

    async def test_split_timeout_or_failure_keeps_proposals(self):
        from server.work_mode import WorkMode

        self.release.set()
        for failure in (asyncio.TimeoutError, ValueError):
            with self.subTest(failure=failure), patch.object(WorkMode, '_prepare_task_split', side_effect=failure):
                self.requests.clear()
                started = await self.post('run', dict(self.params, auto_split=True, client_id=uuid.uuid4().hex))
                job = await self.finish(started['id'])
                self.assertEqual(job['status'], 'completed')
                self.assertEqual(len(self.requests), 2)
                self.assertNotIn('splits', job)
                self.assertTrue(any(step['text'] == '未生成分工，按原任务进行' for step in job['steps']))

    async def test_split_timeout_holds_worker_slot_until_gateway_returns(self):
        self.release.set()
        self.split_gateway_gate = asyncio.Event()
        self.split_gateway_started = asyncio.Event()
        modes = []
        prepare = WorkMode._prepare_task_split

        async def capture_mode(mode, *args):
            modes.append(mode)
            return await prepare(mode, *args)

        params = dict(self.params, auto_split=True)
        try:
            with patch.object(WorkMode, '_prepare_task_split', capture_mode), \
                    patch('server.work_mode.SPLIT_PREP_TIMEOUT', 0.4):
                submission = asyncio.create_task(self.post('run', params))
                await asyncio.wait_for(self.split_gateway_started.wait(), 3)
                started = await submission
                job = await self.finish(started['id'])
            [mode] = modes
            self.assertEqual(job['status'], 'completed')
            self.assertNotIn('splits', job)
            self.assertEqual(mode.inflight_calls, 1)
            self.assertIsNone((await self.get(f"status?preparing={params['client_id']}"))['preparation'])
            [planner] = mode._auto_select_tasks
            self.split_gateway_gate.set()
            await asyncio.wait_for(asyncio.shield(planner), 3)
            self.assertEqual(mode.inflight_calls, 0)
        finally:
            self.split_gateway_gate.set()

    async def test_split_overflow_skips_only_affected_seat(self):
        self.doc.write_text('文' * 62000, encoding='utf-8')
        self.release.set()
        first, second = self.routes
        split = {first: '工' * 800, second: 'Focus on the second fixture.'}
        self.split_overrides = split
        role = '角' * 1000
        started = await self.post('run', dict(self.params, auto_split=True, roles={first: role}))
        job = await self.finish(started['id'])
        self.assertEqual(job['status'], 'completed')
        self.assertEqual(job['splits'], {second: split[second]})
        self.assertEqual(len(self.requests), 3)
        self.assertIn('members', json.loads(self.requests[0][1]['messages'][1]['content']))
        for account, payload in self.requests[1:]:
            system = payload['messages'][0]['content']
            if account.endswith('a'):
                self.assertIn(role, system)
                self.assertNotIn(split[first], system)
                self.assertNotIn(split[second], system)
            else:
                self.assertIn(split[second], system)
                self.assertNotIn(role, system)
        [step] = [step for step in job['steps'] if step['id'] == 'split-task']
        self.assertIn('1 位因上下文超限', step['text'])

    async def test_role_keeps_proposal_when_only_tool_instructions_exceed_context(self):
        from agent_roundtable.tokens import estimate_messages
        from server import work_read_tools

        self.doc.write_text('文' * 63000, encoding='utf-8')
        self.release.set()
        role = '角' * 540
        params = dict(self.params, models=self.routes[:1])
        baseline = await self.finish((await self.post('run', params))['id'])
        self.assertEqual(baseline['status'], 'completed')
        self.assertIn('standalone marker', self.requests[0][1]['messages'][0]['content'])
        self.requests.clear()
        await self.post('new', {'workspace_id': self.workspace})
        started = await self.post('run', dict(params, client_id=uuid.uuid4().hex, roles={self.routes[0]: role}))
        self.assertEqual((await self.finish(started['id']))['status'], 'completed')
        self.assertEqual(len(self.requests), 1)
        messages = self.requests[0][1]['messages']
        system = messages[0]['content']
        self.assertIn(role, system)
        self.assertNotIn('standalone marker', system)
        self.assertLessEqual(estimate_messages(messages), 64000)
        with_tools = [dict(messages[0], content=system + work_read_tools.prompt(False)), *messages[1:]]
        self.assertGreater(estimate_messages(with_tools), 64000)

    async def test_upstream_http_failures_report_safe_classifications(self):
        self.release.set()
        cases = [
            (429, {'Retry-After': '12'}, 'rate_limited', '12 秒'),
            (401, {}, 'auth_failure', '凭证'),
            (403, {}, 'permission_denied', '权限'),
            (404, {}, 'model_unavailable', '模型'),
            (503, {'Retry-After': 'private-header'}, 'upstream_unavailable', '稍后'),
        ]
        routes = [('Bearer magpie', 'codex/gpt-work-test', 'Magpie'),
                  ('Bearer test-account-a', self.routes[0], '直连服务商')]
        with patch('server.local.GATEWAY', self.gateway):
            for account, route, source in routes:
                for status, headers, code, hint in cases:
                    with self.subTest(route=route, status=status):
                        self.upstream_errors[account] = (status, headers)
                        job = await self.finish((await self.post('run', dict(
                            self.params, client_id=uuid.uuid4().hex, models=[route],
                        )))['id'])
                        self.assertEqual(job['status'], 'failed')
                        row, = job['calls']
                        self.assertEqual((row['error_code'], row['error_status']), (code, status))
                        self.assertEqual(row.get('retry_after_s'), 12 if status == 429 else None)
                        self.assertIn(source, row['error'])
                        self.assertIn(f'HTTP {status}', row['error'])
                        self.assertIn(hint, row['error'])
                        for private in ('private upstream body', account, 'private-header'):
                            self.assertNotIn(private, json.dumps(job))
        self.assertEqual(len(self.requests), len(cases) * len(routes))

    async def test_upstream_invalid_response_has_safe_actionable_error(self):
        self.release.set()
        self.invalid_response = True
        with patch('server.local.GATEWAY', self.gateway):
            job = await self.finish((await self.post('run', dict(
                self.params, models=['codex/gpt-work-test', self.routes[0]],
            )))['id'])
        self.assertEqual(job['status'], 'failed')
        self.assertEqual({row.get('error_code') for row in job['calls']}, {'invalid_response'})
        self.assertTrue(all('检查' in row['error'] for row in job['calls']))
        self.assertNotIn('private non-JSON response', json.dumps(job))

    async def test_upstream_transport_failures_have_safe_actionable_errors(self):
        original = http.client.HTTPConnection.request
        for error, code in ((TimeoutError, 'timeout'), (ConnectionRefusedError, 'upstream_unavailable')):
            with self.subTest(error=error):
                def disconnected(connection, method, *args, **kwargs):
                    if method == 'POST':
                        raise error('private transport details')
                    return original(connection, method, *args, **kwargs)

                with (patch('server.local.GATEWAY', self.gateway),
                      patch.object(http.client.HTTPConnection, 'request', disconnected)):
                    job = await self.finish((await self.post('run', dict(
                        self.params, client_id=uuid.uuid4().hex, models=['codex/gpt-work-test', self.routes[0]],
                    )))['id'])
                self.assertEqual(job['status'], 'failed')
                self.assertEqual({row.get('error_code') for row in job['calls']}, {code})
                self.assertNotIn('private transport details', json.dumps(job))

    async def test_retry_replaces_only_failed_proposal_using_original_snapshot(self):
        self.malformed = True
        self.release.set()
        jid = (await self.post('run', self.params))['id']
        initial = await self.finish(jid)
        successful, failed = initial['calls']
        self.assertEqual((initial['status'], failed['status']), ('partial', 'failed'))
        self.assertEqual(failed['usage']['output'], 5)
        self.assertEqual(len(self.requests), 2)
        original = dict(self.requests)['Bearer test-account-b']

        self.doc.write_text('external edit', encoding='utf-8')
        self.malformed = False
        path = f'jobs/{jid}/retry'
        retry = dict(seat_ids=['s2'], client_id=uuid.uuid4().hex)
        started = await self.post(path, retry)
        self.assertEqual(started['retryable_seats'], [])
        done = await self.finish(jid)
        self.assertEqual(initial['retryable_seats'], ['s2'])
        self.assertEqual(done['status'], 'completed')
        self.assertEqual(done['retryable_seats'], [])
        self.assertEqual(done['workspace_id'], initial['workspace_id'])
        self.assertEqual(done['thread_id'], initial['thread_id'])
        self.assertEqual(done['discussion_context'], initial['discussion_context'])
        self.assertEqual(len(done['calls']), 2)
        self.assertEqual(done['calls'][0], successful)
        self.assertEqual(done['calls'][1]['usage'], dict(input=14, output=10, estimated=False))
        self.assertIsNone(done['calls'][1]['error'])
        self.assertEqual(done['decision']['remaining'], 3)
        preserved = {change['id']: change for change in done['changes'] if change['seat'] == 's1'}
        for change in initial['changes']:
            self.assertEqual(dict(preserved[change['id']], conflict=change['conflict']), change)
        self.assertTrue(all(c['conflict'] for c in done['changes'] if c['path'] == 'note.md'))
        self.assertEqual(len(self.requests), 3)
        self.assertEqual(self.requests[-1], ('Bearer test-account-b', original))
        self.assertEqual(self.doc.read_bytes(), b'external edit')

    async def test_retry_replays_receipt_without_repeating_a_failed_attempt(self):
        self.release.set()
        self.upstream_errors = {f'Bearer test-account-{seat}': (429, {'Retry-After': '4'})
                                for seat in ('a', 'b')}
        jid = (await self.post('run', self.params))['id']
        initial = await self.finish(jid)
        self.assertEqual(initial['retryable_seats'], ['s1', 's2'])

        self.release.clear()
        path = f'jobs/{jid}/retry'
        retry = dict(seat_ids=['s2'], client_id=uuid.uuid4().hex)
        try:
            starts = await asyncio.gather(self.post(path, retry), self.post(path, retry))
            self.assertTrue(all(job['status'] == 'running' for job in starts))
            await self.post(path, dict(retry, client_id=uuid.uuid4().hex), 409)
            await self.post(path, dict(retry, seat_ids=['s1']), 409)
        finally:
            self.release.set()
        again = await self.finish(jid)
        self.assertEqual(again['retryable_seats'], ['s1', 's2'])
        self.assertEqual(await self.post(path, retry), again)
        self.assertEqual(len(self.requests), 3)
        self.assertEqual(self.requests[-1][0], 'Bearer test-account-b')

        self.upstream_errors.clear()
        batch = dict(seat_ids=['s2', 's1'], client_id=uuid.uuid4().hex)
        await self.post(path, batch)
        done = await self.finish(jid)
        self.assertEqual(await self.post(path, dict(batch, seat_ids=['s1', 's2'])), done)
        self.assertEqual(done['status'], 'completed')
        self.assertEqual(done['retryable_seats'], [])
        self.assertTrue(all('error_code' not in row and 'retry_after_s' not in row for row in done['calls']))
        self.assertEqual(len(self.requests), 5)

    async def test_retry_rejects_invalid_scope_and_closed_proposals(self):
        self.malformed = True
        self.release.set()
        jid = (await self.post('run', self.params))['id']
        initial = await self.finish(jid)
        path = f'jobs/{jid}/retry'
        retry = dict(seat_ids=['s2'], client_id=uuid.uuid4().hex)
        for invalid in (dict(retry, client_id='not-hex'), dict(retry, seat_ids=[]),
                        dict(retry, seat_ids=[{}]), dict(retry, seat_ids=['s2', 's2']),
                        dict(retry, models=self.routes), dict(retry, permission='read_only')):
            await self.post(path, invalid, 400)
        await self.post(path, dict(retry, seat_ids=['s1', 's2']), 409)
        await self.post(path, dict(retry, seat_ids=['s3']), 409)
        await self.post(path, dict(retry, client_id=self.params['client_id']), 409)
        wrong_origin = await self.client.post('/api/work/' + path, json=retry,
                                              headers={'Origin': 'http://localhost:9000'})
        self.assertEqual(wrong_origin.status, 403)
        await self.post(f'jobs/{uuid.uuid4().hex}/retry', retry, 404)
        self.assertEqual(await self.get('jobs/' + jid), initial)

        applied = await self.post('apply', dict(workspace_id=self.workspace, job_id=jid,
                                                change_id=initial['changes'][0]['id']))
        self.assertEqual(applied['retryable_seats'], [])
        await self.post(path, retry, 409)
        self.assertEqual(len(self.requests), 2)

    async def test_retry_keeps_read_only_and_requires_current_route(self):
        self.malformed = True
        self.release.set()
        jid = (await self.post('run', dict(self.params, permission='read_only')))['id']
        failed = await self.finish(jid)
        retry = dict(seat_ids=['s2'], client_id=uuid.uuid4().hex)
        path = f'jobs/{jid}/retry'
        provider = '/api/providers/' + self.routes[1].split('/')[1]
        disabled = await self.client.put(provider, json={'enabled': False})
        self.assertEqual(disabled.status, 200, await disabled.text())
        await self.post(path, retry, 400)
        self.assertEqual(await self.get('jobs/' + jid), failed)
        self.assertEqual(len(self.requests), 2)
        enabled = await self.client.put(provider, json={'enabled': True})
        self.assertEqual(enabled.status, 200, await enabled.text())

        self.malformed = False
        await self.post(path, retry)
        done = await self.finish(jid)
        self.assertEqual(done['status'], 'completed')
        self.assertEqual(done['permission'], 'read_only')
        self.assertEqual(done['changes'], [])
        self.assertIn('This turn is read-only', self.requests[-1][1]['messages'][0]['content'])
        self.assertEqual(self.doc.read_bytes(), b'original')
        self.assertEqual(len(self.requests), 3)

    async def test_restored_failed_proposal_requires_a_new_turn(self):
        self.malformed = True
        self.release.set()
        jid = (await self.post('run', self.params))['id']
        failed = await self.finish(jid)
        await self.post('new', dict(workspace_id=self.workspace))
        opened = await self.post('open', dict(workspace_id=self.workspace, thread_id=failed['thread_id']))
        self.assertTrue(opened['job']['restored'])
        self.assertEqual(opened['job']['retryable_seats'], [])
        await self.post(f'jobs/{jid}/retry', dict(seat_ids=['s2'], client_id=uuid.uuid4().hex), 409)
        self.assertEqual(len(self.requests), 2)

    async def test_cancel_during_retry_discards_inflight_proposal(self):
        self.malformed = True
        self.release.set()
        jid = (await self.post('run', self.params))['id']
        failed = await self.finish(jid)
        self.malformed = False
        self.both.clear()
        self.release.clear()
        path = f'jobs/{jid}'
        retry = dict(seat_ids=['s2'], client_id=uuid.uuid4().hex)
        try:
            await self.post(path + '/retry', retry)
            await asyncio.wait_for(self.both.wait(), 4)
            cancelled = await self.post(path + '/cancel', {})
            self.assertEqual(cancelled['status'], 'cancelled')
        finally:
            self.release.set()
        done = await self.wait_for_usage(path, 21)
        self.assertEqual(done['status'], 'cancelled')
        self.assertEqual(done['retryable_seats'], [])
        self.assertEqual(done['changes'], failed['changes'])
        self.assertEqual(done['calls'][0], failed['calls'][0])
        self.assertEqual(done['calls'][1]['status'], 'cancelled')
        self.assertEqual(await self.post(path + '/retry', retry), done)
        await self.post(path + '/retry', dict(retry, client_id=uuid.uuid4().hex), 409)
        self.assertEqual(len(self.requests), 3)

    async def test_opencode_session_survives_followup_in_work_thread(self):
        row = await self.client.post('/api/providers', json=dict(
            name='OpenCode Go', protocol='openai', enabled=True, models=['fixture-model'],
            base_url='https://opencode.ai/inference/go/openai/v1', api_key='fixture-open-code',
            source='subscription',
        ))
        self.assertEqual(row.status, 200, await row.text())
        pid = (await row.json())['provider']['id']
        params = dict(self.params, models=[f'direct/{pid}/fixture-model'])

        def loopback(hostname, port, timeout):
            self.assertEqual(hostname, 'opencode.ai')
            return http.client.HTTPConnection(*self.gateway, timeout=timeout)

        self.release.set()
        with patch('server.direct.http.client.HTTPSConnection', loopback):
            first = await self.finish((await self.post('run', params))['id'])
            second = await self.finish((await self.post('run', dict(
                params, client_id=uuid.uuid4().hex, task='Refine the proposal',
            )))['id'])
        self.assertEqual(first['thread_id'], second['thread_id'])
        self.assertNotEqual(first['id'], second['id'])
        self.assertEqual(len(self.opencode_sessions), 2)
        self.assertEqual(self.opencode_sessions[0], self.opencode_sessions[1])

    async def test_delivered_file_requires_approval_and_unchanged_bytes(self):
        self.release.set()
        job = await self.finish((await self.post('run', self.params))['id'])
        change = job['changes'][0]
        path = f"results/{job['id']}/{change['id']}?workspace_id={self.workspace}"
        await self.get(path, 404)
        await self.post('apply', dict(workspace_id=self.workspace, job_id=job['id'], change_id=change['id']))
        self.assertEqual((await self.get(path + '&view=text'))['text'], change['text'])
        response = await self.client.get('/api/work/' + path)
        self.assertEqual(response.status, 200)
        self.assertEqual(await response.read(), (self.root / change['path']).read_bytes())
        self.assertIn('attachment;', response.headers['Content-Disposition'])
        await self.get(path.replace(self.workspace, uuid.uuid4().hex), 409)
        (self.root / change['path']).write_text('modified after approval', encoding='utf-8')
        await self.get(path, 409)

    async def test_project_navigation_preserves_current_and_archived_threads(self):
        first, = (await self.get('projects'))['projects']
        self.assertEqual(first, dict(id=first['id'], name=self.root.name, threads=[]))
        self.assertNotEqual(first['id'], self.workspace)
        await self.post('project', dict(project_id=str(self.root)), 400)
        await self.post('project', dict(project_id=uuid.uuid4().hex), 404)
        self.assertEqual(self.requests, [])

        self.release.set()
        archived = await self.finish((await self.post('run', self.params))['id'])
        await self.post('new', dict(workspace_id=self.workspace))
        current = await self.finish((await self.post('run', dict(
            self.params, client_id=uuid.uuid4().hex, task='Second thread')))['id'])
        other = self.root.with_name('other')
        other.mkdir()
        (other / 'note.md').write_text('second project', encoding='utf8')
        self.picker.return_value = str(other)
        picked = await self.post('pick', {})
        other_id = picked['workspace']['project_id']
        self.assertEqual((await self.get('read?path=note.md'))['text'], 'second project')
        self.assertIsNone(picked['job'])
        self.assertNotEqual(first['id'], other_id)
        expected = [dict(id=current['thread_id'], title='Second thread', pinned=False),
                    dict(id=archived['thread_id'], title='Update note', pinned=False)]
        listed = {row['id']: row for row in (await self.get('projects'))['projects']}
        self.assertEqual(listed, {first['id']: dict(first, threads=expected),
                                  other_id: dict(id=other_id, name=other.name, threads=[])})

        self.picker.reset_mock()
        switched = await self.post('project', dict(project_id=first['id']))
        workspace = switched['workspace']
        self.assertEqual(workspace['project_id'], first['id'])
        self.assertEqual(workspace['name'], self.root.name)
        self.assertNotEqual(workspace['id'], self.workspace)
        self.assertEqual(switched['job']['id'], current['id'])
        self.assertEqual(switched['job']['workspace_id'], workspace['id'])
        self.assertEqual((await self.get('read?path=note.md'))['text'], 'original')
        await self.post('open', dict(workspace_id=self.workspace, thread_id=archived['thread_id']), 409)
        opened = await self.post('open', dict(workspace_id=workspace['id'], thread_id=archived['thread_id']))
        self.assertEqual(opened['job']['id'], archived['id'])
        expected.reverse()
        self.assertEqual((await self.get('threads?workspace_id=' + workspace['id']))['threads'], expected)
        listed = {row['id']: row for row in (await self.get('projects'))['projects']}
        self.assertEqual(listed[first['id']]['threads'], expected)
        self.picker.assert_not_called()
        self.assertEqual(len(self.requests), 4)

    async def test_project_navigation_rejects_a_replaced_root(self):
        first, = (await self.get('projects'))['projects']
        other = self.root.with_name('other')
        other.mkdir()
        self.picker.return_value = str(other)
        selected = await self.post('pick', {})
        self.root.rename(self.root.with_name('moved'))
        self.root.mkdir()
        await self.post('project', dict(project_id=first['id']), 409)
        self.assertEqual(await self.get('status'), selected)
        self.assertEqual(self.requests, [])

    @unittest.skipUnless(os.name == 'nt', 'Windows DPAPI')
    async def test_default_project_requires_consent_and_restores_locally(self):
        project_id = (await self.get('status'))['workspace']['project_id']
        self.assertIsNone((await self.get('projects'))['default_project_id'])
        await self.post('default-project', dict(project_id=str(self.root)), 400)
        await self.post('default-project', dict(project_id=uuid.uuid4().hex), 409)
        self.release.set()
        old_job = await self.finish((await self.post('run', self.params))['id'])
        request_count = len(self.requests)
        self.picker.reset_mock()

        async def restart():
            await self.client.close()
            app = create_app('127.0.0.1:9000', 'restart', self.root.parent)
            self.client = TestClient(TestServer(app), cookie_jar=CookieJar(unsafe=True),
                                     headers={'Host': '127.0.0.1:9000', 'Origin': 'http://127.0.0.1:9000'})
            await self.client.start_server()
            self.addAsyncCleanup(self.client.close)
            await self.client.post('/api/session', json={'token': 'restart'})
            self.assertEqual(await self.get('status'), dict(workspace=None, job=None))

        restore = dict(project_id=project_id, restore=True)
        await restart()
        await self.post('project', restore, 409)
        self.assertIsNone((await self.get('status'))['workspace'])
        await self.post('project', dict(project_id=project_id))
        self.assertEqual(await self.post('default-project', dict(project_id=project_id)),
                         dict(default_project_id=project_id))
        registry = WorkProjects(self.root.parent)
        self.assertEqual(registry.default_project(), project_id)
        ciphertext = registry.default_file.read_bytes()
        self.assertNotIn(project_id.encode(), ciphertext)
        self.assertNotIn(str(self.root).encode(), ciphertext)

        await restart()
        listed = await self.get('projects')
        self.assertEqual(listed['default_project_id'], project_id)
        self.assertNotIn(str(self.root), json.dumps(listed))
        selected = await self.post('project', restore)
        self.assertEqual(selected['workspace']['project_id'], project_id)
        self.assertEqual(selected['job']['id'], old_job['id'])
        self.assertTrue(selected['job']['restored'])
        self.assertEqual(await self.post('project', restore), selected)
        self.assertEqual(await self.get('files'), dict(files=['note.md']))
        await self.post('default-project', dict(project_id=None))
        await restart()
        self.assertIsNone((await self.get('projects'))['default_project_id'])
        await self.post('project', restore, 409)
        self.picker.assert_not_called()
        self.assertEqual(len(self.requests), request_count)
        self.assertEqual(self.doc.read_bytes(), b'original')

    async def test_read_only_ignores_proposals_across_passes_and_blocks_apply(self):
        self.release.set()
        for permission in ('auto_approve', None, []):
            await self.post('run', dict(self.params, permission=permission), 400)
        self.assertEqual(self.requests, [])

        job = await self.finish((await self.post('run', dict(self.params, permission='read_only')))['id'])
        self.assertEqual(job['permission'], 'read_only')
        self.assertEqual(job['changes'], [])
        self.assertEqual({r['summary'] for r in job['calls']}, {'proposal a', 'proposal b'})
        await self.post('jobs/' + job['id'] + '/review', {})
        reviewed = await self.finish(job['id'])
        self.assertEqual(reviewed['status'], 'completed')
        self.assertEqual(reviewed['changes'], [])
        for _, payload in self.requests:
            self.assertIn('This turn is read-only', payload['messages'][0]['content'])
            self.assertNotIn('tools', payload)

        try_apply = dict(workspace_id=self.workspace, job_id=job['id'], change_id=uuid.uuid4().hex)
        await self.post('apply', try_apply, 403)
        follow = await self.finish((await self.post('run', dict(self.params, client_id=uuid.uuid4().hex,
                                                               permission='confirm_write')))['id'])
        self.assertEqual(follow['turns'][0]['permission'], 'read_only')
        await self.post('apply', try_apply, 403)
        self.assertEqual(self.doc.read_bytes(), b'original')
        choice = next(change for change in follow['changes'] if change['path'] == 'note.md')
        await self.post('apply', dict(try_apply, job_id=follow['id'], change_id=choice['id']))
        self.assertEqual(self.doc.read_text(), choice['text'])

    @unittest.skipUnless(os.name == 'nt', 'Windows DPAPI')
    async def test_hypothetical_stored_read_only_change_is_blocked_and_old_history_applies(self):
        self.release.set()
        old_job = await self.finish((await self.post('run', self.params))['id'])
        self.assertEqual(old_job.pop('permission'), 'confirm_write')
        current = await self.finish((await self.post('run', dict(self.params, client_id=uuid.uuid4().hex)))['id'])
        project_id = (await self.get('status'))['workspace']['project_id']
        registry = WorkProjects(self.root.parent)
        history = registry.history(registry.records()[project_id])
        await self.post('new', dict(workspace_id=self.workspace))
        hypothetical = dict(current['turns'][0], id=uuid.uuid4().hex, permission='read_only')
        history.remember(dict(current, turns=[old_job, hypothetical], permission='read_only'))
        restored = (await self.post('open', dict(workspace_id=self.workspace,
                                                thread_id=current['thread_id'])))['job']
        self.assertTrue(restored['restored'])
        self.assertNotIn('permission', restored['turns'][0])
        for turn in (restored, restored['turns'][1]):
            choice = next(change for change in turn['changes'] if change['path'] == 'note.md')
            await self.post('apply', dict(workspace_id=self.workspace, job_id=turn['id'],
                                          change_id=choice['id']), 403)
        self.assertEqual(self.doc.read_bytes(), b'original')
        choice = next(change for change in old_job['changes'] if change['path'] == 'note.md')
        await self.post('apply', dict(workspace_id=self.workspace, job_id=old_job['id'], change_id=choice['id']))
        self.assertEqual(self.doc.read_text(), choice['text'])

    async def test_pinning_validates_workspace_thread_and_idle_state(self):
        project_id = (await self.get('status'))['workspace']['project_id']
        self.release.set()
        archived = await self.finish((await self.post('run', self.params))['id'])
        await self.post('new', dict(workspace_id=self.workspace))
        self.release.clear()
        current = await self.post('run', dict(self.params, client_id=uuid.uuid4().hex, task='Current'))
        pin = dict(workspace_id=self.workspace, thread_id=archived['thread_id'], pinned=True)
        try:
            await self.post('project', dict(project_id=project_id), 409)
            await self.post('pin', pin, 409)
            await self.post('open', dict(workspace_id=self.workspace, thread_id=archived['thread_id']), 409)
            project, = (await self.get('projects'))['projects']
            self.assertFalse(any(row['pinned'] for row in project['threads']))
        finally:
            self.release.set()
        await self.finish(current['id'])

        await self.post('pin', dict(pin, pinned='true'), 400)
        await self.post('pin', dict(pin, thread_id=[]), 400)
        await self.post('pin', dict(pin, thread_id=uuid.uuid4().hex), 404)
        await self.post('pin', dict(pin, workspace_id='stale'), 409)
        await self.post('pin', pin)
        await self.post('pin', pin)
        expected = [dict(id=current['thread_id'], title='Current', pinned=False),
                    dict(id=archived['thread_id'], title='Update note', pinned=True)]
        project, = (await self.get('projects'))['projects']
        self.assertEqual(project['threads'], expected)
        self.assertEqual((await self.get('threads?workspace_id=' + self.workspace))['threads'], expected)
        await self.post('pin', dict(pin, pinned=False))
        project, = (await self.get('projects'))['projects']
        self.assertFalse(any(row['pinned'] for row in project['threads']))
        self.assertEqual(len(self.requests), 4)

    @unittest.skipUnless(os.name == 'nt', 'Windows DPAPI')
    async def test_pinned_project_threads_survive_restart_without_model_calls(self):
        self.release.set()
        job = await self.finish((await self.post('run', self.params))['id'])
        project_id = (await self.get('status'))['workspace']['project_id']
        await self.post('pin', dict(workspace_id=self.workspace, thread_id=job['thread_id'], pinned=True))
        await self.post('new', dict(workspace_id=self.workspace))
        current = await self.finish((await self.post('run', dict(
            self.params, client_id=uuid.uuid4().hex, task='Current thread')))['id'])
        picked = await self.post('pick', {})
        self.assertEqual(picked['workspace']['project_id'], project_id)
        self.assertNotEqual(picked['workspace']['id'], self.workspace)
        expected = [dict(id=project_id, name=self.root.name,
                         threads=[dict(id=current['thread_id'], title='Current thread', pinned=False),
                                  dict(id=job['thread_id'], title='Update note', pinned=True)])]
        await self.client.close()
        registry = (self.root.parent / 'work-projects.dpapi').read_bytes()
        for value in (str(self.root), self.root.name, project_id, job['thread_id']):
            self.assertNotIn(value.encode(), registry)

        self.picker.reset_mock()
        app = create_app('127.0.0.1:9000', 'restart', self.root.parent)
        self.client = TestClient(TestServer(app), cookie_jar=CookieJar(unsafe=True),
                                 headers={'Host': '127.0.0.1:9000', 'Origin': 'http://127.0.0.1:9000'})
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        await self.client.post('/api/session', json={'token': 'restart'})
        self.assertEqual((await self.get('status'))['workspace'], None)
        self.assertEqual((await self.get('projects'))['projects'], expected)
        selected = await self.post('project', dict(project_id=project_id))
        workspace = selected['workspace']
        self.assertEqual(workspace['project_id'], project_id)
        self.assertEqual(selected['job']['id'], current['id'])
        self.assertEqual(selected['job']['workspace_id'], workspace['id'])
        self.assertTrue(selected['job']['restored'])
        opened = await self.post('open', dict(workspace_id=workspace['id'], thread_id=job['thread_id']))
        self.assertEqual(opened['job']['id'], job['id'])
        self.assertEqual(opened['job']['workspace_id'], workspace['id'])
        self.picker.assert_not_called()
        self.assertEqual(len(self.requests), 4)

    async def test_workspace_listing_without_attachments(self):
        self.release.set()
        self.doc.write_text('unattached fixture content', encoding='utf8')
        (self.root / 'api_key.txt').write_text('secret fixture', encoding='utf8')
        (self.root / 'src').mkdir()
        (self.root / 'src' / 'main.py').write_text('pass', encoding='utf8')
        params = dict(self.params, task='你能看到此目录的文件吗？', files=[])
        await self.finish((await self.post('run', dict(params, include_file_list=True)))['id'])
        self.assertEqual(len(self.requests), 2)
        for _, payload in self.requests:
            context = json.loads(payload['messages'][1]['content'])
            self.assertEqual(context['files'], {})
            self.assertEqual(context['workspace_file_list']['paths'], ['note.md', 'src/main.py'])
            self.assertFalse(context['workspace_file_list']['truncated'])
            self.assertNotIn('api_key.txt', payload['messages'][1]['content'])
            self.assertNotIn('unattached fixture content', payload['messages'][1]['content'])
            self.assertNotIn(str(self.root), payload['messages'][1]['content'])
            self.assertNotIn('tools', payload)
        await self.finish((await self.post('run', dict(params, client_id=uuid.uuid4().hex,
                                                     include_file_list=False)))['id'])
        for _, payload in self.requests[2:]:
            self.assertNotIn('workspace_file_list', json.loads(payload['messages'][1]['content']))

    async def test_large_workspace_file_list_is_bounded(self):
        self.release.set()
        for i in range(100):
            (self.root / f'{i:03}.txt').touch()
        params = dict(self.params, files=[], include_file_list=True)
        await self.finish((await self.post('run', params))['id'])
        for _, payload in self.requests:
            listing = json.loads(payload['messages'][1]['content'])['workspace_file_list']
            self.assertEqual(len(listing['paths']), 80)
            self.assertTrue(listing['truncated'])

    def populate_workspace(self):
        for i in range(80):
            (self.root / (f'{i:03}' + '项目资料' * 10 + '.txt')).touch()

    async def test_directory_listing_preserves_followup_history(self):
        self.release.set()
        self.populate_workspace()
        previous = 'Earlier objective: ' + 'x' * 1950
        await self.finish((await self.post('run', dict(self.params, task=previous)))['id'])
        self.doc.write_text('x' * 59000, encoding='utf8')
        followup = dict(self.params, client_id=uuid.uuid4().hex, task='Use the earlier objective',
                        include_file_list=True)
        await self.finish((await self.post('run', followup))['id'])
        self.assertEqual(len(self.requests), 4)
        for _, payload in self.requests[2:]:
            context = json.loads(payload['messages'][1]['content'])
            self.assertEqual(context.get('conversation', [{}])[-1].get('task'), previous)
            self.assertEqual(context['files']['note.md'], 'x' * 59000)

    async def test_directory_listing_does_not_block_review(self):
        self.release.set()
        self.populate_workspace()
        self.doc.write_text('x' * 62000, encoding='utf8')
        job = await self.finish((await self.post('run', dict(self.params, include_file_list=True)))['id'])
        self.assertEqual(job['status'], 'completed')
        proposal = json.loads(self.requests[0][1]['messages'][1]['content'])
        self.assertTrue(proposal['workspace_file_list']['paths'])
        await self.post('jobs/' + job['id'] + '/review', {})
        reviewed = await self.finish(job['id'])
        self.assertEqual(reviewed['status'], 'completed')
        self.assertEqual(len(self.requests), 4)
        for _, payload in self.requests[2:]:
            context = json.loads(payload['messages'][1]['content'])
            self.assertEqual(context['files']['note.md'], 'x' * 62000)
            self.assertEqual(len(context['peer_proposals']), 2)

    async def test_peer_rounds_question_synthesis_and_thread_continuation(self):
        self.release.set()
        self.ask_once = True
        job = await self.finish((await self.post('run', self.params))['id'])
        path = 'jobs/' + job['id'] + '/discuss'
        first = dict(decision_id=job['decision']['id'], rounds=2, direction='Prioritize durability')
        await self.post(path, dict(first, rounds=4), 400)
        await asyncio.gather(self.post(path, first), self.post(path, first))
        paused = await self.finish(job['id'])
        self.assertEqual(paused['round'], 1)
        self.assertEqual(len(self.requests), 4)
        self.assertEqual(paused['decision']['questions'][0]['text'], 'Which finish?')
        for _, payload in self.requests[2:]:
            context = json.loads(payload['messages'][1]['content'])
            self.assertEqual({r['summary'] for r in context['discussion']}, {'proposal a','proposal b'})
            self.assertEqual(context['user_decisions'][0]['text'], 'Prioritize durability')
        second = dict(decision_id=paused['decision']['id'], rounds=1, direction='Use matte finish')
        await self.post(path, second)
        done = await self.finish(job['id'])
        self.assertEqual(done['round'], 2)
        await self.post('jobs/' + job['id'] + '/review', {}, 409)
        self.assertEqual(done['conclusion']['text'], 'Both members support matte finish')
        self.assertEqual(len(self.requests), 7)
        records = json.loads(self.requests[-1][1]['messages'][1]['content'])['discussion']
        self.assertIn('Which finish?', [row.get('question') for row in records])
        self.assertEqual(json.loads(self.requests[-1][1]['messages'][1]['content'])['user_decisions'][-1]['text'], 'Use matte finish')
        self.assertEqual(self.doc.read_bytes(), b'original')
        await self.post(path, second)
        follow = await self.finish((await self.post('run', dict(self.params,client_id=uuid.uuid4().hex,task='Explain the conclusion')))['id'])
        self.assertEqual(follow['turns'][0]['conclusion'],done['conclusion'])
        context = json.loads(self.requests[-1][1]['messages'][1]['content'])
        self.assertIn('Use matte finish',context['conversation'][0]['user_directions'])
        changes = context['conversation'][0]['changes']
        self.assertIn('proposal a', [c.get('text') for c in changes if c['path'] == 'note.md'])
        self.assertIn('proposal b', [c.get('text') for c in changes if c['path'] == 'note.md'])
        self.assertEqual(context['files']['note.md'], 'original')
        self.assertEqual(len(self.requests),9)
        fresh = await self.post('new',dict(workspace_id=self.workspace))
        self.assertIsNone(fresh['job'])
        threads = await self.get('threads?workspace_id='+self.workspace)
        opened = await self.post('open',dict(workspace_id=self.workspace,thread_id=threads['threads'][0]['id']))
        self.assertEqual(opened['job']['turns'][0]['conclusion'],done['conclusion'])
        self.assertEqual(len(self.requests),9)
        change = next(c for c in done['changes'] if c['path'] == 'note.md')
        stale = next(c for c in done['changes'] if c['path'] == 'a.md')
        (self.root / 'a.md').write_bytes(b'external edit')
        request = dict(workspace_id=self.workspace, job_id=done['id'], change_id=change['id'])
        await self.post('apply', dict(request, change_id=stale['id']), 409)
        self.assertEqual((self.root / 'a.md').read_bytes(), b'external edit')
        applied = await self.post('apply', request)
        self.assertEqual(applied['id'], follow['id'])
        self.assertTrue(any(c['applied'] for c in applied['turns'][0]['changes']))
        self.assertEqual(self.doc.read_text(), change['text'])
        await self.post('apply', request)
        await self.post('new',dict(workspace_id=self.workspace))
        await self.post('apply', request, 404)
        self.assertEqual(len(self.requests),9)

    async def test_only_successful_member_can_ask_and_finish(self):
        self.release.set()
        self.ask_initial = True
        for models in (self.routes[:1], self.routes):
            with self.subTest(models=models):
                self.malformed = len(models) > 1
                start = await self.post('run', dict(self.params, models=models, client_id=uuid.uuid4().hex))
                waiting = await self.finish(start['id'])
                decision = waiting['decision']
                self.assertEqual(decision['questions'], [dict(model=self.routes[0], text='Matte or gloss?')])
                self.assertEqual(decision['remaining'], 0)
                before = len(self.requests)
                path = f"jobs/{waiting['id']}/discuss"
                reply = dict(decision_id=decision['id'], rounds=0, direction='The first')
                await self.post(path, dict(reply, rounds=1), 400)
                await self.post(path, dict(reply, direction=' '), 400)
                self.assertEqual(len(self.requests), before)
                await self.post(path, reply)
                done = await self.finish(waiting['id'])
                self.assertTrue(done['conclusion']['text'])
                self.assertEqual(len(self.requests), before + 1)
                context = json.loads(self.requests[-1][1]['messages'][1]['content'])
                self.assertEqual(context['discussion'][0]['question'], 'Matte or gloss?')
                self.assertEqual(context['user_decisions'][0]['text'], 'The first')

    async def test_blank_synthesis_offers_retry_without_automatic_call(self):
        self.release.set()
        self.blank_summary = True
        job = await self.finish((await self.post('run', self.params))['id'])
        path = 'jobs/' + job['id'] + '/discuss'
        await self.post(path, dict(decision_id=job['decision']['id'], rounds=0, direction=''))
        failed = await self.finish(job['id'])
        self.assertNotIn('conclusion', failed)
        self.assertEqual(failed['decision']['reason'], 'retry')
        self.assertEqual(len(self.requests),3)
        self.blank_summary = False
        await self.post(path, dict(decision_id=failed['decision']['id'], rounds=0, direction=''))
        final = await self.finish(job['id'])
        self.assertTrue(final['conclusion']['text'])
        self.assertEqual(len(self.requests),4)

    async def test_end_waiting_task_requires_no_more_calls(self):
        self.release.set()
        job = await self.finish((await self.post('run',self.params))['id'])
        path = 'jobs/' + job['id']
        ended = await self.post(path+'/cancel',{})
        self.assertEqual(ended['status'],'cancelled')
        self.assertIsNone(ended['decision'])
        await self.post(path+'/discuss',dict(decision_id=job['decision']['id'],rounds=1,direction=''),409)
        self.assertEqual(len(self.requests),2)

    async def test_stop_during_discussion_prevents_synthesis(self):
        self.release.set()
        job = await self.finish((await self.post('run', self.params))['id'])
        self.release.clear()
        self.both.clear()
        path = 'jobs/' + job['id']
        request = dict(decision_id=job['decision']['id'], rounds=3, direction='')
        await self.post(path+'/discuss', request)
        await asyncio.wait_for(self.both.wait(), 4)
        await self.post(path+'/cancel', {})
        self.release.set()
        final = await self.finish(job['id'])
        self.assertEqual(final['status'], 'cancelled')
        self.assertIsNone(final['decision'])
        self.assertNotIn('conclusion', final)
        await self.post(path+'/discuss', request)
        self.assertFalse(any('synthesis' in req[1]['messages'][1]['content'] for req in self.requests))
        self.assertTrue(all(c['status']=='cancelled' for c in final['calls'] if c['phase']=='discussion'))

    async def test_resume_waiting_decision_and_summarize_immediately(self):
        self.release.set()
        job = await self.finish((await self.post('run', self.params))['id'])
        await self.post('new',dict(workspace_id=self.workspace))
        restored = await self.post('open',dict(workspace_id=self.workspace,thread_id=job['thread_id']))
        self.assertTrue(restored['job']['restored'])
        self.assertEqual(len(self.requests),2)
        request = dict(decision_id=job['decision']['id'], rounds=0, direction='Use matte finish')
        await self.post('jobs/' + job['id'] + '/discuss',request)
        result = await self.finish(job['id'])
        self.assertEqual(result['conclusion']['text'],'Both members support matte finish')
        self.assertEqual(len(self.requests),3)

    async def test_parallel_account_binding_review_conflict_and_apply(self):
        self.assertEqual((await self.get('files'))['files'], ['note.md'])
        self.assertEqual((await self.get('read?path=note.md'))['text'], 'original')
        await self.get('read?path=note.md&workspace_id=stale', 409)
        self.assertEqual((await self.get('read?path=note.md&workspace_id='+self.workspace))['text'], 'original')
        await self.get('search?q=test', 409)
        await self.get('search?q=&workspace_id=' + self.workspace, 400)
        search = await self.get('search?q=orig&workspace_id=' + self.workspace)
        self.assertEqual(search['matches'][0]['path'], 'note.md')
        self.assertEqual(self.requests, [])
        j1, j2 = await asyncio.gather(self.post('run', self.params), self.post('run', self.params))
        jid = j1['id']
        self.assertEqual(jid, j2['id'])
        await asyncio.wait_for(self.both.wait(), 4)
        self.assertEqual({a for a, _ in self.requests}, {'Bearer test-account-a', 'Bearer test-account-b'})
        for _, payload in self.requests:
            self.assertNotIn('tools', payload)
            self.assertEqual(json.loads(payload['messages'][1]['content']), dict(task='Update note', files={'note.md':'original'}))
        self.release.set()
        first = await self.finish(jid)
        self.assertEqual(first['status'], 'completed')
        self.assertEqual(len(self.requests), 2)
        self.assertTrue(all(c['conflict'] for c in first['changes'] if c['path']=='note.md'))
        self.assertEqual(self.doc.read_bytes(), b'original')
        await asyncio.gather(*(self.post(f'jobs/{jid}/review', {}) for _ in range(2)))
        final = await self.finish(jid)
        self.assertEqual(final['status'], 'completed')
        self.assertEqual(len(self.requests), 4)
        for _, payload in self.requests[2:]:
            peers = json.loads(payload['messages'][1]['content'])['peer_proposals']
            self.assertEqual({p['summary'] for p in peers}, {'proposal a', 'proposal b'})
        self.assertTrue(all(c['usage']==dict(input=7,output=5,estimated=False) for c in final['calls']))
        changes = [c for c in final['changes'] if c['phase']=='review']
        for path in ('note.md','a.md'):
            selected = next(c for c in changes if c['path']==path)
            params = dict(workspace_id=self.workspace, job_id=jid, change_id=selected['id'])
            await self.post('apply', params)
            self.assertEqual((self.root/path).read_bytes(), b'merged')
            await self.post('apply', params)
        self.assertFalse((self.root/'b.md').exists())
        self.assertEqual(len(self.requests), 4)

    async def test_stale_original_and_creation_and_partial(self):
        self.malformed = True
        self.release.set()
        jid = (await self.post('run', self.params))['id']
        job = await self.finish(jid)
        self.assertEqual(job['status'], 'partial')
        failed = next(c for c in job['calls'] if c['status']=='failed')
        self.assertTrue(failed['error'])
        self.assertEqual(failed['usage']['output'], 5)
        for change in job['changes']:
            path = self.root / change['path']
            path.write_bytes(b'external edit')
            await self.post('apply', dict(workspace_id=self.workspace, job_id=jid, change_id=change['id']), 409)
            self.assertEqual(path.read_bytes(), b'external edit')
        await self.post(f'jobs/{jid}/review', {}, 409)
        await self.post('run', dict(self.params,task='different'),409)
        await self.post('run', self.params)
        self.assertEqual(len(self.requests), 2)

    async def test_dynamic_gateway_group_and_work(self):
        with patch('server.local.GATEWAY', self.gateway):
            self.release.set()
            model = 'future/lab/model@1m'
            group = await self.post('group/create', dict(name='Future', members=[dict(model=model)]))
            saved = (await self.get('groups'))['groups'][group['group_id']]
            models = [member['model'] for member in saved['members']]
            self.assertEqual(models, [model])
            await self.post('run', dict(self.params, models=['future/lab/missing']), 400)
            job = await self.finish((await self.post('run', dict(self.params, models=models)))['id'])
            self.assertEqual(job['calls'][0]['status'], 'completed')
            payload = self.requests[0][1]
            self.assertEqual(payload['model'], model)
            self.assertEqual(payload['tool_choice'], 'none')
            self.assertNotIn('tools', payload)

    async def test_gateway_catalog_tools_and_replaced_job_replay(self):
        with patch('server.local.GATEWAY', self.gateway):
            self.release.set()
            await self.post('run', dict(self.params, models=['codex/gpt-missing']), 400)
            first = dict(self.params, models=['codex/gpt-work-test'])
            await self.finish((await self.post('run', first))['id'])
            token, payload = self.requests[0]
            self.assertEqual(token, 'Bearer magpie')
            self.assertEqual(payload['tool_choice'], 'none')
            self.assertNotIn('tools', payload)
            self.assertIn('max_completion_tokens', payload)
            await self.finish((await self.post('run', dict(first, client_id=uuid.uuid4().hex)))['id'])
            await self.post('run', first, 409)
            self.assertEqual(len(self.requests), 2)

    async def test_cancelled_tool_is_terminal_in_response_and_reopened_thread(self):
        self.release.set()
        entered = asyncio.Event()
        release_tool = asyncio.Event()
        finished = asyncio.Event()
        loop = asyncio.get_running_loop()
        call = WorkMode.call

        async def tracked_call(mode, *args):
            try:
                await call(mode, *args)
            finally:
                finished.set()

        def execute(*_args, **_kwargs):
            loop.call_soon_threadsafe(entered.set)
            asyncio.run_coroutine_threadsafe(release_tool.wait(), loop).result(timeout=5)
            return 'fixture result', True

        def tool_step(job):
            return next(step for step in job['steps'] if step['id'] == 'tool-s1-1')

        with (patch('server.work_mode.work_read_tools.request', return_value=('需要读文件', 'note.md')),
              patch('server.work_mode.work_read_tools.MemberTools.execute', execute),
              patch.object(WorkMode, 'call', tracked_call)):
            job = await self.post('run', dict(self.params, models=self.routes[:1]))
            try:
                await asyncio.wait_for(entered.wait(), 5)
                cancelled = await self.post(f"jobs/{job['id']}/cancel", {})
                self.assertEqual(cancelled['status'], 'cancelled')
                await self.post('new', dict(workspace_id=self.workspace))
            finally:
                release_tool.set()
                await asyncio.wait_for(finished.wait(), 5)
            reopened = await self.post('open', dict(workspace_id=self.workspace, thread_id=job['thread_id']))
        self.assertEqual([tool_step(snapshot)['state'] for snapshot in (cancelled, reopened['job'])], ['failed', 'failed'])
        self.assertIn('已取消', tool_step(reopened['job'])['text'])

    async def test_cancel_drains_and_does_not_replay(self):
        self.addAsyncCleanup(self.unblock_model_calls)
        jid = (await self.post('run', self.params))['id']
        await asyncio.wait_for(self.both.wait(), 4)
        self.assertEqual((await self.post(f'jobs/{jid}/cancel', {}))['status'], 'cancelled')
        self.picker.return_value = None
        self.assertEqual((await self.post('pick', {}))['workspace']['id'], self.workspace)
        self.release.set()
        final = await self.wait_for_usage('jobs/' + jid, 14)
        self.assertEqual(final['status'], 'cancelled')
        self.assertEqual(final['changes'], [])
        self.assertTrue(all(c['status']=='cancelled' and c['usage']['input']==7 for c in final['calls']))
        await self.post(f'jobs/{jid}/review', {},409)
        self.assertEqual((await self.post('run', self.params))['status'], 'cancelled')
        self.picker.return_value = None
        self.assertEqual((await self.post('pick', {}))['workspace']['id'], self.workspace)
        self.picker.return_value = str(self.root)
        await self.post('pick', {})
        await self.post('run', self.params,409)
        self.assertEqual(len(self.requests), 2)

    async def test_late_cancelled_replies_cannot_finish_or_add_changes_to_next_job(self):
        self.addAsyncCleanup(self.unblock_model_calls)
        self.followup_release = asyncio.Event()
        first = await self.post('run', self.params)
        await asyncio.wait_for(self.both.wait(), 4)
        self.both.clear()
        await self.post(f"jobs/{first['id']}/cancel", {})
        next_job = await asyncio.wait_for(self.post('run', dict(
            self.params, client_id=uuid.uuid4().hex, task='Follow-up', models=self.routes[:1],
        )), 1)
        path = 'jobs/' + next_job['id']
        self.assertNotEqual(next_job['id'], first['id'])
        await asyncio.wait_for(self.both.wait(), 1)
        self.release.set()
        current = await self.wait_for_usage(path, 14)
        old, = current['turns']
        self.assertEqual(old['status'], 'cancelled')
        self.assertEqual(old['changes'], [])
        self.assertTrue(all(r['status'] == 'cancelled' and not r['summary'] for r in old['calls']))
        self.assertEqual(current['status'], 'running')
        self.assertEqual(current['changes'], [])
        self.assertIsNone(current.get('decision'))
        self.followup_release.set()
        done = await self.finish(next_job['id'])
        self.assertEqual(done['status'], 'completed')
        self.assertEqual(len(done['calls']), 1)
        self.assertEqual(len(done['changes']), 2)
        await self.post('new', dict(workspace_id=self.workspace))
        restored = (await self.post('open', dict(workspace_id=self.workspace, thread_id=first['thread_id'])))['job']
        self.assertEqual(restored['turns'][0], old)

    async def test_three_new_seats_reach_gateway_while_cancelled_seats_are_blocked(self):
        self.addAsyncCleanup(self.unblock_model_calls)
        self.followup_release = asyncio.Event()
        row = await self.client.post('/api/providers', json=dict(name='c', protocol='openai', enabled=True,
            models=['shared-model'], base_url=f'http://{self.gateway[0]}:{self.gateway[1]}/v1', api_key='test-account-c'))
        self.assertEqual(row.status, 200, await row.text())
        models = [*self.routes, 'direct/' + (await row.json())['provider']['id'] + '/shared-model']

        async def arrivals(task):
            while True:
                calls = [account for account, payload in self.requests
                         if json.loads(payload['messages'][1]['content'])['task'] == task]
                if len(calls) >= 3:
                    self.assertCountEqual(calls, ['Bearer test-account-' + seat for seat in 'abc'])
                    return
                await asyncio.sleep(.01)

        first = await self.post('run', dict(self.params, models=models))
        await asyncio.wait_for(arrivals(self.params['task']), 3)
        await self.post(f"jobs/{first['id']}/cancel", {})
        next_job = await self.post('run', dict(self.params, models=models, client_id=uuid.uuid4().hex, task='Follow-up'))
        try:
            await asyncio.wait_for(arrivals('Follow-up'), 2)
            self.assertFalse(self.release.is_set())
        finally:
            self.release.set()
        current = await self.wait_for_usage('jobs/' + next_job['id'], 21)
        self.assertEqual(current['status'], 'running')
        self.assertEqual(current['changes'], [])
        self.assertEqual(current['turns'][0]['status'], 'cancelled')
        self.assertEqual(current['turns'][0]['changes'], [])
        self.followup_release.set()
        done = await self.finish(next_job['id'])
        self.assertEqual(done['status'], 'completed')
        self.assertEqual(len(done['changes']), 6)
        for call in done['calls']:
            self.assertEqual(call['usage']['input'], 7)
            self.assertEqual(call['usage']['output'], 5)

    async def test_shutdown_keeps_store_available_for_detached_call_usage(self):
        self.addAsyncCleanup(self.unblock_model_calls)
        first = await self.post('run', self.params)
        await asyncio.wait_for(self.both.wait(), 4)
        await self.post(f"jobs/{first['id']}/cancel", {})
        other = self.root.with_name('other')
        other.mkdir()
        self.picker.return_value = str(other)
        self.assertIsNone((await asyncio.wait_for(self.post('pick', {}), 1))['job'])

        stopped = asyncio.create_task(self.client.close())
        try:
            await asyncio.wait({stopped}, timeout=.05)
            self.assertFalse(stopped.done(), 'shutdown must not close storage before late usage is recorded')
        finally:
            self.release.set()
            await asyncio.wait_for(stopped, 4)

        app = create_app('127.0.0.1:9000', 'restart', self.root.parent)
        async with TestClient(TestServer(app), cookie_jar=CookieJar(unsafe=True),
                              headers={'Host': '127.0.0.1:9000', 'Origin': 'http://127.0.0.1:9000'}) as reopened:
            async with reopened.post('/api/session', json={'token': 'restart'}) as response:
                self.assertEqual(response.status, 200)
            async with reopened.get('/api/usage?days=1') as response:
                self.assertEqual(response.status, 200)
                rows = (await response.json())['rows']
            self.assertEqual(sum(r['calls'] for r in rows), 2)
            self.assertEqual(sum(r['input'] for r in rows), 14)
            self.assertEqual(sum(r['output'] for r in rows), 10)

    async def test_repeated_cancels_enforce_global_worker_cap_and_recover_after_drain(self):
        from server import work_mode

        self.addAsyncCleanup(self.unblock_model_calls)
        self.assertEqual(getattr(work_mode, 'MAX_WORK_WORKERS', None), 12)
        row = await self.client.post('/api/providers', json=dict(name='c', protocol='openai', enabled=True,
            models=['shared-model'], base_url=f'http://{self.gateway[0]}:{self.gateway[1]}/v1', api_key='test-account-c'))
        self.assertEqual(row.status, 200, await row.text())
        models = [*self.routes, 'direct/' + (await row.json())['provider']['id'] + '/shared-model']

        async def arrivals(task):
            while True:
                calls = [account for account, payload in self.requests
                         if json.loads(payload['messages'][1]['content'])['task'] == task]
                if len(calls) >= 3:
                    return
                await asyncio.sleep(.01)

        for idx in range(4):
            task_name = f'Cancelled pass {idx}'
            job = await self.post('run', dict(self.params, task=task_name, models=models, client_id=uuid.uuid4().hex))
            await asyncio.wait_for(arrivals(task_name), 3)
            await self.post(f"jobs/{job['id']}/cancel", {})

        blocked_cid = uuid.uuid4().hex
        before_count = len(self.requests)
        rejected = await self.client.post('/api/work/run', json=dict(
            self.params, task='Fifth pass over cap', models=models, client_id=blocked_cid,
        ))
        self.assertEqual(rejected.status, 409)
        body = await rejected.json()
        self.assertEqual(body.get('code'), 'work_worker_capacity')
        self.assertNotEqual(body.get('code'), 'rate_limited')
        self.assertIn('后台收尾', body.get('error', ''))
        self.assertEqual(len(self.requests), before_count)

        # Ensure English translation exists for the capacity message.
        work_js = (Path(__file__).resolve().parents[1] / 'web/work.js').read_text(encoding='utf-8')
        self.assertIn(body['error'], work_js)

        # Release all 4 cancelled passes, then verify the same client_id succeeds once capacity drains.
        self.release.set()
        for _ in range(100):
            res = await self.client.post('/api/work/run', json=dict(
                self.params, task='Fifth pass over cap', models=models, client_id=blocked_cid,
            ))
            if res.status == 200:
                recovered = await res.json()
                break
            self.assertEqual(res.status, 409)
            await asyncio.sleep(.02)
        else:
            self.fail('WorkMode did not recover worker capacity after cancelled passes drained')
        done = await self.finish(recovered['id'])
        self.assertEqual(done['status'], 'completed')
        self.assertEqual(len(done['calls']), 3)

    async def test_worker_quota_never_leaks_on_exception_or_early_cancel(self):
        from types import SimpleNamespace

        mode = WorkMode(None, None, None, Problem)
        self.addAsyncCleanup(mode.close, None)
        mode.job = dict(id='j1', phase='proposal', status='running', calls=[], changes=[])
        seat = SimpleNamespace(id='s1', model='m1', reply=lambda *a: (_ for _ in ()).throw(RuntimeError('boom')))
        msgs = [dict(role='system', content='sys'), dict(role='user', content='hi')]

        # 1. checkpoint() raises inside launch() -> inflight_calls must roll back to 0.
        with patch.object(mode, 'checkpoint', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                mode.launch([seat], msgs)
        self.assertEqual(mode.inflight_calls, 0)

        # 2. asyncio.create_task() raises inside launch() -> inflight_calls must roll back to 0.
        def fail_create_task(coro):
            coro.close()
            raise RuntimeError('loop error')

        with patch('server.work_mode.asyncio.create_task', side_effect=fail_create_task):
            with self.assertRaises(RuntimeError):
                mode.launch([seat], msgs)
        self.assertEqual(mode.inflight_calls, 0)

        # 3. Cancelled before run_in_executor -> slot released and seat.reply not invoked.
        called = False

        def never_call(*args):
            nonlocal called
            called = True

        seat_early = SimpleNamespace(id='s1', model='m1', reply=never_call)
        mode.launch([seat_early], msgs)
        mode.stop.set()
        await asyncio.gather(*tuple(mode.runners))
        self.assertFalse(called)
        self.assertEqual(mode.inflight_calls, 0)

        # 4. seat.reply raises unexpected RuntimeError -> slot released.
        mode.launch([seat], msgs)
        await asyncio.gather(*tuple(mode.runners))
        self.assertEqual(mode.inflight_calls, 0)

        # 5. run_in_executor raises RuntimeError -> slot released.
        loop = asyncio.get_running_loop()
        with patch.object(loop, 'run_in_executor', side_effect=RuntimeError('executor broken')):
            mode.launch([seat], msgs)
            await asyncio.gather(*tuple(mode.runners))
        self.assertEqual(mode.inflight_calls, 0)

    async def test_reapplied_delete_can_be_undone_after_reopening_thread(self):
        original = b'\xef\xbb\xbfsynthetic note\r\n'
        self.doc.write_bytes(original)
        self.proposed_changes = [dict(path='note.md', text=None, delete=True)]
        self.release.set()
        job = await self.finish((await self.post('run', dict(self.params, models=self.routes[:1])))['id'])
        self.assertEqual(job['status'], 'completed')
        change, = job['changes']
        self.assertTrue(change['delete'])
        self.assertIs(change['applied'], False)
        self.assertEqual(self.doc.read_bytes(), original)
        request = dict(workspace_id=self.workspace, job_id=job['id'], change_id=change['id'])

        applied = await self.post('apply', request)
        self.assertIs(applied['changes'][0]['applied'], True)
        self.assertFalse(self.doc.exists())

        undone = await self.post('undo', request)
        self.assertIs(undone['changes'][0]['applied'], False)
        self.assertEqual(self.doc.read_bytes(), original)

        reapplied = await self.post('apply', request)
        self.assertIs(reapplied['changes'][0]['applied'], True)
        self.assertFalse(self.doc.exists())

        fresh = await self.post('new', dict(workspace_id=self.workspace))
        self.assertIsNone(fresh['job'])
        reopened = await self.post('open', dict(workspace_id=self.workspace, thread_id=job['thread_id']))
        self.assertTrue(reopened['job']['restored'])
        saved_change, = reopened['job']['changes']
        self.assertEqual(saved_change['id'], change['id'])
        self.assertIs(saved_change['applied'], True)

        undone_again = await self.post('undo', request)
        self.assertIs(undone_again['changes'][0]['applied'], False)
        self.assertEqual(self.doc.read_bytes(), original)

    async def test_archive_and_delete_threads_keep_project_files_and_reject_running(self):
        self.release.set()
        first = await self.finish((await self.post('run', self.params))['id'])
        # Apply a proposed change to create a real deliverable in the project directory.
        change_id = first['changes'][0]['id']
        await self.post('apply', dict(workspace_id=self.workspace, job_id=first['id'], change_id=change_id))
        applied_text = (self.root / 'note.md').read_text(encoding='utf-8')
        await self.post('pin', dict(workspace_id=self.workspace, thread_id=first['thread_id'], pinned=True))

        # Start a second thread and keep it running to verify 409 rejection.
        await self.post('new', dict(workspace_id=self.workspace))
        self.release.clear()
        running = await self.post('run', dict(self.params, client_id=uuid.uuid4().hex, task='Active task'))
        try:
            await self.post('archive', dict(workspace_id=self.workspace, thread_id=first['thread_id'], archived=True), 409)
            await self.post('delete', dict(workspace_id=self.workspace, thread_id=first['thread_id']), 409)
        finally:
            self.release.set()
        await self.finish(running['id'])

        # Validation errors.
        await self.post('archive', dict(workspace_id=self.workspace, thread_id=first['thread_id'], archived='yes'), 400)
        await self.post('archive', dict(workspace_id=self.workspace, thread_id='bad', archived=True), 400)
        await self.post('archive', dict(workspace_id=self.workspace, thread_id=uuid.uuid4().hex, archived=True), 404)
        await self.post('delete', dict(workspace_id=self.workspace, thread_id='bad'), 400)
        await self.post('delete', dict(workspace_id=self.workspace, thread_id=uuid.uuid4().hex), 404)
        await self.post('delete', dict(workspace_id='stale', thread_id=first['thread_id']), 409)

        # Archive the current (running->completed) thread: switches to new thread, stays in index as archived.
        after_archive = await self.post('archive', dict(workspace_id=self.workspace, thread_id=running['thread_id'], archived=True))
        self.assertIsNone(after_archive['job'])
        threads = {row['id']: row for row in (await self.get('threads?workspace_id=' + self.workspace))['threads']}
        self.assertTrue(threads[running['thread_id']].get('archived'))
        # Unarchive it.
        await self.post('archive', dict(workspace_id=self.workspace, thread_id=running['thread_id'], archived=False))
        threads = {row['id']: row for row in (await self.get('threads?workspace_id=' + self.workspace))['threads']}
        self.assertFalse(threads[running['thread_id']].get('archived', False))

        # Open first thread (which wrote note.md and is pinned), then delete it.
        await self.post('open', dict(workspace_id=self.workspace, thread_id=first['thread_id']))
        after_delete = await self.post('delete', dict(workspace_id=self.workspace, thread_id=first['thread_id']))
        self.assertIsNone(after_delete['job'])
        threads = {row['id']: row for row in (await self.get('threads?workspace_id=' + self.workspace))['threads']}
        self.assertNotIn(first['thread_id'], threads)
        # Project file MUST NOT be deleted or modified!
        self.assertEqual((self.root / 'note.md').read_text(encoding='utf-8'), applied_text)
        # Pin was cleared.
        project_id = (await self.get('status'))['workspace']['project_id']
        if os.name == 'nt':
            self.assertNotIn(first['thread_id'], WorkProjects(self.root.parent).records()[project_id]['pins'])
        else:
            proj_rows = {p['id']: p for p in (await self.get('projects'))['projects']}
            self.assertIn(project_id, proj_rows)
            self.assertFalse(any(t['id'] == first['thread_id'] and t.get('pinned') for t in proj_rows[project_id]['threads']))
            self.assertNotIn(project_id, WorkProjects(self.root.parent).records())

    async def test_sending_in_archived_work_thread_auto_unarchives(self):
        self.release.set()
        first = await self.finish((await self.post('run', self.params))['id'])
        tid = first['thread_id']
        await self.post('archive', dict(workspace_id=self.workspace, thread_id=tid, archived=True))
        threads = {row['id']: row for row in (await self.get('threads?workspace_id=' + self.workspace))['threads']}
        self.assertTrue(threads[tid].get('archived'))
        await self.post('open', dict(workspace_id=self.workspace, thread_id=tid))
        follow_up = await self.finish((await self.post('run', dict(
            self.params, client_id=uuid.uuid4().hex, task='Follow up in archived thread')))['id'])
        self.assertEqual(follow_up['thread_id'], tid)
        threads = {row['id']: row for row in (await self.get('threads?workspace_id=' + self.workspace))['threads']}
        self.assertFalse(threads[tid].get('archived', False))

    async def test_auto_summary_validation_and_disabled_matches_legacy(self):
        self.release.set()
        await self.post('run', dict(self.params, client_id=uuid.uuid4().hex, summary_model='codex/not-selected'), 400)
        await self.post('run', dict(self.params, client_id=uuid.uuid4().hex, auto_summary='yes'), 400)
        await self.post('run', dict(self.params, client_id=uuid.uuid4().hex, auto_rounds=4), 400)
        await self.post('run', dict(self.params, client_id=uuid.uuid4().hex, auto_rounds=-1), 400)
        await self.post('run', dict(self.params, client_id=uuid.uuid4().hex, auto_rounds=True), 400)
        job = await self.finish((await self.post('run', dict(
            self.params, client_id=uuid.uuid4().hex, auto_summary=False,
            summary_model=self.params['models'][1], auto_rounds=1)))['id'])
        self.assertIsNotNone(job['decision'])
        self.assertIsNone(job.get('conclusion'))
        self.assertEqual(len(self.requests), 2)

    async def test_auto_summary_with_specified_model_and_auto_rounds(self):
        self.release.set()
        target_model = self.params['models'][1]
        started = await self.post('run', dict(
            self.params, client_id=uuid.uuid4().hex, auto_summary=True,
            summary_model=target_model, auto_rounds=1))
        job = await self.finish(started['id'])
        self.assertEqual(job['status'], 'completed')
        self.assertIsNone(job['decision'])
        self.assertEqual(job['conclusion']['model'], target_model)
        self.assertNotIn('fallback_from', job['conclusion'])
        # 2 proposal + 2 discussion (1 round) + 1 synthesis = 5 calls.
        self.assertEqual(len(self.requests), 5)
        self.assertEqual(self.requests[-1][1]['model'], target_model.split('/')[-1])

    async def test_auto_summary_fallback_when_summary_model_fails(self):
        self.release.set()
        target_model = self.params['models'][1]
        first_model = self.params['models'][0]
        self.fail_synthesis_seat = 'b'
        started = await self.post('run', dict(
            self.params, client_id=uuid.uuid4().hex, auto_summary=True,
            summary_model=target_model, auto_rounds=0))
        job = await self.finish(started['id'])
        self.assertEqual(job['status'], 'partial')
        self.assertIsNone(job['decision'])
        self.assertEqual(job['conclusion']['model'], first_model)
        self.assertEqual(job['conclusion']['fallback_from'], target_model)

    async def test_auto_summary_stops_for_question_or_member_failure(self):
        self.release.set()
        self.ask_initial = True
        job = await self.finish((await self.post('run', dict(
            self.params, client_id=uuid.uuid4().hex, auto_summary=True, auto_rounds=1)))['id'])
        self.assertIsNotNone(job['decision'])
        self.assertEqual(len(job['decision']['questions']), 1)
        self.assertIsNone(job.get('conclusion'))
        self.assertEqual(len(self.requests), 2)

        # Member failure during proposal also stops and prompts user.
        self.ask_initial = False
        self.malformed = True
        await self.post('new', dict(workspace_id=self.workspace))
        failed_job = await self.finish((await self.post('run', dict(
            self.params, client_id=uuid.uuid4().hex,
            auto_summary=True, summary_model=self.params['models'][1], auto_rounds=0)))['id'])
        self.assertIsNone(failed_job.get('conclusion'))
        self.assertEqual(failed_job['status'], 'partial')
