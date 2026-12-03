import unittest

from server.local import prepare_room
from server.names import present


class ParticipantNames(unittest.TestCase):
    def test_named_duplicate_mention_routes_only_to_second(self):
        room = prepare_room(dict(topic='Tea', models=['codex/gpt-test', 'codex/gpt-test-x', 'codex/gpt-test'],
                                 room_tokens=50000, reply_tokens=160, context_tokens=900, max_rounds=4,
                                 converge_at=0.8, blind=False, mode='chat'), 'test')
        self.assertEqual([s.label for s in room.seats], ['gpt-test 1号', 'gpt-test-x', 'gpt-test 2号'])
        room.post('owner', '@gpt-test 2号，你怎么看？')
        self.assertEqual(room.next_turn().seat.id, 's3')

    def test_archive_uses_room_models_and_keeps_original_text(self):
        room = dict(seats=[dict(id='s1', label='1 · codex/gpt-test'), dict(id='s2', label='2 · codex/gpt-test')],
                    messages=[dict(kind='human',author='owner',text='问 @S2'),dict(kind='ai',author='1 · codex/gpt-test',text='hi')])
        user, ai = present(room)['messages']
        self.assertEqual((user['display_author'],user['display_text'],ai['display_author']), ('用户','问 @gpt-test 2号','gpt-test 1号'))
        self.assertEqual(room['messages'][0]['text'], '问 @S2')
