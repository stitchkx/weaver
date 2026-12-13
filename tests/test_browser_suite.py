import io
import os
import re
import subprocess
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]


class BrowserSuiteTests(unittest.TestCase):
    def test_browser_helper_channel_selection(self):
        from tests.browser_helper import chromium_launch_kwargs

        self.assertEqual(chromium_launch_kwargs({}), {'channel': 'chrome'})
        self.assertEqual(chromium_launch_kwargs({'WEAVER_BROWSER_CHANNEL': 'chromium'}), {})
        self.assertEqual(chromium_launch_kwargs({'WEAVER_BROWSER_CHANNEL': 'CHROMIUM'}), {})
        self.assertEqual(chromium_launch_kwargs({'WEAVER_BROWSER_CHANNEL': ''}), {})
        self.assertEqual(chromium_launch_kwargs({'WEAVER_BROWSER_CHANNEL': 'msedge'}), {'channel': 'msedge'})

    def test_suite_defines_47_unique_cases_and_skips_windows_only_on_linux(self):
        from tests import run_browser_suite as suite

        self.assertEqual(len(suite.CASES), 47)
        self.assertIn(('frontend_motion_browser.py', (), False), suite.CASES)
        self.assertIn(('work_read_tools_browser.py', (), False), suite.CASES)
        self.assertIn(('work_agent_groups_browser.py', (), False), suite.CASES)
        self.assertIn(('work_coordinator_vote_browser.py', (), False), suite.CASES)
        self.assertIn(('work_commands_browser.py', (), False), suite.CASES)
        keys = [(script, args) for script, args, _ in suite.CASES]
        self.assertEqual(len(keys), len(set(keys)))

        executed_linux = []

        def fake_run(cmd, **kwargs):
            executed_linux.append(cmd)
            return subprocess.CompletedProcess(cmd, 0)

        out_linux = io.StringIO()
        with patch.object(suite.subprocess, 'run', side_effect=fake_run), redirect_stdout(out_linux):
            rc_linux = suite.run_suite(os_name='posix')
        self.assertEqual(rc_linux, 0)
        self.assertEqual(len(executed_linux), 45)
        self.assertIn('SKIP', out_linux.getvalue())
        self.assertIn('ambiguous_send_browser.py', out_linux.getvalue())
        self.assertIn('chatgpt_browser.py', out_linux.getvalue())

        executed_win = []

        def fake_run_win(cmd, **kwargs):
            executed_win.append(cmd)
            return subprocess.CompletedProcess(cmd, 0)

        out_win = io.StringIO()
        with patch.object(suite.subprocess, 'run', side_effect=fake_run_win), redirect_stdout(out_win):
            rc_win = suite.run_suite(os_name='nt')
        self.assertEqual(rc_win, 0)
        self.assertEqual(len(executed_win), 47)
        self.assertNotIn('SKIP', out_win.getvalue())

    def test_suite_returns_nonzero_when_any_case_fails(self):
        from tests import run_browser_suite as suite

        def fail_second(cmd, **kwargs):
            rc = 1 if 'models' in cmd else 0
            return subprocess.CompletedProcess(cmd, rc)

        with patch.object(suite.subprocess, 'run', side_effect=fail_second), redirect_stdout(io.StringIO()):
            self.assertEqual(suite.run_suite(os_name='posix'), 1)

    def test_ci_workflow_runs_browser_tests_on_ubuntu_and_windows_with_pinned_actions(self):
        workflow = (ROOT / '.github/workflows/ci.yml').read_text(encoding='utf-8')
        self.assertIn('browser-tests:', workflow)
        self.assertIn('ubuntu-latest', workflow)
        self.assertIn('windows-latest', workflow)
        self.assertIn('WEAVER_BROWSER_CHANNEL: chromium', workflow)
        self.assertIn('python tests/run_browser_suite.py', workflow)
        self.assertIn('playwright install --with-deps chromium', workflow)
        self.assertIn('playwright install chromium', workflow)
        uses_lines = re.findall(r'uses:\s*([^\s#]+)', workflow)
        self.assertTrue(uses_lines)
        for ref in uses_lines:
            self.assertRegex(ref, r'^[^@]+@[0-9a-f]{40}$', f'Unpinned action: {ref}')

    def test_suite_scripts_use_shared_browser_helper_and_post_delay_bound(self):
        for name in (
            'startup_recovery_browser.py',
            'draft_send_recovery_browser.py',
            'chat_drafts_browser.py',
            'ambiguous_send_browser.py',
            'work_browser.py',
            'provider_import_browser.py',
            'subscription_browser.py',
            'chatgpt_browser.py',
            'ui_scale_browser.py',
            'theme_settings_browser.py',
            'avatars_browser.py',
            'route_topology_browser.py',
            'model_picker_browser.py',
            'fork_continue_browser.py',
            'usage_breakdown_browser.py',
            'redaction_browser.py',
            'extensions_browser.py',
            'work_review_tiers_browser.py',
            'work_agent_groups_browser.py',
            'work_coordinator_vote_browser.py',
            'work_commands_browser.py',
        ):
            text = (ROOT / 'tests' / name).read_text(encoding='utf-8')
            self.assertIn('launch_chromium', text, name)
            self.assertNotIn("channel='chrome'", text, name)
        draft_text = (ROOT / 'tests/draft_send_recovery_browser.py').read_text(encoding='utf-8')
        self.assertIn('timeout=4000', draft_text)
        self.assertIn('< 3.0', draft_text)


if __name__ == '__main__':
    unittest.main()
