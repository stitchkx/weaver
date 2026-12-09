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

    # Workspace avatars + 3 same-family GPT members showing badges 2 & 3
    import json
    from unittest.mock import patch
    from server.work_files import WorkspaceFiles
    async def fake_models(_req):
        return web.json_response({'data': [
            {'id': 'codex/gpt-5-a'},
            {'id': 'codex/gpt-5-b'},
            {'id': 'codex/gpt-5-c'},
        ]})

    async def fake_chat(_req):
        return web.json_response({
            'choices': [{'message': {'content': json.dumps({
                'summary': '建议更新说明',
                'changes': [{'path': 'note.txt', 'text': 'updated note\n'}],
            })}}],
            'usage': {'prompt_tokens': 10, 'completion_tokens': 10},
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

    with tempfile.TemporaryDirectory() as tmp3, patch('server.local.GATEWAY', ('127.0.0.1', gw_port)):
        ws_dir = Path(tmp3).resolve() / 'ws'
        ws_dir.mkdir()
        (ws_dir / 'note.txt').write_text('hello\n', encoding='utf-8')
        sock3 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock3.bind(('127.0.0.1', 0))
        sock3.listen(16)
        port3 = sock3.getsockname()[1]
        authority3 = f'127.0.0.1:{port3}'
        app3 = create_app(authority3, 'fixture3', Path(tmp3) / 'data', startup_workspace=WorkspaceFiles(ws_dir))
        runner3 = web.AppRunner(app3)
        await runner3.setup()
        await web.SockSite(runner3, sock3).start()
        try:
            async with async_playwright() as pw:
                browser = await launch_chromium(pw)
                page3 = await browser.new_page(viewport={'width': 1280, 'height': 860})
                await page3.goto(f'http://{authority3}/#token=fixture3')
                await page3.locator('#connection.online').wait_for(timeout=10000)
                await page3.get_by_role('button', name='工作', exact=True).click()
                # Trust workspace when prompted
                trust_btn = page3.locator('#work-trust-confirm')
                await trust_btn.wait_for(state='visible', timeout=5000)
                await trust_btn.click()
                await page3.locator('#work-trust-dialog').wait_for(state='hidden', timeout=5000)
                # Open members panel -> check 40px avatars + badges 2 & 3
                await page3.locator('#work-members').click()
                await page3.locator('#work-routes img.ai-avatar').first.wait_for(timeout=5000)
                route_avatars = page3.locator('#work-routes img.ai-avatar')
                assert await route_avatars.count() == 3
                assert await route_avatars.first.get_attribute('width') == '40'
                # Select all 3 GPT models if not already selected
                for i in range(3):
                    cb = page3.locator('#work-routes input[type="checkbox"]').nth(i)
                    if not await cb.is_checked():
                        await cb.check()
                # Enable auto-summary so conclusion renders too
                auto_sum = page3.locator('#work-auto-summary')
                if await auto_sum.is_visible() and not await auto_sum.is_checked():
                    await auto_sum.check()
                await page3.keyboard.press('Escape')

                await page3.locator('#work-task').fill('更新 note.txt')
                await page3.locator('#work-run').click()
                await page3.locator('#work-conclusion img.ai-avatar').wait_for(timeout=15000)

                # Verify 32px avatars in proposals + badges 2 & 3
                call_avatars = page3.locator('#work-agents .work-byline img.ai-avatar')
                assert await call_avatars.count() >= 3
                assert await call_avatars.first.get_attribute('width') == '32'
                badges = await page3.locator('#work-agents .work-byline .ai-avatar-badge').all_inner_texts()
                assert '2' in badges and '3' in badges, f'expected badges 2 and 3 in work replies, got {badges}'

                # Verify 32px avatar in conclusion & 28px avatar in changes
                assert await page3.locator('#work-conclusion img.ai-avatar').get_attribute('width') == '32'
                change_av = page3.locator('#work-changes img.ai-avatar').first
                await expect(change_av).to_be_visible()
                assert await change_av.get_attribute('width') == '28'
                await browser.close()
        finally:
            await runner3.cleanup()
            await gw_runner.cleanup()

    print('PASS: ai-girls 1x/2x avatars, minimal SVG switch, hover credits, CREDITS.md dialog, and workspace avatars with same-family badges')


if __name__ == '__main__':
    asyncio.run(main())
