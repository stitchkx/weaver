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
    received_bodies = []

    async def fake_models(_request):
        return web.json_response({'data': [{'id': 'deepseek/deepseek-chat'}]})

    async def fake_chat(request):
        body = await request.json()
        received_bodies.append(body)
        user_msg = body['messages'][-1]['content']
        return web.json_response({
            'choices': [{'message': {'content': f'已收到：{user_msg}'}}],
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

                # Default is OFF -> badge hidden
                await expect(page.locator('#redaction-badge')).to_be_hidden()

                # Enable redaction in Settings -> Privacy
                await page.locator('#settings').click()
                await page.locator('[data-category="privacy"]').click()
                async with page.expect_response(lambda r: r.url.endswith('/api/preferences') and r.request.method == 'PATCH' and r.status == 200):
                    await page.locator('#redaction-enabled').check()
                await page.locator('#preferences .dialog-head button[aria-label="关闭设置"]').click()

                # Badge now visible
                await expect(page.locator('#redaction-badge')).to_be_visible()

                # Send message containing email
                secret_email = 'secret-user@demo.org'
                await page.locator('#message').fill(f'请联系 {secret_email}')
                await page.locator('#send').click()
                await expect(page.locator('#timeline')).to_contain_text(f'已收到：', timeout=10000)
                # UI shows restored original email
                await expect(page.locator('#timeline')).to_contain_text(secret_email)

                # Mock gateway received placeholder, NOT original email!
                assert received_bodies, 'gateway did not receive call'
                sent_text = json.dumps(received_bodies[-1], ensure_ascii=False)
                assert secret_email not in sent_text, f'email leaked to gateway: {sent_text}'
                assert '⟦邮箱1⟧' in sent_text, f'placeholder missing in gateway payload: {sent_text}'

                # Check stats panel shows count >= 1
                await page.locator('#settings').click()
                await page.locator('[data-category="privacy"]').click()
                await expect(page.locator('#redaction-stats')).to_contain_text('累计脱敏')

                print('PASS: pre-send redaction masks gateway payload, restores UI reply, shows badge and stats')
                await browser.close()
        finally:
            await runner.cleanup()
            await gw_runner.cleanup()


if __name__ == '__main__':
    asyncio.run(main())
