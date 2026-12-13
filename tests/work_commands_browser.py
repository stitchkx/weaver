"""Exercise registered project commands and writable tools through Weaver's UI."""
import asyncio
from contextlib import asynccontextmanager
import json
import socket
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlparse

from aiohttp import web
from aiohttp.test_utils import TestServer
from playwright.async_api import async_playwright, expect

from browser_helper import launch_chromium
from work_agent_groups_browser import enter_work, trust_project
from server.local import create_app
from server.work_files import WorkspaceFiles


MODEL = 'codex/gpt-fixture'
FIRST = 'Command Workshop'
SECOND = 'Command Annex'
ORIGINAL = 'Fixture check'
EDITED = 'Verify synthetic file'
AUTO_TASK = 'Fixture automatic write'
CONFIRM_TASK = 'Fixture confirm-write'
DELETE_TASK = 'Fixture file deletion'
AUTO_FILE = 'auto.txt'
CONFIRM_FILE = 'confirm.txt'
DELETE_FILE = 'delete.txt'
PAYLOAD = 'synthetic tool-loop content'
VERIFIED = 'synthetic verification passed'


def reply(summary, changes=(), *, continue_tools=False):
    return json.dumps({'summary': summary, 'changes': list(changes), 'continue_tools': continue_tools})


@asynccontextmanager
async def command_fixture():
    command = {}
    calls = {AUTO_TASK: [], CONFIRM_TASK: [], DELETE_TASK: []}

    async def catalog(_request):
        return web.json_response({'data': [{'id': MODEL}]})

    async def gateway(request):
        body = await request.json()
        messages = body['messages']
        system = messages[0]['content']
        if 'standalone marker' not in system:
            text = '{"weather":[],"queries":[],"files":[]}'
        else:
            task = json.loads(messages[-1]['content'])['task']
            seen = calls[task]
            seen.append('\n'.join(message['content'] for message in messages))
            if task == AUTO_TASK:
                responses = [reply('Prepare synthetic file', [{'path': AUTO_FILE, 'text': PAYLOAD}], continue_tools=True),
                             f'【需要运行命令：{command["id"]}】', reply('Automatic workflow complete')]
            elif task == CONFIRM_TASK:
                responses = [reply('Stage synthetic file', [{'path': CONFIRM_FILE, 'text': PAYLOAD}], continue_tools=True),
                             reply('Pending workflow complete')]
            else:
                responses = [reply('Prepare synthetic deletion', [{'path': DELETE_FILE, 'text': PAYLOAD}], continue_tools=True),
                             reply('Stage synthetic deletion', [{'path': DELETE_FILE, 'text': None, 'delete': True}], continue_tools=True),
                             reply('Deletion workflow complete')]
            text = responses[len(seen) - 1]
        return web.json_response({'choices': [{'message': {'content': text}}],
                                  'usage': {'prompt_tokens': 6, 'completion_tokens': 2}})

    upstream = web.Application()
    upstream.router.add_get('/v1/models', catalog)
    upstream.router.add_post('/v1/chat/completions', gateway)
    async with TestServer(upstream) as gateway_server:
        with TemporaryDirectory() as tmp, socket.socket() as sock:
            root = Path(tmp).resolve()
            first, second = (root / name for name in (FIRST, SECOND))
            first.mkdir()
            second.mkdir()
            (first / 'checks').mkdir()
            sock.bind(('127.0.0.1', 0))
            authority = f'127.0.0.1:{sock.getsockname()[1]}'
            origin = f'http://{authority}'
            with (patch('server.local.GATEWAY', ('127.0.0.1', gateway_server.port)),
                  patch('server.work_picker.pick_directory', return_value=str(second))):
                app = create_app(authority, 'fixture', root / 'data', startup_workspace=WorkspaceFiles(first))
                runner = web.AppRunner(app)
                await runner.setup()
                try:
                    await web.SockSite(runner, sock).start()
                    async with async_playwright() as playwright:
                        browser = await launch_chromium(playwright)
                        page = await browser.new_page(viewport={'width': 1280, 'height': 860},
                                                      service_workers='block', reduced_motion='reduce')
                        page.set_default_timeout(7000)

                        async def loopback_only(route):
                            if route.request.url.startswith(f'{origin}/'):
                                await route.continue_()
                            else:
                                await route.abort()

                        await page.route('**/*', loopback_only)
                        await page.goto(f'{origin}/#token=fixture')
                        try:
                            yield page, first, command, calls
                        finally:
                            await browser.close()
                finally:
                    await runner.cleanup()


async def open_commands(page):
    await page.locator('#work-folder').click()
    await page.locator('#work-command-open').click()
    await expect(page.locator('#work-command-dialog')).to_be_visible()


async def select_project(page, name):
    await page.locator('#work-folder').click()
    await page.locator('#work-project-options').get_by_role('button', name=name, exact=True).click()
    await expect(page.locator('#work-folder')).to_have_text(name)


def command_response(method):
    return lambda response: ('/api/work/commands' in urlparse(response.url).path
                             and response.request.method == method)


async def submit_command(page, method, label, args, cwd):
    await page.locator('#work-command-label').fill(label)
    await page.locator('#work-command-args').fill('\n'.join(args))
    await page.locator('#work-command-cwd').fill(cwd)
    async with page.expect_response(command_response(method)) as saved:
        await page.locator('#work-command-submit').click()
    response = await saved.value
    assert response.ok, await response.text()
    item = (await response.json())['command']
    assert (item['label'], item['command'], item['cwd']) == (label, args, cwd), item
    await expect(page.locator('#work-command-editor')).to_be_hidden()
    return item


async def check_crud(page, command):
    dialog = page.locator('#work-command-dialog')
    opener = page.locator('#work-command-open')
    rows = page.locator('#work-command-list .work-command-row')
    await enter_work(page)
    await expect(page.locator('#work-folder')).to_have_text(FIRST)
    await page.locator('#work-trust-cancel').click()
    await page.locator('#work-folder').click()
    await expect(page.locator('#work-project-menu')).to_be_visible()
    await expect(opener).to_be_hidden()
    await expect(dialog).to_be_hidden()
    await page.locator('#work-project-options').get_by_role('button', name=FIRST, exact=True).click()
    await trust_project(page)
    await open_commands(page)
    await expect(page.locator('#work-command-list')).to_have_text('此项目尚未登记命令。')
    await page.locator('#work-command-add').click()
    original = await submit_command(page, 'POST', ORIGINAL, [sys.executable, '-c', 'print("placeholder")'], '')
    await expect(rows.locator('strong')).to_have_text(ORIGINAL)

    await page.reload()
    await enter_work(page)
    await open_commands(page)
    await expect(rows.locator('strong')).to_have_text(ORIGINAL)
    await rows.get_by_role('button', name=f'编辑命令「{ORIGINAL}」').click()
    await expect(page.locator('#work-command-args')).to_have_value('\n'.join(original['command']))
    script = f"from pathlib import Path; assert Path('../{AUTO_FILE}').read_text() == {PAYLOAD!r}; print({VERIFIED!r})"
    args = [sys.executable, '-c', script]
    edited = await submit_command(page, 'PATCH', EDITED, args, 'checks')
    assert edited['id'] == original['id'] and edited['project_id'] == original['project_id'], edited
    command.update(edited)
    await expect(rows.locator('strong')).to_have_text(EDITED)
    await expect(rows.locator('code')).to_have_text(json.dumps(args, ensure_ascii=False, separators=(',', ':')))
    await expect(rows.locator('small')).to_have_text('工作目录：checks')
    await page.locator('#work-command-close').click()

    await page.locator('#work-pick').click()
    await expect(page.locator('#work-folder')).to_have_text(SECOND)
    await trust_project(page)
    await open_commands(page)
    await expect(page.locator('#work-command-list')).to_have_text('此项目尚未登记命令。')
    await expect(rows).to_have_count(0)
    await page.locator('#work-command-close').click()
    await select_project(page, FIRST)
    await open_commands(page)
    await expect(rows.locator('strong')).to_have_text(EDITED)
    await page.locator('#work-command-close').click()
    print('PASS: trusted project CRUD entry, reload persistence, argument boundaries, project isolation')


async def set_permission(page, permission):
    await page.locator('#work-approval').click()
    await page.locator(f'#work-permission-{permission}').click()


async def run_task(page, task, summary):
    await page.locator('#work-task').fill(task)
    await page.locator('#work-run').click()
    await expect(page.locator('#work-agents')).to_contain_text(summary, timeout=15000)


async def apply_pending(page, locator):
    await locator.check()
    page.once('dialog', lambda dialog: dialog.accept())
    async with page.expect_response(lambda response: response.url.endswith('/api/work/apply')) as applied:
        await page.locator('#work-apply').click()
    response = await applied.value
    assert response.ok, await response.text()


async def check_workflows(page, first, command, calls):
    await page.locator('#work-members').click()
    await page.locator(f'#work-routes input[value="{MODEL}"]').check()
    await page.locator('#work-auto-files').uncheck()
    await page.locator('#work-auto-summary').uncheck()
    await page.keyboard.press('Escape')
    timeline = page.locator('#work-step-timeline .step-text')
    current = page.locator('#work-changes')

    await set_permission(page, 'auto-new')
    await run_task(page, AUTO_TASK, 'Automatic workflow complete')
    assert (first / AUTO_FILE).read_text(encoding='utf-8') == PAYLOAD
    assert len(calls[AUTO_TASK]) == 3, calls[AUTO_TASK]
    assert command['id'] in calls[AUTO_TASK][0]
    assert VERIFIED in calls[AUTO_TASK][-1]
    chinese = [f'提交文件改动：{AUTO_FILE} · 已写入 {AUTO_FILE}', f'运行命令：{EDITED} · 退出码 0']
    await expect(timeline.filter(has_text='提交文件改动：').or_(timeline.filter(has_text='运行命令：'))).to_have_text(chinese)

    await page.evaluate("window.weaverI18n.setLanguage('en')")
    english = [f'Submit file changes: {AUTO_FILE} · Wrote {AUTO_FILE}', f'Run command: {EDITED} · Exit code 0']
    await expect(timeline.filter(has_text='Submit file changes:').or_(timeline.filter(has_text='Run command:'))).to_have_text(english)
    await page.evaluate("window.weaverI18n.setLanguage('zh-CN')")

    await page.locator('#work-new').click()
    await set_permission(page, 'confirm')
    await run_task(page, CONFIRM_TASK, 'Pending workflow complete')
    pending = current.locator('[data-pending-write]')
    await expect(pending).to_contain_text(CONFIRM_FILE)
    assert not (first / CONFIRM_FILE).exists()
    assert len(calls[CONFIRM_TASK]) == 2 and all(command['id'] not in prompt for prompt in calls[CONFIRM_TASK])
    assert '尚未写入磁盘' in calls[CONFIRM_TASK][-1]
    await expect(timeline.filter(has_text='运行命令：')).to_have_count(0)
    await apply_pending(page, pending.get_by_role('checkbox'))
    assert (first / CONFIRM_FILE).read_text(encoding='utf-8') == PAYLOAD
    print('PASS: automatic write then real command and ordered bilingual timeline; manual write approval')

    await page.locator('#work-new').click()
    await set_permission(page, 'auto-new')
    await run_task(page, DELETE_TASK, 'Deletion workflow complete')
    assert (first / DELETE_FILE).read_text(encoding='utf-8') == PAYLOAD
    await expect(pending).to_contain_text('拟删除文件')
    details = pending.locator('[data-change-id]').last
    await details.get_by_text('查看文件改动', exact=True).click()
    await details.get_by_text('完整原文与提案', exact=True).click()
    await expect(details.locator('.work-diff')).to_contain_text('将删除此文件')
    await apply_pending(page, pending.get_by_role('checkbox', name='拟删除文件', exact=False))
    await expect(current).to_contain_text(f'已删除 {FIRST} / {DELETE_FILE}')
    assert not (first / DELETE_FILE).exists()
    await current.get_by_role('button', name='撤销', exact=True).click()
    await expect(page.locator('#work-message')).to_have_text(f'已恢复「{DELETE_FILE}」。')
    assert (first / DELETE_FILE).read_text(encoding='utf-8') == PAYLOAD
    print('PASS: deletion preview, manual approval under automatic tier, and undo restoration')


async def check_removal(page, command):
    await page.evaluate("window.weaverI18n.setLanguage('en')")
    await open_commands(page)
    await expect(page.locator('#work-command-title')).to_have_text('Project commands')
    delete = page.get_by_role('button', name=f'Delete command “{EDITED}”')
    page.once('dialog', lambda dialog: dialog.accept())
    async with page.expect_response(command_response('DELETE')) as removed:
        await delete.click()
    response = await removed.value
    assert response.ok, await response.text()
    assert (await response.json())['id'] == command['id']
    await expect(page.locator('#work-command-list')).to_have_text('No commands registered for this project.')
    await page.reload()
    await enter_work(page)
    await open_commands(page)
    await expect(page.locator('#work-command-list')).to_have_text('此项目尚未登记命令。')
    print('PASS: localized command deletion and persisted removal after refresh')


async def main():
    async with command_fixture() as (page, first, command, calls):
        await check_crud(page, command)
        await check_workflows(page, first, command, calls)
        await check_removal(page, command)


if __name__ == '__main__':
    asyncio.run(main())
