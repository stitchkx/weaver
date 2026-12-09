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
    release = asyncio.Event()
    started = asyncio.Event()

    async def fake_models(_request):
        return web.json_response({'data': [{'id': 'deepseek/deepseek-chat'}]})

    async def fake_chat(_request):
        started.set()
        await asyncio.wait_for(release.wait(), timeout=15)
        return web.json_response({
            'choices': [{'message': {'content': 'topology ok'}}],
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
        (Path(tmp) / 'appearance.json').write_text(
            json.dumps({'seats': {'s1': {'model': 'deepseek/deepseek-chat'}, 's2': {'model': ''}, 's3': {'model': ''}, 's4': {'model': ''}}}),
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

                # Send a message so s1 enters thinking state
                await page.locator('#message').fill('测试路由动画')
                await page.locator('#send').click()
                await asyncio.wait_for(started.wait(), timeout=10)

                # Open Settings -> Routes while model is thinking
                await page.locator('#settings').click()
                await page.locator('[data-category="routes"]').click()
                lane = page.locator('.route-lane.is-active')
                await expect(lane).to_have_count(1, timeout=5000)
                await expect(lane.locator('.seat-node')).to_contain_text('正在回复…')
                anim_name = await lane.locator('.route-line-svg line').first.evaluate(
                    'el => getComputedStyle(el).animationName'
                )
                assert anim_name != 'none', f'expected active line animation, got {anim_name}'

                # Emulate prefers-reduced-motion: reduce -> animationName must become none
                await page.emulate_media(reduced_motion='reduce')
                reduced_anim = await lane.locator('.route-line-svg line').first.evaluate(
                    'el => getComputedStyle(el).animationName'
                )
                assert reduced_anim == 'none', f'expected none under reduced motion, got {reduced_anim}'
                await page.emulate_media(reduced_motion='no-preference')

                # Release reply -> is-active removed
                release.set()
                await expect(page.locator('.route-lane.is-active')).to_have_count(0, timeout=8000)

                print('PASS: routing topology active dash animation, reduced-motion disable, and completion cleanup')
                await browser.close()
        finally:
            await runner.cleanup()
            await gw_runner.cleanup()


if __name__ == '__main__':
    asyncio.run(main())
