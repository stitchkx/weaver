import unittest

from agent_roundtable.budget import BudgetConfig
from agent_roundtable.chat import ChatRoom
from agent_roundtable.room import RoomConfig
from agent_roundtable.seats import MockSeat, Reply


class ChatEngineTests(unittest.TestCase):
    def room(self):
        budget = BudgetConfig(room_tokens=1200, context_tokens=600, reply_tokens=160)
        seats = [MockSeat(id=f's{i}', label=f'GPT {i}', owner='me') for i in range(2)]
        return ChatRoom(RoomConfig(room_id='chat', mode='chat', topic='Fruit', owner='me', budget=budget), seats)

    def test_multiple_rule_edits_replace_only_one_pending_reply(self):
        room = self.room()
        room.post('me', '/pace 1')
        room.post('me', '@s1 question')
        first = room.next_turn()
        room.post('me', '/rule verify')
        room.post('me', '/rule verify-again')
        room.finish_turn(first, Reply('old', 10, 4, False))
        self.assertEqual(room.budget.spent, 14)
        replacement = room.next_turn()
        self.assertIsNotNone(replacement)
        self.assertIn('verify-again', replacement.context.messages[0]['content'])
        room.finish_turn(replacement, Reply('new', 5, 2, False))
        self.assertEqual([m.text for m in room.messages if m.kind == 'ai'], ['new'])
        self.assertIsNone(room.next_turn())

    def test_failed_reply_retries_same_member(self):
        room = self.room()
        room.post('me', 'first')
        old = room.next_turn()
        room.finish_turn(old, None)
        healthy = room.next_turn()
        self.assertNotEqual(healthy.seat.id, old.seat.id)
        room.finish_turn(healthy, Reply('Healthy', 2, 3, False))
        self.assertIsNone(room.next_turn())
        room.post('me', '/retry')
        retry = room.next_turn()
        self.assertEqual(retry.seat.id, old.seat.id)
        room.finish_turn(retry, Reply('Recovered [WAIT]', 4, 2, False))
        self.assertIsNone(room.failed_turn)
        self.assertIsNone(room.next_turn())
        self.assertEqual([c.seat for c in room.budget.charges], ['s0', 's1', 's0'])

    def test_pause_resume_discards_inflight_and_routes_latest_mention(self):
        room = self.room()
        room.post('me', 'first')
        old = room.next_turn()
        room.post('me', '/pause')
        room.post('me', '@s1 next')
        self.assertTrue(room.chat_paused)
        room.post('me', '/resume')
        room.finish_turn(old, Reply('obsolete', 4, 2, False))
        self.assertEqual(room.budget.spent, 6)
        self.assertEqual(room.messages[-1].kind, 'human')
        self.assertEqual(room.next_turn().seat.id, 's1')

    def test_settings_pace_and_duplicates_across_questions(self):
        room = self.room()
        for cmd in ('/style detailed', '/mode debate', '/pace 1', '/pace 5'):
            room.post('me', cmd)
        room.post('me', 'question')
        turn = room.next_turn()
        self.assertIn('详细', turn.context.messages[0]['content'])
        self.assertIn('反驳', turn.context.messages[0]['content'])
        room.finish_turn(turn, Reply('First answer', 8, 3, False))
        self.assertIsNone(room.next_turn())
        room.post('me', 'other ideas?')
        room.finish_turn(room.next_turn(), Reply('First answer [WAIT]', 7, 4, False))
        self.assertEqual([m.text for m in room.messages if m.kind == 'ai'], ['First answer', 'First answer'])
        self.assertEqual(room.budget.spent, 22)

    def test_summary_sources_pause_and_continuation(self):
        room = self.room()
        room.post('me', 'first question')
        room.finish_turn(room.next_turn(), Reply('First answer [WAIT]', 2, 3, False))
        room.post('me', '/pause')
        room.post('me', 'another idea')
        room.post('me', '/summary')
        turn = room.next_turn()
        transcript = turn.context.messages[-1]['content']
        self.assertIn('[1] 用户：first question', transcript)
        self.assertRegex(transcript, r'\[2\] GPT [01]：First answer')
        self.assertIn('[3] 用户：another idea', transcript)
        self.assertNotIn('话题：', transcript)
        room.finish_turn(turn, Reply('Two ideas [1] [3]', 6, 2, False))
        self.assertEqual(room.messages[-1].tag, 'summary')
        self.assertIsNone(room.next_turn())
        room.post('me', '/summary')
        room.finish_turn(room.next_turn(), Reply('Made up [999]', 7, 2, False))
        self.assertEqual(sum(m.tag == 'summary' for m in room.messages), 1)
        room.post('me', '/resume')
        self.assertIsNotNone(room.next_turn())

    def test_summary_requires_full_context(self):
        room = self.room()
        room.post('me', '过长' * 900)
        room.post('me', 'recent')
        room.post('me', '/summary')
        self.assertIsNone(room.next_turn())
        self.assertIn('完整讨论记录', room.events[-1]['text'])

    def test_preflight_budget_and_seat_caps(self):
        room = self.room()
        room.post('me', '/seatcap s0 760')
        room.budget.charge('s0', 500, 100, True)
        room.post('me', '@s0 fruit ideas?')
        self.assertIsNone(room.next_turn())
        room.post('me', '@s1 fruit ideas?')
        turn = room.next_turn()
        self.assertEqual(turn.seat.id, 's1')
        room.finish_turn(turn, Reply('Apple [WAIT]', 390, 55, False))
        room.post('me', '@s1 any more suggestions?')
        self.assertIsNone(room.next_turn())
        self.assertEqual(room.budget.spent, 1045)

    def test_stop_and_renew_during_call(self):
        room = self.room()
        room.post('me', 'first')
        turn = room.next_turn()
        room.post('me', '/stop')
        room.post('me', '/renew 500')
        room.finish_turn(turn, Reply('old reply', 90, 2, False))
        self.assertFalse(any(m.kind == 'ai' for m in room.messages))
        self.assertEqual(room.budget.spent, 92)
        self.assertIsNone(room.next_turn())
        room.post('me', 'second')
        self.assertIsNotNone(room.next_turn())

    def test_latest_input_must_fit_context(self):
        room = self.room()
        room.post('me', '过长' * 1000)
        self.assertIsNone(room.next_turn())
        self.assertEqual(room.budget.spent, 0)

    def test_reply_invitation_cannot_expand_user_subset(self):
        room = self.room()
        room.post('me', '@s0 pick a route')
        first = room.next_turn()
        room.finish_turn(first, Reply('Try the short route. @S1，你怎么看？ [WAIT]', 12, 8, False))
        self.assertIsNone(room.next_turn())

    def test_each_question_visits_every_seat_in_order(self):
        room = self.room()
        for question in ('question one', 'question two'):
            room.post('me', question)
            for i in range(2):
                turn = room.next_turn()
                self.assertEqual(turn.seat.id, f's{i}')
                history = '\n'.join(m['content'] for m in turn.context.messages[1:])
                self.assertIn(question, history)
                if i:
                    self.assertGreater(history.rindex('Same answer'), history.rindex(question))
                room.finish_turn(turn, Reply('Same answer [WAIT]', 4, 2, False))
            self.assertIsNone(room.next_turn())
        self.assertEqual([m.seat_id for m in room.messages if m.kind == 'ai'], ['s0', 's1'] * 2)
        self.assertEqual(room.budget.spent, 24)

    def test_chinese_controls_and_single_message_subset(self):
        room = self.room()
        room.post('me', '让 @GPT 0 别说话了，讨论苹果')
        self.assertIn('s0', room.muted)
        turn = room.next_turn()
        self.assertEqual(turn.seat.id, 's1')
        room.finish_turn(turn, Reply('ok', 4, 2, False))
        self.assertIsNone(room.next_turn())
        room.post('me', '解除静音 GPT 0，这轮只让 GPT 1 回答')
        self.assertNotIn('s0', room.muted)
        turn = room.next_turn()
        self.assertEqual(turn.seat.id, 's1')
        room.finish_turn(turn, Reply('@s0', 4, 2, False))
        self.assertIsNone(room.next_turn())
        room.post('me', '只让 GPT 回答')
        self.assertIsNone(room.next_turn())
        room.post('me', '继续讨论')
        self.assertEqual(room.next_turn().seat.id, 's0')

    def test_resume_finishes_pending_seats_after_pass(self):
        room = self.room()
        room.post('me', 'question')
        room.finish_turn(room.next_turn(), Reply('[PASS]', 3, 2, False))
        old = room.next_turn()
        room.post('me', '/pause')
        room.finish_turn(old, Reply('obsolete', 4, 2, False))
        self.assertIsNone(room.next_turn())
        room.post('me', '/resume')
        turn = room.next_turn()
        self.assertEqual(turn.seat.id, 's1')
        room.finish_turn(turn, Reply('current', 5, 2, False))
        self.assertIsNone(room.next_turn())
        self.assertEqual([m.text for m in room.messages if m.kind == 'ai'], ['本轮没有补充。', 'current'])

    def test_ordinary_prose_is_a_question_for_every_seat(self):
        for question in ('不要说话的原因是什么', '请解释 foo@example.com'):
            room = self.room()
            room.post('me', question)
            for seat in room.seats:
                turn = room.next_turn()
                self.assertIs(turn.seat, seat)
                room.finish_turn(turn, Reply('', 4, 2, False))
                self.assertEqual(room.messages[-1].tag, 'pass')

    def test_mute_during_call_and_new_question_reset(self):
        room = self.room()
        room.post('me', 'first')
        stale = room.next_turn()
        room.post('me', '/mute s0')
        room.finish_turn(stale, Reply('hidden', 7, 4, False))
        next_seat = room.next_turn()
        self.assertEqual(next_seat.seat.id, 's1')
        self.assertNotIn('hidden', str(next_seat.context.messages))
        room.post('me', '/unmute s0')
        room.post('me', 'second')
        room.finish_turn(next_seat, Reply('also hidden', 3, 2, False))
        self.assertEqual(room.budget.spent, 16)
        current = room.next_turn()
        self.assertEqual(current.seat.id, 's0')
        self.assertNotIn('hidden', str(current.context.messages))

    def test_current_question_and_all_answers_must_fit(self):
        seats = [MockSeat(id=f's{i}', label=f'GPT {i}', owner='me') for i in range(3)]
        budget = BudgetConfig(room_tokens=10000, context_tokens=500, reply_tokens=64)
        room = ChatRoom(RoomConfig('cap', 'Tea', budget, mode='chat', owner='me'), seats)
        room.post('me', 'First question')
        first = room.next_turn()
        room.finish_turn(first, Reply('甲' * 120, 4, 2, False))
        second = room.next_turn()
        self.assertEqual(second.seat.id, 's1')
        room.finish_turn(second, Reply('乙' * 260, 4, 2, False))
        self.assertIsNone(room.next_turn())
        self.assertEqual(room.budget.spent, 12)
        self.assertIn('GPT 2 的上下文上限', room.events[-1]['text'])
