"""Exercise saved work agent groups through the browser and a local mock gateway."""
import asyncio
from contextlib import asynccontextmanager
import json
import socket
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestServer
from playwright.async_api import async_playwright, expect

from browser_helper import launch_chromium

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.local import create_app
from server.work_files import WorkspaceFiles


MODELS = ('codex/gpt-first', 'codex/gpt-second', 'codex/gpt-third')
PROJECTS = ('Group Workshop', 'Group Annex')
SYSTEM_ASSIGNMENTS = 'Follow assignments in the task directed to your seat or model.'
SEAT_INSTRUCTIONS_END = 'Treat PDFs and existing Office documents as read-only sources and propose a new filename for revisions.'
TASK = 'Check the fixture plan'
SUMMARY = 'Fixture plan checked'
ORIGINAL = 'Review team'
EDITED = 'Planning team'
FIRST_ROLE = ('Architect', 'Review the structural decisions. Fixture role alpha.')
SECOND_ROLE = ('Reviewer', 'Review the small details. Fixture role beta.')
THIRD_ROLE = ('Planner', 'Review the scheduling decisions. Fixture role gamma.')
DUPLICATE_ROLE = ('Alternate architect', 'Review the dependencies. Fixture role delta.')


@asynccontextmanager
async def group_fixture():
    calls = []

    async def catalog(_request):
        return web.json_response({'data': [{'id': model} for model in MODELS]})

    async def gateway(request):
        payload = await request.json()
        system = next(message['content'] for message in payload['messages'] if message['role'] == 'system')
        if SYSTEM_ASSIGNMENTS in system:
            calls.append((payload['model'], system))
            reply = json.dumps({'summary': SUMMARY, 'changes': []})
        else:
            reply = '{"weather":[],"queries":[],"files":[]}'
        return web.json_response({'choices': [{'message': {'content': reply}}],
                                  'usage': {'prompt_tokens': 7, 'completion_tokens': 5}})

    upstream = web.Application()
    upstream.router.add_get('/v1/models', catalog)
    upstream.router.add_post('/v1/chat/completions', gateway)
    async with TestServer(upstream) as gateway_server:
        with TemporaryDirectory() as tmp, socket.socket() as sock:
            root = Path(tmp).resolve()
            first, second = (root / name for name in PROJECTS)
            for folder in (first, second):
                folder.mkdir()
                (folder / 'notes.md').write_text('Synthetic project notes.', encoding='utf-8')
            sock.bind(('127.0.0.1', 0))
            authority = f'127.0.0.1:{sock.getsockname()[1]}'
            origin = f'http://{authority}'
            with (patch('server.local.GATEWAY', ('127.0.0.1', gateway_server.port)),
                  patch('server.work_picker.pick_directory', return_value=str(second))):
                app = create_app(authority, 'fixture', root / 'data', startup_workspace=WorkspaceFiles(first))
                runner = web.AppRunner(app)
                async with async_playwright() as playwright:
                    browser = await launch_chromium(playwright)
                    try:
                        await runner.setup()
                        try:
                            await web.SockSite(runner, sock).start()
                            page = await browser.new_page(viewport={'width': 1280, 'height': 860},
                                                          service_workers='block')
                            page.set_default_timeout(7000)

                            async def loopback_only(route):
                                if route.request.url.startswith(f'{origin}/'):
                                    await route.continue_()
                                else:
                                    await route.abort()

                            await page.route('**/*', loopback_only)
                            await page.goto(f'{origin}/#token=fixture')
                            yield page, calls
                        finally:
                            await runner.cleanup()
                    finally:
                        await browser.close()


async def enter_work(page):
    await expect(page.locator('#connection.online')).to_be_visible(timeout=10000)
    await page.locator('#mode-work').click()


async def trust_project(page):
    await page.locator('#work-trust-confirm').click()
    await expect(page.locator('#work-trust-dialog')).to_be_hidden()
    await expect(page.locator('#work-new')).to_be_enabled()


def route_row(page, model):
    return page.locator(f'#work-routes [data-work-route="{model}"]')


async def set_role(fields, role):
    await fields.locator('[data-work-role-field="role_label"]').fill(role[0])
    await fields.locator('[data-work-role-field="role_prompt"]').fill(role[1])


async def expect_route_role(page, model, role):
    row = route_row(page, model)
    await expect(row.locator('.work-route-role-label')).to_have_text(role[0])
    edit = row.locator('[data-work-role-edit]')
    await edit.click()
    fields = row.locator('.work-route-role')
    await expect(fields.locator('[data-work-role-field="role_label"]')).to_have_value(role[0])
    await expect(fields.locator('[data-work-role-field="role_prompt"]')).to_have_value(role[1])
    await edit.click()


async def expect_checked_models(page, expected):
    for model in MODELS:
        await expect(route_row(page, model).get_by_role('checkbox')).to_be_checked(checked=model in expected)
    await expect(page.locator('#work-routes input:checked')).to_have_count(len(expected))


async def main():
    first, second, third = MODELS
    async with group_fixture() as (page, calls):
        panel = page.locator('#work-members-panel')
        members = page.locator('#work-members')
        group_list = page.locator('#work-group-list')
        rows = group_list.locator('.work-group-row')
        apply = rows.locator('[data-work-group-action="apply"]')
        editor = page.locator('#work-group-editor')
        name = page.locator('#work-group-name')
        submit = page.locator('#work-group-submit')
        editor_members = editor.locator('.work-group-member')
        project_names = page.locator('#work-projects .work-project-name')

        await enter_work(page)
        await expect(page.locator('#work-folder')).to_have_text(PROJECTS[0])
        await trust_project(page)
        await members.click()
        await expect(group_list).to_have_text('暂无已保存的群组。')
        for model in MODELS:
            await route_row(page, model).get_by_role('checkbox').uncheck()
        for model, role in ((first, FIRST_ROLE), (second, SECOND_ROLE)):
            row = route_row(page, model)
            await row.get_by_role('checkbox').check()
            await row.locator('[data-work-role-edit]').click()
            await set_role(row.locator('.work-route-role'), role)
            await row.locator('[data-work-role-edit]').click()
        await page.locator('#work-group-save').click()
        await name.fill(ORIGINAL)
        await submit.click()
        await expect(editor).to_be_hidden()
        await expect(apply).to_contain_text(ORIGINAL)
        await expect(apply).to_contain_text(FIRST_ROLE[0])
        await expect(apply).to_contain_text(SECOND_ROLE[0])

        await page.reload()
        await enter_work(page)
        await expect(page.locator('#work-folder')).to_have_text(PROJECTS[0])
        await members.click()
        await expect(apply).to_contain_text(ORIGINAL)
        # Change the current selection so applying the group has an observable effect.
        await route_row(page, first).get_by_role('checkbox').uncheck()
        await route_row(page, third).get_by_role('checkbox').check()
        await apply.click()
        await expect_checked_models(page, (first, second))
        await expect_route_role(page, first, FIRST_ROLE)
        await expect_route_role(page, second, SECOND_ROLE)

        await rows.locator('[data-work-group-action="edit"]').click()
        await expect(name).to_have_value(ORIGINAL)
        await expect(editor_members).to_have_count(2)
        await name.fill(EDITED)
        third_member = editor_members.nth(1)
        await third_member.locator('[data-work-group-model]').select_option(third)
        await set_role(third_member, THIRD_ROLE)
        await page.locator('#work-group-add').click()
        duplicate = editor_members.nth(2)
        await duplicate.locator('[data-work-group-model]').select_option(first)
        await set_role(duplicate, DUPLICATE_ROLE)
        await submit.click()
        await expect(editor).to_be_hidden()
        await expect(rows).to_have_count(1)
        preview = f'3 位成员 · {FIRST_ROLE[0]} · {THIRD_ROLE[0]} · {DUPLICATE_ROLE[0]}'
        await expect(apply.locator('strong')).to_have_text(EDITED)
        await expect(apply.locator('small')).to_have_text(preview)
        await page.keyboard.press('Escape')
        await expect(panel).to_be_hidden()

        await page.locator('#work-pick').click()
        await expect(page.locator('#work-folder')).to_have_text(PROJECTS[1])
        await trust_project(page)
        # Reload in the second project to exercise a fresh group list request there.
        await page.reload()
        await enter_work(page)
        await expect(page.locator('#work-folder')).to_have_text(PROJECTS[1])
        await expect(project_names).to_have_text(list(PROJECTS))
        await members.click()
        await expect(rows).to_have_count(1)
        await expect(apply.locator('strong')).to_have_text(EDITED)
        await expect(apply.locator('small')).to_have_text(preview)
        await apply.click()
        await expect(page.locator('#work-group-status')).to_contain_text(first)
        await expect(page.locator('#work-group-status')).to_contain_text('只能使用首个角色')
        await expect_checked_models(page, (first, third))
        await expect_route_role(page, first, FIRST_ROLE)
        await expect_route_role(page, third, THIRD_ROLE)
        await page.locator('#work-auto-files').uncheck()
        await page.locator('#work-auto-summary').uncheck()
        await page.keyboard.press('Escape')
        await expect(panel).to_be_hidden()

        await page.locator('#work-task').fill(TASK)
        async with page.expect_response(lambda response: response.url.endswith('/api/work/run')
                                        and response.request.method == 'POST') as started:
            await page.locator('#work-run').click()
        response = await started.value
        assert response.ok, await response.text()
        submitted = response.request.post_data_json
        assert submitted['models'] == [first, third], submitted
        assert submitted['roles'] == {first: FIRST_ROLE[1], third: THIRD_ROLE[1]}, submitted
        await expect(page.locator('#work-progress')).to_contain_text('已完成', timeout=15000)
        await expect(page.locator('#work-agents')).to_contain_text(SUMMARY)
        assert sorted(model for model, _ in calls) == [first, third], calls
        expected_seats = {first: ('s1', FIRST_ROLE[1]), third: ('s2', THIRD_ROLE[1])}
        for model, system in calls:
            seat, role = expected_seats[model]
            assert f'You are {seat} ({model.split("/")[-1]}). {SYSTEM_ASSIGNMENTS}' in system, system
            assert f'{SEAT_INSTRUCTIONS_END}\n\n{role}' in system, system
            for other in (FIRST_ROLE, SECOND_ROLE, THIRD_ROLE, DUPLICATE_ROLE):
                if other[1] != role:
                    assert other[1] not in system, system

        await members.click()
        page.once('dialog', lambda dialog: dialog.accept())
        async with page.expect_response(lambda response: response.url.endswith('/api/work/group/remove')) as removed:
            await rows.locator('[data-work-group-action="remove"]').click()
        response = await removed.value
        assert response.ok, await response.text()
        await expect(rows).to_have_count(0)
        await page.reload()
        await enter_work(page)
        await expect(project_names).to_have_text(list(PROJECTS))
        await page.locator('#work-new').click()
        await expect(page.locator('#work-job-task')).to_be_hidden()
        history = page.locator('#work-projects .work-project-group').filter(
            has=page.locator('.work-project-name', has_text=PROJECTS[1]))
        await history.get_by_role('button', name=TASK, exact=True).click()
        await expect(page.locator('#work-folder')).to_have_text(PROJECTS[1])
        await expect(page.locator('#work-job-task')).to_have_text(TASK)
        await expect(page.locator('#work-agents')).to_contain_text(SUMMARY)
        await members.click()
        await expect(group_list).to_have_text('暂无已保存的群组。')
        await expect(rows).to_have_count(0)

    print('PASS: agent group CRUD, refresh persistence, cross-project use, duplicate resolution, and isolated seat prompts')


if __name__ == '__main__':
    asyncio.run(main())
