import asyncio
import socket
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from aiohttp import web
from playwright.async_api import async_playwright, expect

from browser_helper import launch_chromium

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.local import create_app
from server.store import Store
from server.usage import UsageLedger


async def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        store = Store(root)
        ledger = UsageLedger(store)
        ts = datetime.now(timezone.utc).isoformat()
        ledger.record({
            'timestamp': ts, 'pathKind': 'magpie', 'providerId': '',
            'model': 'deepseek/deepseek-chat', 'durationMs': 500, 'success': True,
            'usage': {'inputTokens': 120, 'outputTokens': 80},
        })
        ledger.record({
            'timestamp': ts, 'pathKind': 'direct', 'providerId': 'prov-demo',
            'model': 'claude-3-5-sonnet', 'durationMs': 800, 'success': False,
            'usage': None,
        })
        store.close()

        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(('127.0.0.1', 0))
        sock.listen(16)
        port = sock.getsockname()[1]
        authority = f'127.0.0.1:{port}'
        app = create_app(authority, 'fixture', root)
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
                await page.locator('[data-category="usage"]').click()
                dash = page.locator('#usage-dashboard')
                await expect(dash.locator('.usage-provider-card')).to_have_count(2)
                await expect(dash.locator('.usage-sparkline')).to_have_count(2)
                await expect(dash).to_contain_text('这里只统计经过织雀的调用')

                # Switch segmented time ranges (24h, 30, all)
                for r in ('24h', '30', 'all', '1'):
                    await dash.locator(f'.usage-seg-btn[data-range="{r}"]').click()
                    await expect(dash.locator(f'.usage-seg-btn[data-range="{r}"]')).to_have_attribute('aria-pressed', 'true')
                    await expect(dash.locator('.usage-provider-card')).to_have_count(2)

                # Switch to table view and verify persistence across reload
                async with page.expect_response(lambda r: r.url.endswith('/api/preferences') and r.request.method == 'PATCH' and r.status == 200):
                    await dash.locator('.usage-seg-btn[data-usage-view="table"]').click()
                await expect(dash.locator('.usage-provider-card')).to_have_count(0)
                await expect(dash.locator('.usage-breakdown table')).to_have_count(1)

                await page.reload()
                await page.locator('#connection.online').wait_for(timeout=10000)
                await page.locator('#settings').click()
                await page.locator('[data-category="usage"]').click()
                await expect(dash.locator('.usage-seg-btn[data-usage-view="table"]')).to_have_attribute('aria-pressed', 'true')

                print('PASS: usage segmented ranges, provider cards with sparklines, quota disclaimer, and card/table toggle persistence')
                await browser.close()
        finally:
            await runner.cleanup()


if __name__ == '__main__':
    asyncio.run(main())
