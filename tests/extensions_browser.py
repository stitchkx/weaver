import asyncio
import socket
import sys
import tempfile
from pathlib import Path

from aiohttp import web
from playwright.async_api import async_playwright, expect

from browser_helper import launch_chromium, safe_reload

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
                await page.locator('[data-category="extensions"]').click()
                await expect(page.locator('#extensions-list .extension-card')).to_have_count(7)

                async def toggle_ext(ext_id):
                    async with page.expect_response(lambda r: r.url.endswith('/api/preferences') and r.request.method == 'PATCH' and r.status == 200) as resp_info:
                        await page.locator(f'.extension-card[data-extension="{ext_id}"] [role="switch"]').click()
                    resp = await resp_info.value
                    await resp.finished()
                    await expect(page.locator('#save-state')).to_have_text('设置已保存')

                # Default: redaction OFF, others ON
                await expect(page.locator('.extension-card[data-extension="redaction"] [role="switch"]')).to_have_attribute('aria-checked', 'false')
                await expect(page.locator('.extension-card[data-extension="usage"] [role="switch"]')).to_have_attribute('aria-checked', 'true')

                # Turn off usage, topology, highlights, animations, artifacts, workMode; turn on redaction
                await toggle_ext('usage')
                await expect(page.locator('.settings-nav [data-category="usage"]')).to_be_hidden()

                await toggle_ext('redaction')
                await expect(page.locator('#redaction-enabled')).to_be_checked()

                await toggle_ext('highlights')
                await expect(page.locator('#chat-highlights')).not_to_be_checked()

                await toggle_ext('animations')
                await expect(page.locator('html')).to_have_attribute('data-ui-animations', 'false')

                await toggle_ext('artifacts')
                await toggle_ext('workMode')

                # Close settings and verify sidebar / topbar entries hidden
                await page.locator('#preferences .dialog-head button[aria-label="关闭设置"]').click()
                await expect(page.locator('#artifact-shelf')).to_be_hidden()
                await expect(page.locator('#mode-work')).to_be_hidden()
                await expect(page.locator('#redaction-badge')).to_be_visible()

                # Reload preserves states
                await safe_reload(page)
                await page.locator('#connection.online').wait_for(timeout=10000)
                await expect(page.locator('#artifact-shelf')).to_be_hidden()
                await expect(page.locator('#mode-work')).to_be_hidden()

                # Re-enable entries
                await page.locator('#settings').click()
                await page.locator('[data-category="extensions"]').click()
                await toggle_ext('usage')
                await toggle_ext('artifacts')
                await toggle_ext('workMode')
                await expect(page.locator('.settings-nav [data-category="usage"]')).to_be_visible()
                await page.locator('#preferences .dialog-head button[aria-label="关闭设置"]').click()
                await expect(page.locator('#artifact-shelf')).to_be_visible()
                await expect(page.locator('#mode-work')).to_be_visible()

                print('PASS: built-in extensions toggles hide/restore entries, sync highlights/redaction, and persist across reload')
                await browser.close()
        finally:
            await runner.cleanup()


if __name__ == '__main__':
    asyncio.run(main())
