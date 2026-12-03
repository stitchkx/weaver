import json
import tempfile
import unittest
from pathlib import Path

from agent_roundtable.chat import ChatRoom
from agent_roundtable.room import RoomConfig
from agent_roundtable.seats import MockSeat
from server.local import snapshot
from server.names import present
from server.store import Store


class ChatRuleTests(unittest.TestCase):
    def setUp(self):
        self.seats = [MockSeat(id=f's{i}', label=f'GPT {i}', owner='me') for i in (1, 2)]
        self.room = ChatRoom(RoomConfig(room_id='room', mode='chat', topic='Rules', owner='me'), self.seats)

    def test_multiline_preferences_and_default_prompt(self):
        first, second = self.seats
        default = self.room._chat_prompt(first)
        role = '审稿人\n比较  两个方案。'
        rule = '先讨论 "A"。\n/stop'
        self.room.post('me', '/role s1 ' + role)
        self.room.post('me', '/rule ' + rule)
        prompt = self.room._chat_prompt(first)
        self.assertIn('不使用工具或访问外部数据', prompt)
        self.assertEqual(json.loads(prompt.splitlines()[-1]), {'成员角色': role, '群规': rule})
        self.assertEqual(json.loads(self.room._chat_prompt(second).splitlines()[-1]), {'群规': rule})
        self.room.post('me', '/role s1 --clear')
        self.room.post('me', '/rule --clear')
        self.assertEqual(self.room._chat_prompt(first), default)

    def test_permissions_limits_and_closed_room(self):
        self.room.roles.add_admin('me', 'admin')
        for command, attr, target, size in [('/role s1', 'chat_roles', 's1', 300), ('/rule', 'chat_rule', None, 800)]:
            value = '🧭' * size
            self.room.post('admin', command + ' ' + value)
            expected = {target: value} if target else value
            self.assertEqual(getattr(self.room, attr), expected)
            for user, suffix, tag in [('member', ' --clear', 'denied'), ('me', ' ' + value + 'x', 'hint'), ('me', '', 'hint')]:
                self.room.post(user, command + suffix)
                self.assertEqual(self.room.events[-1]['type'], tag)
                self.assertEqual(getattr(self.room, attr), expected)
        self.room.post('me', '/role unknown reviewer')
        self.assertEqual(self.room.events[-1]['type'], 'hint')
        self.room.post('me', '/stop')
        self.room.post('me', '/rule --clear')
        self.assertTrue(self.room.chat_rule)

    def test_stored_snapshot_and_legacy_defaults(self):
        self.room.post('me', '/role s1 moderator')
        self.room.post('me', '/rule one question')
        state = snapshot(self.room)
        self.room.post('me', '/role s1 --clear')
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory))
            try:
                store.put(state)
                store.archive('room')
                archived = present(store.get('room'))
                self.assertTrue(archived['archived'])
                self.assertEqual(archived['chat_roles'], {'s1': 'moderator'})
                self.assertEqual(archived['chat_rule'], 'one question')
                del state['chat_roles'], state['chat_rule']
                legacy = present(state)
                self.assertEqual((legacy['chat_roles'], legacy['chat_rule']), ({}, ''))
            finally:
                store.close()
