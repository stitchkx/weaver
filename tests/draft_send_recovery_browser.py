"""Functional draft-send regressions against an isolated local server."""
import asyncio
import re
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from playwright.async_api import async_playwright, expect
from browser_helper import launch_chromium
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
    expected = ('Could not save the draft locally. After restarting, a repeated send may not be detected.'
                if language == 'en' else '草稿未能保存到本机，重启后可能无法识别重复发送。')
    warning_before_post = []

    async def observe_warning(route):
        warning_before_post.append(await page.locator('#notice').text_content())
        await route.continue_()

    await page.route(POST, observe_warning)
    await submit(page, msg, 2)
    assert warning_before_post == [expected], warning_before_post
    await expect(page.locator('#notice')).to_have_text('')
    assert len(posts) == len(writes) == 1 and posts[0]['client_id'] == writes[0]
    assert gateway.call_count == 2, gateway.call_count


async def slow_storage(page, gateway, new_room):
    if new_room:
        await page.locator('#new-chat').click()
    message = 'Send while draft storage is slow'
    release, held = asyncio.Event(), asyncio.Event()
    held_key = None
    loop = asyncio.get_running_loop()
    held_at = None

    async def delay(route):
        nonlocal held_key, held_at
        data = route.request.post_data_json if route.request.method == 'PUT' else None
        if data and data['key'] != 'chat:new' and data['text'] == message and not held.is_set():
            held_key = data['key']
            held_at = loop.time()
            held.set()
            await release.wait()
            await route.continue_()
        else:
            await route.continue_()

    def cleared(response):
        request = response.request
        if not response.url.endswith('/api/drafts') or request.method != 'PUT':
            return False
        data = request.post_data_json
        return response.ok and data['key'] == held_key and not data['text']

    await page.route('**/api/drafts', delay)
    await page.locator('#message').fill(message)
    post_sent_at = None

    def record_post(request):
        nonlocal post_sent_at
        if post_sent_at is None and POST.search(request.url):
            post_sent_at = loop.time()

    page.on('request', record_post)
    try:
        async with page.expect_response(cleared, timeout=9000) as clear:
            async with page.expect_response(POST, timeout=4000) as sent:
                clicked_at = loop.time()
                await page.locator('#send').click()
                await asyncio.wait_for(held.wait(), 1)
            assert post_sent_at is not None, 'POST request was not observed'
            post_delay = post_sent_at - clicked_at
            assert post_delay < 3.0, f'POST took {post_delay:.2f}s after click (expected < 3.0s)'
            assert (await sent.value).ok and not release.is_set()
            await expect(page.locator('#timeline .human p').filter(has_text=message)).to_have_count(1)
            await expect(page.locator('#timeline')).to_contain_text('Fixture reply')
            await expect(page.locator('#message')).to_have_value('')
            if not new_room:
                await expect(page.locator('#notice')).to_have_text('')
            await asyncio.sleep(max(0, held_at + 5 - loop.time()))
            release.set()
        assert (await clear.value).ok
    finally:
        page.remove_listener('request', record_post)
        release.set()
    assert gateway.call_count == 2
    await page.reload()
    await page.get_by_role('button', name=message if new_room else 'Draft send fixture', exact=True).click()
    await expect(page.locator('#timeline .human p').filter(has_text=message)).to_have_count(1)
    await expect(page.locator('#message')).to_have_value('')
    stored = await page.evaluate('async key => (await (await fetch(`/api/drafts?key=${encodeURIComponent(key)}`)).json()).text', held_key)
    assert stored == '', stored


async def lost_post_after_draft_failure(page, gateway, language):
    message = 'Submit despite two transient failures'
    ids = []

    async def fail_draft(route):
        if route.request.method == 'PUT' and route.request.post_data_json['text'] == message:
            await route.fulfill(status=500, json={'error': 'Synthetic draft error'})
        else:
            await route.continue_()

    async def drop_first(route):
        ids.append(route.request.post_data_json['client_id'])
        if len(ids) == 1:
            assert (await route.fetch()).ok
            await route.abort('connectionreset')
        else:
            await route.continue_()

    await page.route('**/api/drafts', fail_draft)
    await page.route(POST, drop_first)
    await page.locator('#message').fill(message)
    await page.locator('#send').click()
    await expect(page.locator('#send')).to_be_enabled()
    notice = page.locator('#notice')
    await expect(notice).to_contain_text('Failed to fetch')
    await expect(notice).to_contain_text('After restarting, a repeated send may not be detected.'
                                         if language == 'en' else '重启后可能无法识别重复发送。')
    await page.locator('#send').click()
    await expect(page.locator('#message')).to_have_value('')
    await expect(page.locator('#timeline .human p').filter(has_text=message)).to_have_count(1)
    assert len(ids) == 2 and ids[0] == ids[1], ids
    assert gateway.call_count == 2


async def main(case, language='zh'):
    with (TemporaryDirectory() as directory, patch('server.local.catalog', return_value=[MODEL]),
          patch('server.local.read_catalog', return_value=[MODEL]), patch('server.local.check_latest', return_value=None),
          patch('server.local.gateway_json', return_value=REPLY) as gateway):
        async with service(Path(directory)) as url, async_playwright() as pw:
            browser = await launch_chromium(pw)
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
    if case.startswith('slow-'):
        asyncio.run(main(slow_storage, case == 'slow-new'))
    elif case.startswith('lost-'):
        asyncio.run(main(lost_post_after_draft_failure, case[5:]))
    else:
        asyncio.run(main(duplicate_text) if case == 'duplicate' else main(storage_failure, case))
