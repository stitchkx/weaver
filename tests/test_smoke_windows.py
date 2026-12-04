"""Regression tests for the Windows archive smoke test's error handling."""
from contextlib import contextmanager, redirect_stderr
from io import StringIO
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile


@unittest.skipUnless(sys.platform == 'win32', 'Windows file sharing semantics')
class WindowsSmokeTests(unittest.TestCase):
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
