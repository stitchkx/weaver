"""Run the browser regression invocations across Windows and Linux."""
import os
from pathlib import Path
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parents[1]

# (script, args, windows_only)
CASES = (
    ('startup_recovery_browser.py', (), False),
    ('startup_recovery_browser.py', ('models',), False),
    ('startup_recovery_browser.py', ('preferences',), False),
    ('startup_recovery_browser.py', ('partial',), False),
    ('startup_recovery_browser.py', ('backoff',), False),
    ('startup_recovery_browser.py', ('unselected',), False),
    ('draft_send_recovery_browser.py', ('zh',), False),
    ('draft_send_recovery_browser.py', ('en',), False),
    ('draft_send_recovery_browser.py', ('duplicate',), False),
    ('draft_send_recovery_browser.py', ('slow-existing',), False),
    ('draft_send_recovery_browser.py', ('slow-new',), False),
    ('draft_send_recovery_browser.py', ('lost-zh',), False),
    ('draft_send_recovery_browser.py', ('lost-en',), False),
    ('chat_drafts_browser.py', (), False),
    ('ambiguous_send_browser.py', (), True),
    ('work_browser.py', ('delivery-versions', 'cross-thread-delivery', 'mixed-batch', 'lost-batch'), False),
    ('work_browser.py', ('batch-status-failed', 'localized-write-errors', 'stale-delivery', 'stale-delivery-en', 'stale-delivery-zh'), False),
    ('work_browser.py', ('work-settings',), False),
    ('work_browser.py', ('archive-delete',), False),
    ('work_browser.py', ('work-trust-files',), False),
    ('work_browser.py', ('work-auto-summary',), False),
    ('provider_import_browser.py', (), False),
    ('subscription_browser.py', (), False),
    ('chatgpt_browser.py', (), True),  # 非 Windows 下服务端按设计返回 DPAPI 503，本机 ChatGPT 登录仅支持 Windows DPAPI
    ('ui_scale_browser.py', (), False),
    ('theme_settings_browser.py', (), False),
    ('avatars_browser.py', (), False),
    ('route_topology_browser.py', (), False),
    ('model_picker_browser.py', (), False),
    ('fork_continue_browser.py', (), False),
    ('usage_breakdown_browser.py', (), False),
    ('redaction_browser.py', (), False),
    ('extensions_browser.py', (), False),
    ('work_review_tiers_browser.py', (), False),
    ('provider_catalog_browser.py', (), False),
    ('work_tree_menu_browser.py', (), False),
    ('lead_writer_browser.py', (), False),
    ('web_research_browser.py', (), False),
    ('work_projects_browser.py', (), False),
    ('work_explorer_browser.py', (), False),
    ('streaming_steps_browser.py', (), False),
    ('work_parity_browser.py', (), False),
    ('frontend_motion_browser.py', (), False),
    ('work_read_tools_browser.py', (), False),
    ('work_agent_groups_browser.py', (), False),
    ('work_coordinator_vote_browser.py', (), False),
    ('work_commands_browser.py', (), False),
)


def case_label(script: str, args: tuple[str, ...]) -> str:
    return ' '.join((script, *args))


def run_suite(filters: tuple[str, ...] = (), *, os_name: str | None = None, timeout: int = 120) -> int:
    platform_name = os.name if os_name is None else os_name
    selected = [
        entry for entry in CASES
        if not filters or any(token in case_label(entry[0], entry[1]) for token in filters)
    ]
    if not selected:
        print(f'No browser cases matched filters: {filters}', file=sys.stderr)
        return 2

    env = {**os.environ, 'PYTHONPATH': str(ROOT), 'PYTHONUTF8': '1'}
    passed = skipped = failed = 0
    suite_start = time.monotonic()

    for script, args, windows_only in selected:
        label = case_label(script, args)
        if windows_only and platform_name != 'nt':
            skipped += 1
            print(f'SKIP {label}: requires persistent Windows DPAPI draft storage (non-Windows drafts are in-memory only)', flush=True)
            continue

        cmd = [sys.executable, str(ROOT / 'tests' / script), *args]
        started = time.monotonic()
        try:
            proc = subprocess.run(cmd, cwd=str(ROOT), env=env, timeout=timeout)
            rc = proc.returncode
        except subprocess.TimeoutExpired:
            rc = 124
        elapsed = time.monotonic() - started

        if rc == 0:
            passed += 1
            print(f'PASS [{elapsed:.1f}s] {label}', flush=True)
        else:
            failed += 1
            print(f'FAIL [{elapsed:.1f}s] (exit {rc}) {label}', flush=True)

    total_elapsed = time.monotonic() - suite_start
    print(f'Browser suite summary: passed={passed} skipped={skipped} failed={failed} total={len(selected)} elapsed={total_elapsed:.1f}s', flush=True)
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(run_suite(tuple(sys.argv[1:])))
