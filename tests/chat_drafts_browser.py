"""Exercise unsent chat draft navigation and restart in the browser."""
import asyncio
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from unittest.mock import patch

from playwright.async_api import async_playwright, expect
from browser_helper import launch_chromium
from history_navigation_browser import service


async def main():
    model = 'codex/gpt-draft-test'
    draft_text = 'Unsent message in a saved chat'
    with (TemporaryDirectory() as directory, patch('server.local.catalog', return_value=[model]),
          patch('server.local.read_catalog', return_value=[model]),
          patch('server.local.check_latest', return_value=None),
          patch('server.local.gateway_json') as inference):
        async with async_playwright() as pw:
            browser = await launch_chromium(pw)
            async with service(Path(directory)) as url:
                page = await browser.new_page()
                await page.goto(url)
                await page.wait_for_function('() => typeof ready !== "undefined" && ready')
                await page.evaluate('''model => json('/api/rooms', {
                    topic:'Saved chat', mode:'chat', models:[model], room_tokens:50000,
                    reply_tokens:300, context_tokens:4000, converge_at:.8, max_rounds:4, blind:false
                }).then(refresh)''', model)
                item = page.get_by_role('button', name='Saved chat', exact=True)
                composer = page.locator('#message')
                await composer.fill('Unsent new chat')
                await item.click()
                await expect(composer).to_have_value('')
                await composer.fill(draft_text)
                await page.locator('#new-chat').click()
                await expect(composer).to_have_value('Unsent new chat')
                await item.click()
                await expect(composer).to_have_value(draft_text)
                await page.close()
            async with service(Path(directory)) as url:
                page = await browser.new_page()
                await page.goto(url)
                if os.name == 'nt':
                    composer = page.locator('#message')
                    await expect(composer).to_have_value('Unsent new chat')
                    await page.get_by_role('button', name='Saved chat', exact=True).click()
                    await expect(composer).to_have_value(draft_text)
                    await page.locator('#new-chat').click()
                    await expect(composer).to_have_value('Unsent new chat')
                    await page.locator('#members').click()
                    await page.locator('#seat-list select').first.select_option(model)
                    await page.keyboard.press('Escape')
                    await expect(page.locator('#preferences')).to_be_hidden()
                    post = re.compile(r'/api/rooms/[a-f0-9]+/post$')
                    await page.route(post, lambda route: route.fulfill(status=503, json={'error': 'Fixture send failed'}))
                    await page.locator('#send').click()
                    created = page.get_by_role('button', name='Unsent new chat', exact=True)
                    await expect(created).to_be_visible()
                    await expect(page.locator('#send')).to_be_enabled()
                    await page.locator('#new-chat').click()
                    await expect(composer).to_have_value('')
                    await created.click()
                    await expect(composer).to_have_value('Unsent new chat')
            inference.assert_not_called()
            await browser.close()
            print('PASS chat drafts follow the active conversation without sending, with Windows restart recovery')


if __name__ == '__main__':
    asyncio.run(main())
