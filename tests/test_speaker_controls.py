import unittest

from agent_roundtable.chat import ChatRoom
from agent_roundtable.room import RoomConfig
from agent_roundtable.seats import MockSeat, Reply


class SpeakerControlTests(unittest.TestCase):
    def room(self, models=('lab/alpha', 'lab/bravo', 'lab/gpt-sol-3')):
        seats = [MockSeat(id=f's{i}', owner=f'u{i}', label=model.split('/')[-1], model=model)
                 for i, model in enumerate(models)]
        return ChatRoom(RoomConfig(room_id='test', mode='chat', topic='routing', owner='me'), seats)

    def ask(self, room, text, user='me'):
        room.post(user, text)
        replies = []
        while turn := room.next_turn():
            replies.append(turn.seat.id)
            room.finish_turn(turn, Reply('ok', 3, 2, False))
        return replies

    def test_scoped_exclusions_and_other_members_in_either_order(self):
        for text in ('这轮 bravo 先旁听，其他人接着聊', '其他人接着聊，这轮 bravo 先旁听',
                     '这次不要让 bravo 发言', '本轮，除了 bravo 以外，大家都说说吧',
                     '这轮 bravo，你先别插嘴', '这一轮让 bravo 当听众吧'):
            with self.subTest(text=text):
                room = self.room()
                self.assertEqual(self.ask(room, text), ['s0', 's2'])
                self.assertEqual(self.ask(room, '继续讨论'), ['s0', 's1', 's2'])

    def test_persistent_silence_and_explicit_resume(self):
        for text in ('以后让 bravo 先旁听，继续讨论', '先别让 bravo 开口', 'bravo，你先别插嘴',
                     'bravo 就先当听众吧', '麻烦让 bravo 暂时别插话了好吗？'):
            with self.subTest(text=text):
                room = self.room()
                self.assertEqual(self.ask(room, text), ['s0', 's2'])
                self.assertEqual(self.ask(room, '@bravo'), [])
                self.assertEqual(self.ask(room, '大家继续回答'), ['s0', 's2'])
                self.assertEqual(self.ask(room, '请让 bravo 恢复发言，只听 @bravo 的看法'), ['s1'])

    def test_last_real_speaker_and_mixed_references(self):
        room = self.room()
        self.assertEqual(self.ask(room, '只请上一位回答'), [])
        self.assertEqual(self.ask(room, '@BRAVO 回答'), ['s1'])
        for tag in ('summary', 'pass'):
            room._append(kind='ai', author='alpha', seat_id='s0', text='other', tag=tag)
        self.assertEqual(self.ask(room, '只让 sol 和刚才发言的那位回答'), ['s1', 's2'])
        self.assertEqual(self.ask(room, '@sol，@alpha，请评价'), ['s0', 's2'])
        self.assertEqual(self.ask(room, '这轮 bravo 别说话，@sol 你怎么看'), ['s2'])

    def test_ordinary_text_and_quotations(self):
        for text in ('别让它静音', '请解释「让 bravo 别说话了」这句话', 'bravo 可以发言吗？',
                     '不要静音 bravo', '为什么要让 bravo 先旁听？', '静音 bravo 是什么意思？',
                     '除了 bravo，还有哪些模型支持这个功能？', '`@sol` 是什么？',
                     '> bravo\n> 静音 @alpha\n\n谁来解释？', '```\n静音 bravo\n@sol\n```\n请解释'):
            with self.subTest(text=text):
                room = self.room()
                self.assertEqual(self.ask(room, text), ['s0', 's1', 's2'])
                self.assertFalse(room.muted)

    def test_atomic_failures_no_turns_or_partial_changes(self):
        for text, user in [('静音 alpha，@absent 请回答', 'me'), ('静音 alpha 和 bravo', 'u0'),
                           ('只让 sol 回答', 'me'), ('只让 @unknown 回答', 'me')]:
            with self.subTest(text=text):
                room = self.room(('alpha', 'bravo-sol', 'gpt-sol'))
                self.assertEqual(self.ask(room, text, user), [])
                self.assertFalse(room.muted)
                self.assertEqual(room.budget.spent, 0)
                self.assertFalse(any(e['type'] == 'mute' for e in room.events))

    def test_exception_predicates_and_mixed_control_clauses(self):
        for text, expected in [('这轮除了 bravo 以外，其他人先别发言', ['s1']),
                               ('除了 bravo，sol 回答', ['s2']),
                               ('静音 bravo，sol 回答这个问题', ['s2']),
                               ('只让 sol，alpha 回答', ['s0', 's2']),
                               ('这次不要让 nonexistent 说话', [])]:
            with self.subTest(text=text):
                self.assertEqual(self.ask(self.room(), text), expected)

    def test_exact_names_win_over_inferred_aliases(self):
        room = self.room(('bravo', 'bravo-sol'))
        self.assertEqual(self.ask(room, '@bravo'), ['s0'])
        self.assertEqual(self.ask(room, '只听 sol 的意见'), ['s1'])

    def test_admin_mute_protection(self):
        room = self.room()
        room.post('me', '/mute s1')
        self.assertEqual(self.ask(room, 'bravo 恢复发言', 'u1'), [])
        self.assertEqual(room.muted, {'s1': 'admin'})
