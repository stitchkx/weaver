"""Keyboard focus enters a newly opened narrow chat drawer."""
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from playwright.async_api import async_playwright, expect
from history_navigation_browser import service


async def main():
    with (TemporaryDirectory() as directory, patch('server.local.catalog', return_value=[]),
          patch('server.local.check_latest', return_value=None)):
        async with service(Path(directory)) as url, async_playwright() as pw:
            browser = await pw.chromium.launch(channel='chrome')
            try:
                page = await browser.new_page(viewport={'width': 521, 'height': 683})
                await page.goto(url)
                await expect(page.locator('#connection')).to_have_class('online')
                menu = page.locator('#menu')
                await menu.press('Enter')
                await expect(page.locator('#new-chat')).to_be_focused(timeout=1200)
                await page.keyboard.press('Escape')
                await expect(menu).to_be_focused()
                await menu.press('Enter')
                await page.keyboard.press('Escape')
                await expect(menu).to_be_focused()
            finally:
                await browser.close()
    print('PASS narrow drawer keyboard focus and restoration')


if __name__ == '__main__':
    asyncio.run(main())
