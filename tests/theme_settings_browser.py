import asyncio
import socket
import sys
import tempfile
from pathlib import Path

from aiohttp import web
from playwright.async_api import async_playwright, expect

from browser_helper import launch_chromium

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.local import create_app


async def main():
    with tempfile.TemporaryDirectory() as tmp:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(('127.0.0.1', 0))
        sock.listen(16)
        port = sock.getsockname()[1]
        authority = f'127.0.0.1:{port}'
        app = create_app(authority, 'fixture', Path(tmp))
        runner = web.AppRunner(app)
        await runner.setup()
        await web.SockSite(runner, sock).start()
        try:
            async with async_playwright() as pw:
                browser = await launch_chromium(pw)
                page = await browser.new_page(viewport={'width': 1280, 'height': 860})
                await page.goto(f'http://{authority}/#token=fixture')
                await page.locator('#connection.online').wait_for(timeout=10000)

                await page.locator('#settings').click()
                await page.locator('[data-category="appearance"]').click()
                panel = page.locator('#theme-panel')
                await expect(panel).to_be_visible()

                async def pick(group, value):
                    async with page.expect_response(lambda r: r.url.endswith('/api/preferences') and r.request.method == 'PATCH' and r.status == 200):
                        await panel.locator(f'[data-group="{group}"] [role="radio"][data-value="{value}"]').click()

                await pick('theme', 'dark')
                await pick('colorPreset', 'lake-light')
                await pick('font', 'serif')
                await pick('font', 'large')
                await pick('radius', '1.0')
                await pick('density', 'comfortable')

                vars_now = await page.evaluate('''() => {
                    const s = document.documentElement.style;
                    return {
                        dark: document.documentElement.dataset.dark,
                        preset: document.documentElement.dataset.colorPreset,
                        accent: s.getPropertyValue('--accent').trim(),
                        font: s.getPropertyValue('--font-ui').trim(),
                        radius: s.getPropertyValue('--radius').trim(),
                        density: s.getPropertyValue('--density').trim(),
                    };
                }''')
                assert vars_now == {
                    'dark': 'true',
                    'preset': 'lake-light',
                    'accent': '#75cfd1',
                    'font': 'var(--serif)',
                    'radius': '16px',
                    'density': '1.16',
                }, vars_now

                # Reload preserves all theme settings
                await page.reload()
                await page.locator('#connection.online').wait_for(timeout=10000)
                await expect(page.locator('html')).to_have_attribute('data-color-preset', 'lake-light')
                await expect(page.locator('html')).to_have_attribute('data-ui-radius', '1.0')
                await expect(page.locator('html')).to_have_attribute('data-ui-density', 'comfortable')

                # Single group reset + reset all
                await page.locator('#settings').click()
                await page.locator('[data-category="appearance"]').click()
                async with page.expect_response(lambda r: r.url.endswith('/api/preferences') and r.request.method == 'PATCH' and r.status == 200):
                    await panel.locator('[data-group="radius"] .appearance-group-reset').click()
                await expect(page.locator('html')).to_have_attribute('data-ui-radius', 'auto')
                await expect(page.locator('html')).to_have_attribute('data-color-preset', 'lake-light')

                async with page.expect_response(lambda r: r.url.endswith('/api/preferences') and r.request.method == 'PATCH' and r.status == 200):
                    await page.locator('#appearance-reset-all').click()
                await expect(page.locator('html')).to_have_attribute('data-color-preset', 'default')
                await expect(page.locator('html')).to_have_attribute('data-ui-font', 'auto')
                await expect(page.locator('html')).to_have_attribute('data-ui-density', 'default')

                print('PASS: theme panel CSS variables, reload persistence, group reset, and reset all')
                await browser.close()
        finally:
            await runner.cleanup()


if __name__ == '__main__':
    asyncio.run(main())
