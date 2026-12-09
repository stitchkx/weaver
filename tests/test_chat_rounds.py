import unittest

from agent_roundtable.budget import BudgetConfig
from agent_roundtable.chat import ChatRoom
from agent_roundtable.room import RoomConfig
from agent_roundtable.seats import MockSeat, Reply


class ScriptSeat(MockSeat):
    def __init__(self, sid, label, fn):
        super().__init__(id=sid, owner='owner', label=label)
        self._fn = fn

    def reply(self, messages, max_tokens):
        return self._fn(messages, max_tokens)


def make_room(seats, *, rounds=3, room_tokens=60000, reply_tokens=300, context_tokens=3000, converge_at=0.8):
    cfg = RoomConfig(
        room_id='r-rounds',
        topic='讨论轮数测试',
        owner='owner',
        mode='chat',
        rounds_per_trigger=rounds,
        budget=BudgetConfig(
            room_tokens=room_tokens,
            reply_tokens=reply_tokens,
            context_tokens=context_tokens,
            converge_at=converge_at,
            max_rounds=20,
        ),
    )
    room = ChatRoom(cfg, seats)
    return room


def drain(room, max_steps=30):
    turns = []
    for _ in range(max_steps):
        turn = room.next_turn()
        if turn is None:
            break
        turns.append(turn)
        reply = turn.seat.reply(turn.context.messages, room.budget.cfg.reply_tokens)
        room.finish_turn(turn, reply)
    return turns


class ChatDiscussionRoundsTests(unittest.TestCase):
    def test_three_seats_three_rounds_produces_nine_replies(self):
        prompts = []
        counter = [0]

        def make_seat(sid, label):
            def fn(messages, max_tokens):
                counter[0] += 1
                prompts.append((sid, messages[0]['content']))
                # Unique text per turn so novelty stays high across all 3 rounds.
                return Reply(f'{label} 第 {counter[0]} 条独特观点：alpha{counter[0]} beta{counter[0]} gamma{counter[0]}', 80, 40, False)
            return ScriptSeat(sid, label, fn)

        seats = [make_seat('s1', '甲'), make_seat('s2', '乙'), make_seat('s3', '丙')]
        room = make_room(seats, rounds=3)
        room.post('owner', '请展开讨论这个架构方案')
        turns = drain(room)
        ai_msgs = [m for m in room.messages if m.kind == 'ai' and not m.tag]
        self.assertEqual(len(turns), 9)
        self.assertEqual(len(ai_msgs), 9)
        # Round 1 has no "这是第 N 轮" prompt; rounds 2 and 3 include it.
        self.assertNotIn('这是第 2 轮', prompts[0][1])
        self.assertIn('这是第 2 轮', prompts[3][1])
        self.assertIn('这是第 3 轮', prompts[6][1])

    def test_all_pass_in_round_stops_early(self):
        calls = {'s1': 0, 's2': 0, 's3': 0}

        def make_seat(sid, label):
            def fn(messages, max_tokens):
                calls[sid] += 1
                if calls[sid] == 1:
                    return Reply(f'{label} 第一轮观点：unique_{sid}_111', 80, 30, False)
                return Reply('[PASS]', 80, 5, False)
            return ScriptSeat(sid, label, fn)

        seats = [make_seat('s1', '甲'), make_seat('s2', '乙'), make_seat('s3', '丙')]
        room = make_room(seats, rounds=3)
        room.post('owner', '聊聊这个方案')
        turns = drain(room)
        # 3 replies in round 1 + 3 [PASS] in round 2 = 6 turns; round 3 must not run.
        self.assertEqual(len(turns), 6)
        self.assertEqual(calls, {'s1': 2, 's2': 2, 's3': 2})

    def test_low_budget_stops_at_current_round_with_hint(self):
        counter = [0]

        def make_seat(sid, label):
            def fn(messages, max_tokens):
                counter[0] += 1
                return Reply(f'{label} 观点 {counter[0]}：token_heavy_{counter[0]}', 900, 300, False)
            return ScriptSeat(sid, label, fn)

        seats = [make_seat('s1', '甲'), make_seat('s2', '乙'), make_seat('s3', '丙')]
        # 3 calls * 1200 = 3600 tokens; with room_tokens=4200 and converge_at=0.8 (3360),
        # round 1 completes (or hits budget) and round 2 cannot run.
        room = make_room(seats, rounds=3, room_tokens=4200, reply_tokens=300, context_tokens=3000, converge_at=0.95)
        room.post('owner', '预算有限测试')
        turns = drain(room)
        self.assertEqual(len(turns), 3)
        hints = [ev.get('text', '') for ev in room.events if ev.get('type') == 'hint']
        self.assertTrue(any('额度' in h for h in hints), hints)

    def test_human_message_mid_discussion_resets_round_count(self):
        counter = [0]

        def make_seat(sid, label):
            def fn(messages, max_tokens):
                counter[0] += 1
                return Reply(f'{label} 新观点 #{counter[0]}：delta{counter[0]} epsilon{counter[0]}', 80, 30, False)
            return ScriptSeat(sid, label, fn)

        seats = [make_seat('s1', '甲'), make_seat('s2', '乙'), make_seat('s3', '丙')]
        room = make_room(seats, rounds=3)
        room.post('owner', '第一个问题')
        # Run 4 turns (all 3 of round 1 + 1st seat of round 2).
        for _ in range(4):
            t = room.next_turn()
            self.assertIsNotNone(t)
            room.finish_turn(t, t.seat.reply(t.context.messages, 300))
        self.assertEqual(room.discussion_round, 2)
        # Human sends a new message -> resets round count back to 1 and runs 9 full turns.
        room.post('owner', '换个新问题')
        self.assertEqual(room.discussion_round, 1)
        turns = drain(room)
        self.assertEqual(len(turns), 9)


if __name__ == '__main__':
    unittest.main()
