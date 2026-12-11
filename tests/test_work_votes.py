import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from agent_roundtable.seats import Reply
from agent_roundtable.tokens import estimate_messages
from server import work_discussion
from server.local import Problem
from server.work_files import WorkspaceFiles
from server.work_history import WorkHistory
from server.work_mode import AUTO_ALL, CONFIRM_WRITE, WorkMode


class WorkVoteTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.note = root / 'note.md'
        self.note.write_bytes(b'original')
        self.models = ['fixture/a', 'fixture/b', 'fixture/c']
        service = SimpleNamespace(calls=None, providers=SimpleNamespace(routes=lambda: self.models))
        self.mode = WorkMode(lambda: service, None, None, Problem)
        self.addAsyncCleanup(self.mode.close_pool)
        self.mode.files = WorkspaceFiles(root)
        self.mode.workspace = dict(id='workspace')
        self.mode.base = {'note.md': self.mode.files.read('note.md')}
        self.mode.context = dict(task='Update note', files={'note.md': 'original'})

    async def finish_passes(self):
        while self.mode.runners:
            await asyncio.wait_for(asyncio.gather(*self.mode.runners), 5)

    async def run_review(self, review_fields, *, failed_proposal=None, other_fields=None, permission=CONFIRM_WRITE,
                         roles=None, review_limit=None):
        requests = []
        other_fields = other_fields or {}

        def make_seat(seat_id, model):
            def reply(messages, _max_tokens):
                payload = json.loads(messages[1]['content'])
                phase = 'review' if 'peer_proposals' in payload else payload.get('phase', 'proposal')
                requests.append((phase, seat_id, messages[0]['content'], payload))
                if phase == 'proposal' and seat_id == failed_proposal:
                    return Reply('invalid proposal', 1, 1, False)
                changes = [{'path': 'note.md', 'text': seat_id}] if phase == 'proposal' else []
                fields = review_fields.get(seat_id, {}) if phase == 'review' else other_fields
                return Reply(json.dumps(dict(summary=f'{phase} {seat_id}', changes=changes, **fields)), 1, 1, False)
            return SimpleNamespace(id=seat_id, model=model, reply=reply)

        mode = self.mode
        mode.seats = [make_seat(f's{i}', model) for i, model in enumerate(self.models, 1)]
        mode.job = dict(id=uuid4().hex, task='Update note', workspace_id='workspace', phase='proposal', status='running',
                        reviewed=False, calls=[], changes=[], models=self.models, permission=permission, roles=roles or {})
        mode.launch(mode.seats, mode.messages(mode.context))
        await self.finish_passes()
        if review_limit is not None:
            mode.max_input = lambda: review_limit
        await mode.review(mode.job['id'])
        await self.finish_passes()
        return mode.job, requests

    async def test_review_requests_and_counts_valid_votes(self):
        approve = dict(seat='s1', stance='approve')
        revise = dict(seat='s1', stance='revise')
        job, requests = await self.run_review({'s2': {'vote': approve}, 's3': {'vote': revise}})
        self.assertEqual(job['vote_summary'], {'s1': {'approve': 1, 'revise': 1}})
        rows = [r for r in job['calls'] if r['phase'] == 'review']
        self.assertEqual([r.get('vote') for r in rows], [None, approve, revise])
        self.assertTrue(all(r['status'] == 'completed' for r in rows))
        for phase, _, prompt, payload in requests:
            if phase == 'review':
                self.assertIn('"vote"', prompt)
                self.assertIn('peer_proposals', prompt)
                self.assertEqual([peer['seat'] for peer in payload['peer_proposals']], ['s1', 's2', 's3'])
            else:
                self.assertNotIn('"vote"', prompt)

    async def test_review_without_votes_preserves_comments(self):
        job, _ = await self.run_review({})
        rows = [r for r in job['calls'] if r['phase'] == 'review']
        self.assertEqual([(r['status'], r['summary'], r['error']) for r in rows],
                         [('completed', f'review s{i}', None) for i in range(1, 4)])
        self.assertTrue(all('vote' not in row for row in rows))
        self.assertEqual(job.get('vote_summary'), {})

    async def test_invalid_votes_are_ignored_without_rejecting_reviews(self):
        for invalid in (
            {'seat': 's1', 'stance': 'approve'},  # Self vote.
            {'seat': 's3', 'stance': 'approve'},  # This seat's proposal failed.
            {'seat': 's99', 'stance': 'approve'},
            {'seat': 's2', 'stance': 'abstain'},
            {'seat': 's2', 'stance': ['approve']},
            {'seat': ['s2'], 'stance': 'approve'},
            {'seat': 's2'}, {'stance': 'approve'}, {}, [], None,
        ):
            with self.subTest(vote=invalid):
                valid = {'seat': 's1', 'stance': 'revise'}
                job, _ = await self.run_review({'s1': {'vote': invalid}, 's2': {'vote': valid}}, failed_proposal='s3')
                first, second = [r for r in job['calls'] if r['phase'] == 'review']
                self.assertEqual((first['status'], first['summary'], first['error']), ('completed', 'review s1', None))
                self.assertNotIn('vote', first)
                self.assertEqual(second['vote'], valid)
                self.assertEqual(job.get('vote_summary'), {'s1': {'approve': 0, 'revise': 1}})

    async def test_other_phases_ignore_vote(self):
        job, _ = await self.run_review({}, other_fields={'vote': {'seat': 's2', 'stance': 'approve'}})
        await work_discussion.decide(self.mode, job['id'], dict(decision_id=job['decision']['id'], rounds=1, direction=''))
        await self.finish_passes()
        for phase in ('proposal', 'discussion', 'synthesis'):
            with self.subTest(phase=phase):
                rows = [r for r in job['calls'] if r['phase'] == phase]
                self.assertEqual(len(rows), 1 if phase == 'synthesis' else 3)
                for row in rows:
                    self.assertEqual(row['status'], 'completed')
                    self.assertEqual(row['summary'], f"{phase} {row['seat']}")
                    self.assertNotIn('vote', row)
        self.assertEqual(job.get('vote_summary'), {})

    async def test_unanimous_votes_leave_the_choice_to_explicit_apply(self):
        approve = {'vote': {'seat': 's1', 'stance': 'approve'}}
        job, _ = await self.run_review({'s2': approve, 's3': approve}, permission=AUTO_ALL)
        self.assertEqual(job.get('vote_summary'), {'s1': {'approve': 2, 'revise': 0}})
        self.assertEqual(self.note.read_bytes(), b'original')
        self.assertTrue(all(not change['applied'] for change in job['changes']))
        choice = next(c for c in job['changes'] if c['seat'] == 's2')
        await self.mode.apply(dict(workspace_id='workspace', job_id=job['id'], change_id=choice['id']))
        self.assertTrue(choice['applied'])
        self.assertEqual(self.note.read_bytes(), b's2')

    async def test_review_omits_vote_guidance_only_for_seats_without_room(self):
        role = 'A detailed fixture role. ' * 30
        roles = {self.models[0]: role}
        _, roomy_requests = await self.run_review({}, roles=roles)
        payload = next(payload for phase, _, _, payload in roomy_requests if phase == 'review')
        review_messages = self.mode.messages(payload)
        baseline = self.mode.seat_messages(review_messages, 's1', self.models[0], role)
        limit = estimate_messages(baseline)

        job, requests = await self.run_review({}, roles=roles, review_limit=limit)
        reviews = {seat: prompt for phase, seat, prompt, _ in requests if phase == 'review'}
        self.assertEqual(reviews['s1'], baseline[0]['content'])
        self.assertIn('"vote"', reviews['s2'])
        self.assertIn('"vote"', reviews['s3'])
        self.assertEqual(job['status'], 'completed')

    async def test_followup_preserves_vote_totals_on_the_prior_turn(self):
        vote = {'seat': 's1', 'stance': 'approve'}
        prior, _ = await self.run_review({'s2': {'vote': vote}})
        mode = self.mode
        seats = {seat.id: seat for seat in mode.seats}
        mode.local_seat = lambda data, *_: seats[data['id']]
        mode.history = WorkHistory(self.note.parent, root=self.note.parent)

        followup = await mode.start(dict(workspace_id='workspace', client_id=uuid4().hex,
                                         task='Follow up', models=self.models, files=['note.md']))
        await self.finish_passes()
        self.assertNotIn('vote_summary', followup)
        [snapshot] = followup['turns']
        self.assertEqual(snapshot['id'], prior['id'])
        self.assertEqual(snapshot.get('vote_summary'), {'s1': {'approve': 1, 'revise': 0}})
        self.assertEqual(mode.history.load('workspace')['turns'][0]['vote_summary'], snapshot['vote_summary'])
