import asyncio
import codecs
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from agent_roundtable.seats import Reply
from server import work_commands, work_read_tools
from server.local import Problem
from server.work_files import WorkspaceFiles
from server.work_mode import WorkMode, parse_reply


def response(changes=(), **kwargs):
    return json.dumps(dict(summary='fixture answer', changes=list(changes), **kwargs))


real_commands_supported = unittest.skipUnless(os.name == 'nt' or sys.platform.startswith('linux'),
                                             'Command runner supports Windows and Linux')


class WritableToolTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.mode = WorkMode(lambda: None, None, None, Problem)
        self.addAsyncCleanup(self.mode.close_pool)
        self.mode.files = WorkspaceFiles(self.root)
        self.mode.workspace = dict(id='workspace', project_id='project')
        self.mode.base = {}
        self.commands = {}
        self.mode.commands = SimpleNamespace(records=lambda project_id: self.commands if project_id == 'project' else {})
        self.mode._read_prefs = lambda: {'trustedWorkProjects': {'project': True}}

    async def run_seat(self, replies, *, permission='auto_all', phase='proposal', members=1):
        row = dict(phase=phase, status='queued', usage=None, seat='s1')
        job = dict(id='job', task='Synthetic task', phase=phase, status='running', permission=permission,
                   models=['fixture'] * members, changes=[], calls=[row], workspace_id='workspace')
        self.mode.job = job
        seen = []
        stream = iter(replies)

        def reply(messages, _limit):
            seen.append(messages)
            next_reply = next(stream, None)
            if next_reply is None:
                raise AssertionError('unexpected additional model call')
            if callable(next_reply):
                next_reply = next_reply(messages)
            return Reply(next_reply, 1, 1, False)

        seat = SimpleNamespace(id='s1', model='fixture', reply=reply)
        await self.mode.call(job, self.mode.stop, seat, row,
                             [{'role': 'system', 'content': 'test'}, {'role': 'user', 'content': 'fixture'}], lambda: None)
        return job, row, seen

    def register(self, script):
        self.commands['fixed-id'] = dict(label='验证', command=[sys.executable, '-I', script], cwd='')

    def test_schema_validates_continue_and_delete(self):
        for invalid in (None, 1, 'true', []):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                parse_reply(response(continue_tools=invalid))
        deletion = dict(path='note.md', text=None, delete=True)
        self.assertEqual(parse_reply(response([deletion], continue_tools=True))['changes'], [deletion])
        with self.assertRaises(ValueError):
            parse_reply(response([dict(deletion, text='')]))
        self.assertEqual(parse_reply(response([deletion]), read_only=True)['changes'], [])

    @real_commands_supported
    async def test_automatic_write_then_command_uses_current_script(self):
        script = self.root / 'verify.py'
        script.write_text("print('previous fixture')\n", encoding='utf-8')
        self.mode.base['verify.py'] = self.mode.files.read('verify.py')
        self.register('verify.py')
        edited = "print('new fixture')\n"

        def verify_after_write(messages):
            self.assertEqual(script.read_text(encoding='utf-8'), edited)
            self.assertIn('已写入 verify.py', messages[-2]['content'])
            return '【需要运行命令：fixed-id】'

        def final(messages):
            self.assertIn('new fixture', messages[-2]['content'])
            self.assertNotIn('previous fixture', messages[-2]['content'])
            self.assertIn('退出码 0', messages[-2]['content'])
            return response()

        job, row, seen = await self.run_seat([
            response([dict(path='verify.py', text=edited)], continue_tools=True), verify_after_write, final])
        self.assertEqual(row['status'], 'completed')
        self.assertTrue(job['changes'][0]['auto_applied'])
        self.assertEqual(job['read_tool_counts'], {'s1': 2})
        self.assertIn('fixed-id', seen[0][0]['content'])
        self.assertNotIn(sys.executable, seen[0][0]['content'])

    async def test_queued_phases_require_existing_synthesis_to_apply(self):
        self.register('never-executed.py')
        for phase in ('proposal', 'discussion'):
            with self.subTest(phase=phase):
                self.mode._tool_members.clear()
                path = f'{phase}.md'
                change = dict(path=path, text='fixture')
                target = self.root / path

                def verify_pending(messages):
                    self.assertFalse(target.exists())
                    self.assertIn('尚未写入磁盘', messages[-2]['content'])
                    return response()

                job, row, seen = await self.run_seat([
                    response([change], continue_tools=True), verify_pending], phase=phase, members=2)
                self.assertEqual(row['status'], 'completed')
                self.assertNotIn('需要运行命令', seen[0][0]['content'])
                self.assertFalse(job['changes'][0]['applied'])
                await self.mode.auto_apply_changes(job)
                self.assertFalse(target.exists())
                job['phase'] = 'synthesis'
                seat = SimpleNamespace(id='s1', model='fixture')
                await self.mode.stage_changes(job, self.mode.stop, seat, 'synthesis', [change])
                await self.mode.auto_apply_changes(job)
                self.assertEqual(target.read_text(encoding='utf-8'), 'fixture')

    async def test_permission_and_unknown_id_do_not_spawn(self):
        self.register('never-executed.py')
        with patch.object(self.mode.command_processes, 'run') as run:
            for permission, members in [('read_only', 1), ('confirm_write', 1), ('auto_new', 2)]:
                with self.subTest(permission=permission, members=members):
                    self.mode._tool_members.clear()
                    _, row, seen = await self.run_seat(['【需要运行命令：fixed-id】'], permission=permission, members=members)
                    self.assertNotIn('需要运行命令', seen[0][0]['content'])
                    self.assertEqual(len(seen), 1)
                    self.assertEqual(row['status'], 'failed')
            self.mode._tool_members.clear()
            job, row, seen = await self.run_seat(['【需要运行命令：unknown-id】', response()], permission='auto_new')
            self.assertEqual(row['status'], 'completed')
            self.assertIn('未找到此命令', seen[1][-2]['content'])
            self.assertEqual(job['read_tool_counts'], {'s1': 1})
            run.assert_not_called()

    async def test_confirm_delete_uses_existing_apply_and_sha(self):
        note = self.root / 'note.md'
        original = codecs.BOM_UTF16_LE + 'fixture\r\n'.encode('utf-16-le')
        note.write_bytes(original)
        deletion = dict(path='note.md', text=None, delete=True)
        job, row, seen = await self.run_seat([response([deletion], continue_tools=True), response()])
        self.assertEqual(row['status'], 'completed')
        self.assertTrue(note.exists())
        self.assertIn('删除文件需人工确认', seen[1][-2]['content'])
        job['status'] = 'completed'
        await self.mode.auto_apply_changes(job)
        self.assertTrue(note.exists())
        choice = dict(workspace_id='workspace', job_id='job', change_id=job['changes'][0]['id'])
        for _ in range(2):
            await self.mode.apply(choice)
            self.assertFalse(note.exists())
            await self.mode.undo(choice)
            self.assertEqual(note.read_bytes(), original)

    @real_commands_supported
    async def test_cancel_and_close_stop_tracked_subprocess(self):
        script = self.root / 'wait.py'
        script.write_text('import time\ntime.sleep(30)\n', encoding='utf-8')
        self.register('wait.py')
        loop = asyncio.get_running_loop()
        collect = work_commands._collect
        for interrupt in ('cancel', 'close'):
            with self.subTest(interrupt=interrupt):
                registered = asyncio.Event()
                captured = []

                def on_collect(process, *args):
                    captured.append(process)
                    loop.call_soon_threadsafe(registered.set)
                    return collect(process, *args)

                with patch.object(work_commands, '_collect', on_collect):
                    task = asyncio.create_task(self.run_seat(['【需要运行命令：fixed-id】']))
                    await asyncio.wait_for(registered.wait(), 5)
                    started = time.monotonic()
                    if interrupt == 'cancel':
                        self.mode.cancel('job')
                    else:
                        await self.mode.begin_close()
                    job, row, seen = await asyncio.wait_for(task, 2)
                    self.assertLess(time.monotonic() - started, 2)
                    self.assertIsNotNone(captured[0].returncode)
                    self.assertEqual((job['status'], row['status'], len(seen)), ('cancelled', 'cancelled', 1))
                self.mode.stop.clear()
                self.mode._tool_members.clear()

    async def test_tool_step_settles_when_cancelled_or_closed_before_result_is_recorded(self):
        loop = asyncio.get_running_loop()
        for closing in (False, True):
            with self.subTest(closing=closing):
                self.mode.stop = threading.Event()
                self.mode._tool_members.clear()
                executing = asyncio.Event()
                release = threading.Event()

                def execute(*_, **kwargs):
                    loop.call_soon_threadsafe(executing.set)
                    if not release.wait(5):
                        raise AssertionError('tool fixture was not released')
                    return 'partial fixture result', True

                with patch.object(work_read_tools.MemberTools, 'execute', execute):
                    task = asyncio.create_task(self.run_seat(['【需要读文件：fixture.md】']))
                    try:
                        await asyncio.wait_for(executing.wait(), 5)
                        step = next(s for s in self.mode.job['steps'] if s['id'] == 'tool-s1-1')
                        self.assertEqual(step['state'], 'running')
                        if closing:
                            await self.mode.begin_close()
                        else:
                            self.mode.cancel('job')
                    finally:
                        release.set()
                        job, row, seen = await asyncio.wait_for(task, 5)
                final = next(s for s in job['steps'] if s['id'] == step['id'])
                self.assertEqual(final['state'], 'failed')
                self.assertIn('已取消', final['text'])
                self.assertEqual((row['status'], len(seen)), ('cancelled', 1))
                self.assertEqual(self.mode._tool_members['s1'].results, [])

    async def test_writes_and_reads_share_four_tool_steps(self):
        def write(index):
            return response([dict(path=f'fixture-{index}.md', text='fixture')], continue_tools=True)

        job, row, seen = await self.run_seat([
            write(0), '【需要读文件：fixture-0.md】', write(2), '【需要读文件：fixture-2.md】', write(4)])
        self.assertEqual(row['status'], 'completed')
        self.assertEqual(job['read_tool_counts'], {'s1': work_read_tools.LIMIT})
        self.assertEqual(len(seen), work_read_tools.LIMIT + 1)
        self.assertIn(work_read_tools.FINAL, seen[-1][0]['content'])
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ['fixture-0.md', 'fixture-2.md'])

    async def test_cancellation_after_dispatch_skips_filesystem_apply(self):
        dispatched = asyncio.Event()
        release = threading.Event()
        loop = asyncio.get_running_loop()
        to_thread = asyncio.to_thread

        async def delay_write(fn, *args, **kwargs):
            if getattr(fn, '__func__', None) is WorkspaceFiles.read:
                return await to_thread(fn, *args, **kwargs)

            def queued_write():
                loop.call_soon_threadsafe(dispatched.set)
                if not release.wait(5):
                    raise AssertionError('queued fixture was not released')
                return fn(*args, **kwargs)

            return await to_thread(queued_write)

        change = dict(path='cancelled.md', text='fixture')
        with (patch('server.work_mode.asyncio.to_thread', delay_write),
              patch.object(self.mode.files, 'apply', wraps=self.mode.files.apply) as apply):
            task = asyncio.create_task(self.run_seat([response([change], continue_tools=True)]))
            start_blocked = False
            try:
                await asyncio.wait_for(dispatched.wait(), 5)
                self.mode.cancel('job')
                try:
                    self.mode.idle()
                except Problem:
                    start_blocked = True
            finally:
                release.set()
                job, row, _ = await asyncio.wait_for(task, 5)
            apply.assert_not_called()
        self.assertEqual(row['status'], 'cancelled')
        self.assertFalse(job['changes'][0]['applied'])
        self.assertFalse((self.root / change['path']).exists())
        self.assertTrue(start_blocked)
        self.mode.idle()

    async def test_final_auto_apply_skips_queued_write_on_cancel(self):
        job, _, _ = await self.run_seat([response([dict(path='final.md', text='fixture')])])
        self.assertFalse((self.root / 'final.md').exists())
        dispatched = asyncio.Event()
        release = asyncio.Event()
        to_thread = asyncio.to_thread

        async def dispatch(fn, *args):
            dispatched.set()
            await release.wait()
            return await to_thread(fn, *args)

        with (patch('server.work_mode.asyncio.to_thread', dispatch),
              patch.object(self.mode.files, 'apply', wraps=self.mode.files.apply) as apply):
            pending = asyncio.create_task(self.mode.auto_apply_changes(job))
            start_blocked = False
            try:
                await asyncio.wait_for(dispatched.wait(), 5)
                self.mode.cancel(job['id'])
                try:
                    self.mode.idle()
                except Problem:
                    start_blocked = True
            finally:
                release.set()
                await asyncio.wait_for(pending, 5)
            self.assertEqual(job['status'], 'cancelled')
            self.assertFalse((self.root / 'final.md').exists())
            apply.assert_not_called()
        self.assertFalse(job['changes'][0]['applied'])
        self.assertTrue(start_blocked)
        self.mode.idle()

    async def test_auto_new_preserves_existing_file_and_reports_blocked_changes(self):
        note = self.root / 'note.md'
        note.write_text('existing', encoding='utf-8')
        changes = [dict(path='note.md', text='revised'), dict(path='new.md', text='⟦邮箱1⟧')]
        job, row, seen = await self.run_seat([response(changes, continue_tools=True), response()], permission='auto_new')
        self.assertEqual(row['status'], 'completed')
        self.assertEqual(note.read_text(encoding='utf-8'), 'existing')
        self.assertFalse((self.root / 'new.md').exists())
        self.assertTrue(all(not change['applied'] for change in job['changes']))
        self.assertIn('当前权限仅自动新建文件', seen[1][-2]['content'])
        self.assertIn('包含残留脱敏占位符，需人工检查', seen[1][-2]['content'])

    async def test_no_continue_preserves_normal_final_reply(self):
        for fields in ({}, {'continue_tools': False}):
            with self.subTest(fields=fields):
                job, row, seen = await self.run_seat([response([dict(path='new.md', text='fixture')], **fields)])
                self.assertEqual(len(seen), 1)
                self.assertEqual(row['status'], 'completed')
                self.assertFalse((self.root / 'new.md').exists())
                job['status'] = 'completed'
                self.assertFalse(job['changes'][0]['applied'])
