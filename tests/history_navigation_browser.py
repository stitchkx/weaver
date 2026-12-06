"""Run with uv run --with playwright --with aiohttp tests/history_navigation_browser.py [evidence-directory]."""
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from aiohttp import web
from playwright.async_api import async_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.local import create_app


@asynccontextmanager
async def service(directory):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        host = f'127.0.0.1:{sock.getsockname()[1]}'
        runner = web.AppRunner(create_app(host, 'demo', directory))
        await runner.setup()
        try:
            await web.SockSite(runner, sock).start()
            yield f'http://{host}/#token=demo'
        finally:
            await runner.cleanup()


async def main():
    models = ['codex/gpt-first']
    async def screenshot(page, name):
        if len(sys.argv) > 1:
            dest = Path(sys.argv[1]); dest.mkdir(parents=True, exist_ok=True)
            await page.screenshot(path=dest / f'{name}.png')

    response = {'choices': [{'message': {'content': '可以继续。我们先核对上次讨论的记录。'}}],
                'usage': {'prompt_tokens': 12, 'completion_tokens': 8}}
    with (TemporaryDirectory() as tmp, patch('server.local.catalog', return_value=models),
          patch('server.local.gateway_json', return_value=response)):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(channel='chrome')
            async with service(Path(tmp)) as url:
                page = await browser.new_page()
                await page.goto(url)
                await page.wait_for_function('ready')
                rid = await page.evaluate('''async models => (await json('/api/rooms', {
                    topic:'历史导航验证', mode:'chat', models, room_tokens:50000,
                    reply_tokens:300, context_tokens:4000, converge_at:.8, max_rounds:4, blind:false})).id''', models)
                await page.close()
            async with service(Path(tmp)) as url:
                page = await browser.new_page(viewport={'width':1366, 'height':800})
                errors = []
                page.on('pageerror', lambda e: errors.append(str(e)))
                await page.goto(url)
                chat = page.get_by_role('button', name='历史导航验证', exact=True)
                await chat.click()
                await expect(page.locator('#message')).to_be_editable()
                await page.locator('#message').fill('继续讨论')
                await expect(page.locator('#send')).to_be_enabled()
                await page.locator('#send').click()
                await expect(page.locator('#timeline')).to_contain_text('继续讨论')
                await expect(page.locator('#timeline')).to_contain_text('我们先核对')
                await screenshot(page, 'resumed-chat')
                await page.evaluate('''async models => {
                    await json('/api/preferences', {temporaryChats:true}, 'PATCH');
                    await json('/api/rooms', {topic:'临时验证', mode:'chat', models, room_tokens:50000,
                        reply_tokens:300, context_tokens:4000, converge_at:.8, max_rounds:4, blind:false});
                    await refresh();
                }''', models)
                await expect(page.get_by_role('button', name='临时验证', exact=True)).to_be_visible()
                await expect(page.get_by_role('button', name='更多操作：临时验证')).to_have_count(0)
                more = page.locator('.history-more'); await more.click()
                await expect(page.get_by_role('button', name='归档聊天')).to_be_focused()
                await page.keyboard.press('Escape'); await expect(more).to_be_focused()
                await more.click(); await screenshot(page, 'history-menu')
                await page.get_by_role('button', name='归档聊天').click()
                await expect(chat).to_have_count(0)
                api = url.partition('/#')[0] + f'/api/rooms/{rid}'
                assert (await (await page.request.get(api)).json())['user_archived']
                await page.locator('#settings').click()
                await page.locator('#settings-search').fill('恢复')
                await page.keyboard.press('Enter')
                await expect(page.locator('#settings-archive')).to_be_visible()
                search = page.locator('#archive-search')
                for locale, hint in (
                    ('zh-CN', '按标题搜索已归档的聊天'),
                    ('en', 'Search archived chats by title'),
                    ('zh-CN', '按标题搜索已归档的聊天'),
                ):
                    await page.evaluate('(locale) => window.weaverI18n.setLanguage(locale)', locale)
                    await expect(search).to_have_attribute('placeholder', hint)
                    await expect(search).to_have_accessible_name(hint)
                await search.fill('继续讨论')  # In the message body, not the title.
                await expect(page.locator('#archived-list')).to_have_text('没有匹配的聊天')
                await search.fill('历史')
                await screenshot(page, 'archived-settings')
                await page.get_by_role('button', name='恢复「历史导航验证」').click()
                await expect(page.locator('#archive-status')).to_contain_text('已恢复')
                assert not (await (await page.request.get(api)).json())['user_archived']
                await page.go_back(); await expect(page.locator('#preferences')).to_be_hidden()
                await chat.click(); await expect(page.locator('#message')).to_be_editable()
                await page.set_viewport_size({'width':390, 'height':844})
                await page.locator('#menu').click(); await page.locator('#settings').click()
                await expect(page.locator('#settings-search')).to_be_focused()
                await screenshot(page, 'mobile-settings')
                await page.locator('[data-category=archive]').click()
                await expect(page.locator('#settings-archive h3')).to_be_focused()
                await page.locator('#settings-back').click()
                await expect(page.locator('#settings-search')).to_be_focused()
                await page.keyboard.press('Escape'); await expect(page.locator('#menu')).to_be_focused()
                assert not errors, errors
                await browser.close()
                print('PASS restart composer, archive/restore API readback, search, keyboard, browser back and mobile navigation')


if __name__ == '__main__':
    asyncio.run(main())
