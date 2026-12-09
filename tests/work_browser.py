"""Run with uv run --no-project --with playwright --with aiohttp tests/work_browser.py."""
import asyncio
from contextlib import asynccontextmanager
import json
from pathlib import Path
import re
import socket
import sys
import tempfile
from unittest.mock import patch

from aiohttp import web
from playwright.async_api import async_playwright, expect
from browser_helper import launch_chromium

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent_roundtable.seats import UpstreamError
from server.local import create_app
from server.work_files import WorkspaceFiles


@asynccontextmanager
async def work_fixture(second_model_failures=0, propose_change=False, second_model_error=None, proposal_paths=(),
                       trust=True, browser_preview=False):
    models = ['codex/gpt-first', 'codex/gpt-second']
    calls = []

    def gateway(method, path, payload):
        context = json.loads(payload['messages'][1]['content'])
        calls.append((payload['model'], context))
        paths = proposal_paths or (('proposal.md',) if propose_change else ())
        changes = [{'path': path, 'text': context['task']} for path in paths]
        output = json.dumps(dict(summary='Fixture proposal', changes=changes))
        if payload['model'] == models[1] and sum(model == models[1] for model, _ in calls) <= second_model_failures:
            if second_model_error is not None:
                raise second_model_error
            output = 'malformed proposal'
        return {'choices': [{'message': {'content': output}}],
                'usage': {'prompt_tokens': 7, 'completion_tokens': 5}}

    with socket.socket() as sock, tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        project = root / 'Workshop'
        project.mkdir()
        second = root / 'Archive'
        second.mkdir()
        (second / 'archive.md').write_text('separate fixture', encoding='utf-8')
        for index in range(82):
            (project / f'note-{index:02d}.md').write_text('fixture text', encoding='utf-8')
        sock.bind(('127.0.0.1', 0))
        host = f'127.0.0.1:{sock.getsockname()[1]}'
        app = create_app(host, 'demo', root / 'data', browser_preview=browser_preview,
                         startup_workspace=WorkspaceFiles(project))
        runner = web.AppRunner(app)
        with (patch('server.local.catalog', return_value=models),
              patch('server.local.gateway_json', side_effect=gateway),
              patch('server.work_picker.pick_directory', return_value=str(second))):
            async with async_playwright() as pw:
                browser = await launch_chromium(pw)
                await runner.setup()
                try:
                    await web.SockSite(runner, sock).start()
                    context = await browser.new_context()
                    page = await context.new_page()
                    page.set_default_timeout(5000)
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    await page.goto(f'http://{host}/#token=demo')
                    await page.locator('#mode-work').click()
                    await expect(page.locator('#work-folder')).to_have_text('Workshop')
                    if trust:
                        await page.locator('#work-trust-confirm').click()
                        await expect(page.locator('#work-new')).to_be_enabled()
                    yield page, models, calls, root
                    assert not errors, errors
                finally:
                    await runner.cleanup()
                    await browser.close()


async def directory_sharing():
    async with work_fixture() as (page, models, calls, _):
        scope = page.locator('#work-include-file-list')
        await expect(scope).to_be_visible(timeout=1500)
        await expect(scope).not_to_be_checked()
        await page.locator('#work-members').click()
        await page.locator(f'#work-routes input[value="{models[0]}"]').check()
        await page.keyboard.press('Escape')
        await page.locator('#work-attach').click()
        await page.locator('#work-files input[value="note-00.md"]').check()
        await page.keyboard.press('Escape')
        await page.locator('#work-task').fill('Summarize the selected file')
        await page.locator('#work-run').click()
        await expect(page.locator('#work-progress')).to_contain_text('已完成')
        assert len(calls) == 1 and calls[0][1]['files'] == {'note-00.md': 'fixture text'}, calls
        assert 'workspace_file_list' not in calls[0][1], calls
        await scope.check()
        await expect(page.locator('#work-file-list-option')).to_contain_text('80')
        await expect(page.locator('#work-file-list-option')).to_contain_text('82')
        await page.locator('#work-task').fill('List available files')
        await page.locator('#work-run').click()
        await expect(page.locator('#work-job-task')).to_have_text('List available files')
        await expect(page.locator('#work-progress')).to_contain_text('已完成')
        shared = calls[1][1]['workspace_file_list']
        assert len(shared['paths']) == 80 and shared['truncated'], shared
        assert all('/' not in path and '\\' not in path for path in shared['paths']), shared
        await page.locator('#work-pick').click()
        await expect(page.locator('#work-folder')).to_have_text('Archive')
        await expect(scope).not_to_be_checked()
        await expect(page.locator('#work-file-list-option')).to_contain_text('1')
        print('PASS: directory sharing starts off, selected file contents can be sent alone, and enabled scope matches the 80-path cap')


async def draft_restoration():
    async with work_fixture() as (page, models, calls, _):
        field = page.locator('#work-task')
        await page.locator('#work-members').click()
        await page.locator(f'#work-routes input[value="{models[0]}"]').check()
        await page.keyboard.press('Escape')
        await field.fill('Published task')
        await page.locator('#work-run').click()
        await expect(page.locator('#work-progress')).to_contain_text('已完成')
        await expect(page.locator('#work-new')).to_be_enabled()
        await page.locator('#work-attach').click()
        await page.locator('#work-files input[value="note-01.md"]').check()
        await page.keyboard.press('Escape')
        await field.fill('Draft for published task')
        await page.locator('#work-new').click()
        await expect(field).to_have_value('')
        await field.fill('Draft for new conversation')
        await page.get_by_role('button', name='Published task', exact=True).click()
        await expect(field).to_have_value('Draft for published task', timeout=2000)
        await page.locator('#work-attach').click()
        await expect(page.locator('#work-files input[value="note-01.md"]')).to_be_checked()
        await page.keyboard.press('Escape')
        await page.reload()
        await page.locator('#mode-work').click()
        await expect(field).to_have_value('Draft for published task')
        await page.locator('#work-new').click()
        await expect(field).to_have_value('Draft for new conversation')
        await page.locator('#work-pick').click()
        await expect(page.locator('#work-folder')).to_have_text('Archive')
        await expect(field).to_have_value('')
        await field.fill('Draft for another project')
        await page.get_by_role('button', name='Published task', exact=True).click()
        await expect(field).to_have_value('Draft for published task')
        await page.get_by_role('button', name=re.compile('Archive$')).last.click()
        await expect(page.locator('#work-folder')).to_have_text('Archive')
        await expect(field).to_have_value('Draft for another project')
        await page.get_by_role('button', name='Published task', exact=True).click()
        await expect(field).to_have_value('Draft for published task')
        await expect(page.locator('#work-new')).to_be_enabled()
        started, release = asyncio.Event(), asyncio.Event()

        async def delay_draft(route):
            response = await route.fetch()
            started.set()
            await release.wait()
            await route.fulfill(response=response)

        await page.route(re.compile(r'/api/drafts\?key=work(?:%3A|:)'), delay_draft)
        await page.reload()
        await page.locator('#mode-work').click()
        try:
            await asyncio.wait_for(started.wait(), 5)
            await field.fill('Draft typed during restore')
        finally:
            release.set()
        await expect(page.locator('#work-new')).to_be_enabled()
        await expect(field).to_have_value('Draft typed during restore')
        await page.locator('#work-attach').click()
        await expect(page.locator('#work-files input[value="note-01.md"]')).to_be_checked()
        await page.keyboard.press('Escape')
        await page.unroute(re.compile(r'/api/drafts\?key=work(?:%3A|:)'), delay_draft)
        async with page.expect_response(lambda response: response.url.endswith('/api/drafts') and
                                        response.request.method == 'PUT' and
                                        response.request.post_data_json['text'] == 'Draft saved when leaving Work') as saved:
            await field.fill('Draft saved when leaving Work')
            await page.locator('#mode-chat').click()
        response = await saved.value
        assert response.ok and response.request.post_data_json['files'] == ['note-01.md']
        await page.reload()
        await page.locator('#mode-work').click()
        await expect(field).to_have_value('Draft saved when leaving Work')
        await page.locator('#work-attach').click()
        await expect(page.locator('#work-files input[value="note-01.md"]')).to_be_checked()
        assert len(calls) == 1, calls
        print('PASS: drafts restore by project and thread, preserve an edit during reload, and make no inference calls')


async def draft_reload_during_restore():
    async with work_fixture() as (page, _, calls, _):
        field = page.locator('#work-task')
        await page.locator('#work-attach').click()
        await page.locator('#work-files input[value="note-01.md"]').check()
        await page.keyboard.press('Escape')
        async with page.expect_response(lambda response: response.url.endswith('/api/drafts')
                                        and response.request.method in ('PUT', 'PATCH')
                                        and response.request.post_data_json['text'] == 'Saved draft') as saved:
            await field.fill('Saved draft')
        response = await saved.value
        assert response.ok
        key = response.request.post_data_json['key']
        draft_url = re.compile(r'/api/drafts\?key=work(?:%3A|:)')
        loading, release = asyncio.Event(), asyncio.Event()

        async def hold_draft(route):
            loading.set()
            await release.wait()
            await route.continue_()

        await page.route(draft_url, hold_draft)
        await page.reload()
        await page.locator('#mode-work').click()
        try:
            await asyncio.wait_for(loading.wait(), 5)
            await field.fill('Edited before restore')
            await page.reload()
        finally:
            await page.unroute_all(behavior='ignoreErrors')
            release.set()
        await page.wait_for_function('''async key => {
            const draft = await json(`/api/drafts?${new URLSearchParams({key})}`);
            return draft.text === 'Edited before restore';
        }''', arg=key, polling=50)
        await page.locator('#mode-work').click()
        await expect(field).to_have_value('Edited before restore')
        await page.locator('#work-attach').click()
        await expect(page.locator('#work-files input[value="note-01.md"]')).to_be_checked()
        assert not calls, calls
        print('PASS: reload during draft restoration saves the text edit and preserves the saved reference files')


async def send_shortcut():
    async with work_fixture() as (page, models, calls, _):
        field = page.locator('#work-task')
        await page.locator('#work-members').click()
        await page.locator(f'#work-routes input[value="{models[0]}"]').check()
        await page.keyboard.press('Escape')
        await field.fill('Send with Enter')
        await field.press('Enter')
        await expect(page.locator('#work-progress')).to_contain_text('已完成')
        await page.locator('#send-shortcut').select_option('modifier', force=True)
        await expect(page.locator('#work-run')).to_have_attribute('aria-keyshortcuts', 'Control+Enter Meta+Enter', timeout=2000)
        await expect(page.locator('#work-context-hint')).to_contain_text('Ctrl')
        await field.fill('Send with modifier')
        await field.press('Enter')
        await expect(field).to_have_value('Send with modifier\n')
        assert len(calls) == 1, calls
        await field.press('Control+Enter')
        await expect(page.locator('#work-job-task')).to_have_text('Send with modifier')
        await expect(page.locator('#work-progress')).to_contain_text('已完成')
        assert len(calls) == 2, calls
        print('PASS: Work uses the shared Enter and Ctrl/Command+Enter setting and hint')


async def manual_retry():
    async with work_fixture(second_model_failures=1) as (page, models, calls, _):
        await page.locator('#work-members').click()
        for model in models:
            await page.locator(f'#work-routes input[value="{model}"]').check()
        await page.keyboard.press('Escape')
        await page.locator('#work-task').fill('Produce two proposals')
        await page.locator('#work-run').click()
        await expect(page.locator('#work-progress')).to_contain_text('部分完成')
        assert sorted(model for model, _ in calls) == sorted(models), calls
        retry = page.get_by_role('button', name=f'重试 Magpie / {models[1]} 的提案')
        await expect(retry).to_be_visible(timeout=2000)
        async with page.expect_request(lambda req: req.url.endswith('/retry')) as sent:
            await retry.click()
        request = await sent.value
        assert request.post_data_json['seat_ids'] == ['s2']
        await expect(page.locator('#work-progress')).to_contain_text('已完成')
        assert len(calls) == 3 and calls[-1][0] == models[1], calls
        assert calls[-1][1] == next(context for model, context in calls if model == models[1])
        await expect(retry).to_have_count(0)
        print('PASS: one explicit retry resends only the failed model’s proposal with the original context')


async def retry_after_lost_response():
    async with work_fixture(second_model_failures=2) as (page, models, calls, _):
        await page.locator('#work-members').click()
        for model in models:
            await page.locator(f'#work-routes input[value="{model}"]').check()
        await page.keyboard.press('Escape')
        await page.locator('#work-task').fill('Retry a failed proposal twice')
        await page.locator('#work-run').click()
        retry = page.get_by_role('button', name=f'重试 Magpie / {models[1]} 的提案')

        async def lose_response(route):
            response = await route.fetch()
            assert response.ok
            await route.abort()

        await page.route('**/retry', lose_response, times=1)
        async with page.expect_request('**/retry') as first:
            await retry.click()
        first_request = await first.value
        await expect(page.locator('#work-refresh')).to_be_visible()
        await page.wait_for_function("async path => (await json(path)).status === 'partial'",
                                     arg=first_request.url.removesuffix('/retry'), polling=50)
        assert len(calls) == 3 and calls[-1][0] == models[1], calls
        async with page.expect_request('**/retry') as second:
            await retry.click()
        second_request = await second.value
        assert second_request.post_data_json['client_id'] != first_request.post_data_json['client_id']
        await expect(page.locator('#work-progress')).to_have_text('提案 · 已完成')
        assert len(calls) == 4 and calls[-1] == calls[-2], calls
        print('PASS: a lost retry response does not consume the next explicit retry click')


async def english_provider_failure():
    error = UpstreamError.http('Magpie 本机网关', 429, '12')
    async with work_fixture(second_model_failures=1, second_model_error=error) as (page, models, _, _):
        await page.locator('#ui-language').select_option('en', force=True)
        await page.locator('#work-members').click()
        await page.locator(f'#work-routes input[value="{models[1]}"]').check()
        await page.keyboard.press('Escape')
        await page.locator('#work-task').fill('Show an upstream error')
        await page.locator('#work-run').click()
        failure = page.locator('#work-agents .work-answer')
        await expect(failure).to_have_text('Magpie gateway request failed (HTTP 429). '
                                           'Rate limited. Check your account usage and try again later. '
                                           'Wait 12 seconds before retrying.')
        await page.locator('#ui-language').select_option('zh-CN', force=True)
        await expect(failure).to_have_text(str(error))
        print('PASS: provider failure details, HTTP status, and retry delay switch languages in Work')


async def english_work():
    async with work_fixture(propose_change=True) as (page, models, _, _):
        await page.locator('#ui-language').select_option('en', force=True)
        await expect(page.locator('#work-empty-hint')).to_contain_text('Choose participating models', timeout=2000)
        await page.locator('#work-members').click()
        for model in models:
            await page.locator(f'#work-routes input[value="{model}"]').check()
        await page.keyboard.press('Escape')
        await page.locator('#work-attach').click()
        await page.get_by_role('button', name='Preview note-00.md', exact=True).click()
        await expect(page.locator('#work-preview-text')).to_have_text('fixture text')
        await page.get_by_text('Search file contents', exact=True).click()
        await page.get_by_role('searchbox', name='Find text in the workspace').fill('fixture text')
        await page.get_by_role('button', name='Search', exact=True).click()
        await page.get_by_role('button', name='Add to reference files note-00.md', exact=True).click()
        await expect(page.get_by_role('button', name='Remove from reference files note-00.md', exact=True)).to_be_visible()
        await page.locator('#ui-language').select_option('zh-CN', force=True)
        await page.get_by_role('button', name='移出参考文件 note-00.md', exact=True).click()
        await expect(page.get_by_role('button', name='加入参考文件 note-00.md', exact=True)).to_be_visible()
        await page.locator('#ui-language').select_option('en', force=True)
        await page.keyboard.press('Escape')
        await page.locator('#work-task').fill('Compare proposals')
        await page.locator('#work-run').click()
        await expect(page.locator('#work-progress')).to_have_text('Proposal · Completed')
        await expect(page.locator('#work-discuss')).to_contain_text('How many more rounds should they discuss?')
        await page.locator('#work-changes summary').filter(has_text='View file changes').first.click()
        await expect(page.locator('#work-changes')).to_contain_text('Original and proposed files')
        await page.locator('#ui-language').select_option('zh-CN', force=True)
        await expect(page.locator('#work-progress')).to_have_text('提案 · 已完成')
        await expect(page.locator('#work-discuss')).to_contain_text('成员已提交意见，还要讨论几轮？')
        print('PASS: Work composer, file search and selection, proposal, discussion, and diff controls switch languages in place')


async def delivery_versions(stale_tab=False):
    async with work_fixture(propose_change=True) as (page, models, _, _):
        page.on('dialog', lambda dialog: dialog.accept())
        await page.locator('#work-members').click()
        await page.locator(f'#work-routes input[value="{models[0]}"]').check()
        await page.keyboard.press('Escape')
        stale = None
        language = 'zh-CN' if stale_tab == 'zh' else 'en'
        for task in ('First delivery', 'Second delivery'):
            if task == 'Second delivery' and stale_tab:
                stale = await page.context.new_page()
                await stale.goto(page.url)
                await stale.locator('#mode-work').click()
                await expect(stale.locator('.work-deliverable')).to_have_count(1)
            if task == 'Second delivery':
                await page.locator('#work-attach').click()
                await page.locator('#work-files input[value="proposal.md"]').check()
                await page.keyboard.press('Escape')
            await page.locator('#work-task').fill(task)
            await page.locator('#work-run').click()
            await expect(page.locator('#work-job-task')).to_have_text(task)
            await expect(page.locator('#work-progress')).to_contain_text('已完成')
            await page.locator('#work-changes input').check()
            await page.locator('#work-apply').click()
            await expect(page.locator('#work-message')).to_contain_text('已将 1 项改动写入')

        rows = page.locator('.work-deliverable')
        await expect(rows).to_have_count(2)
        await expect(rows.first).to_contain_text('第 2 次任务')
        await expect(rows.last).to_contain_text('第 1 次任务')
        if stale:
            page = stale
            rows = page.locator('.work-deliverable')
            await expect(rows).to_have_count(1)
        await page.locator('#ui-language').select_option(language, force=True)
        await expect(rows.last).to_contain_text('Task 1' if language == 'en' else '第 1 次任务')
        preview = re.compile('Preview' if language == 'en' else '预览')
        await rows.last.get_by_role('button', name=preview).click()
        content = page.locator('#work-result-preview-text')
        await expect(content).to_have_text('A later delivery replaced this file.' if language == 'en' else '文件已被后续交付覆盖。')
        if stale_tab in {'en', 'zh'}:
            await page.route('**/api/work/status', lambda route: route.abort('connectionreset'))
        await page.get_by_role('button', name='Show replacement delivery' if language == 'en' else '查看替代交付').click()
        if stale_tab in {'en', 'zh'}:
            await expect(content).to_have_text('Refresh to view the replacement delivery.' if language == 'en' else '请刷新后查看替代交付。')
        else:
            await expect(rows).to_have_count(2)
            await expect(rows.first.get_by_role('button', name=preview)).to_be_focused()
        if stale_tab in {'en', 'zh'}:
            print(f'PASS: stale tab shows refresh hint ({stale_tab})')
        elif stale_tab:
            print('PASS: stale tab locates replacement after status refresh')
        else:
            print('PASS: same-name deliveries show their turns and older previews explain replacement')


async def cross_thread_delivery():
    async with work_fixture(propose_change=True) as (page, models, _, root):
        page.on('dialog', lambda dialog: dialog.accept())
        for task in ('Original delivery', 'Other conversation delivery'):
            if task != 'Original delivery':
                await page.locator('#work-new').click()
            await page.locator('#work-members').click()
            await page.locator(f'#work-routes input[value="{models[0]}"]').check()
            await page.keyboard.press('Escape')
            if task != 'Original delivery':
                await page.locator('#work-attach').click()
                await page.locator('#work-files input[value="proposal.md"]').check()
                await page.keyboard.press('Escape')
            await page.locator('#work-task').fill(task)
            await page.locator('#work-run').click()
            await expect(page.locator('#work-job-task')).to_have_text(task)
            await page.locator('#work-changes input').check()
            await page.locator('#work-apply').click()
            await expect(page.locator('#work-message')).to_contain_text('已将 1 项改动写入')
        await page.get_by_role('button', name='Original delivery', exact=True).click()
        await expect(page.locator('#work-job-task')).to_have_text('Original delivery')
        await page.locator('.work-deliverable').get_by_role('button', name=re.compile('预览')).click()
        await expect(page.locator('#work-result-preview-text')).to_have_text('文件已被修改（可能是织雀的其他对话或外部程序）。')
        assert (root / 'Workshop' / 'proposal.md').read_text(encoding='utf-8') == 'Other conversation delivery'
    print('PASS: cross-conversation replacement does not claim an external edit')


async def mixed_batch_results():
    for language, summary, written, failed in (
        ('zh-CN', '写入成功 1 项，失败 1 项', '已写入：written.md', '写入失败：conflict.md。文件已在预览后修改'),
        ('en', 'Applied: 1. Failed: 1.', 'Applied: written.md', 'Failed: conflict.md. File changed since preview'),
    ):
        async with work_fixture(proposal_paths=('conflict.md', 'written.md')) as (page, models, _, root):
            page.on('dialog', lambda dialog: dialog.accept())
            await page.locator('#ui-language').select_option(language, force=True)
            await page.locator('#work-members').click()
            await page.locator(f'#work-routes input[value="{models[0]}"]').check()
            await page.keyboard.press('Escape')
            project = root / 'Workshop'
            (project / 'conflict.md').write_text('Original version', encoding='utf-8')
            await page.reload()
            await page.locator('#mode-work').click()
            await expect(page.locator('#work-new')).to_be_enabled()
            await page.locator('#work-members').click()
            await page.locator(f'#work-routes input[value="{models[0]}"]').check()
            await page.keyboard.press('Escape')
            await page.locator('#ui-language').select_option(language, force=True)
            await page.locator('#work-attach').click()
            await page.locator('#work-files input[value="conflict.md"]').check()
            await page.keyboard.press('Escape')
            await page.locator('#work-task').fill('Write both files')
            await page.locator('#work-run').click()
            await expect(page.locator('#work-changes section').filter(has_text='conflict.md')).to_be_visible()
            (project / 'conflict.md').write_text('External version', encoding='utf-8')
            for name in ('conflict.md', 'written.md'):
                await page.locator('#work-changes section').filter(has_text=name).locator('input').check()
            await page.locator('#work-apply').click()
            status = page.locator('#work-message')
            await expect(status).to_contain_text(summary)
            await expect(status).to_contain_text(written)
            await expect(status).to_contain_text(failed)
            assert (project / 'conflict.md').read_text(encoding='utf-8') == 'External version'
            assert (project / 'written.md').read_text(encoding='utf-8') == 'Write both files'
            await expect(page.locator('#work-changes section').filter(has_text='conflict.md').locator('input')).to_be_enabled()
        print(f'PASS: batch continues after a conflict and reports both files ({language})')


async def lost_batch_response():
    names = ('first.md', 'second.md')
    async with work_fixture(proposal_paths=names) as (page, models, _, root):
        page.on('dialog', lambda dialog: dialog.accept())
        await page.locator('#work-members').click()
        await page.locator(f'#work-routes input[value="{models[0]}"]').check()
        await page.keyboard.press('Escape')
        await page.locator('#work-task').fill('Write both files')
        await page.locator('#work-run').click()
        for name in names:
            await page.locator('#work-changes section').filter(has_text=name).locator('input').check()
        statuses = []

        async def lose_second(route):
            response = await route.fetch()
            statuses.append(response.status)
            if len(statuses) == 2:
                await route.abort('connectionreset')
            else:
                await route.fulfill(response=response)

        await page.route('**/api/work/apply', lose_second)
        await page.locator('#work-apply').click()
        await expect(page.locator('#work-message')).to_contain_text('写入成功 2 项，失败 0 项')
        assert statuses == [200, 200], statuses
        state = await page.evaluate("() => json('/api/work/status')")
        assert {c['path'] for c in state['job']['changes'] if c['applied']} == set(names)
        for name in names:
            assert (root / 'Workshop' / name).read_text(encoding='utf-8') == 'Write both files'
    print('PASS: batch summary reconciles a lost response with both persisted writes')


async def batch_with_failed_status():
    names = ('first.md', 'second.md')
    async with work_fixture(proposal_paths=names) as (page, models, _, root):
        page.on('dialog', lambda dialog: dialog.accept())
        await page.locator('#work-members').click()
        await page.locator(f'#work-routes input[value="{models[0]}"]').check()
        await page.keyboard.press('Escape')
        await page.locator('#work-task').fill('Write both files')
        await page.locator('#work-run').click()
        for name in names:
            await page.locator('#work-changes section').filter(has_text=name).locator('input').check()
        await page.route('**/api/work/status', lambda route: route.abort('connectionreset'))
        await page.locator('#work-apply').click()
        await expect(page.locator('#work-message')).to_contain_text('未能核实写入结果，请刷新后查看。')
        for name in names:
            assert (root / 'Workshop' / name).read_text(encoding='utf-8') == 'Write both files'
        await expect(page.locator('#work-changes [data-pending-write]')).to_have_count(0)
        await expect(page.locator('#work-apply')).to_be_disabled()
        await expect(page.locator('#work-refresh')).to_be_visible()
    print('PASS: confirmed writes leave the pending list even when final status fails')


async def localized_write_errors():
    for language in ('en', 'zh-CN'):
        names = ('storage.md', 'unknown.md', 'conflict.md', 'single.md')
        errors = dict(zip(names, [(503, '本机记录暂时无法读写。'), (507, '合成未知写入错误。'),
                                  (409, '此文件已有变更被应用。'), (507, '合成未知写入错误。')]))
        async with work_fixture(proposal_paths=names) as (page, models, _, _):
            page.on('dialog', lambda dialog: dialog.accept())
            await page.locator('#ui-language').select_option(language, force=True)
            await page.locator('#work-members').click()
            await page.locator(f'#work-routes input[value="{models[0]}"]').check()
            await page.keyboard.press('Escape')
            await page.locator('#work-task').fill('Apply fixture files')
            await page.locator('#work-run').click()
            inputs = {name: page.locator('#work-changes section').filter(has_text=name).locator('input') for name in names}
            by_id = {}
            for name, input_ in inputs.items():
                by_id[await input_.get_attribute('value')] = errors[name]
                if name != 'single.md':
                    await input_.check()

            async def fail(route):
                status, message = by_id[route.request.post_data_json['change_id']]
                await route.fulfill(status=status, json={'error': message})

            await page.route('**/api/work/apply', fail)
            await page.locator('#work-apply').click()
            notice = page.locator('#work-message')
            if language == 'en':
                await expect(notice).to_contain_text('Applied: 0. Failed: 3.')
                assert not re.search(r'[\u3400-\u9fff]', await notice.inner_text())
                for reason in ('Local records are temporarily unavailable.', 'Write failed (HTTP 507).',
                               'Changes have already been applied to this file.'):
                    await expect(notice).to_contain_text(reason)
            else:
                for _, reason in errors.values():
                    await expect(notice).to_contain_text(reason)
            for name in names[:-1]:
                await inputs[name].uncheck()
            await inputs['single.md'].check()
            await page.locator('#work-apply').click()
            await expect(notice).to_have_text('Write failed (HTTP 507).' if language == 'en' else errors['single.md'][1])
    print('PASS: write errors translate known reasons and localize unknown reasons')


async def work_settings_entry():
    async with work_fixture() as (page, _, _, _):
        await page.set_viewport_size({'width': 1280, 'height': 800})
        sidebar_btn = page.locator('#work-sidebar #work-settings')
        heading_btn = page.locator('.work-heading #work-heading-settings')
        prefs = page.locator('#preferences')

        await expect(sidebar_btn).to_be_visible()
        await expect(sidebar_btn).to_contain_text('设置')
        await expect(heading_btn).not_to_be_visible()

        await sidebar_btn.click()
        await expect(prefs).to_be_visible()
        await page.locator('#ui-language').select_option('en', force=True)
        await prefs.locator('button[aria-label="Close settings"]').click()
        await expect(prefs).not_to_be_visible()
        await expect(page.locator('#work-view')).to_be_visible()
        await expect(page.locator('#mode-work')).to_have_attribute('aria-pressed', 'true')
        await expect(sidebar_btn).to_contain_text('Settings')
        await expect(heading_btn).to_have_attribute('aria-label', 'Settings')
        await expect(heading_btn).to_have_attribute('title', 'Settings')

        await page.set_viewport_size({'width': 560, 'height': 800})
        await expect(page.locator('#work-sidebar')).not_to_be_visible()
        await expect(heading_btn).to_be_visible()
        await heading_btn.click()
        await expect(prefs).to_be_visible()
        await prefs.locator('button[aria-label="Close settings"]').click()
        await expect(prefs).not_to_be_visible()
        await expect(page.locator('#work-view')).to_be_visible()
        await expect(page.locator('#mode-work')).to_have_attribute('aria-pressed', 'true')
    print('PASS: work view opens settings from sidebar and narrow header and stays in work mode')


async def archive_and_delete_ui():
    async with work_fixture(propose_change=True) as (page, models, _, root):
        dialogs = []
        async def accept_dialog(dialog):
            dialogs.append(dialog.message)
            await dialog.accept()
        page.on('dialog', lambda d: asyncio.create_task(accept_dialog(d)))

        # 1. Work mode: run a task, apply a change, archive thread -> moves to bottom 已归档, then delete -> project file intact.
        await page.locator('#work-members').click()
        await page.locator(f'#work-routes input[value="{models[0]}"]').check()
        await page.keyboard.press('Escape')
        await page.locator('#work-task').fill('Deliverable work task')
        await page.locator('#work-run').click()
        await expect(page.locator('#work-progress')).to_contain_text('已完成')
        await page.locator('#work-changes input').first.check()
        await page.locator('#work-apply').click()
        await expect(page.locator('#work-message')).to_contain_text('已将')
        assert (root / 'Workshop' / 'proposal.md').read_text(encoding='utf-8') == 'Deliverable work task'

        more = page.locator('#work-projects .work-thread-more').first
        await expect(more).to_be_visible()
        await more.click()
        await page.locator('#work-thread-menu').get_by_role('button', name='归档').click()
        archived_section = page.locator('#work-archived-section')
        await expect(archived_section).to_be_visible()
        await archived_section.locator('summary').click()
        await expect(page.locator('#work-archived')).to_contain_text('Deliverable work task')

        # Delete archived work thread: confirm mentions project files are untouched; thread disappears; file stays intact.
        await page.locator('#work-archived .work-thread-more').first.click()
        await page.locator('#work-thread-menu').get_by_role('button', name='删除').click()
        await expect(archived_section).to_be_hidden()
        assert any('不会删除项目目录中的任何文件' in m for m in dialogs), dialogs
        assert (root / 'Workshop' / 'proposal.md').read_text(encoding='utf-8') == 'Deliverable work task'

        # 2. Chat mode: create a chat + closed/read-only chat, archive and delete from sidebar & Settings->Archived.
        await page.locator('#mode-chat').click()
        await page.evaluate('''async models => {
            await json('/api/rooms', {topic:'可归档对话', mode:'chat', models, room_tokens:50000,
                reply_tokens:300, context_tokens:4000, converge_at:.8, max_rounds:4, blind:false});
            await json('/api/rooms', {topic:'可删除对话', mode:'chat', models, room_tokens:50000,
                reply_tokens:300, context_tokens:4000, converge_at:.8, max_rounds:4, blind:false});
            await refresh();
        }''', models)
        # Archive first chat from sidebar menu, then delete it from Settings -> Archived.
        await page.get_by_role('button', name='更多操作：可归档对话').click()
        await page.locator('#history-menu').get_by_role('button', name='归档聊天').click()
        await expect(page.get_by_role('button', name='可归档对话', exact=True)).to_have_count(0)
        await page.locator('#settings').click()
        await page.locator('[data-category=archive]').click()
        await expect(page.locator('#archived-list')).to_contain_text('可归档对话')
        await page.get_by_role('button', name='删除「可归档对话」').click()
        await expect(page.locator('#archived-list')).not_to_contain_text('可归档对话')
        await page.locator('#preferences button[aria-label="关闭设置"]').click()

        # Delete second chat directly from sidebar menu.
        await page.get_by_role('button', name='更多操作：可删除对话').click()
        await page.locator('#history-menu').get_by_role('button', name='删除').click()
        await expect(page.get_by_role('button', name='可删除对话', exact=True)).to_have_count(0)
    print('PASS: chat and work archive and delete UI flows work and preserve project files')


async def work_trust_and_file_tree():
    async with work_fixture(trust=False) as (page, models, calls, root):
        (root / 'Workshop' / 'docs').mkdir(exist_ok=True)
        (root / 'Workshop' / 'docs' / 'guide.md').write_text('nested guide content', encoding='utf-8')
        await page.set_viewport_size({'width': 1280, 'height': 800})

        # 1. Trust dialog appears on first untrusted project open; cancelling hides file tree.
        dialog = page.locator('#work-trust-dialog')
        await expect(dialog).to_be_visible()
        await expect(dialog).to_contain_text('是否信任此文件夹')
        await page.locator('#work-trust-cancel').click()
        await expect(dialog).not_to_be_visible()
        await expect(page.locator('#work-tree')).to_contain_text('未信任，无法浏览文件')
        await expect(page.locator('#work-tree input[type="checkbox"]')).to_have_count(0)

        # 2. Trusting opens file tree immediately, saves only project id (no path plaintext) in appearance.json.
        await page.locator('#work-trust-retry').click()
        await expect(dialog).to_be_visible()
        await page.locator('#work-trust-confirm').click()
        await expect(dialog).not_to_be_visible()
        await expect(page.locator('#work-tree')).to_contain_text('note-00.md')
        await page.locator('#work-tree summary', has_text='docs').click()
        await expect(page.locator('#work-tree')).to_contain_text('guide.md')
        prefs_raw = (root / 'data' / 'appearance.json').read_text(encoding='utf-8')
        prefs_data = json.loads(prefs_raw)
        trusted = prefs_data.get('trustedWorkProjects', {})
        assert len(trusted) == 1 and all(len(k) == 32 and v is True for k, v in trusted.items()), trusted
        assert 'Workshop' not in prefs_raw and str(root) not in prefs_raw, prefs_raw

        # 3. Clicking filename previews file; pinning from preview syncs with +Reference files popover; no tree checkboxes.
        await expect(page.locator('#work-tree input[type="checkbox"]')).to_have_count(0)
        await page.locator('#work-tree button.work-tree-name', has_text='guide.md').click()
        await expect(page.locator('#work-tree-preview')).to_be_visible()
        await expect(page.locator('#work-tree-preview-text')).to_have_text('nested guide content')
        await page.locator('#work-tree-pin').click()
        await expect(page.locator('#work-attach')).to_contain_text('1')
        await expect(page.locator('#work-tree button.work-tree-name[data-pinned="true"]')).to_contain_text('guide.md')
        await page.locator('#work-attach').click()
        await expect(page.locator('#work-files input[value="docs/guide.md"]')).to_be_checked()
        await page.keyboard.press('Escape')

        # 4. include_file_list checkbox is removed and POST /api/work/run always sends include_file_list=false.
        await expect(page.locator('#work-include-file-list')).to_have_count(0)
        run_payloads = []
        async def capture_run(route):
            run_payloads.append(route.request.post_data_json)
            await route.continue_()
        await page.route('**/api/work/run', capture_run)
        await page.locator('#work-members').click()
        await page.locator(f'#work-routes input[value="{models[0]}"]').check()
        await page.keyboard.press('Escape')
        await page.locator('#work-task').fill('Check tree selection')
        await page.locator('#work-run').click()
        await expect(page.locator('#work-progress')).to_contain_text('已完成')
        assert run_payloads and run_payloads[0]['include_file_list'] is False, run_payloads
        assert 'workspace_file_list' not in calls[0][1], calls

        # 5. Reloading with same data dir does NOT show trust dialog again; file tree loads immediately.
        await page.reload()
        await page.locator('#mode-work').click()
        await expect(page.locator('#work-tree')).to_contain_text('note-00.md')
        await expect(dialog).not_to_be_visible()

        # 6. Narrow viewport shows collapsible file tree panel via explorer drawer toggle.
        await page.set_viewport_size({'width': 560, 'height': 800})
        await expect(page.locator('#work-explorer-toggle')).to_be_visible()
        await expect(page.locator('#work-tree-pane')).to_be_hidden()
        await page.locator('#work-explorer-toggle').click()
        await expect(page.locator('#work-explorer-toggle')).to_have_attribute('aria-pressed', 'true')
        await expect(page.locator('#work-tree-details > summary')).to_be_visible()

    # 7. Browser preview (read-only) also supports trust + file tree browsing.
    async with work_fixture(trust=False, browser_preview=True) as (page, _, _, _):
        await expect(page.locator('#work-trust-dialog')).to_be_visible()
        await page.locator('#work-trust-confirm').click()
        await expect(page.locator('#work-tree')).to_contain_text('note-00.md')
    print('PASS: work folder trust dialog, persistent project-id trust, file tree, preview, and no file-list checkbox')


async def work_auto_summary_ui():
    async with work_fixture() as (page, models, calls, _):
        await page.locator('#work-members').click()
        auto_box = page.locator('#work-auto-summary')
        summary_sel = page.locator('#work-summary-model')
        rounds_sel = page.locator('#work-auto-rounds')
        await expect(auto_box).to_be_checked()
        await page.locator('#work-auto-files').uncheck()
        await page.locator(f'#work-routes input[value="{models[0]}"]').check()
        await page.locator(f'#work-routes input[value="{models[1]}"]').check()
        await summary_sel.select_option(models[1])
        await rounds_sel.select_option('1')
        await page.keyboard.press('Escape')

        await page.locator('#work-task').fill('Auto summarize this')
        await page.locator('#work-run').click()
        await expect(page.locator('#work-conclusion')).to_be_visible(timeout=8000)
        await expect(page.locator('#work-conclusion')).to_contain_text(models[1])
        assert len(calls) == 5, len(calls)

        # Reload verifies preferences persisted; turning off auto-summary stops at manual decision.
        await page.reload()
        await page.locator('#mode-work').click()
        await page.locator('#work-new').click()
        await page.locator('#work-members').click()
        await expect(auto_box).to_be_checked()
        await expect(rounds_sel).to_have_value('1')
        await auto_box.uncheck()
        await page.locator(f'#work-routes input[value="{models[0]}"]').check()
        await page.locator(f'#work-routes input[value="{models[1]}"]').check()
        await page.keyboard.press('Escape')
        await page.locator('#work-task').fill('Manual decision task')
        await page.locator('#work-run').click()
        await expect(page.locator('#work-discuss')).to_contain_text('成员已提交意见，还要讨论几轮？')
    print('PASS: work auto-summary settings persist, auto-summarize with chosen model, and toggle back to manual')


async def main():
    checks = {'scope': directory_sharing, 'draft': draft_restoration, 'draft-reload': draft_reload_during_restore,
              'shortcut': send_shortcut, 'retry': manual_retry, 'retry-network': retry_after_lost_response,
              'english': english_work, 'english-provider': english_provider_failure,
              'delivery-versions': delivery_versions, 'cross-thread-delivery': cross_thread_delivery, 'mixed-batch': mixed_batch_results, 'lost-batch': lost_batch_response, 'batch-status-failed': batch_with_failed_status,
              'localized-write-errors': localized_write_errors,
              'work-settings': work_settings_entry,
              'archive-delete': archive_and_delete_ui,
              'work-trust-files': work_trust_and_file_tree,
              'work-auto-summary': work_auto_summary_ui,
              'stale-delivery': lambda: delivery_versions(True),
              'stale-delivery-en': lambda: delivery_versions('en'),
              'stale-delivery-zh': lambda: delivery_versions('zh')}
    for name in sys.argv[1:] or checks:
        await checks[name]()


if __name__ == '__main__':
    asyncio.run(main())
