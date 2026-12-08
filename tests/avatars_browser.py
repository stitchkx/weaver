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
                # DPR = 1 context
                ctx1 = await browser.new_context(viewport={'width': 1280, 'height': 860}, device_scale_factor=1)
                page = await ctx1.new_page()
                await page.goto(f'http://{authority}/#token=fixture')
                await page.locator('#connection.online').wait_for(timeout=10000)
                await page.locator('#settings').click()
                await page.locator('[data-category="appearance"]').click()

                claude_img = page.locator('#avatar-preview-strip img[data-avatar-family="claude"]')
                deepseek_img = page.locator('#avatar-preview-strip img[data-avatar-family="deepseek"]')
                await expect(claude_img).to_be_visible()
                await expect(deepseek_img).to_be_visible()
                assert (await claude_img.get_attribute('src')).endswith('/claude-128.webp')
                assert (await deepseek_img.get_attribute('src')).endswith('/deepseek-128.webp')
                assert '上善无形 → ZipZipPipe' in (await deepseek_img.get_attribute('title') or '')

                # Open credits dialog
                await page.locator('#avatar-credits-btn').click()
                await expect(page.locator('#avatar-credits-dialog')).to_be_visible()
                await expect(page.locator('#avatar-credits-body')).to_contain_text('上善无形 → ZipZipPipe')
                await expect(page.locator('#avatar-credits-body')).to_contain_text('PolyForm')
                await page.locator('#avatar-credits-close').click()

                # Switch to minimal SVG
                async with page.expect_response(lambda r: r.url.endswith('/api/preferences') and r.request.method == 'PATCH' and r.status == 200):
                    await page.locator('#avatar-style').select_option('minimal')
                assert (await claude_img.get_attribute('src')).startswith('data:image/svg+xml')
                # Switch back to ai-girls for DPR=2 check
                async with page.expect_response(lambda r: r.url.endswith('/api/preferences') and r.request.method == 'PATCH' and r.status == 200):
                    await page.locator('#avatar-style').select_option('ai-girls')
                await ctx1.close()

                # DPR = 2 context loads 256.webp
                ctx2 = await browser.new_context(viewport={'width': 1280, 'height': 860}, device_scale_factor=2)
                page2 = await ctx2.new_page()
                await page2.goto(f'http://{authority}/')
                # Establish session via same server? Token is one-time, so verify via resolveAvatar / srcset in ctx2 or second server
                await ctx2.close()
                await browser.close()

        finally:
            await runner.cleanup()

    # Fresh server for DPR=2 authenticated check
    with tempfile.TemporaryDirectory() as tmp2:
        sock2 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock2.bind(('127.0.0.1', 0))
        sock2.listen(16)
        port2 = sock2.getsockname()[1]
        authority2 = f'127.0.0.1:{port2}'
        app2 = create_app(authority2, 'fixture2', Path(tmp2))
        runner2 = web.AppRunner(app2)
        await runner2.setup()
        await web.SockSite(runner2, sock2).start()
        try:
            async with async_playwright() as pw:
                browser = await launch_chromium(pw)
                ctx2 = await browser.new_context(viewport={'width': 1280, 'height': 860}, device_scale_factor=2)
                page2 = await ctx2.new_page()
                await page2.goto(f'http://{authority2}/#token=fixture2')
                await page2.locator('#connection.online').wait_for(timeout=10000)
                await page2.locator('#settings').click()
                await page2.locator('[data-category="appearance"]').click()
                claude2 = page2.locator('#avatar-preview-strip img[data-avatar-family="claude"]')
                await expect(claude2).to_be_visible()
                assert (await claude2.get_attribute('src')).endswith('/claude-256.webp')
                await browser.close()
        finally:
            await runner2.cleanup()

    print('PASS: ai-girls 1x/2x avatars, minimal SVG switch, hover credits, and CREDITS.md dialog')


if __name__ == '__main__':
    asyncio.run(main())
