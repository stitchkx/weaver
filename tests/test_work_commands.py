import concurrent.futures
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from server import work_commands
from server.work_commands import CommandProcesses, WorkCommands, command_cwd
from server.work_files import WorkspaceFiles


class CommandStorageTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = WorkCommands(directory.name)

    def test_project_scoped_crud(self):
        cid, record = self.store.register('one', 'Run tests', ['pytest', '-q'], '')
        other_id, other = self.store.register('two', 'Run tests', ['pytest'], '')
        self.assertEqual(record['project_id'], 'one')
        self.assertEqual(self.store.records('one'), {cid: record})
        self.assertEqual(self.store.records('two'), {other_id: other})
        with self.assertRaises(KeyError):
            self.store.update('two', cid, label='Wrong project')
        with self.assertRaises(KeyError):
            self.store.remove('two', cid)
        updated = self.store.update('one', cid, label='Run lint', command=['lint'], cwd='tools')
        self.assertEqual(updated, dict(record, label='Run lint', command=['lint'], cwd='tools'))
        self.assertEqual(self.store.update('one', cid, cwd=''), dict(updated, cwd=''))
        self.store.remove('one', cid)
        self.assertEqual(self.store.records('one'), {})
        self.assertEqual(self.store.records('two'), {other_id: other})
        self.store.remove_project('two')
        self.assertEqual(self.store.records('two'), {})

    @unittest.skipUnless(os.name == 'nt', 'DPAPI persistence requires Windows')
    def test_dpapi_round_trip(self):
        cid, record = self.store.register('one', 'Run tests', ['pytest'], '')
        self.assertNotIn(b'Run tests', self.store.file.read_bytes())
        self.assertEqual(WorkCommands(self.store.directory).records('one'), {cid: record})

    def test_rejects_invalid_record_fields(self):
        invalid = {
            'label': [None, '', ' ', 3, 'x' * 81, 'a\rb', 'a\nb', 'a\x00b', '\nvalid'],
            'command': [[], ['x'] * 21, ('x',), 'x', [1], [''], ['x' * 201], ['a\x00b']],
            'cwd': [None, 3, '..', '.', 'a/../b', '/tmp', 'C:/tmp', 'C:tmp', 'a\\b',
                    'a//b', 'a/', 'a\x00b', 'a.'],
        }
        valid = dict(label='Run', command=['pytest'], cwd='')
        cid, record = self.store.register('one', **valid)
        for key, values in invalid.items():
            for value in values:
                with self.subTest(key=key, value=value):
                    with self.assertRaises(ValueError):
                        self.store.register('one', **(valid | {key: value}))
                    with self.assertRaises(ValueError):
                        self.store.update('one', cid, **{key: value})
        self.assertEqual(self.store.records('one'), {cid: record})

    def test_preserves_argv_at_validation_limits(self):
        argv = ['x' * 200] * 18 + ['two words', ' padded  ']
        _, record = self.store.register('one', 'x' * 80, argv, '')
        self.assertEqual(record['command'], argv)


@unittest.skipUnless(os.name == 'nt' or sys.platform.startswith('linux'), 'Command runner supports Windows and Linux')
class CommandRunnerTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        tmp = Path(directory.name).resolve()
        self.root = tmp / 'project'
        self.root.mkdir()
        self.files = WorkspaceFiles(self.root)
        self.runner = CommandProcesses()
        self.stop = threading.Event()

    def run_python(self, code, *args, cwd=''):
        return self.runner.run('job', self.files, dict(command=[sys.executable, '-c', code, *args], cwd=cwd), self.stop)

    def start_worker(self, code):
        pool = concurrent.futures.ThreadPoolExecutor(1)
        self.addCleanup(pool.shutdown)
        self.addCleanup(self.runner.terminate)
        self.addCleanup(self.stop.set)
        return pool.submit(self.run_python, code)

    def test_fixed_argv_runs_current_script_contents(self):
        script = self.root / 'verify.py'
        registry = WorkCommands(self.root.parent)
        _, record = registry.register('one', 'Verify', [sys.executable, script.name, 'a & b'], '')
        for version in ('old', 'new'):
            script.write_text(f'import sys\nprint({version!r}, sys.argv[1])\n', encoding='utf-8')
            result = self.runner.run('job', self.files, record, self.stop)
            self.assertEqual(result['returncode'], 0)
            self.assertEqual(result['stdout'].strip(), f'{version} a & b')
            self.assertEqual(result['stderr'], '')
            self.assertFalse(result['truncated'] or result['timed_out'] or result['cancelled'])

    @unittest.skipUnless(os.name == 'nt', 'Windows batch execution')
    def test_windows_batch_command_relative_to_selected_cwd(self):
        folder = self.root / 'folder'
        folder.mkdir()
        for extension in ('.cmd', '.bat'):
            with self.subTest(extension=extension):
                batch = folder / ('test script' + extension)
                batch.write_text('@echo off\necho %~1\nexit /b 7\n', encoding='ascii')
                record = dict(command=['./' + batch.name, 'fixed value'], cwd='folder')
                result = self.runner.run('job', self.files, record, self.stop)
                self.assertEqual(result['returncode'], 7, result)
                self.assertEqual(result['stdout'].strip(), 'fixed value')

    def test_minimal_environment_and_relative_cwd(self):
        folder = self.root / 'sub' / 'dir'
        folder.mkdir(parents=True)
        self.assertEqual(command_cwd(self.files, 'sub/dir'), folder)
        code = 'import os; print(os.getcwd()); print(os.getenv("WEAVER_FAKE_TOKEN")); print(bool(os.getenv("PATH")))'
        with patch.dict(os.environ, {'WEAVER_FAKE_TOKEN': 'synthetic-secret'}):
            result = self.run_python(code, cwd='sub/dir')
        self.assertEqual(result['returncode'], 0, result)
        self.assertEqual(result['stdout'].splitlines(), [str(folder), 'None', 'True'])

    def test_cwd_rechecked_at_execution(self):
        folder = self.root / 'sub'
        folder.mkdir()
        self.assertEqual(command_cwd(self.files, 'sub'), folder)
        folder.rmdir()
        folder.write_text('not a directory', encoding='ascii')
        with self.assertRaises((ValueError, OSError)):
            self.run_python('print("must not start")', cwd='sub')

    @unittest.skipUnless(os.name == 'nt', 'Windows suspended process launch')
    def test_windows_cwd_identity_mismatch_after_job_assignment_aborts_launch(self):
        (self.root / 'sub').mkdir()
        other = self.root / 'other'
        other.mkdir()
        other_identity = other.stat()
        assign_job = work_commands._assign_job
        verify_directory = self.files.verify_directory
        popen = work_commands.subprocess.Popen
        children = []
        assigned = False

        def create_child(*args, **kwargs):
            process = popen(*args, **kwargs)
            children.append(process)
            return process

        def assign_child(job, process):
            nonlocal assigned
            assigned = bool(assign_job(job, process))
            return assigned

        def verify(parts, expected):
            verify_directory(parts, other_identity if assigned else expected)

        with (patch.object(work_commands.subprocess, 'Popen', side_effect=create_child),
              patch.object(work_commands, '_assign_job', side_effect=assign_child),
              patch.object(work_commands, '_resume', side_effect=AssertionError('unexpected resume')) as resume,
              patch.object(self.files, 'verify_directory', side_effect=verify)):
            with self.assertRaisesRegex(ValueError, 'Workspace directory changed'):
                self.run_python('pass', cwd='sub')
        self.assertTrue(assigned)
        resume.assert_not_called()
        self.assertEqual(len(children), 1)
        self.assertIsNotNone(children[0].returncode)
        self.assertEqual(self.runner._running, {})

    def test_cancellation_during_cwd_verification_is_prompt_and_prevents_launch(self):
        verifying = threading.Event()
        release = threading.Event()
        verify_directory = self.files.verify_directory

        def verify(*args):
            verifying.set()
            self.assertTrue(release.wait(5), 'cwd verification was not released')
            verify_directory(*args)

        with (patch.object(self.files, 'verify_directory', side_effect=verify),
              patch.object(work_commands.subprocess, 'Popen', side_effect=AssertionError('unexpected launch')),
              concurrent.futures.ThreadPoolExecutor(2) as pool):
            worker = pool.submit(self.run_python, 'pass')
            try:
                self.assertTrue(verifying.wait(2), 'cwd verification did not start')
                self.stop.set()
                pool.submit(self.runner.terminate, 'job').result(timeout=2)
            finally:
                release.set()
            result = worker.result(timeout=2)
        self.assertTrue(result['cancelled'])
        self.assertIsNone(result['returncode'])

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Linux descriptor-backed cwd')
    def test_linux_launch_uses_pinned_cwd_without_inheriting_descriptor(self):
        from subprocess import Popen

        folder = self.root / 'sub'
        folder.mkdir()
        pinned = self.root / 'pinned'
        outside = self.root.parent / 'outside'
        outside.mkdir()

        def swap_and_launch(argv, *, cwd, **kwargs):
            folder.rename(pinned)
            folder.symlink_to(outside, target_is_directory=True)
            return Popen([*argv, Path(cwd).name], cwd=cwd, **kwargs)

        code = ('import os, sys\nprint(os.getcwd())\n'
                'try:\n    os.fstat(int(sys.argv[1]))\n'
                'except OSError:\n    print("descriptor closed")\n')
        with patch.object(work_commands.subprocess, 'Popen', side_effect=swap_and_launch):
            result = self.run_python(code, cwd='sub')
        self.assertEqual(result['stdout'].splitlines(), [str(pinned), 'descriptor closed'], result)

    def test_cwd_rejects_link_outside_project(self):
        outside = self.root.parent / 'outside'
        outside.mkdir()
        link = self.root / 'linked'
        if os.name == 'nt':
            import subprocess
            subprocess.run(['cmd.exe', '/c', 'mklink', '/J', str(link), str(outside)],
                           check=True, capture_output=True, shell=False)
        else:
            link.symlink_to(outside, target_is_directory=True)
        with self.assertRaises((ValueError, OSError)):
            command_cwd(self.files, 'linked')

    def test_bare_name_uses_only_absolute_host_path(self):
        name = Path(sys.executable).name
        project_executable = self.root / name
        project_executable.write_text('not an executable')
        project_executable.chmod(0o755)
        record = dict(command=[name, '-c', 'print("host interpreter")'], cwd='')
        with patch.dict(os.environ, {'PATH': os.pathsep.join(['.', 'relative', str(Path(sys.executable).parent)])}):
            result = self.runner.run('job', self.files, record, self.stop)
        self.assertEqual(result['stdout'].strip(), 'host interpreter', result)

    def test_drains_both_streams_beyond_bounded_capture(self):
        limit = work_commands.MAX_OUTPUT_BYTES
        code = ('import os, sys\n'
                'for _ in range(16):\n'
                '    os.write(1, b"o" * int(sys.argv[1]))\n'
                '    os.write(2, b"e" * int(sys.argv[1]))\n')
        result = self.run_python(code, str(limit))
        self.assertEqual(result['returncode'], 0, result)
        self.assertEqual(result['stdout'], 'o' * limit)
        self.assertEqual(result['stderr'], 'e' * limit)
        self.assertTrue(result['truncated'])

    def test_timeout_stops_and_reaps_command(self):
        with patch.object(work_commands, 'COMMAND_TIMEOUT_S', 0.4):
            started = time.monotonic()
            result = self.run_python('import time; print("started", flush=True); time.sleep(30)')
        self.assertLess(time.monotonic() - started, 2)
        self.assertTrue(result['timed_out'])
        self.assertFalse(result['cancelled'])
        self.assertIsNotNone(result['returncode'])
        self.assertIn('started', result['stdout'])

    def test_cancel_does_not_wait_for_timeout(self):
        ready = self.root / 'ready'
        future = self.start_worker('from pathlib import Path; import time; Path("ready").touch(); time.sleep(30)')
        deadline = time.monotonic() + 5
        while not ready.exists():
            self.assertLess(time.monotonic(), deadline, 'child did not start')
            self.stop.wait(0.01)
        started = time.monotonic()
        self.stop.set()
        self.runner.terminate('job')
        result = future.result(timeout=2)
        self.assertLess(time.monotonic() - started, 2)
        self.assertTrue(result['cancelled'])
        self.assertFalse(result['timed_out'])
        self.assertIsNotNone(result['returncode'])

    def test_pre_cancelled_command_is_never_launched(self):
        self.stop.set()
        result = self.run_python('from pathlib import Path; Path("ran").touch()')
        self.assertTrue(result['cancelled'])
        self.assertIsNone(result['returncode'])
        self.assertFalse((self.root / 'ran').exists())

    def test_descendant_holding_pipes_stops_on_completion_and_cancel(self):
        (self.root / 'child.py').write_text(
            'import os, time\nfrom pathlib import Path\n'
            'held = open("held", "a")\n'
            'if os.name != "nt":\n    import fcntl\n    fcntl.flock(held, fcntl.LOCK_EX)\n'
            'Path("child.pid").write_text(str(os.getpid()))\n'
            'time.sleep(8)\n')
        code = ('import subprocess, sys, time\nfrom pathlib import Path\n'
                'subprocess.Popen([sys.executable, "child.py"], close_fds=False)\n'
                'while not Path("finish").exists(): time.sleep(0.01)\n'
                'print("parent done", flush=True)\n')
        for cancelled in (False, True):
            with self.subTest(cancelled=cancelled):
                self.stop.clear()
                (self.root / 'finish').unlink(missing_ok=True)
                child_pid = self.root / 'child.pid'
                child_pid.unlink(missing_ok=True)
                future = self.start_worker(code)
                deadline = time.monotonic() + 5
                while not child_pid.exists() or not child_pid.read_text():
                    self.assertLess(time.monotonic(), deadline, 'descendant did not start')
                    self.stop.wait(0.01)
                if os.name == 'nt':
                    import _winapi
                    handle = _winapi.OpenProcess(0x100000, False, int(child_pid.read_text()))
                    self.addCleanup(_winapi.CloseHandle, handle)
                if cancelled:
                    self.stop.set()
                    self.runner.terminate('job')
                else:
                    (self.root / 'finish').touch()
                result = future.result(timeout=2)
                self.assertEqual(result['cancelled'], cancelled)
                if not cancelled:
                    self.assertEqual(result['returncode'], 0, result)
                    self.assertEqual(result['stdout'].strip(), 'parent done')
                if os.name == 'nt':
                    self.assertEqual(_winapi.WaitForSingleObject(handle, 1000), _winapi.WAIT_OBJECT_0)
                else:
                    import fcntl
                    with (self.root / 'held').open('a') as held:
                        deadline = time.monotonic() + 1
                        while True:
                            try:
                                fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
                                break
                            except BlockingIOError:
                                self.assertLess(time.monotonic(), deadline, 'descendant still holds the file')
                                time.sleep(0.01)


@unittest.skipUnless(sys.platform == 'darwin', 'Darwin fail-closed launch')
class DarwinCommandRunnerTests(unittest.TestCase):
    def test_runner_refuses_to_launch(self):
        with tempfile.TemporaryDirectory() as directory:
            files = WorkspaceFiles(Path(directory).resolve())
            with self.assertRaises(OSError):
                CommandProcesses().run('job', files, dict(command=[sys.executable, '-V'], cwd=''), threading.Event())
