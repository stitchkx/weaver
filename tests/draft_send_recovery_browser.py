"""Functional draft-send regressions against an isolated local server."""
import asyncio
import re
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from playwright.async_api import async_playwright, expect
from history_navigation_browser import service

MODEL = 'codex/gpt-draft-recovery'
POST = re.compile(r'/api/rooms/[a-f0-9]+/post$')
REPLY = dict(choices=[dict(message=dict(content='Fixture reply [WAIT]'))],
             usage=dict(prompt_tokens=3, completion_tokens=3))


async def submit(page, message, count):
    await page.locator('#message').fill(message)
    await page.locator('#send').click()
    await expect(page.locator('#timeline .human')).to_have_count(count, timeout=4000)
    await expect(page.locator('#timeline')).to_contain_text('Fixture reply')
    await expect(page.locator('#message')).to_have_value('')


async def storage_failure(page, gateway, language):
    msg = 'Send with failed draft storage'
    writes, posts = [], []

    async def fail(route):
        data = route.request.post_data_json if route.request.method == 'PUT' else None
        if data and data['text'] == msg:
            if data.get('client_id'):
                writes.append(data['client_id'])
            await route.fulfill(status=500, json={'error': 'Synthetic draft error'})
        else:
            await route.continue_()

    await page.route('**/api/drafts', fail)
    page.on('request', lambda req: posts.append(req.post_data_json) if POST.search(req.url) else None)
    await submit(page, msg, 2)
    expected = ('Could not save the draft locally. After restarting, a repeated send may not be detected.'
                if language == 'en' else '草稿未能保存到本机，重启后可能无法识别重复发送。')
    await expect(page.locator('#notice')).to_have_text(expected)
    assert len(posts) == len(writes) == 1 and posts[0]['client_id'] == writes[0]
    assert gateway.call_count == 2, gateway.call_count


async def main(case, language='zh'):
    with (TemporaryDirectory() as directory, patch('server.local.catalog', return_value=[MODEL]),
          patch('server.local.read_catalog', return_value=[MODEL]), patch('server.local.check_latest', return_value=None),
          patch('server.local.gateway_json', return_value=REPLY) as gateway):
        async with service(Path(directory)) as url, async_playwright() as pw:
            browser = await pw.chromium.launch(channel='chrome')
            try:
                page = await browser.new_page()
                await page.goto(url)
                await expect(page.locator('#connection')).to_have_class('online')
                await page.locator('#members').click()
                await page.locator('#seat-list select').first.select_option(MODEL)
                await page.keyboard.press('Escape')
                if language == 'en':
                    await page.evaluate("window.weaverI18n.setLanguage('en')")
                await submit(page, 'Draft send fixture', 1)
                await case(page, gateway, language)
            finally:
                await browser.close()
    print(f'PASS {case.__name__} ({language})')


async def duplicate_text(page, gateway, language):
    text = '继续'
    await submit(page, text, 2)
    dialogs = []

    async def dismiss(dialog):
        dialogs.append(dialog.message)
        await dialog.dismiss()

    page.on('dialog', dismiss)
    await submit(page, text, 3)
    assert not dialogs and gateway.call_count == 3, dialogs

    # Store a legacy receipt-less draft through the real draft API.
    room = await page.evaluate('selected')
    response = await page.evaluate('data => fetch("/api/drafts", {method:"PUT", headers:{"Content-Type":"application/json"}, body:JSON.stringify(data)}).then(r => r.ok)', dict(key='chat:' + room, text=text, files=[]))
    assert response
    await page.reload()
    await page.get_by_role('button', name='Draft send fixture', exact=True).click()
    await expect(page.locator('#message')).to_have_value(text)
    await page.locator('#send').click()
    await expect(page.locator('#send')).to_be_enabled()
    assert len(dialogs) == 1 and '内容相同' in dialogs[0], dialogs
    assert gateway.call_count == 3


if __name__ == '__main__':
    case = sys.argv[1] if len(sys.argv) > 1 else 'zh'
    asyncio.run(main(duplicate_text) if case == 'duplicate' else main(storage_failure, case))
