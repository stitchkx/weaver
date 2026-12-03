import unittest

from agent_roundtable.budget import BudgetConfig
from agent_roundtable.chat import ChatRoom
from agent_roundtable.room import RoomConfig
from agent_roundtable.seats import MockSeat, Reply
from agent_roundtable.tokens import estimate_messages


class RollingSummaryTests(unittest.TestCase):
    def room(self):
        budget = BudgetConfig(room_tokens=10000, context_tokens=600, reply_tokens=160)
        seats = [MockSeat(id=f's{i}', label=f'Seat {i}', owner='me') for i in range(2)]
        room = ChatRoom(RoomConfig('rolling', 'Fruit', budget, mode='chat', owner='me'), seats)
        for i in range(6):
            room.post('me', f'item {i + 1} ' + '果' * 110)
        room.post('me', '@s1 next?')
        return room

    def test_auto_partial_then_manual_extension_and_continuation(self):
        room = self.room()
        first = room.next_turn()
        end = first.summary_sources
        self.assertTrue(first.automatic)
        self.assertGreater(end, 1)
        self.assertLess(end, 7)
        self.assertEqual(first.context.kept, end)
        self.assertEqual(first.context.dropped, 7 - end)
        self.assertEqual(first.context.est_tokens, estimate_messages(first.context.messages))
        self.assertLessEqual(first.context.est_tokens, 600)
        room.finish_turn(first, Reply('Keep apples [1]', 70, 5, False))
        self.assertIn(f'另有 {7 - end} 条未纳入', room.messages[-1].text)
        turn = room.next_turn()
        self.assertFalse(turn.automatic)
        self.assertEqual(turn.seat.id, 's1')
        text = '\n'.join(m['content'] for m in turn.context.messages)
        self.assertIn('Keep apples [1]', text)
        self.assertIn('@s1 next?', text)
        room.finish_turn(turn, Reply('Answer [WAIT]', 20, 4, False))
        room.post('me', '/summary')
        extension = room.next_turn()
        text = extension.context.messages[-1]['content']
        self.assertIn('Keep apples [1]', text)
        self.assertNotIn('item 1 ', text)
        self.assertIn(f'[{end + 1}] 用户：item {end + 1}', text)
        self.assertIn('[8] Seat 1：Answer', text)
        self.assertEqual(extension.context.est_tokens, estimate_messages(extension.context.messages))
        room.finish_turn(extension, Reply('Spurious old source [2]', 91, 4, False))
        self.assertEqual(room.summary_through, end)
        room.post('me', '/summary')
        room.finish_turn(room.next_turn(), Reply('Apples [1], answer [8]', 100, 8, False))
        self.assertEqual(room.summary_through, 8)
        self.assertEqual(room.budget.spent, 302)
        self.assertIsNone(room.next_turn())

    def test_failed_or_stale_auto_summary_is_charged_and_does_not_loop(self):
        for failure in ('error', 'stale', 'bad_ref'):
            with self.subTest(failure=failure):
                room = self.room()
                turn = room.next_turn()
                reply = None
                if failure == 'stale':
                    room.post('me', '@s1 override')
                    reply = Reply('Obsolete [1]', 11, 2, False)
                elif failure == 'bad_ref':
                    reply = Reply('Outside chunk [7]', 11, 2, False)
                room.finish_turn(turn, reply)
                self.assertEqual(room.budget.spent, 13 if reply else turn.context.est_tokens)
                self.assertEqual(room.summary_through, 0)
                self.assertFalse(room.next_turn().automatic)

    def test_summary_preflight_observes_room_and_seat_budgets(self):
        room = self.room()
        room.post('me', '/seatcap s0 760')
        room.budget.charge('s0', 500, 100, False)
        room.post('me', '/summary')
        turn = room.next_turn()
        self.assertEqual(turn.seat.id, 's1')
        room.finish_turn(turn, None)
        room.budget.charge('s1', room.budget.remaining() - 160, 0, False)
        before = room.budget.spent
        room.post('me', '/summary')
        self.assertIsNone(room.next_turn())
        self.assertEqual(room.budget.spent, before)

    def test_new_stretch_rearms_auto_summary(self):
        room = self.room()
        first = room.next_turn()
        room.finish_turn(first, Reply('Apples [1]', 10, 2, False))
        for i in range(3):
            room.post('me', f'follow-up {i} ' + '梨' * 100)
        second = room.next_turn()
        self.assertTrue(second.automatic)
        self.assertGreater(second.summary_sources, first.summary_sources)
        self.assertIn('Apples [1]', second.context.messages[-1]['content'])
