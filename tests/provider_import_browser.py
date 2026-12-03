"""Exercise provider imports with disposable Weaver storage and a loopback relay."""
import asyncio
import json
import socket
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from aiohttp import web
from playwright.async_api import async_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.local import create_app


async def serve(app):
    runner = web.AppRunner(app)
    await runner.setup()
    sock = socket.socket()
    sock.bind(('127.0.0.1', 0))
    host = '127.0.0.1:' + str(sock.getsockname()[1])
    await web.SockSite(runner, sock).start()
    return runner, host


async def main():
    calls = []

    async def upstream(request):
        calls.append(request.headers.get('Authorization'))
        return web.json_response({'choices': [{'message': {'content': 'local fixture'}}]})

    relay = web.Application()
    relay.router.add_post('/v1/chat/completions', upstream)
    upstream_runner, relay_host = await serve(relay)
    endpoint = f'http://{relay_host}/v1'
    with tempfile.TemporaryDirectory() as tmp, patch('server.local.catalog', return_value=[]), patch('server.local.read_catalog', return_value=[]):
        sock = socket.socket()
        sock.bind(('127.0.0.1', 0))
        host = '127.0.0.1:' + str(sock.getsockname()[1])
        runner = web.AppRunner(create_app(host, 'fixture', Path(tmp)))
        await runner.setup()
        await web.SockSite(runner, sock).start()
        try:
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(channel='chrome')
                page = await browser.new_page()
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                await page.goto('http://' + host + '/#token=fixture')
                await page.locator('#settings').click()
                await page.locator('[data-category="providers"]').click()
                file = page.locator('#provider-file')
                commit = page.locator('#provider-commit')
                status = page.locator('#provider-status')
                key = 'fixture-credential-only'
                config = {'providers': [dict(name=name, base_url=endpoint, models=['fixture'], api_key=key) for name in ['Relay A', 'Relay B', 'Unselected']]}
                config['providers'].append({'base_url': 'http://external.invalid/?key=' + key})

                header_key = 'synthetic-header-only'
                config['providers'].extend([
                    {'base_url': endpoint, 'models': ['org/' + header_key]},
                    {'options': {'baseURL': endpoint + '/' + header_key,
                                 'headers': {'Authorization': 'Bearer ' + header_key}}},
                ])

                async def upload(name, content):
                    await file.set_input_files({'name': name, 'mimeType': 'text/plain', 'buffer': content.encode()})

                async def rows():
                    return await page.evaluate("fetch('/api/providers').then(r=>r.json()).then(r=>r.providers)")

                await upload('settings.json', json.dumps(config))
                await expect(status).to_contain_text('已跳过 3 项')
                await expect(commit).to_be_disabled()
                assert not await rows() and key not in await page.locator('#settings-providers').inner_text()
                cards = page.locator('.import-candidate')
                await expect(cards).to_have_count(3)
                assert header_key not in await page.locator('#settings-providers').inner_text()
                await cards.nth(0).get_by_label('Relay A').check()
                await cards.nth(0).get_by_label('同时保存', exact=False).check()
                await cards.nth(1).get_by_label('Relay B').check()
                await commit.click()
                await expect(status).to_contain_text('已导入 2 个')
                stored = await rows()
                assert [(r['name'], r['has_key']) for r in stored] == [('Relay A', True), ('Relay B', False)]
                assert key not in json.dumps(stored) and not calls
                assert header_key not in (Path(tmp) / 'providers.json').read_text()
                row = page.locator('.provider-row').filter(has_text='Relay A')
                await row.locator('summary').click()
                await row.get_by_text('更换密钥').click()
                await expect(page.locator('#provider-key')).to_have_value('')
                await page.locator('#provider-key').fill('fixture-rotated')
                await page.locator('#provider-form [type=submit]').click()
                await expect(status).to_contain_text('已保存 Relay A')
                await row.get_by_role('button', name='测试回复', exact=False).click()
                await expect(status).to_contain_text('连接成功')
                assert calls == ['Bearer fixture-rotated']
                await row.get_by_role('switch').click()
                await expect(status).to_contain_text('已停用')
                assert not (await rows())[0]['enabled']
                await row.locator('summary').click()
                await row.get_by_text('添加另一把密钥').click()
                await expect(page.locator('#provider-key')).to_have_value('')
                await expect(page.locator('#provider-url')).to_have_value(endpoint)
                await page.locator('#provider-key').fill('second-fixture')
                await page.locator('#provider-form [type=submit]').click()
                await expect(status).to_contain_text('已保存')
                records = await rows()
                assert not records[0]['enabled'] and records[-1]['enabled'] and records[-1]['has_key']
                assert records[-1]['id'] != records[0]['id'] and calls == ['Bearer fixture-rotated']
                toml = "model_provider='custom'\nmodel='test-model'\n[model_providers.custom]\nbase_url='" + endpoint + "'\n[model_providers.oauth]\nrequires_openai_auth=true\n"
                await upload('config.toml', toml)
                await expect(page.locator('#provider-preview')).to_contain_text('需要账户登录')
                await expect(cards).to_contain_text('密钥需另行填写')
                await cards.get_by_label('custom').check()
                await commit.click()
                await expect(status).to_contain_text('已导入 1 个')
                assert (await rows())[-1]['models'] == ['test-model']
                await upload('bad.json', '{')
                await expect(status).to_contain_text('无法解析 JSON')
                await expect(commit).to_be_hidden()
                await page.locator('#provider-add').click()
                await page.locator('#provider-preset-search').fill('dashscope')
                options = await page.locator('#provider-preset option').evaluate_all('(items) => items.filter(x => !x.hidden).map(x => x.value)')
                assert options == ['custom', 'Qwen']
                await page.locator('#provider-preset').select_option('Qwen')
                await expect(page.locator('#provider-url')).to_have_value('https://dashscope.aliyuncs.com/compatible-mode/v1')
                await page.locator('#provider-cancel').click()
                await page.set_viewport_size({'width': 390, 'height': 800})
                assert await page.locator('#provider-browser').evaluate('(el) => el.scrollWidth <= el.clientWidth + 1')
                assert not errors, errors
                print('PASS: selective import, explicit key consent, skip reasons, rotation, relay test, toggle, TOML, bad file and mobile layout')
                await browser.close()
        finally:
            await runner.cleanup()
            await upstream_runner.cleanup()


if __name__ == '__main__':
    asyncio.run(main())
