import asyncio
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from aiohttp import CookieJar
from aiohttp.test_utils import TestClient, TestServer
from server.intent_assist import proposal
from server.local import create_app, prepare_room

MODELS = ['codex/gpt-first', 'codex/gpt-second']
CONFIG = dict(topic='意图测试', mode='chat', models=MODELS, room_tokens=50000,
              context_tokens=4000, reply_tokens=300, converge_at=.8, max_rounds=4, blind=False)
DRAFT = '让第二把椅子的主人当一回听众。\n怎么确定价格？@s2'
PLAN = dict(only=[], skip=['s2'], mute=[], unmute=[])


class IntentTests(unittest.IsolatedAsyncioTestCase):
    def test_closed_schema_and_parser(self):
        room = prepare_room(CONFIG, 'example')
        for raw in ['[]', '{}', json.dumps(dict(PLAN, text='/stop')), json.dumps(dict(PLAN, only=['s2'])),
                    json.dumps(dict(PLAN, mute=['s3'])), json.dumps(dict(PLAN, skip=['s2', 's2'])),
                    json.dumps(dict(PLAN, skip='s2')), '{"only":[],"only":[],"skip":[],"mute":[],"unmute":[]}']:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                proposal(raw, room, DRAFT)
        for action, line in [('only', '这轮只让@s1、@s2回答'), ('skip', '这轮跳过@s1、@s2'),
                             ('mute', '静音@s1、@s2'), ('unmute', '解除静音@s1、@s2')]:
            data = dict.fromkeys(PLAN, []) | {action:['s1', 's2']}
            self.assertEqual(proposal(json.dumps(data), room, DRAFT), line.replace('@s1', '@gpt-first').replace('@s2', '@gpt-second') + '\n\n> ' + DRAFT.replace('\n', '\n> '))
        self.assertIsNone(proposal(json.dumps(dict.fromkeys(PLAN, [])), room, DRAFT))
        room.by_id['s2'].label = '带；分隔符'
        self.assertTrue(proposal(json.dumps(PLAN), room, DRAFT).startswith('这轮跳过@s2\n'))

    async def test_endpoint_billing_and_concurrency(self):
        with tempfile.TemporaryDirectory() as tmp, patch('server.local.catalog', return_value=MODELS):
            app = create_app('127.0.0.1:9000', 'bootstrap', Path(tmp))
            async with TestClient(TestServer(app), cookie_jar=CookieJar(unsafe=True),
                                  headers={'Host':'127.0.0.1:9000', 'Origin':'http://127.0.0.1:9000'}) as client:
                await client.post('/api/session', json={'token':'bootstrap'})
                rid = (await (await client.post('/api/rooms', json=CONFIG)).json())['id']
                url = '/api/rooms/' + rid
                data = dict(seat='s2', draft=DRAFT)
                quote = url + '/intent/quote'
                run = url + '/intent/interpret'
                original = await (await client.get(url)).json()
                entered, release = threading.Event(), threading.Event()
                def gateway(method, path, payload):
                    self.assertEqual(payload['model'], MODELS[1])
                    self.assertEqual(payload['tool_choice'], 'none')
                    self.assertNotIn('tools', payload)
                    self.assertEqual(json.loads(payload['messages'][1]['content'])['draft'], DRAFT)
                    entered.set()
                    self.assertTrue(release.wait(5))
                    return {'choices':[{'message':{'content':json.dumps(PLAN)}}], 'usage':{'prompt_tokens':40,'completion_tokens':9}}
                with patch('server.local.gateway_json', side_effect=gateway) as upstream:
                    q = await (await client.post(quote, json=data)).json()
                    self.assertEqual(q['model'], MODELS[1]); self.assertGreater(q['input'], 0)
                    upstream.assert_not_called()
                    confirmed = dict(data, quote=q['quote'])
                    self.assertEqual((await client.post(run, json=dict(confirmed, draft='改动'))).status, 409)
                    future = asyncio.ensure_future(client.post(run, json=confirmed))
                    self.assertTrue(await asyncio.to_thread(entered.wait, 5))
                    try:
                        self.assertEqual((await client.post(url+'/post', json={'text':'/stop'})).status, 409)
                        self.assertEqual((await client.delete(url)).status, 409)
                        self.assertEqual((await client.post(run, json=confirmed)).status, 409)
                    finally:
                        release.set()
                    response = await future
                    self.assertEqual(response.status, 200, await response.text())
                    result = await response.json()
                    self.assertEqual(result['used'], 49)
                    self.assertEqual(result['draft'], '这轮跳过@gpt-second\n\n> ' + DRAFT.replace('\n', '\n> '))
                    self.assertEqual((await client.post(run, json=confirmed)).status, 409)
                    upstream.assert_called_once()
                state = await (await client.get(url)).json()
                self.assertEqual(state['messages'], original['messages'])
                self.assertEqual([s['spent'] for s in state['seats']], [0,49])
                with patch('server.local.gateway_json', return_value={
                    'choices':[{'message':{'content':'invalid'}}], 'usage':{'prompt_tokens':4200,'completion_tokens':6}}):
                    q = await (await client.post(quote, json=data)).json()
                    self.assertEqual((await client.post(run,json=dict(data, quote=q['quote']))).status,422)
                    self.assertEqual((await (await client.get(url)).json())['spent'],4255)
                for command in ['/mute s2', '/seatcap s2 4300']:
                    await client.post(url+'/post', json={'text':command})
                    self.assertEqual((await client.post(quote,json=data)).status,409)
                    await client.post(url+'/post', json={'text':'/unmute s2'})
                self.assertEqual((await client.delete(url)).status,200)
                self.assertEqual((await client.get(url)).status,404)
