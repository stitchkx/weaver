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

                # Verify proportional column width across 380 / 1280 / 1920
                widths = {}
                for w, h in [(1280, 860), (1920, 1080), (380, 560)]:
                    await page.set_viewport_size({'width': w, 'height': h})
                    metrics = await page.evaluate('''() => ({
                        col: document.querySelector('.column').getBoundingClientRect().width,
                        overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                        zoom: getComputedStyle(document.documentElement).zoom
                    })''')
                    assert metrics['overflow'] <= 1, f'horizontal overflow at {w}px: {metrics}'
                    widths[w] = metrics['col']
                    await expect(page.locator('#send')).to_be_visible()
                    if w <= 720:
                        await expect(page.locator('#menu')).to_be_visible()
                    else:
                        await expect(page.locator('#settings')).to_be_visible()
                assert widths[1920] >= widths[1280] >= 900, f'expected wider column on 1920px: {widths}'

                # Keyboard shortcuts Ctrl+=, Ctrl+-, Ctrl+0 + persistence across reload
                await page.set_viewport_size({'width': 1280, 'height': 860})
                base_font = await page.evaluate('parseFloat(getComputedStyle(document.documentElement).fontSize)')
                async with page.expect_response(lambda r: r.url.endswith('/api/preferences') and r.request.method == 'PATCH' and r.status == 200):
                    await page.keyboard.press('Control+=')
                await expect(page.locator('html')).to_have_attribute('data-ui-scale', '110')
                async with page.expect_response(lambda r: r.url.endswith('/api/preferences') and r.request.method == 'PATCH' and r.status == 200):
                    await page.keyboard.press('Control+=')
                await expect(page.locator('html')).to_have_attribute('data-ui-scale', '125')
                scaled_font = await page.evaluate('parseFloat(getComputedStyle(document.documentElement).fontSize)')
                assert scaled_font > base_font * 1.15, (base_font, scaled_font)

                # Reload preserves 125%
                await page.reload()
                await page.locator('#connection.online').wait_for(timeout=10000)
                await expect(page.locator('html')).to_have_attribute('data-ui-scale', '125')

                # Narrow 380x560 stays usable at 125% and 150%
                await page.set_viewport_size({'width': 380, 'height': 560})
                for expected_scale in ('125', '150'):
                    if expected_scale == '150':
                        await page.keyboard.press('Control+=')
                    await expect(page.locator('html')).to_have_attribute('data-ui-scale', expected_scale)
                    overflow = await page.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')
                    assert overflow <= 1, f'overflow at 380px / {expected_scale}%: {overflow}'
                    await expect(page.locator('#menu')).to_be_visible()
                    await expect(page.locator('#send')).to_be_visible()

                # Reset via Ctrl+0 and verify Ctrl+-
                await page.keyboard.press('Control+0')
                await expect(page.locator('html')).to_have_attribute('data-ui-scale', '100')
                await page.keyboard.press('Control+-')
                await expect(page.locator('html')).to_have_attribute('data-ui-scale', '90')

                print('PASS: responsive widths (380/1280/1920), Ctrl+=/Ctrl+-/Ctrl+0 scaling, persistence, and 380px@150%')
                await browser.close()
        finally:
            await runner.cleanup()


if __name__ == '__main__':
    asyncio.run(main())
