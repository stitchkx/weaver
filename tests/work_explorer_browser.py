"""Browser regression for Round 4 Req 1+4: Explorer sidebar header, toggle/shortcut, resize persistence, and 380px drawer."""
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
from server.work_files import WorkspaceFiles


async def main():
    with tempfile.TemporaryDirectory() as tmp:
        ws_dir = Path(tmp).resolve() / 'explorer_proj'
        ws_dir.mkdir()
        (ws_dir / 'root.txt').write_text('root file\n', encoding='utf-8')
        sub = ws_dir / 'sub'
        sub.mkdir()
        (sub / 'deep.txt').write_text('deep content\n', encoding='utf-8')

        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(('127.0.0.1', 0))
        sock.listen(16)
        port = sock.getsockname()[1]
        authority = f'127.0.0.1:{port}'
        app = create_app(authority, 'fixture', Path(tmp) / 'data', startup_workspace=WorkspaceFiles(ws_dir))
        runner = web.AppRunner(app)
        await runner.setup()
        await web.SockSite(runner, sock).start()
        try:
            async with async_playwright() as pw:
                browser = await launch_chromium(pw)
                page = await browser.new_page(viewport={'width': 1280, 'height': 860})
                await page.goto(f'http://{authority}/#token=fixture')
                await page.locator('#connection.online').wait_for(timeout=10000)

                await page.get_by_role('button', name='工作', exact=True).click()
                trust_btn = page.locator('#work-trust-confirm')
                await trust_btn.wait_for(state='visible', timeout=5000)
                await trust_btn.click()
                await page.locator('#work-trust-dialog').wait_for(state='hidden', timeout=5000)

                pane = page.locator('#work-tree-pane')
                await expect(pane).to_be_visible()
                await expect(page.locator('.work-explorer-title')).to_have_text('资源管理器')
                await expect(page.locator('#work-explorer-project')).to_have_text('explorer_proj')

                # Header clears top window controls (y >= 36px) and has 4 accessible buttons
                header_box = await page.locator('.work-explorer-header').bounding_box()
                assert header_box and header_box['y'] >= 36, f'explorer header too close to top window buttons: {header_box}'
                for btn_id, label in [
                    ('#work-explorer-refresh', '刷新'),
                    ('#work-explorer-collapse', '全部折叠'),
                    ('#work-explorer-locate', '定位当前文件'),
                    ('#work-explorer-close', '关闭面板'),
                ]:
                    btn = page.locator(btn_id)
                    await expect(btn).to_have_attribute('title', label)
                    await expect(btn).to_have_attribute('aria-label', label)

                # Expand sub/, preview sub/deep.txt, then Collapse All -> Locate Current File
                await page.locator('#work-tree details.work-tree-folder > summary').first.click()
                deep_btn = page.locator('#work-tree .work-tree-name[data-path="sub/deep.txt"]')
                await expect(deep_btn).to_be_visible()
                await deep_btn.click()
                await expect(page.locator('#work-tree-preview-text')).to_contain_text('deep content')

                for _ in range(5):
                    await page.locator('#work-explorer-collapse').click()
                    await expect(page.locator('#work-tree details.work-tree-folder').first).not_to_have_attribute('open', '')

                    await page.locator('#work-explorer-locate').click()
                    await expect(page.locator('#work-tree details.work-tree-folder').first).to_have_attribute('open', '')
                    await expect(page.locator('#work-tree .work-tree-name[data-path="sub/deep.txt"].is-located')).to_be_visible()

                # Refresh picks up newly added file on disk
                (ws_dir / 'fresh.txt').write_text('fresh\n', encoding='utf-8')
                await page.locator('#work-explorer-refresh').click()
                await expect(page.locator('#work-tree .work-tree-name[data-path="fresh.txt"]')).to_be_visible()

                # Resize via keyboard on separator (300 -> 360) and verify reload persistence
                resizer = page.locator('#work-explorer-resizer')
                await resizer.focus()
                for _ in range(3):
                    async with page.expect_response(lambda r: r.url.endswith('/api/preferences') and r.request.method == 'PATCH' and r.status == 200) as ri:
                        await page.keyboard.press('ArrowLeft')
                    await (await ri.value).finished()
                await expect(resizer).to_have_attribute('aria-valuenow', '360')

                # Close via header Close button, then toggle via Ctrl+Shift+E, then close via topbar toggle & reload
                async with page.expect_response(lambda r: r.url.endswith('/api/preferences') and r.request.method == 'PATCH' and r.status == 200) as ri:
                    await page.locator('#work-explorer-close').click()
                await (await ri.value).finished()
                await expect(pane).to_be_hidden()

                async with page.expect_response(lambda r: r.url.endswith('/api/preferences') and r.request.method == 'PATCH' and r.status == 200) as ri:
                    await page.keyboard.press('Control+Shift+E')
                await (await ri.value).finished()
                await expect(pane).to_be_visible()

                async with page.expect_response(lambda r: r.url.endswith('/api/preferences') and r.request.method == 'PATCH' and r.status == 200) as ri:
                    await page.locator('#work-explorer-toggle').click()
                await (await ri.value).finished()
                await expect(pane).to_be_hidden()

                # Reload -> remains closed, width 360 preserved, double-click resets to 300
                await page.reload()
                await page.locator('#connection.online').wait_for(timeout=10000)
                await page.get_by_role('button', name='工作', exact=True).click()
                await expect(pane).to_be_hidden()
                await page.locator('#work-explorer-toggle').click()
                await expect(pane).to_be_visible()
                await expect(page.locator('#work-explorer-resizer')).to_have_attribute('aria-valuenow', '360')
                await page.locator('#work-explorer-resizer').dblclick()
                await expect(page.locator('#work-explorer-resizer')).to_have_attribute('aria-valuenow', '300')

                # 380px narrow viewport -> starts closed, toggle opens overlay drawer, backdrop click closes
                await page.set_viewport_size({'width': 380, 'height': 800})
                await expect(pane).to_be_hidden()
                await page.locator('#work-explorer-toggle').click()
                await expect(pane).to_be_visible()
                pos = await pane.evaluate("el => getComputedStyle(el).position")
                assert pos == 'fixed', f'expected fixed drawer on 380px, got {pos}'
                backdrop = page.locator('#work-explorer-backdrop')
                await expect(backdrop).to_be_visible()
                await backdrop.click(position={'x': 10, 'y': 200})
                await expect(pane).to_be_hidden()

                # Locate Current File still works while workspace sync is busy (e.g. slow /api/models)
                await page.set_viewport_size({'width': 1280, 'height': 860})
                await page.get_by_role('button', name='对话', exact=True).click()
                models_in_flight = asyncio.Event()
                release_models = asyncio.Event()
                models_done = asyncio.Event()

                async def slow_models(route):
                    models_in_flight.set()
                    await release_models.wait()
                    await route.continue_()
                    models_done.set()

                await page.route('**/api/models', slow_models)
                try:
                    await page.get_by_role('button', name='工作', exact=True).click()
                    await asyncio.wait_for(models_in_flight.wait(), timeout=5.0)
                    await expect(pane).to_be_visible()
                    sub_folder = page.locator('#work-tree details.work-tree-folder').first
                    await expect(sub_folder).to_be_visible()
                    if await sub_folder.get_attribute('open') is None:
                        await sub_folder.locator('> summary').click()
                    busy_deep = page.locator('#work-tree .work-tree-name[data-path="sub/deep.txt"]')
                    await expect(busy_deep).to_be_visible()
                    await busy_deep.click()
                    await expect(page.locator('#work-tree-preview-text')).to_contain_text('deep content')
                    assert not release_models.is_set()
                    await page.locator('#work-explorer-collapse').click()
                    await expect(sub_folder).not_to_have_attribute('open', '')
                    await page.locator('#work-explorer-locate').click()
                    await expect(sub_folder).to_have_attribute('open', '')
                    await expect(page.locator('#work-tree .work-tree-name[data-path="sub/deep.txt"].is-located')).to_be_visible()
                finally:
                    release_models.set()
                    if models_in_flight.is_set():
                        await asyncio.wait_for(models_done.wait(), timeout=5.0)
                    await page.unroute('**/api/models', slow_models)

                await browser.close()
            print('PASS: Explorer header/4 buttons, toggle & Ctrl+Shift+E, resize/reload persistence, busy locate, and 380px overlay drawer')
        finally:
            await runner.cleanup()


if __name__ == '__main__':
    asyncio.run(main())
