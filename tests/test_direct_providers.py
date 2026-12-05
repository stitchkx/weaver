import asyncio
import http.client
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aiohttp import CookieJar, web
from aiohttp.test_utils import TestClient, TestServer

from agent_roundtable.seats import SeatError
from server.local import create_app
from server.providers import Providers


class DirectProviderTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.client = TestClient(TestServer(create_app('127.0.0.1:8000', 'boot', self.directory)),
                                 cookie_jar=CookieJar(unsafe=True), headers={
                                     'Host': '127.0.0.1:8000', 'Origin': 'http://127.0.0.1:8000'})
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.assertEqual((await self.client.get('/api/providers')).status, 401)
        await self.client.post('/api/session', json={'token': 'boot'})
        self.calls = []
        self.reply_mode = 'ok'
        async def upstream(req):
            body = await req.read()
            self.calls.append((req.path, dict(req.headers), json.loads(body) if body else None))
            if self.reply_mode == 'redirect':
                return web.Response(status=307, headers={'Location': '/trap'})
            if self.reply_mode == 'fail':
                return web.Response(status=401, text='private-token-a')
            if req.path == '/v1/models':
                return web.json_response({'data': [
                    {'id': 'org/manual'}, {'id': 'org/manual'}, {'id': 'has spaces'},
                    {'id': 'org/private-token-a'}, {'id': 7},
                ], 'metadata': 'private-token-a'})
            if req.path == '/v1/responses':
                return web.json_response({'status': 'completed', 'output': [
                    {'type': 'reasoning'}, {'type': 'message', 'role': 'assistant', 'content': [
                        {'type': 'output_text', 'text': 'Responses reply'}]}],
                    'usage': {'input_tokens': 10, 'output_tokens': 3}})
            if req.path == '/v1/messages':
                return web.json_response({'content': [{'type': 'text', 'text': 'Anthropic reply'}],
                                          'usage': {'input_tokens': 8, 'output_tokens': 2,
                                                    'cache_creation_input_tokens': 10, 'cache_read_input_tokens': 100}})
            return web.json_response({'choices': [{'message': {'content': 'OpenAI reply'}}]})
        gateway = web.Application()
        gateway.router.add_route('*', '/{path:.*}', upstream)
        self.upstream = TestServer(gateway)
        await self.upstream.start_server()
        self.addAsyncCleanup(self.upstream.close)
        self.address = str(self.upstream.make_url('/v1'))
        self.settings = dict(topic='test', mode='round', room_tokens=50000, reply_tokens=100,
                             context_tokens=2000, converge_at=0.8, max_rounds=1, blind=False)

    async def register(self, protocol, key, models):
        data = dict(name=protocol, protocol=protocol, base_url=self.address, models=models,
                    enabled=True, api_key=key)
        response = await self.client.post('/api/providers', json=data)
        self.assertEqual(response.status, 200, await response.text())
        self.assertNotIn(key, await response.text())
        return '/api/providers/' + (await response.json())['provider']['id']

    async def test_discovery_binding_and_key_storage(self):
        url = await self.register('openai', 'private-token-a', [])
        self.assertFalse(self.calls)
        self.assertEqual(await (await self.client.post(url+'/discover')).json(), {'models': ['org/manual']})
        self.assertEqual(self.calls[-1][2], None)
        self.assertTrue((await (await self.client.post(url+'/test')).json())['ok'])
        self.assertEqual(self.calls[-1][0], '/v1/models')
        self.reply_mode = 'redirect'
        self.assertEqual((await self.client.post(url+'/discover')).status, 502)
        self.assertFalse(any(req[0] == '/trap' for req in self.calls))
        for address in ('https://other.example', 'http://public.example/v1', 'https://x:y@example.com'):
            self.assertEqual((await self.client.put(url, json={'base_url': address})).status, 400)
        response = await self.client.put(url, json={'models': ['org/manual']})
        self.assertTrue((await response.json())['provider']['has_key'])
        self.reply_mode = 'fail'
        failed = await (await self.client.post(url+'/test')).json()
        self.assertFalse(failed['ok'])
        self.assertNotIn('private-token-a', str(failed))
        config = Providers(self.directory)
        if config.storage == 'windows-dpapi':
            self.assertEqual(config.resolve(url.rsplit('/', 1)[1], probe=True)[3], 'private-token-a')
        self.assertNotIn('private-token-a', config.path.read_text())
        self.assertEqual(await (await self.client.get('/api/preferences')).json(), {})
        self.assertEqual((await self.client.delete(url)).status, 200)
        self.assertEqual((await (await self.client.get('/api/providers')).json())['providers'], [])

    async def test_draft_discovery_uses_request_credentials_and_does_not_save(self):
        route = '/api/providers/discover'
        key = 'private-token-a'
        draft = {'protocol': 'anthropic', 'base_url': self.address + '/', 'api_key': key}
        response = await self.client.post(route, json=draft)
        self.assertEqual(response.status, 200, await response.text())
        self.assertEqual(await response.json(), {'models': ['org/manual']})
        path, headers, payload = self.calls.pop()
        self.assertEqual(path, '/v1/models')
        self.assertEqual(headers['x-api-key'], key)
        self.assertEqual(headers['anthropic-version'], '2023-06-01')
        self.assertNotIn('Authorization', headers)
        self.assertIsNone(payload)

        for invalid in ({'base_url': self.address + '?key=' + key},
                        {'base_url': self.address + '/' + key},
                        {'base_url': 'http://public.example/v1'},
                        {'base_url': f'https://user:{key}@example.invalid/v1'},
                        {'protocol': 'unknown'}, {'api_key': ''}, {'api_key': key + '\r\n'},
                        {'api_key': None}, {'name': 'unexpected'}):
            with self.subTest(invalid=invalid):
                response = await self.client.post(route, json={**draft, **invalid})
                self.assertEqual(response.status, 400)
                self.assertNotIn(key, await response.text())
        self.assertFalse(self.calls)

        for mode in ('fail', 'redirect'):
            self.reply_mode = mode
            response = await self.client.post(route, json={**draft, 'protocol': 'responses'})
            self.assertEqual(response.status, 502)
            self.assertNotIn(key, await response.text())
        self.assertEqual([path for path, _, _ in self.calls], ['/v1/models', '/v1/models'])
        self.assertTrue(all(headers['Authorization'] == 'Bearer ' + key for _, headers, _ in self.calls))
        self.assertEqual((await (await self.client.get('/api/providers')).json())['providers'], [])
        self.assertFalse((self.directory / 'providers.json').exists())
        with patch('server.local.gateway_json', return_value={'data': []}):
            self.assertEqual((await (await self.client.get('/api/diagnostics')).json())['recentCalls'], [])

    async def test_minimax_subscription_rejects_non_plan_keys(self):
        urls = ('https://api.minimax.cn/v1', 'https://api.minimax.io/v1',
                'https://api.minimax.io:443/v1', 'https://API.MINIMAX.IO/v1/')
        for url in urls:
            data = dict(name='MiniMax M Plan', protocol='openai', base_url=url,
                        models=['MiniMax-M3.1-Flash'], enabled=True, source='subscription')
            ordinary_key = 'pay-as-you-go-fixture'
            bad = await self.client.post('/api/providers', json={**data, 'api_key': ordinary_key})
            self.assertEqual(bad.status, 400)
            self.assertNotIn(ordinary_key, await bad.text())
            plan_key = 'sk-' + 'cp-' + 'fixture-test-only'
            saved = await self.client.post('/api/providers', json={**data, 'api_key': plan_key})
            self.assertEqual(saved.status, 200)
            pid = (await saved.json())['provider']['id']
            rotation = await self.client.put('/api/providers/' + pid, json={'api_key': ordinary_key})
            self.assertEqual(rotation.status, 400)
        self.assertFalse(self.calls)

    async def test_opencode_go_session_header_is_stable_per_room_and_provider(self):
        from server.direct import DirectSeat

        def loopback(hostname, port, timeout):
            self.assertIn(hostname, ('opencode.ai', 'other.example'))
            return http.client.HTTPConnection('127.0.0.1', self.upstream.port, timeout=timeout)

        registry = Providers(self.directory)
        options = dict(name='OpenCode Go', protocol='openai', models=['kimi-k3'], enabled=True,
                       source='subscription', api_key='opencode-fixture')
        url = 'https://opencode.ai/inference/go/openai/v1'
        ids = [registry.save({**options, 'base_url': host})['id'] for host in
               (url, url, 'https://other.example/inference/go/openai/v1')]
        room_ids = ('room-one', 'room-one', 'room-two', 'room-one', 'room-one')
        with patch('server.direct.http.client.HTTPSConnection', loopback):
            for room, pid in zip(room_ids, [ids[0], ids[0], ids[0], ids[1], ids[2]]):
                seat = DirectSeat(id='s1', label='Kimi', owner='local', model=f'direct/{pid}/kimi-k3',
                                  room_id=room, providers=registry)
                await asyncio.to_thread(seat.reply, [{'role': 'user', 'content': 'Reply OK.'}], 32)
        sessions = [headers.get('x-opencode-session') for _, headers, _ in self.calls]
        self.assertTrue(sessions[0])
        self.assertEqual(sessions[0], sessions[1])
        self.assertEqual(len(set(sessions[1:4])), 3)
        self.assertIsNone(sessions[4])
        self.assertTrue(all('room-' not in value for value in sessions[:4]))

    def test_opencode_discovery_filters_non_chat_and_unavailable_free_models(self):
        from server.direct import discovered_models

        entries = [dict(id='chat', type='chat', go={'monthly_usage': {'go': 10}}),
                   dict(id='embedding', type='embedding'), dict(id='decision', type='decision'),
                   dict(id='free', type='chat', go={'monthly_usage': None})]
        with patch('server.direct.request_json', return_value={'data': entries}):
            key = 'fixture-open-code'
            opencode = ('openai', 'https://OpenCode.ai:443/inference/go/openai/v1', None, key)
            self.assertEqual(discovered_models(opencode), ['chat'])
            relay = ('openai', self.address, None, key)
            self.assertEqual(discovered_models(relay), ['chat', 'embedding', 'decision', 'free'])

    async def test_responses_only_relay_without_magpie(self):
        url = await self.register('responses', 'private-token-a', ['org/manual'])
        result = await (await self.client.post(url + '/test')).json()
        self.assertTrue(result['ok'], result)
        path, headers, payload = self.calls.pop()
        self.assertEqual(path, '/v1/responses')
        self.assertEqual(headers['Authorization'], 'Bearer private-token-a')
        self.assertEqual(payload, {'model': 'org/manual', 'input': [{'role': 'user', 'content': 'Reply OK.'}],
                                   'max_output_tokens': 32, 'store': False})
        recent = (await (await self.client.get('/api/diagnostics')).json())['recentCalls']
        self.assertEqual(recent[-1]['usage'], {'inputTokens': 10, 'outputTokens': 3})

    def test_responses_reasoning_only_usage(self):
        from server.direct import complete
        response = {'status': 'incomplete', 'output': [{'type': 'reasoning'}],
                    'usage': {'input_tokens': 41, 'output_tokens': 96}}
        with patch('server.direct.request_json', return_value=response):
            reply = complete(('responses', self.address, 'model', 'test-secret'), [], 96)
        self.assertIn('未返回可见正文', reply.text)
        self.assertEqual((reply.tokens_in, reply.tokens_out), (41, 96))

    async def test_direct_and_mixed_room_routing(self):
        a = await self.register('openai', 'private-token-a', ['org/manual'])
        b = await self.register('anthropic', 'private-token-b', ['org/manual'])
        with patch('server.local.gateway_json', side_effect=SeatError('offline')) as offline:
            models = (await (await self.client.get('/api/models')).json())['models']
            self.assertEqual(len(set(models)), 2)
            offline.reset_mock()
            self.assertEqual((await self.client.post('/api/preview', json=dict(self.settings, models=models))).status, 200)
            created = await self.client.post('/api/rooms', json=dict(self.settings, models=models))
            room = '/api/rooms/' + (await created.json())['id']
            state = await (await self.client.post(room+'/post', json={'text': 'go'})).json()
            self.assertEqual(state['phase'], 'closed')
            self.assertEqual([s['display_name'] for s in state['seats']], ['manual 1号', 'manual 2号'])
            anthropic_seat = next(s for s in state['seats'] if b.rsplit('/', 1)[1] in s['model'])
            self.assertEqual(anthropic_seat['spent'], 240)  # Discussion and final each consumed 120 tokens.
            self.assertNotIn('private-token', str(state))
            offline.assert_not_called()
            rows = (await (await self.client.get('/api/diagnostics')).json())['recentCalls']
            self.assertEqual([r['model'] for r in rows], ['org/manual'] * 4)
            self.assertTrue(all(r['pathKind'] == 'direct' and r['success'] for r in rows))
            self.assertEqual([r['usage'] for r in rows].count({'inputTokens': 118, 'outputTokens': 2}), 2)
            self.assertEqual([r['usage'] for r in rows].count(None), 2)
        self.assertEqual(len(self.calls), 4)
        for path, headers, payload in self.calls:
            self.assertNotIn('tools', payload)
            self.assertEqual(payload['model'], 'org/manual')
            if path == '/v1/messages':
                self.assertEqual(headers['x-api-key'], 'private-token-b')
                self.assertNotIn('Authorization', headers)
                self.assertTrue(payload['system'])
            else:
                self.assertEqual(path, '/v1/chat/completions')
                self.assertEqual(headers['Authorization'], 'Bearer private-token-a')
                self.assertNotIn('x-api-key', headers)
        self.reply_mode = 'fail'
        count = len(self.calls)
        with patch('server.local.gateway_json') as magpie_fallback:
            failed = await (await self.client.post(b+'/test')).json()
            self.assertFalse(failed['ok'])
            magpie_fallback.assert_not_called()
        with patch('server.local.gateway_json', return_value={'data': []}):
            diagnostics = await (await self.client.get('/api/diagnostics')).json()
        failed_call = diagnostics['recentCalls'][0]
        self.assertFalse(failed_call['success'])
        self.assertIsNone(failed_call['usage'])
        for private in ('private-token', self.address, 'Anthropic reply', 'OpenAI reply', 'Reply OK.'):
            self.assertNotIn(private, str(diagnostics))
        self.assertEqual(len(self.calls), count + 1)
        self.assertEqual(self.calls[-1][1]['x-api-key'], 'private-token-b')
        self.reply_mode = 'ok'
        def magpie(method, path, payload=None):
            if method == 'GET':
                return {'data': [{'id': 'codex/gpt-test'}]}
            self.assertEqual(payload['model'], 'codex/gpt-test')
            return {'choices': [{'message': {'content': 'Magpie reply'}}]}
        with patch('server.local.gateway_json', side_effect=magpie):
            mixed = ['codex/gpt-test', models[0]]
            created = await self.client.post('/api/rooms', json=dict(self.settings, models=mixed))
            room = '/api/rooms/' + (await created.json())['id']
            # Existing seats must re-check revocation at call time.
            await self.client.put(a, json={'enabled': False})
            count = len(self.calls)
            state = await (await self.client.post(room+'/post', json={'text': 'go'})).json()
            self.assertEqual(len(self.calls), count)
            self.assertIn('Magpie reply', str(state))
            self.assertEqual((await (await self.client.get('/api/models')).json())['models'], [mixed[0], models[1]])
        await self.client.delete(b)

    async def test_exact_base_and_official_openai_token_limit(self):
        url = await self.register('openai', 'private-token-a', ['gpt-6'])
        base = str(self.upstream.make_url('/'))
        changed = await self.client.put(url, json={'base_url': base, 'api_key': 'replacement-token'})
        self.assertEqual(changed.status, 200)
        self.assertTrue((await (await self.client.post(url+'/test')).json())['ok'])
        self.assertEqual(self.calls[-1][0], '/chat/completions')
        self.assertEqual(self.calls[-1][1]['Authorization'], 'Bearer replacement-token')
        await self.client.put(url, json={'base_url': 'https://api.openai.com/v1', 'api_key': 'another-token'})
        with patch('server.direct.request_json', return_value={'choices': [{'message': {'content': 'OK'}}]}) as call:
            self.assertTrue((await (await self.client.post(url+'/test')).json())['ok'])
            self.assertEqual(call.call_args.args[3]['max_completion_tokens'], 32)
            self.assertNotIn('max_tokens', call.call_args.args[3])
        bad = await self.client.put('/api/preferences', json={'nested': [{'api_key': 'another-token'}]})
        self.assertEqual(bad.status, 400)
        self.assertEqual(await (await self.client.get('/api/preferences')).json(), {})

    def test_memory_only_restart(self):
        registry = Providers(self.directory)
        registry.storage = 'memory-only'
        registry.save(dict(protocol='openai', name='Local', base_url=self.address, models=['m'], enabled=True,
                           api_key='memory-secret'))
        self.assertEqual(len(registry.routes()), 1)
        restarted = Providers(self.directory)
        restarted.storage = 'memory-only'
        self.assertEqual(restarted.routes(), [])
        self.assertFalse(restarted.listing()['providers'][0]['has_key'])
        self.assertNotIn('memory-secret', registry.path.read_text())
