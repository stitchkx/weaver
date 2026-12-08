"""Browser regression for Round 3 Req 8: lead writer summary card, collapsed PASS line, and set lead writer."""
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
    async def fake_models(_req):
        return web.json_response({'data': [
            {'id': 'deepseek/deepseek-chat'},
            {'id': 'google/gemini-2.5-pro'},
            {'id': 'qwen-cn/qwen-max'},
        ]})

    async def fake_chat(req):
        body = await req.json()
        sys_msg = body['messages'][0]['content']
        if '主笔' in sys_msg:
            text = '【总结】全员无异议，采用方案一。【/总结】'
        else:
            text = '[PASS]'
        return web.json_response({
            'choices': [{'message': {'content': text}}],
            'usage': {'prompt_tokens': 15, 'completion_tokens': 10},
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
        (Path(tmp) / 'appearance.json').write_text(json.dumps({
            'chatLeadWriter': True,
            'chatDiscussionRounds': 2,
            'seats': {
                's1': {'model': 'deepseek/deepseek-chat'},
                's2': {'model': 'google/gemini-2.5-pro'},
                's3': {'model': 'qwen-cn/qwen-max'},
            },
        }), encoding='utf-8')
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

                await page.locator('#message').fill('请决定最终方案')
                await page.locator('#send').click()

                # Lead summary card appears
                lead_card = page.locator('.lead-summary-card')
                await expect(lead_card).to_be_visible(timeout=12000)
                await expect(lead_card).to_contain_text('主笔总结')
                await expect(lead_card).to_contain_text('全员无异议')

                # No "本轮没有补充" bubble; only one collapsed .pass-summary-line
                assert await page.locator('.message .bubble', has_text='本轮没有补充').count() == 0
                pass_line = page.locator('.pass-summary-line')
                await expect(pass_line).to_have_count(1)
                await expect(pass_line).to_contain_text('讨论已收敛，交给主笔总结')

                # Open Settings -> Routes and switch lead writer to seat 2
                await page.locator('#settings').click()
                await page.locator('[data-category="routes"]').click()
                await expect(page.locator('#seat-list .seat').nth(0).locator('.seat-role-badge.is-lead')).to_have_text('主笔')
                async with page.expect_response(lambda r: '/lead' in r.url and r.request.method == 'PUT' and r.status == 200):
                    await page.locator('[data-set-lead="s2"]').click()
                await expect(page.locator('#seat-list .seat').nth(1).locator('.seat-role-badge.is-lead')).to_have_text('主笔')

                await browser.close()
            print('PASS: lead writer summary card, collapsed PASS line (zero spam bubbles), and set lead writer')
        finally:
            await runner.cleanup()
            await gw_runner.cleanup()


if __name__ == '__main__':
    asyncio.run(main())
