import unittest

from agent_roundtable.budget import BudgetConfig
from agent_roundtable.chat import ChatRoom
from agent_roundtable.room import RoomConfig
from agent_roundtable.seats import MockSeat, Reply


class FnSeat(MockSeat):
    def __init__(self, *, id, owner, label, model, fn):
        super().__init__(id=id, owner=owner, label=label, model=model)
        self._fn = fn

    def reply(self, messages, max_tokens):
        return self._fn(messages, max_tokens)


class ChatLeadWriterTests(unittest.TestCase):
    def _run_all(self, room):
        spoken = []
        while True:
            turn = room.next_turn()
            if turn is None:
                break
            reply = turn.seat.reply(turn.context.messages, 400)
            spoken.append((turn.seat.id, turn.lead_summary))
            room.finish_turn(turn, reply)
        return spoken

    def test_three_members_lead_skips_discussion_and_summarizes_last(self):
        counter = [0]

        def distinct(label):
            def fn(_m, _t):
                counter[0] += 1
                return Reply(f'{label} 的新观点编号{counter[0]}：独立论据{counter[0] * 19}。', 20, 15, False)
            return fn

        seats = [
            FnSeat(id='s1', owner='o', label='Lead', model='m1', fn=distinct('Lead')),
            FnSeat(id='s2', owner='o', label='D2', model='m2', fn=distinct('D2')),
            FnSeat(id='s3', owner='o', label='D3', model='m3', fn=distinct('D3')),
        ]
        cfg = RoomConfig(
            room_id='lw3', topic='方案', mode='chat', owner='o',
            budget=BudgetConfig(room_tokens=100000, context_tokens=6000, reply_tokens=400),
            rounds_per_trigger=2, lead_writer='s1',
        )
        room = ChatRoom(cfg, seats)
        room.start()
        room.post('o', '请讨论部署方案')
        spoken = self._run_all(room)

        # Discussion turns only have s2 and s3 (rotated in round 2), then final lead_summary by s1
        discussion_turns = [sid for sid, is_lead in spoken if not is_lead]
        lead_turns = [sid for sid, is_lead in spoken if is_lead]
        self.assertNotIn('s1', discussion_turns)
        self.assertEqual(discussion_turns, ['s2', 's3', 's3', 's2'])
        self.assertEqual(lead_turns, ['s1'])
        self.assertEqual(room.messages[-1].tag, 'lead_summary')
        self.assertEqual(room.messages[-1].seat_id, 's1')

    def test_two_members_lead_participates_and_summarizes(self):
        counter = [0]

        def distinct(label):
            def fn(_m, _t):
                counter[0] += 1
                return Reply(f'{label} 独立观点{counter[0]}：补充材料{counter[0] * 23}。', 20, 15, False)
            return fn

        seats = [
            FnSeat(id='s1', owner='o', label='Lead', model='m1', fn=distinct('Lead')),
            FnSeat(id='s2', owner='o', label='D2', model='m2', fn=distinct('D2')),
        ]
        cfg = RoomConfig(
            room_id='lw2', topic='方案', mode='chat', owner='o',
            budget=BudgetConfig(room_tokens=100000, context_tokens=6000, reply_tokens=400),
            rounds_per_trigger=1, lead_writer='s1',
        )
        room = ChatRoom(cfg, seats)
        room.start()
        room.post('o', '两位成员讨论')
        spoken = self._run_all(room)
        self.assertEqual(spoken, [('s1', False), ('s2', False), ('s1', True)])
        self.assertEqual(room.messages[-1].tag, 'lead_summary')

    def test_all_pass_triggers_immediate_lead_summary(self):
        seats = [
            FnSeat(id='s1', owner='o', label='Lead', model='m1',
                   fn=lambda _m, _t: Reply('【总结】最终结论【/总结】', 20, 15, False)),
            FnSeat(id='s2', owner='o', label='D2', model='m2',
                   fn=lambda _m, _t: Reply('[PASS]', 10, 5, False)),
            FnSeat(id='s3', owner='o', label='D3', model='m3',
                   fn=lambda _m, _t: Reply('[PASS]', 10, 5, False)),
        ]
        cfg = RoomConfig(
            room_id='lwp', topic='收敛', mode='chat', owner='o',
            budget=BudgetConfig(room_tokens=100000, context_tokens=6000, reply_tokens=400),
            rounds_per_trigger=4, lead_writer='s1',
        )
        room = ChatRoom(cfg, seats)
        room.start()
        room.post('o', '还有补充吗？')
        spoken = self._run_all(room)
        # Round 1 both discussants PASS -> immediately hand off to lead writer without rounds 2-4
        self.assertEqual(spoken, [('s2', False), ('s3', False), ('s1', True)])
        self.assertEqual(room.discussion_round, 1)
        self.assertEqual(room.messages[-1].tag, 'lead_summary')

    def test_lead_writer_failure_falls_back_to_another_member(self):
        seats = [
            FnSeat(id='s1', owner='o', label='Lead', model='m1', fn=lambda _m, _t: None),
            FnSeat(id='s2', owner='o', label='D2', model='m2',
                   fn=lambda _m, _t: Reply('D2 观点与代笔总结内容。', 15, 12, False)),
            FnSeat(id='s3', owner='o', label='D3', model='m3',
                   fn=lambda _m, _t: Reply('[PASS]', 10, 5, False)),
        ]
        cfg = RoomConfig(
            room_id='lwf', topic='回退', mode='chat', owner='o',
            budget=BudgetConfig(room_tokens=100000, context_tokens=6000, reply_tokens=400),
            rounds_per_trigger=1, lead_writer='s1',
        )
        room = ChatRoom(cfg, seats)
        room.start()
        room.post('o', '请总结')
        spoken = self._run_all(room)
        self.assertEqual(spoken, [('s2', False), ('s3', False), ('s1', True), ('s2', True)])
        self.assertEqual(room.messages[-1].tag, 'lead_summary')
        self.assertEqual(room.messages[-1].seat_id, 's2')
        self.assertIn('主笔 Lead 未完成，已由 D2 代为总结', room.messages[-1].text)

    def test_legacy_room_without_lead_writer_keeps_previous_behavior(self):
        seats = [
            FnSeat(id=f's{i}', owner='o', label=f'M{i}', model=f'm{i}',
                   fn=lambda _m, _t, n=i: Reply(f'M{n} 回复内容 {n * 11}', 10, 10, False))
            for i in range(1, 4)
        ]
        cfg = RoomConfig(
            room_id='legacy', topic='旧房间', mode='chat', owner='o',
            budget=BudgetConfig(room_tokens=100000, context_tokens=6000, reply_tokens=400),
            rounds_per_trigger=1,
        )
        room = ChatRoom(cfg, seats)
        room.start()
        room.post('o', '测试旧行为')
        spoken = self._run_all(room)
        self.assertEqual(spoken, [('s1', False), ('s2', False), ('s3', False)])
        self.assertFalse(any(m.tag == 'lead_summary' for m in room.messages))


if __name__ == '__main__':
    unittest.main()
