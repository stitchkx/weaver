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


async def main():
    async def fake_models(_request):
        return web.json_response({
            'data': [
                {'id': 'deepseek/deepseek-chat'},
                {'id': 'google/gemini-2.5-pro'},
            ]
        })

    async def fake_chat(_request):
        return web.json_response({
            'choices': [{'message': {'content': 'old reply'}}],
            'usage': {'prompt_tokens': 5, 'completion_tokens': 4},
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
        (Path(tmp) / 'appearance.json').write_text(
            json.dumps({'seats': {'s1': {'model': 'deepseek/deepseek-chat'}, 's2': {'model': ''}, 's3': {'model': ''}}}),
            encoding='utf-8',
        )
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

                # Create an initial conversation
                await page.locator('#message').fill('原始对话的第一句话')
                await page.locator('#send').click()
                await expect(page.locator('#timeline')).to_contain_text('old reply', timeout=10000)

                # Click 换模型继续 on the history row
                row = page.locator('#history .history-row').first
                await row.hover()
                await row.get_by_role('button', name='换模型继续', exact=False).click()
                dlg = page.locator('#fork-model-dialog')
                await expect(dlg).to_be_visible()

                # Pick gemini via unified model picker
                await page.locator('#fork-model-pick').click()
                pop = page.locator('.mp-popover')
                await expect(pop).to_be_visible()
                await pop.locator('.mp-item[data-route="google/gemini-2.5-pro"]').click()
                await pop.locator('.mp-search').press('Escape')

                await page.locator('#fork-model-confirm').click()
                await expect(dlg).to_be_hidden()

                # Verify new room opened with 接续自 notice and original content
                await expect(page.locator('#timeline')).to_contain_text('接续自：', timeout=10000)
                await expect(page.locator('#timeline')).to_contain_text('原始对话的第一句话')
                await expect(page.locator('#timeline')).to_contain_text('old reply')
                await expect(page.locator('#history .history-row')).to_have_count(2)

                print('PASS: fork conversation with other models via model picker preserves history and shows 接续自 notice')
                await browser.close()
        finally:
            await runner.cleanup()
            await gw_runner.cleanup()


if __name__ == '__main__':
    asyncio.run(main())
