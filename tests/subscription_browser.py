"""Run with uv run --with playwright --with aiohttp tests/subscription_browser.py."""
import asyncio
import http.client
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
from server.providers import Providers


async def main():
    calls = []
    key = 'test-only-plan-credential'

    async def upstream(request):
        calls.append((request.path, dict(request.headers), await request.json()))
        if request.path.endswith('/messages'):
            return web.json_response({'content': [{'type': 'thinking', 'thinking': 'internal'}, {'type': 'text', 'text': 'local reply'}]})
        return web.json_response({'choices': [{'message': {'content': 'local reply'}}]})

    fake = web.Application()
    fake.router.add_post('/{path:.*}', upstream)
    runner = web.AppRunner(fake)
    await runner.setup()
    with socket.socket() as upstream_sock, socket.socket() as app_sock:
        for sock in (upstream_sock, app_sock):
            sock.bind(('127.0.0.1', 0))
        await web.SockSite(runner, upstream_sock).start()
        host = '127.0.0.1:' + str(app_sock.getsockname()[1])

        def local_connection(hostname, port, timeout):
            assert hostname in {'api.synthetic.new', 'api.nano-gpt.com', 'api.minimax.cn', 'api.minimax.io', 'opencode.ai'}
            return http.client.HTTPConnection(*upstream_sock.getsockname(), timeout=timeout)

        with tempfile.TemporaryDirectory() as tmp, patch('server.local.catalog', return_value=[]), patch('server.direct.http.client.HTTPSConnection', local_connection):
            app = web.AppRunner(create_app(host, 'demo', Path(tmp)))
            await app.setup()
            await web.SockSite(app, app_sock).start()
            try:
                async with async_playwright() as pw:
                    browser = await launch_chromium(pw)
                    page = await browser.new_page()
                    await page.goto('http://' + host + '/#token=demo')
                    await page.locator('#settings').click()
                    await page.locator('[data-category="providers"]').click()
                    panel = page.locator('#subscription-plans')
                    await page.locator('[data-catalog-key="plans"]').click()
                    configs = [
                        ('api.synthetic.new', {'env': {'ANTHROPIC_BASE_URL': 'https://api.synthetic.new/anthropic', 'ANTHROPIC_AUTH_TOKEN': key, 'ANTHROPIC_MODEL': 'syn:large:text'}}, '/anthropic/v1/messages'),
                        ('api.nano-gpt.com', {'base_url': 'https://api.nano-gpt.com/api/v1', 'models': ['example-model'], 'api_key': key}, '/api/subscription/v1/chat/completions'),
                        ('api.minimax.cn', {'base_url': 'https://api.minimax.cn/v1', 'models': ['MiniMax-M3.1-Flash'], 'api_key': 'sk-cp-' + key}, '/v1/chat/completions'),
                        ('api.minimax.io', {'base_url': 'https://api.minimax.io/v1', 'models': ['MiniMax-M3.1-Flash'], 'api_key': 'sk-cp-' + key}, '/v1/chat/completions'),
                        ('opencode.ai', {'base_url': 'https://opencode.ai/inference/go/openai/v1', 'models': ['kimi-k3'], 'api_key': key}, '/inference/go/openai/v1/chat/completions'),
                    ]
                    async def upload(config):
                        await panel.locator('[type=file]').set_input_files({'name': 'settings.json', 'mimeType': 'application/json', 'buffer': json.dumps(config).encode()})

                    await upload({'base_url': 'https://other.invalid', 'api_key': key})
                    await panel.get_by_text('无法导入', exact=False).wait_for()
                    for upstream_host, config, path in configs:
                        await upload(config)
                        await panel.get_by_text('已读取选定配置', exact=False).wait_for()
                        model = await panel.locator('textarea').input_value()
                        address = await panel.get_by_label('接口地址').input_value()
                        name = await panel.locator('option:checked').inner_text()
                        confirmations = []

                        async def inspect(dialog):
                            confirmations.append(dialog.message)
                            await (dialog.dismiss() if len(confirmations) == 1 else dialog.accept())

                        page.on('dialog', inspect)
                        save = panel.get_by_role('button', name='核对并保存订阅')
                        await save.click()
                        before = await page.evaluate("fetch('/api/providers').then(r=>r.json())")
                        assert all(row['name'] != name for row in before['providers'])
                        await save.click()
                        await panel.get_by_text('订阅已保存', exact=False).wait_for()
                        page.remove_listener('dialog', inspect)
                        assert len(confirmations) == 2 and all(all(value in msg for value in [name, address, model]) and key not in msg for msg in confirmations)
                        assert not await panel.locator('[type=password]').input_value()
                        await page.locator('#provider-back').click()
                        card = page.locator('.provider-row').filter(has_text=name)
                        await page.locator('#provider-filter').select_option('subscription')
                        await expect(card).to_have_count(1)
                        await card.locator('.provider-chevron').click()
                        await page.locator('#provider-edit-actions').get_by_role('button', name='测试回复', exact=False).click()
                        await page.locator('#provider-status').get_by_text('连接成功', exact=False).wait_for()
                        endpoint, headers, body = calls[-1]
                        assert endpoint == path and body['model'] == model
                        sent_key = config['api_key'] if 'api_key' in config else key
                        assert 'x-api-key' not in headers and headers.get('Authorization') == 'Bearer ' + sent_key
                        assert not {'tools', 'tool_choice'} & body.keys()
                        session = headers.get('x-opencode-session')
                        assert bool(session) == (upstream_host == 'opencode.ai')
                        if session:
                            assert headers['User-Agent'].startswith('Weaver/')
                        await page.locator('#provider-back').click()
                        await page.locator('[data-catalog-key="plans"]').click()
                    assert len(calls) == len(configs)
                    db = Providers(Path(tmp))
                    assert key not in db.path.read_text()
                    if sys.platform == 'win32':
                        assert db.storage == 'windows-dpapi' and len(db.routes()) == len(configs)
                        for row in db.listing()['providers']:
                            expected_key = 'sk-cp-' + key if row['name'].startswith('MiniMax') else key
                            assert db.resolve(row['id'], probe=True)[3] == expected_key
                    await page.locator('#provider-back').click()
                    await page.locator('[data-category="appearance"]').click()
                    await page.locator('#ui-language').select_option('en')
                    await page.locator('[data-category="providers"]').click()
                    await page.locator('[data-catalog-key="plans"]').click()
                    await expect(panel.get_by_label('Subscription API key')).to_be_visible(timeout=1500)
                    await expect(panel.get_by_role('button', name='Review and save subscription')).to_be_visible()
                    print('PASS: five subscription presets, file import, confirmation/cancel, provider-specific wire requests, English labels and', db.storage)
                    await browser.close()
            finally:
                await app.cleanup()
                await runner.cleanup()


if __name__ == '__main__':
    asyncio.run(main())
