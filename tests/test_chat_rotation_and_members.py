import asyncio
import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from agent_roundtable.budget import BudgetConfig
from agent_roundtable.chat import ChatRoom
from agent_roundtable.room import RoomConfig
from agent_roundtable.seats import MockSeat, Reply
from server.local import create_app


class FnSeat(MockSeat):
    def __init__(self, *, id, owner, label, model, fn):
        super().__init__(id=id, owner=owner, label=label, model=model)
        self._fn = fn

    def reply(self, messages, max_tokens):
        return self._fn(messages, max_tokens)


class ChatRotationAndMembersTests(unittest.IsolatedAsyncioTestCase):
    def test_five_members_three_rounds_rotation_and_full_context(self):
        seen_contexts = []
        counter = [0]

        def make_reply(label):
            def fn(messages, _max_tokens):
                counter[0] += 1
                seen_contexts.append((label, messages))
                return Reply(
                    text=f'{label} 提出独特视角编号{counter[0]}：维度{counter[0] * 17}与实验数据{counter[0] * 31}。',
                    tokens_in=20, tokens_out=15, estimated=False,
                )
            return fn

        seats = [
            FnSeat(id=f's{i}', owner='owner', label=f'M{i}', model=f'm{i}', fn=make_reply(f'M{i}'))
            for i in range(1, 6)
        ]
        cfg = RoomConfig(
            room_id='rot1',
            topic='架构评审',
            mode='chat',
            owner='owner',
            budget=BudgetConfig(room_tokens=200000, context_tokens=8000, reply_tokens=400, converge_at=0.95),
            rounds_per_trigger=3,
        )
        room = ChatRoom(cfg, seats)
        room.start()
        room.post('owner', '请五位成员讨论缓存策略')

        spoken = []
        while True:
            turn = room.next_turn()
            if turn is None:
                break
            reply = turn.seat.reply(turn.context.messages, 400)
            spoken.append(turn.seat.id)
            room.finish_turn(turn, reply)

        self.assertEqual(
            spoken,
            [
                's1', 's2', 's3', 's4', 's5',
                's2', 's3', 's4', 's5', 's1',
                's3', 's4', 's5', 's1', 's2',
            ],
        )
        sys_prompt = seen_contexts[0][1][0]['content']
        self.assertIn('[PASS]', sys_prompt)
        self.assertIn('不要复述别人说过的内容', sys_prompt)

        for idx in range(1, len(seen_contexts)):
            ctx_blob = '\n'.join(m['content'] for m in seen_contexts[idx][1])
            self.assertIn(f'独特视角编号{idx}', ctx_blob)

    def test_duplicate_reply_becomes_pass_with_raw_text_and_stops_rounds(self):
        repeated = '我建议采用双层缓存方案，先查内存再查磁盘，并设置过期时间避免脏读。'

        seats = [
            FnSeat(id='s1', owner='owner', label='A', model='m1',
                   fn=lambda _m, _t: Reply(text=repeated, tokens_in=20, tokens_out=20, estimated=False)),
            FnSeat(id='s2', owner='owner', label='B', model='m2',
                   fn=lambda _m, _t: Reply(text=repeated, tokens_in=20, tokens_out=20, estimated=False)),
        ]
        cfg = RoomConfig(
            room_id='dup1',
            topic='缓存',
            mode='chat',
            owner='owner',
            budget=BudgetConfig(room_tokens=50000, context_tokens=4000, reply_tokens=400, novelty_min=0.15),
            rounds_per_trigger=3,
        )
        room = ChatRoom(cfg, seats)
        room.start()
        room.post('owner', '缓存怎么设计？')

        # Round 1: A speaks (novel), B repeats A -> B becomes PASS with raw_text
        t1 = room.next_turn()
        room.finish_turn(t1, t1.seat.reply(t1.context.messages, 400))
        t2 = room.next_turn()
        room.finish_turn(t2, t2.seat.reply(t2.context.messages, 400))

        ai_r1 = [m for m in room.messages if m.kind == 'ai']
        self.assertEqual(len(ai_r1), 2)
        self.assertEqual(ai_r1[0].tag, '')
        self.assertEqual(ai_r1[1].tag, 'pass')
        self.assertEqual(ai_r1[1].raw_text, repeated)

        # Round 2: rotated order (B then A), both repeat -> both become PASS -> stops without Round 3
        t3 = room.next_turn()
        self.assertEqual(t3.seat.id, 's2')
        room.finish_turn(t3, t3.seat.reply(t3.context.messages, 400))
        t4 = room.next_turn()
        self.assertEqual(t4.seat.id, 's1')
        room.finish_turn(t4, t4.seat.reply(t4.context.messages, 400))

        self.assertIsNone(room.next_turn(), 'all-duplicate round must not extend into round 3')
        self.assertEqual(room.discussion_round, 2)

    async def test_api_allows_1_to_8_members_and_rejects_9(self):
        async def fake_models(_req):
            return web.json_response({'data': [{'id': 'deepseek/deepseek-chat'}]})

        gw_app = web.Application()
        gw_app.router.add_get('/v1/models', fake_models)
        gw_runner = web.AppRunner(gw_app)
        await gw_runner.setup()
        gw_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        gw_sock.bind(('127.0.0.1', 0))
        gw_sock.listen(16)
        gw_port = gw_sock.getsockname()[1]
        await web.SockSite(gw_runner, gw_sock).start()

        with tempfile.TemporaryDirectory() as tmp, patch('server.local.GATEWAY', ('127.0.0.1', gw_port)):
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.bind(('127.0.0.1', 0))
            sock.listen(16)
            port = sock.getsockname()[1]
            authority = f'127.0.0.1:{port}'
            origin = f'http://{authority}'
            app = create_app(authority, 'tok', Path(tmp))
            runner = web.AppRunner(app)
            await runner.setup()
            await web.SockSite(runner, sock).start()
            try:
                import aiohttp
                async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as sess:
                    async with sess.post(f'{origin}/api/session', json={'token': 'tok'}, headers={'Origin': origin}) as resp:
                        self.assertEqual(resp.status, 200)

                    def room_payload(n):
                        return {
                            'mode': 'chat',
                            'topic': f'test {n}',
                            'models': ['deepseek/deepseek-chat'] * n,
                            'room_tokens': 20000,
                            'context_tokens': 3000,
                            'reply_tokens': 400,
                            'converge_at': 0.8,
                            'max_rounds': 4,
                            'blind': False,
                        }

                    async with sess.post(f'{origin}/api/rooms', json=room_payload(1), headers={'Origin': origin}) as r1:
                        self.assertEqual(r1.status, 200)
                        d1 = await r1.json()
                        rid1 = d1['id']
                    async with sess.get(f'{origin}/api/rooms/{rid1}') as g1:
                        self.assertEqual(len((await g1.json())['seats']), 1)

                    async with sess.post(f'{origin}/api/rooms', json=room_payload(8), headers={'Origin': origin}) as r8:
                        self.assertEqual(r8.status, 200)
                        d8 = await r8.json()
                        rid8 = d8['id']
                    async with sess.get(f'{origin}/api/rooms/{rid8}') as g8:
                        self.assertEqual(len((await g8.json())['seats']), 8)

                    async with sess.post(f'{origin}/api/rooms', json=room_payload(9), headers={'Origin': origin}) as r9:
                        self.assertEqual(r9.status, 400)
            finally:
                await runner.cleanup()
        await gw_runner.cleanup()


if __name__ == '__main__':
    unittest.main()
