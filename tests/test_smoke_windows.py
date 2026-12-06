"""Regression tests for the Windows archive smoke test's error handling."""
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from zipfile import ZipFile


@unittest.skipUnless(sys.platform == 'win32', 'Windows file sharing semantics')
class WindowsSmokeTests(unittest.TestCase):
    def test_webview_accepts_ready_marker(self):
        import asyncio
        from scripts import smoke_windows

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'desktop-startup.log').touch()
            (root / 'desktop-ready').write_text('ready', encoding='ascii')
            with (patch.object(smoke_windows.win32event, 'WaitForSingleObject',
                               return_value=smoke_windows.win32event.WAIT_TIMEOUT),
                  redirect_stdout(StringIO()) as output):
                asyncio.run(smoke_windows.check_webview(None, root / 'profile'))
            self.assertIn('authenticated WebSocket passed', output.getvalue())

    def test_job_assignment_failure_survives_failed_process_cleanup(self):
        from scripts import smoke_windows

        for termination_error, expected_cleanup_error in (
            (OSError('termination denied'), 'termination denied'),
            (None, 'still running after terminating the unassigned process'),
        ):
            with self.subTest(cleanup_error=expected_cleanup_error):
                process, thread, job = MagicMock(), MagicMock(), MagicMock()
                errors = StringIO()
                with (
                    patch.object(smoke_windows.win32job, 'CreateJobObject', return_value=job),
                    patch.object(smoke_windows.win32job, 'QueryInformationJobObject',
                                 return_value={'BasicLimitInformation': {'LimitFlags': 0}}),
                    patch.object(smoke_windows.win32job, 'SetInformationJobObject'),
                    patch.object(smoke_windows.win32process, 'CreateProcess', return_value=(process, thread, 1, 0)),
                    patch.object(smoke_windows.win32job, 'AssignProcessToJobObject',
                                 side_effect=RuntimeError('job assignment denied')),
                    patch.object(smoke_windows.win32api, 'TerminateProcess', side_effect=termination_error),
                    patch.object(smoke_windows.win32event, 'WaitForSingleObject',
                                 return_value=smoke_windows.win32event.WAIT_TIMEOUT),
                    redirect_stderr(errors),
                    self.assertRaisesRegex(RuntimeError, 'job assignment denied'),
                    smoke_windows.launch(Path('Weaver.exe'), Path('data'), Path('webview')),
                ):
                    self.fail('The process must not be resumed after job assignment fails')
                self.assertIn(expected_cleanup_error, errors.getvalue())
                process.Close.assert_called_once()
                thread.Close.assert_called_once()
                job.Close.assert_called_once()

    def test_success_reports_archive_sha256(self):
        from scripts import smoke_windows

        @contextmanager
        def simulate_launch(exe, data, profile):
            data.mkdir()
            (data / 'rooms.sqlite3').touch()
            yield None, 0

        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / 'fixture.zip'
            with ZipFile(archive, 'w') as package:
                package.writestr('Weaver/Weaver.exe', b'x' * 150_000)
            output = StringIO()
            with (patch.object(smoke_windows, 'launch', simulate_launch),
                  patch.object(smoke_windows, 'check_exe'),
                  patch.object(smoke_windows, 'check_webview'),
                  patch.object(smoke_windows, 'close_window'), redirect_stdout(output)):
                smoke_windows.run(archive, 'x64', '0.1.5')
            self.assertIn(f'PASS fixture.zip SHA-256 {sha256(archive.read_bytes()).hexdigest()}',
                          output.getvalue())

    def test_taken_database_lock_does_not_hide_startup_failure(self):
        from scripts import smoke_windows

        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / 'fixture.zip'
            with ZipFile(archive, 'w') as package:
                package.writestr('Weaver/Weaver.exe', b'fixture')
            data = connection = None

            @contextmanager
            def simulate_launch(exe, profile_data, browser_profile):
                nonlocal data, connection
                data = profile_data
                data.mkdir()
                connection = sqlite3.connect(data / 'local-lock.sqlite3')
                connection.execute('BEGIN IMMEDIATE')
                (data.parent / 'desktop-startup.log').write_text(
                    'Example startup error at http://127.0.0.1/#token=fixture-secret', encoding='utf-8')
                yield None, 0

            try:
                errors = StringIO()
                with (patch.object(smoke_windows, 'launch', simulate_launch),
                      patch.object(smoke_windows, 'check_exe'),
                      patch.object(smoke_windows, 'check_webview', side_effect=RuntimeError('WebView2 startup failed')),
                      self.assertRaisesRegex(RuntimeError, 'WebView2 startup failed'), redirect_stderr(errors)):
                    smoke_windows.run(archive, 'x64', '0.1.3')
                self.assertIn('local-lock.sqlite3', errors.getvalue())
                self.assertIn('Example startup error', errors.getvalue())
                self.assertNotIn('fixture-secret', errors.getvalue())
            finally:
                if connection is not None:
                    connection.close()
                if data is not None:
                    shutil.rmtree(data.parent, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
