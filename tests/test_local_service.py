import asyncio
from datetime import datetime
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from aiohttp import CookieJar, WSServerHandshakeError
from aiohttp.test_utils import TestClient, TestServer

from server.local import create_app


class LocalServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.model = 'codex/gpt-test'
        self.config = dict(topic='CSV check', models=[self.model] * 3, room_tokens=50000,
                           reply_tokens=160, context_tokens=800, converge_at=0.8,
                           max_rounds=1, blind=False)
        app = create_app('127.0.0.1:9000', 'test-bootstrap', Path(tmp.name))
        self.client = TestClient(TestServer(app), cookie_jar=CookieJar(unsafe=True),
                                 headers={'Host': '127.0.0.1:9000', 'Origin': 'http://127.0.0.1:9000'})
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.calls = []

        def gateway(method, path, payload=None):
            if method == 'GET':
                return {'data': [{'id': self.model}]}
            self.assertEqual(path, '/v1/chat/completions')
            self.assertNotIn('tools', payload)
            self.assertEqual(payload['tool_choice'], 'none')
            self.assertEqual(payload['max_completion_tokens'], 160)
            self.calls.append(payload)
            return {'choices': [{'message': {'content': 'Checked CSV.'}}],
                    'usage': {'prompt_tokens': 100, 'completion_tokens': 3}, 'model': self.model}

        mock = patch('server.local.gateway_json', side_effect=gateway)
        mock.start()
        self.addCleanup(mock.stop)

    async def authorize(self):
        response = await self.client.post('/api/session', json={'token': 'test-bootstrap'})
        self.assertEqual(response.status, 200)

    async def test_session_and_origin(self):
        self.assertEqual((await self.client.get('/api/rooms')).status, 401)
        await self.authorize()
        self.assertEqual((await self.client.post('/api/session', json={'token': 'test-bootstrap'})).status, 401)
        with self.assertRaises(WSServerHandshakeError) as rejected:
            await self.client.ws_connect('/ws', headers={'Origin': 'https://example.com'})
        self.assertEqual(rejected.exception.status, 403)
        async with self.client.ws_connect('/ws') as ws:
            self.assertFalse(ws.closed)

    async def test_diagnostics_guard_and_supported_catalog(self):
        url = '/api/diagnostics'
        self.assertEqual((await self.client.get(url)).status, 401)
        await self.authorize()
        self.assertEqual((await self.client.get(url, headers={'Host': 'other'})).status, 403)
        for data, status, models in [
            ({'data': [{'id': self.model}] * 2 + [{'id': 'https://secret.example'}]}, 'ready', [self.model]),
            ({'data': [{'id': 'unsupported'}]}, 'empty', []),
            ({'data': []}, 'empty', []),
            ({'error': 'private error'}, 'unavailable', []),
        ]:
            with self.subTest(status=status), patch('server.local.gateway_json', return_value=data) as gateway:
                response = await self.client.get(url)
                self.assertEqual(response.status, 200)
                self.assertEqual(await response.json(), {'recentCalls': [], 'gateway': {
                    'address': 'http://127.0.0.1:3425/v1', 'reachable': True,
                    'catalogStatus': status, 'models': models}})
                gateway.assert_called_once_with('GET', '/v1/models')

    async def test_preferences_require_owner_and_valid_small_object(self):
        endpoint = '/api/preferences'
        self.assertEqual((await self.client.get(endpoint)).status, 401)
        await self.authorize()
        settings = {'theme': 'dark', 'avatars': {'s1': '🐈'}}
        self.assertEqual((await self.client.put(endpoint, json=settings)).status, 200)
        self.assertEqual((await self.client.put(endpoint, json=[])).status, 400)
        self.assertEqual((await self.client.put(endpoint, json={'bad': 'z'*50000})).status, 413)
        self.assertEqual(await (await self.client.get(endpoint)).json(), settings)

    async def test_preview_round_export_and_controls(self):
        await self.authorize()
        preview = await self.client.post('/api/preview', json=self.config)
        self.assertEqual((await preview.json())['seat_count'], 3)
        self.assertEqual(self.calls, [])
        created = await self.client.post('/api/rooms', json=dict(self.config, mode='round'))
        url = '/api/rooms/' + (await created.json())['id']
        async def post(text):
            response = await self.client.post(url + '/post', json={'text': text})
            self.assertEqual(response.status, 200, await response.text())
            return await response.json()
        self.assertEqual((await self.client.post(url+'/post', json={'text': 'hello','user':'other'})).status, 400)
        await post('/静音 s1')
        await post('/解除静音 s1')
        self.assertEqual((await post('/席位额度 s1 5000'))['seats'][0]['cap'], 5000)
        state = await post('start')
        self.assertEqual(state['phase'], 'closed')
        self.assertEqual(len(self.calls), 6)
        rows = (await (await self.client.get('/api/diagnostics')).json())['recentCalls']
        self.assertEqual(len(rows), 6)
        for row in rows:
            self.assertGreaterEqual(row['durationMs'], 0)
            self.assertIsNotNone(datetime.fromisoformat(row['timestamp']).tzinfo)
            self.assertEqual(row, {'timestamp': row['timestamp'], 'durationMs': row['durationMs'],
                                   'pathKind': 'magpie', 'model': self.model, 'success': True,
                                   'usage': {'inputTokens': 100, 'outputTokens': 3}})
        self.assertEqual(state['spent'], 618)
        self.assertEqual(sum(m['tag'] == 'final' for m in state['messages']), 3)
        exported = await self.client.get(url + '/export')
        self.assertIn('filename="weaver-', exported.headers['Content-Disposition'])
        self.assertIn('Checked CSV.', await exported.text())
        self.assertEqual((await post('/续 3000'))['limit'], 53000)

    async def test_default_chat_replies_from_all_three_seats(self):
        await self.authorize()
        created = await self.client.post('/api/rooms', json=self.config)
        url = '/api/rooms/' + (await created.json())['id']
        await self.client.post(url + '/post', json={'text': 'Compare options'})
        for _ in range(100):
            state = await (await self.client.get(url)).json()
            if not state['thinking']:
                break
            await asyncio.sleep(.02)
        replies = [m for m in state['messages'] if m['kind'] == 'ai']
        self.assertEqual([m['author'] for m in replies], [s['label'] for s in state['seats']])
        self.assertEqual([m['text'] for m in replies], ['Checked CSV.'] * 3)
        self.assertEqual(state['spent'], 309)
        for index, call in enumerate(self.calls):
            history = str(call['messages'][1:])
            self.assertIn('Compare options', history)
            self.assertEqual(history.count('Checked CSV.'), index)

    async def test_chat_summary_and_controls_through_api(self):
        await self.authorize()
        created = await self.client.post('/api/rooms', json=self.config)
        url = '/api/rooms/' + (await created.json())['id']

        async def post(text):
            response = await self.client.post(url + '/post', json={'text': text})
            self.assertEqual(response.status, 200)
            return await response.json()

        self.assertTrue((await post('/pause'))['chat_paused'])
        self.assertEqual((await post('/style detailed'))['chat_style'], 'detailed')
        self.assertEqual((await post('/mode review'))['chat_mode'], 'review')
        self.assertEqual((await post('/pace 2'))['chat_pace'], 2)
        await post('Check dates first')
        await post('Then verify totals')
        self.assertFalse(self.calls)
        with patch('server.local.gateway_json', return_value={
                'choices': [{'message': {'content': 'Check dates [1] and totals [2].'}}]}) as gateway:
            await post('/summary')
            for _ in range(100):
                state = await (await self.client.get(url)).json()
                if not state['thinking']:
                    break
                await asyncio.sleep(.02)
            self.assertEqual(gateway.call_count, 1)
            self.assertEqual(gateway.call_args.args[2]['tool_choice'], 'none')
            visible = [m for m in state['messages'] if m['kind'] in ('human', 'ai')]
            self.assertEqual([m.get('source_number') for m in visible], [1, 2, None])
            self.assertEqual(visible[-1]['tag'], 'summary')
            self.assertTrue(state['chat_paused'])
        self.assertFalse((await post('/resume'))['chat_paused'])

    async def test_chat_interruption_incremental_reads_and_resume(self):
        await self.authorize()
        created = await self.client.post('/api/rooms', json=dict(self.config, max_rounds=4))
        url = '/api/rooms/' + (await created.json())['id']
        entered = [threading.Event() for _ in range(4)]
        release = [threading.Event() for _ in entered]
        contexts = []
        replies = ['obsolete', 'Ask @s3 about apples [WAIT]', 'Apples are ripe. [WAIT]', '[PASS]']

        def gateway(method, path, payload):
            i = len(contexts)
            contexts.append(payload['messages'])
            entered[i].set()
            if not release[i].wait(5):
                raise AssertionError('test gateway timed out')
            return {'choices': [{'message': {'content': replies[i]}}],
                    'usage': {'prompt_tokens': 9, 'completion_tokens': 3}}

        async def post(text):
            response = await asyncio.wait_for(self.client.post(url + '/post', json={'text': text}), 2)
            self.assertEqual(response.status, 200)
            return await response.json()

        async def idle():
            for _ in range(100):
                state = await (await self.client.get(url)).json()
                if not state['thinking']:
                    return state
                await asyncio.sleep(.02)
            self.fail('chat never paused')

        with patch('server.local.gateway_json', side_effect=gateway):
            try:
                state = await post('@s2 first question')
                self.assertEqual(state['mode'], 'chat')
                self.assertEqual(state['thinking'], state['seats'][1]['label'])
                self.assertTrue(await asyncio.to_thread(entered[0].wait, 2))
                state = await post('@s1 @s3 correction')
                self.assertEqual(state['messages'][-1]['text'], '@s1 @s3 correction')
                self.assertEqual(await (await self.client.get(url)).json(), state)
                release[0].set()
                self.assertTrue(await asyncio.to_thread(entered[1].wait, 2))
                self.assertIn('@s1 @s3 correction', contexts[1][-1]['content'])
                release[1].set()
                self.assertTrue(await asyncio.to_thread(entered[2].wait, 2))
                state = await (await self.client.get(url)).json()
                invitation = 'Ask @s3 about apples'
                self.assertEqual(state['messages'][-1]['text'], invitation)
                self.assertEqual(state['thinking'], state['seats'][2]['label'])
                self.assertIn(invitation, contexts[2][-1]['content'])
                release[2].set()
                state = await idle()
                self.assertEqual([m['text'] for m in state['messages'] if m['kind'] == 'ai'],
                                 [invitation, 'Apples are ripe.'])
                self.assertEqual(state['phase'], 'open')
                self.assertEqual(state['spent'], 36)
                self.assertTrue((await post('@s1 continue'))['thinking'])
                release[3].set()
                state = await idle()
                self.assertEqual(state['spent'], 48)
                self.assertEqual(state['messages'][-1]['tag'], 'pass')
            finally:
                for event in release:
                    event.set()

    async def test_chat_validates_mode_and_supports_open_routes(self):
        await self.authorize()
        response = await self.client.post('/api/preview', json=dict(self.config, mode='chat', models=['qwen-cn/qwen-test']))
        self.assertEqual(response.status, 200)
        for settings in [dict(mode='unknown'), dict(mode='chat', blind=True)]:
            response = await self.client.post('/api/rooms', json=dict(self.config, **settings))
            self.assertEqual(response.status, 400)

    async def test_post_idempotency(self):
        await self.authorize()
        created = await self.client.post('/api/rooms', json=dict(self.config, mode='chat'))
        url = '/api/rooms/' + (await created.json())['id'] + '/post'
        payload = {'text': '@s1 hello', 'client_id': 'ab' * 16}
        responses = await asyncio.gather(*(self.client.post(url, json=payload) for _ in range(4)))
        for response in responses:
            state = await response.json()
            self.assertEqual(response.status, 200)
            self.assertEqual(sum(m['kind'] == 'human' for m in state['messages']), 1)
        self.assertEqual(len(self.calls), 1)
        conflict = await self.client.post(url, json=dict(payload, text='different'))
        self.assertEqual(conflict.status, 409)
        for invalid in [None, '123', 'z' * 32]:
            bad = await self.client.post(url, json=dict(payload, client_id=invalid))
            self.assertEqual(bad.status, 400)

    async def test_catalog_supports_multiple_chat_families(self):
        await self.authorize()
        ids = ['codex/gpt-test', 'deepseek/deepseek-test', 'google/models/gemini-test', 'qwen-cn/qwen-test']
        rows = [{'id': model} for model in ids + ['claude/claude-test', 'auto']]
        with patch('server.local.gateway_json', return_value={'data': rows}):
            response = await self.client.get('/api/models')
            self.assertEqual(set((await response.json())['models']), set(ids))

    async def test_blind_answers_and_history(self):
        await self.authorize()
        response = await self.client.post('/api/rooms', json=dict(self.config, blind=True))
        url = '/api/rooms/' + (await response.json())['id']
        snapshot = await (await self.client.get(url)).json()
        self.assertEqual(sum(m['tag'] == 'blind' for m in snapshot['messages']), 3)
        self.assertEqual(len((await (await self.client.get('/api/rooms')).json())['rooms']), 1)

    async def test_pin_unpin_and_forget_local_history(self):
        await self.authorize()
        created = await self.client.post('/api/rooms', json=self.config)
        url = '/api/rooms/' + (await created.json())['id']
        state = await (await self.client.post(url + '/post', json={'text':'hello'})).json()
        key = next(m['message_id'] for m in state['messages'] if m['kind']=='human')
        for value in (True, False):
            response = await self.client.post(url + '/pin', json={'message_id':key,'pinned':value})
            self.assertEqual(response.status, 200)
            state = await (await self.client.get(url)).json()
            self.assertEqual(next(m['pinned'] for m in state['messages'] if m.get('message_id')==key), value)
        self.assertEqual((await self.client.delete(url)).status, 200)
        self.assertEqual((await self.client.get(url)).status, 404)
