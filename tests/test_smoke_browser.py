"""Browser release smoke CLI compatibility."""
import subprocess
import sys
import unittest


class BrowserSmokeTests(unittest.TestCase):
    def test_cli_help(self):
        result = subprocess.run([sys.executable, '-m', 'scripts.smoke_browser', '--help'],
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('usage:', result.stdout)
