"""Exercise assignment planning and peer-review votes through a loopback browser fixture."""
import asyncio
import json
import re
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestServer
from playwright.async_api import async_playwright, expect

from browser_helper import launch_chromium
from server.local import create_app
from server.work_files import WorkspaceFiles


MODELS = ('codex/gpt-first', 'codex/gpt-second')
ROLE_LABEL = 'Fixture architect'
ROLE_PROMPT = 'Check the structure of the plan.'
ASSIGNMENTS = {
    MODELS[0]: 'Fixture assignment: assess dependencies.',
    MODELS[1]: 'Fixture assignment: estimate the timeline.',
}
VOTES = {
    MODELS[0]: {'seat': 's2', 'stance': 'approve'},
    MODELS[1]: {'seat': 's1', 'stance': 'revise'},
}
OUTPUT_FILE = 'proposal.md'
SKIP_TASK = 'Continue with the original fixture plan'


async def submit_task(page, task, while_starting=None):
    await page.locator('#work-task').fill(task)
    async with page.expect_response(lambda response: response.url.endswith('/api/work/run')
                                    and response.request.method == 'POST') as started:
        await page.locator('#work-run').click()
        if while_starting:
            await while_starting()
    response = await started.value
    assert response.ok, await response.text()
    await expect(page.locator('#work-progress')).to_have_text(
        re.compile(r'^提案 · 已完成(?: · 仅本次可用)?$'), timeout=15000,
    )
    return response.request.post_data_json


def reply_for(page, summary):
    return page.locator('#work-agents .work-call').filter(has=page.get_by_text(summary, exact=True))


async def open_timeline(page):
    timeline = page.locator('#work-step-timeline details')
    if await timeline.get_attribute('open') is None:
        await timeline.locator('summary').click()


async def exercise(page, output, calls, allow_plan):
    await expect(page.locator('#connection.online')).to_be_visible(timeout=10000)
    await page.locator('#mode-work').click()
    await page.locator('#work-trust-confirm').click()
    await expect(page.locator('#work-trust-dialog')).to_be_hidden()

    members = page.locator('#work-members')
    auto_split = page.get_by_role('checkbox', name='自动规划分工', exact=True)
    split_step = page.locator('#work-step-timeline [data-step-id="split-task"]')
    await members.click()
    await expect(auto_split).not_to_be_checked()
    rows = [page.locator(f'#work-routes [data-work-route="{model}"]') for model in MODELS]
    for row in rows:
        await row.get_by_role('checkbox').uncheck()
    for row in rows:
        await row.get_by_role('checkbox').check()
    await rows[0].locator('[data-work-role-edit]').click()
    await rows[0].locator('[data-work-role-field="role_label"]').fill(ROLE_LABEL)
    await rows[0].locator('[data-work-role-field="role_prompt"]').fill(ROLE_PROMPT)
    await rows[0].locator('[data-work-role-edit]').click()
    await page.locator('#work-auto-files').uncheck()
    await page.locator('#work-auto-summary').uncheck()
    await page.keyboard.press('Escape')

    request = await submit_task(page, 'Review the fixture plan with defaults')
    assert request['auto_split'] is False and 'role_labels' not in request, request
    await expect(split_step).to_have_count(0)
    assert sorted((phase, model) for phase, model, _ in calls) == [('proposal', model) for model in MODELS], calls
    assert all(assignment not in text for _, _, text in calls for assignment in ASSIGNMENTS.values()), calls
    calls.clear()

    async with page.expect_response(lambda response: response.url.endswith('/api/work/new')) as switched:
        await page.locator('#work-new').click()
    response = await switched.value
    assert response.ok, await response.text()
    await expect(page.locator('#work-job-task')).to_be_hidden()
    await members.click()
    await auto_split.check()
    await page.keyboard.press('Escape')

    async def verify_running_step():
        try:
            preparing = page.locator('#work-prep-timeline [data-step-id="split-task"]')
            await expect(preparing).to_be_in_viewport()
            await expect(preparing).to_have_attribute('data-state', 'running')
            await expect(preparing.locator('.step-text')).to_have_text('正在规划分工…')
        finally:
            allow_plan.set()

    request = await submit_task(page, 'Review the fixture plan with assignments', verify_running_step)
    assert request['auto_split'] is True, request
    assert request['models'] == list(MODELS), request
    assert request['role_labels'] == {MODELS[0]: ROLE_LABEL}, request
    assert request['roles'] == {MODELS[0]: ROLE_PROMPT}, request
    await open_timeline(page)
    await expect(split_step).to_be_visible()
    await expect(split_step).to_have_attribute('data-state', 'done')
    await expect(split_step.locator('.step-text')).to_have_text('已为 2 位成员规划分工')
    assert [phase for phase, _, _ in calls] == ['split', 'proposal', 'proposal'], calls
    assert ROLE_LABEL in calls[0][2] and ROLE_PROMPT in calls[0][2], calls[0]
    for _, model, text in calls[1:]:
        assert ASSIGNMENTS[model] in text, text
        assert all(other == model or assignment not in text for other, assignment in ASSIGNMENTS.items()), text

    totals = page.locator('#work-agents .work-vote-summary')
    await expect(totals).to_have_count(0)
    page.once('dialog', lambda dialog: dialog.accept())
    async with page.expect_response(lambda response: response.url.endswith('/review')) as reviewed:
        await page.locator('#work-review').click()
    response = await reviewed.value
    assert response.ok, await response.text()
    await expect(page.locator('#work-progress')).to_have_text(
        re.compile(r'^互审 · 已完成(?: · 仅本次可用)?$'), timeout=15000,
    )
    proposals = [reply_for(page, f'Fixture proposal by {model}') for model in MODELS]
    labels = [await proposal.locator('.work-byline strong').inner_text() for proposal in proposals]
    reviews = [reply_for(page, f'Fixture review by {model}') for model in MODELS]
    await expect(reviews[0].locator('.work-byline .work-review-vote')).to_have_text(f'投给 {labels[1]} · 赞成')
    await expect(reviews[1].locator('.work-byline .work-review-vote')).to_have_text(f'投给 {labels[0]} · 建议修改')
    await expect(proposals[0].locator('.work-byline .work-vote-summary')).to_have_text('获得 0 票赞成、1 票建议修改')
    await expect(proposals[1].locator('.work-byline .work-vote-summary')).to_have_text('获得 1 票赞成、0 票建议修改')
    await expect(totals).to_have_count(2)
    await expect(page.locator('#work-changes')).to_contain_text('内容冲突，请核对差异并选择一个版本。')
    await expect(page.locator('#work-changes input:checked')).to_have_count(0)
    await expect(page.locator('#work-apply')).to_be_disabled()
    assert not output.exists(), output

    await page.evaluate("window.weaverI18n.setLanguage('en')")
    await expect(split_step.locator('.step-text')).to_have_text('Planned assignments for 2 members')
    await expect(reviews[0].locator('.work-byline .work-review-vote')).to_have_text(f'Voted for {labels[1]} · Approve')
    await expect(proposals[0].locator('.work-byline .work-vote-summary')).to_have_text('Approval votes: 0 · Revision votes: 1')
    await members.click()
    await expect(page.get_by_role('checkbox', name='Automatically plan assignments', exact=True)).to_be_checked()
    await page.keyboard.press('Escape')

    await page.evaluate("window.weaverI18n.setLanguage('zh-CN')")
    await page.locator('#work-scroll').evaluate('(chat) => { chat.scrollTop = chat.scrollHeight; }')
    allow_plan.clear()
    await submit_task(page, SKIP_TASK, verify_running_step)
    await expect(page.locator('#work-prep-timeline')).to_be_hidden()
    await expect(page.locator('#work-prep-timeline [data-step-id]')).to_have_count(0)
    await open_timeline(page)
    await expect(split_step.locator('.step-text')).to_have_text('未生成分工，按原任务进行')
    await page.evaluate("window.weaverI18n.setLanguage('en')")
    await expect(split_step.locator('.step-text')).to_have_text('No assignments were generated. Continuing with the original task.')


async def main():
    calls = []
    allow_plan = asyncio.Event()

    async def catalog(_request):
        return web.json_response({'data': [{'id': model} for model in MODELS]})

    async def gateway(request):
        payload = await request.json()
        model = payload['model']
        text = '\n'.join(message['content'] for message in payload['messages'])
        if 'peer_proposals' in text:
            phase = 'review'
            reply = {'summary': f'Fixture review by {model}', 'changes': [], 'vote': VOTES[model]}
        elif 'Follow assignments in the task directed to your seat or model.' in text:
            phase = 'proposal'
            reply = {'summary': f'Fixture proposal by {model}',
                     'changes': [{'path': OUTPUT_FILE, 'text': f'Proposed by {model}\n'}]}
        else:
            phase = 'split'
            await asyncio.wait_for(allow_plan.wait(), timeout=12)
            reply = {'assignments': {} if SKIP_TASK in text else ASSIGNMENTS}
        calls.append((phase, model, text))
        return web.json_response({'choices': [{'message': {'content': json.dumps(reply)}}],
                                  'usage': {'prompt_tokens': 8, 'completion_tokens': 6}})

    upstream = web.Application()
    upstream.router.add_get('/v1/models', catalog)
    upstream.router.add_post('/v1/chat/completions', gateway)
    async with TestServer(upstream) as gateway_server, async_playwright() as playwright:
        with TemporaryDirectory() as tmp, socket.socket() as sock:
            root = Path(tmp).resolve()
            project = root / 'Fixture Project'
            project.mkdir()
            sock.bind(('127.0.0.1', 0))
            authority = f'127.0.0.1:{sock.getsockname()[1]}'
            origin = f'http://{authority}'
            with patch('server.local.GATEWAY', ('127.0.0.1', gateway_server.port)):
                app = create_app(authority, 'fixture', root / 'data', startup_workspace=WorkspaceFiles(project))
                runner = web.AppRunner(app)
                await runner.setup()
                try:
                    await web.SockSite(runner, sock).start()
                    browser = await launch_chromium(playwright)
                    try:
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
                        await exercise(page, project / OUTPUT_FILE, calls, allow_plan)
                    finally:
                        await browser.close()
                finally:
                    await runner.cleanup()
    print('PASS: opt-in split timeline, seat assignments, review votes and proposal totals, and manual file selection')


if __name__ == '__main__':
    asyncio.run(main())
