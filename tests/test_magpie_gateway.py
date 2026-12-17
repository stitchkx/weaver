import asyncio
import os
import socket
import tempfile
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from aiohttp import CookieJar, web
from aiohttp.test_utils import TestClient, TestServer

from server.local import create_app


AUTHORITY = '127.0.0.1:9000'
MODEL = 'codex/gpt-mock'
CLAUDE = 'claude/claude-unaudited'


class MagpieGatewayTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        data = tempfile.TemporaryDirectory()
        self.addCleanup(data.cleanup)
        self.data_dir = Path(data.name)

    async def weaver(self, environment_port=''):
        with patch.dict(os.environ, ROUNDTABLE_MAGPIE_PORT=environment_port):
            app = create_app(AUTHORITY, 'test-bootstrap', self.data_dir)
            client = TestClient(TestServer(app), cookie_jar=CookieJar(unsafe=True),
                                headers={'Host': AUTHORITY, 'Origin': f'http://{AUTHORITY}'})
            self.addAsyncCleanup(client.close)
            await client.start_server()
        return client

    async def fake_gateway(self, reply='Mock Magpie reply', redirect_catalog=False):
        calls = []

        async def models(request):
            calls.append((request.path, request.headers.get('Authorization'), None))
            if redirect_catalog:
                raise web.HTTPFound('/redirected')
            ids = getattr(self, 'catalog_ids', [MODEL, CLAUDE, 'auto'])
            return web.json_response({'data': [{'id': model} for model in ids]})

        async def completion(request):
            calls.append((request.path, request.headers.get('Authorization'), await request.json()))
            return web.json_response({'choices': [{'message': {'content': reply}}],
                                      'usage': {'prompt_tokens': 42, 'completion_tokens': 5}})

        app = web.Application()
        app.router.add_get('/v1/models', models)
        app.router.add_get('/redirected', models)
        app.router.add_post('/v1/chat/completions', completion)
        server = TestServer(app, host='127.0.0.1')
        self.addAsyncCleanup(server.close)
        await server.start_server()
        return server, calls

    async def authorize(self, client):
        response = await client.post('/api/session', json={'token': 'test-bootstrap'})
        self.assertEqual(response.status, 200)

    async def gateway(self, client):
        response = await client.get('/api/magpie')
        self.assertEqual(response.status, 200, await response.text())
        return await response.json()

    async def create_room(self, client, model=MODEL):
        return await client.post('/api/rooms', json={
            'topic': 'Mock gateway', 'models': [model], 'room_tokens': 50000,
            'reply_tokens': 160, 'context_tokens': 800, 'converge_at': 0.8,
            'max_rounds': 1, 'blind': False,
        })

    async def reply(self, client, room):
        url = '/api/rooms/' + room
        response = await client.post(url + '/post', json={'text': 'Test gateway route'})
        self.assertEqual(response.status, 200, await response.text())
        async def wait_for_reply():
            while True:
                result = await (await client.get(url)).json()
                if not result['thinking']:
                    return [row['text'] for row in result['messages'] if row['kind'] == 'ai']
                await asyncio.sleep(.02)

        return await asyncio.wait_for(wait_for_reply(), timeout=5)

    async def test_dynamic_catalog_refresh_and_chat(self):
        expected = ['auto/claude-example', 'api/claude-example', 'cursor/model@300k',
                    'gemini/example', 'qwen-cn/vendor/model', 'next.cloud/team/v2:fast+']
        self.catalog_ids = expected + [None, 3, CLAUDE, 'CLAUDE/unsafe', 'direct/id/name',
                                       'auto', 'p/', '/model', 'p//m', 'p/../m', 'p/./m', 'p/bad name',
                                       'p/<tag>', 'p/a\n', 'https://example.org', 'p/' + 'x' * 254,
                                       expected[0]]
        gateway, calls = await self.fake_gateway()
        client = await self.weaver(str(gateway.port))
        await self.authorize(client)
        self.assertEqual((await self.gateway(client))['models'], sorted(expected))
        new = 'future-provider/lab/model@1m'
        self.assertEqual((await self.create_room(client, new)).status, 400)
        self.catalog_ids.append(new)
        self.assertEqual((await (await client.get('/api/models')).json())['models'], sorted(expected + [new]))
        response = await self.create_room(client, new)
        self.assertEqual(response.status, 200, await response.text())
        room = (await response.json())['id']
        self.assertEqual(await self.reply(client, room), ['Mock Magpie reply'])
        await client.close()
        client = await self.weaver(str(gateway.port))
        await self.authorize(client)
        self.assertEqual(await self.reply(client, room), ['Mock Magpie reply'] * 2)
        payload = calls[-1][2]
        self.assertEqual(payload['model'], new)
        self.assertNotIn('tools', payload)
        self.assertEqual(payload['tool_choice'], 'none')
        self.catalog_ids.remove(new)
        self.assertEqual((await self.create_room(client, new)).status, 400)

    async def test_default_loopback_discovers_only_approved_models(self):
        gateway, calls = await self.fake_gateway()
        # The real default port may already be in use. Test the requested address
        # and send the traffic to our own HTTP server without touching that port.
        def connect(host, port, **options):
            self.assertEqual((host, port), ('127.0.0.1', 3425))
            return HTTPConnection('127.0.0.1', gateway.port, **options)

        opener = patch('server.local.http.client.HTTPConnection', side_effect=connect)
        opener.start()
        self.addCleanup(opener.stop)
        client = await self.weaver()
        self.assertEqual((await client.get('/api/magpie')).status, 401)
        await self.authorize(client)
        data = await self.gateway(client)
        self.assertEqual(data['port'], 3425)
        self.assertEqual(data['portSource'], 'default')
        self.assertEqual(data['gateway']['address'], 'http://127.0.0.1:3425/v1')
        self.assertEqual(data['gateway']['catalogStatus'], 'ready')
        self.assertEqual(data['models'], [MODEL])
        response = await client.get('/api/models')
        self.assertEqual(await response.json(), {'models': [MODEL]})
        response = await self.create_room(client, CLAUDE)
        self.assertEqual(response.status, 400)
        response = await self.create_room(client)
        self.assertEqual(response.status, 200, await response.text())
        self.assertEqual(await self.reply(client, (await response.json())['id']), ['Mock Magpie reply'])
        self.assertEqual(calls[:-1], [('/v1/models', 'Bearer magpie', None)] * 3)
        self.assertEqual(calls[-1][:2], ('/v1/chat/completions', 'Bearer magpie'))

    async def test_manual_port_updates_existing_and_restored_room_inference(self):
        first, first_calls = await self.fake_gateway(reply='First mock')
        second, second_calls = await self.fake_gateway(reply='Second mock')
        client = await self.weaver()
        self.assertEqual((await client.put('/api/magpie', json={'port': first.port})).status, 401)
        await self.authorize(client)
        response = await client.put('/api/magpie', json={'port': first.port}, headers={'Origin': 'http://other'})
        self.assertEqual(response.status, 403)
        self.assertEqual((await client.put('/api/magpie', json={'port': first.port})).status, 200)
        self.assertEqual((await self.gateway(client))['gateway']['models'], [MODEL])
        response = await self.create_room(client)
        self.assertEqual(response.status, 200, await response.text())
        room = (await response.json())['id']
        self.assertEqual(await self.reply(client, room), ['First mock'])
        self.assertEqual((await client.put('/api/magpie', json={'port': second.port})).status, 200)
        self.assertEqual(await self.reply(client, room), ['First mock', 'Second mock'])
        self.assertEqual([entry[0] for entry in first_calls], ['/v1/models', '/v1/models', '/v1/chat/completions'])
        path, authorization, payload = second_calls[0]
        self.assertEqual((path, authorization), ('/v1/chat/completions', 'Bearer magpie'))
        self.assertEqual(payload['model'], MODEL)
        self.assertEqual(payload['tool_choice'], 'none')
        self.assertEqual(payload['max_completion_tokens'], 160)
        self.assertNotIn('tools', payload)

        await client.close()
        client = await self.weaver(environment_port='not-a-port')
        await self.authorize(client)
        state = await self.gateway(client)
        self.assertEqual((state['port'], state['portSource']), (second.port, 'manual'))
        self.assertEqual(await self.reply(client, room), ['First mock', 'Second mock', 'Second mock'])
        self.assertEqual((await client.put('/api/magpie', json={'port': None})).status, 200)
        await client.close()
        client = await self.weaver()
        await self.authorize(client)
        with patch('server.local.http.client.HTTPConnection',
                   return_value=HTTPConnection('127.0.0.1', second.port)) as opener:
            state = await self.gateway(client)
        opener.assert_called_once_with('127.0.0.1', 3425, timeout=10)
        self.assertEqual((state['port'], state['portSource']), (3425, 'default'))

    async def test_environment_port_takes_precedence_over_the_saved_port(self):
        manual, manual_calls = await self.fake_gateway()
        override, override_calls = await self.fake_gateway(reply='Environment mock')
        client = await self.weaver()
        await self.authorize(client)
        self.assertEqual((await client.put('/api/magpie', json={'port': manual.port})).status, 200)
        await client.close()

        client = await self.weaver(environment_port=str(override.port))
        await self.authorize(client)
        state = await self.gateway(client)
        self.assertEqual((state['port'], state['portSource']), (override.port, 'environment'))
        response = await client.put('/api/magpie', json={'port': None})
        self.assertEqual(response.status, 409)
        diagnostics = await (await client.get('/api/diagnostics')).json()
        self.assertEqual(diagnostics['gateway'], state['gateway'])
        response = await self.create_room(client)
        self.assertEqual(response.status, 200, await response.text())
        self.assertEqual(await self.reply(client, (await response.json())['id']), ['Environment mock'])
        self.assertEqual(manual_calls, [])
        self.assertEqual([entry[0] for entry in override_calls], ['/v1/models'] * 3 + ['/v1/chat/completions'])

        await client.close()
        client = await self.weaver()
        await self.authorize(client)
        self.assertEqual((await self.gateway(client))['port'], manual.port)

    async def test_bad_port_or_address_fields_do_not_change_the_port(self):
        gateway, calls = await self.fake_gateway(redirect_catalog=True)
        client = await self.weaver()
        await self.authorize(client)
        self.assertEqual((await client.put('/api/magpie', json={'port': gateway.port})).status, 200)
        invalid = [{'port': port} for port in (0, -1, 65536, '3425', True, 3425.5, ['3425'])]
        invalid += [{'port': 3425, 'host': '127.0.0.2'}, {'url': 'http://example.test:3425'}, {}]
        for payload in invalid:
            with self.subTest(payload=payload):
                self.assertEqual((await client.put('/api/magpie', json=payload)).status, 400)
        state = await self.gateway(client)
        self.assertEqual(state['port'], gateway.port)
        self.assertEqual(state['gateway']['catalogStatus'], 'unavailable')
        self.assertEqual(state['models'], [])
        self.assertEqual(calls, [('/v1/models', 'Bearer magpie', None)])

    async def test_offline_port_reports_status_and_stays_saved(self):
        with socket.socket() as unused:
            unused.bind(('127.0.0.1', 0))
            _, port = unused.getsockname()
            client = await self.weaver()
            await self.authorize(client)
            self.assertEqual((await client.put('/api/magpie', json={'port': port})).status, 200)
            state = await self.gateway(client)
            self.assertEqual((state['port'], state['portSource']), (port, 'manual'))
            self.assertEqual(state['gateway']['catalogStatus'], 'offline')
            self.assertEqual(state['models'], [])
