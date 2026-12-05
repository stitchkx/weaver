"""Exercise startup recovery in Chromium against an isolated local service."""
import asyncio
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from playwright.async_api import async_playwright, expect
from history_navigation_browser import service


async def main():
    model = 'codex/gpt-startup-fixture'
    attempts = {'models': 0, 'rooms': 0, 'session': 0}
    async def route_api(route):
        name = route.request.url.rsplit('/', 1)[1]
        attempts[name] += 1
        if name != 'session' and attempts[name] <= 2:
            await route.abort('connectionreset')
        else:
            await route.continue_()

    with TemporaryDirectory() as directory, patch('server.local.catalog', return_value=[model]), \
            patch('server.local.read_catalog', return_value=[model]), patch('server.local.check_latest', return_value=None):
        async with service(Path(directory)) as url, async_playwright() as pw:
            browser = await pw.chromium.launch(channel='chrome')
            try:
                page = await browser.new_page()
                await page.route(re.compile(r'/api/(models|rooms|session)$'), route_api)
                await page.goto(url)
                await expect(page.locator('#connection')).to_have_class('online', timeout=8000)
                assert attempts['session'] == 1, attempts
                await page.locator('#members').click()
                await page.locator('#seat-list select').first.select_option(model)
                await page.keyboard.press('Escape')
                await page.locator('#message').fill('Ready after transient startup error')
                await expect(page.locator('#send')).to_be_enabled()
            finally:
                await browser.close()
    print('PASS startup restored the authenticated connection with a single bootstrap')


if __name__ == '__main__':
    asyncio.run(main())
