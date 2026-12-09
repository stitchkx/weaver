"""Browser regression for Round 3 Req 3: large dir workspace, auto-expand, context menu, and work settings."""
import asyncio
import json
import socket
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from aiohttp import web
from playwright.async_api import async_playwright, expect

from browser_helper import launch_chromium

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.local import create_app
from server.work_files import WorkspaceFiles


async def main():
    async def fake_models(_req):
        return web.json_response({'data': [{'id': 'deepseek/deepseek-chat'}]})

    async def fake_chat(_req):
        return web.json_response({
            'choices': [{'message': {'content': json.dumps({'summary': 'ok from big dir', 'changes': []})}}],
            'usage': {'prompt_tokens': 10, 'completion_tokens': 5},
        })

    gw_app = web.Application()
    gw_app.router.add_get('/v1/models', fake_models)
    gw_app.router.add_post('/v1/chat/completions', fake_chat)
    gw_runner = web.AppRunner(gw_app)
    await gw_runner.setup()
    gw_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    gw_sock.bind(('127.0.0.1', 0))
    gw_sock.listen(16)
    gw_port = gw_sock.getsockname()[1]
    await web.SockSite(gw_runner, gw_sock).start()

    with tempfile.TemporaryDirectory() as tmp, patch('server.local.GATEWAY', ('127.0.0.1', gw_port)):
        ws_dir = Path(tmp).resolve() / 'bigws'
        ws_dir.mkdir()
        (ws_dir / 'alpha.txt').write_text('hello alpha\n', encoding='utf-8')
        sub = ws_dir / 'sub'
        sub.mkdir()
        (sub / 'nested.txt').write_text('nested\n', encoding='utf-8')
        for i in range(2050):
            (ws_dir / f'z_{i:04d}.txt').write_bytes(b'x')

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
                ctx = await browser.new_context(viewport={'width': 1280, 'height': 860}, permissions=['clipboard-read', 'clipboard-write'])
                page = await ctx.new_page()
                await page.goto(f'http://{authority}/#token=fixture')
                await page.locator('#connection.online').wait_for(timeout=10000)

                await page.get_by_role('button', name='工作', exact=True).click()
                trust_btn = page.locator('#work-trust-confirm')
                await expect(trust_btn).to_be_visible(timeout=5000)
                await trust_btn.click()

                # Auto-expanded tree with truncation notice (2050+ > 2000) without error
                await expect(page.locator('#work-tree-details')).to_have_attribute('open', '')
                await expect(page.locator('.work-dir-truncated')).to_contain_text('此目录条目过多，只显示前 2000 项')

                # Right-click context menu on alpha.txt -> Copy relative path writes to clipboard
                alpha_btn = page.locator('#work-tree .work-tree-name[data-path="alpha.txt"]')
                await expect(alpha_btn).to_be_visible()
                await alpha_btn.click(button='right')
                menu = page.locator('.work-ctx-menu')
                await expect(menu).to_be_visible()
                await menu.get_by_role('menuitem', name='复制相对路径').click()
                await expect(menu).to_have_count(0)
                copied = await page.evaluate("() => navigator.clipboard.readText()")
                assert copied == 'alpha.txt', f'expected alpha.txt in clipboard, got {copied!r}'

                # Keyboard Shift+F10 opens context menu and Escape closes it
                await alpha_btn.focus()
                await page.keyboard.press('Shift+F10')
                await expect(page.locator('.work-ctx-menu')).to_be_visible()
                await page.keyboard.press('Escape')
                await expect(page.locator('.work-ctx-menu')).to_have_count(0)

                # Select a model and start a work conversation in this large directory
                await page.locator('#work-members').click()
                cb = page.locator('#work-routes input[type="checkbox"]').first
                if not await cb.is_checked():
                    await cb.check()
                await page.keyboard.press('Escape')
                await page.locator('#work-task').fill('检查 alpha.txt')
                await page.locator('#work-run').click()
                await expect(page.locator('#work-agents')).to_contain_text('ok from big dir', timeout=10000)

                # Settings -> Work has context limit (default 64k) and skip dirs
                await page.locator('#work-settings').click()
                await page.locator('[data-category="work"]').click()
                await expect(page.locator('#work-context-tokens')).to_have_value('64000')
                assert 'node_modules' in await page.locator('#work-skip-dirs').input_value()

                await browser.close()
            print('PASS: large dir lazy tree, auto-expand, context menu (mouse+keyboard+clipboard), new task, and work settings')
        finally:
            await runner.cleanup()
            await gw_runner.cleanup()


if __name__ == '__main__':
    asyncio.run(main())
