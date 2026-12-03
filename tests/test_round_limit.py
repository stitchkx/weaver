import unittest

from agent_roundtable.budget import BudgetConfig
from agent_roundtable.room import Room, RoomConfig
from agent_roundtable.seats import MockSeat


class RoundLimitTests(unittest.TestCase):
    def test_last_allowed_round_closes_without_another_trigger(self):
        room = Room(RoomConfig('one', 'check', owner='owner', rounds_per_trigger=1,
                               budget=BudgetConfig(max_rounds=1)),
                    [MockSeat('seat', 'owner', 'seat', replies=['first'], final='done')])
        room.post('owner', 'start')
        self.assertEqual(room.stop_reason, 'converged:max_rounds')
        self.assertEqual(room.finals, {'seat': 'done'})