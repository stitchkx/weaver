import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from server.agent_groups import AgentGroups


MEMBERS = [
    {'model': 'fixture/chat', 'role_label': '架构师', 'role_prompt': '核对设计。'},
    {'model': 'fixture/chat', 'role_label': '审查员', 'role_prompt': '核对实现。'},
]


class AgentGroupsTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.groups = AgentGroups(self.root)

    def test_register_update_remove_and_duplicate_models(self):
        group_id, group = self.groups.register('  审查组  ', MEMBERS)
        self.assertEqual(group['name'], '审查组')
        self.assertEqual(group['members'], MEMBERS)
        self.assertTrue(group['created_at'])
        self.assertEqual(self.groups.records(), {group_id: group})
        edited = self.groups.rename(group_id, '新名称')
        self.assertEqual(edited['name'], '新名称')
        self.assertEqual(edited['members'], MEMBERS)
        replacement = [{'model': 'fixture/other', 'role_label': '', 'role_prompt': ''}]
        edited = self.groups.update_members(group_id, replacement)
        self.assertEqual(edited['members'], replacement)
        self.assertEqual(edited['created_at'], group['created_at'])
        with self.assertRaises(ValueError):
            self.groups.update(group_id, name='这个名字不应保存', members=[])
        self.assertEqual(self.groups.records(), {group_id: edited})
        self.groups.remove(group_id)
        self.assertEqual(self.groups.records(), {})
        with self.assertRaises(KeyError):
            self.groups.remove(group_id)

    def test_invalid_names_and_members(self):
        for value in (None, 12, '', '   ', 'x' * 81, 'x\ry', 'x\ny', 'x\x00y', '\nx'):
            with self.subTest(name=value), self.assertRaises(ValueError):
                self.groups.register(value, MEMBERS)
        invalid_members = [None, {}, [], MEMBERS * 3, ['fixture/chat'], [{}]]
        invalid_members.extend([[dict(MEMBERS[0], **{field: value})] for field, values in (
            ('model', (None, '', '   ', 'a\x00b')),
            ('role_label', (None, 1, 'x' * 41, 'a\x00b')),
            ('role_prompt', (None, 1, 'x' * 2001, 'a\x00b')),
        ) for value in values])
        for members in invalid_members:
            with self.subTest(members=repr(members)[:120]), self.assertRaises(ValueError):
                self.groups.register('夹具', members)
        self.assertEqual(self.groups.records(), {})
        _, allowed = self.groups.register('名' * 80, [dict(MEMBERS[0], role_label='角' * 40, role_prompt='文' * 2000)] * 5)
        self.assertEqual(len(allowed['members']), 5)

    @unittest.skipUnless(os.name == 'nt', 'Windows DPAPI')
    def test_windows_new_instance_reads_sealed_records(self):
        group_id, group = self.groups.register('夹具', MEMBERS)
        self.assertEqual(AgentGroups(self.root).records(), {group_id: group})
        raw = (self.root / 'agent-groups.dpapi').read_bytes()
        self.assertNotIn(b'fixture/chat', raw)
        self.assertNotIn('核对设计。'.encode(), raw)

    def test_non_windows_records_live_only_in_the_instance(self):
        another = AgentGroups(self.root)
        with patch('server.work_history.os.name', 'posix'):
            group_id, group = self.groups.register('夹具', MEMBERS)
            self.assertEqual(self.groups.records(), {group_id: group})
            self.assertEqual(another.records(), {})
        self.assertFalse((self.root / 'agent-groups.dpapi').exists())
