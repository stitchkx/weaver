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
from browser_helper import launch_chromium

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

    custom_calls = []
    stale_started = asyncio.Event()
    stale_release = asyncio.Event()

    async def custom_models(request):
        authorization = request.headers['Authorization']
        custom_calls.append((request.method, request.path, authorization))
        key = authorization.removeprefix('Bearer ')
        if key == 'fixture-stale-credential':
            stale_started.set()
            await asyncio.wait_for(stale_release.wait(), timeout=10)
            return web.json_response({'data': [{'id': 'stale-fixture-model'}]})
        return web.json_response({'data': [{'id': 'manual-fixture-model'}, {'id': 'org/' + key}]})

    async def custom_response(request):
        custom_calls.append((request.method, request.path, request.headers.get('Authorization'), await request.json()))
        return web.json_response({'status': 'completed', 'output': [
            {'type': 'message', 'role': 'assistant', 'content': [{'type': 'output_text', 'text': 'local fixture'}]},
        ]})

    relay = web.Application()
    relay.router.add_post('/v1/chat/completions', upstream)
    relay.router.add_get('/manual/v1/models', custom_models)
    relay.router.add_post('/manual/v1/responses', custom_response)
    upstream_runner, relay_host = await serve(relay)
    endpoint = f'http://{relay_host}/v1'
    with (tempfile.TemporaryDirectory() as tmp,
          patch('server.local.catalog', return_value=[]),
          patch('server.local.read_catalog', return_value=[]),
          patch('server.local.check_latest', return_value=None)):
        sock = socket.socket()
        sock.bind(('127.0.0.1', 0))
        host = '127.0.0.1:' + str(sock.getsockname()[1])
        runner = web.AppRunner(create_app(host, 'fixture', Path(tmp)))
        await runner.setup()
        await web.SockSite(runner, sock).start()
        try:
            async with async_playwright() as pw:
                browser = await launch_chromium(pw)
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
                    if await page.locator('#provider-import').is_hidden():
                        await page.locator('#provider-import-toggle').click()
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
                await row.locator('.provider-chevron').click()
                await page.locator('#provider-edit-actions').get_by_text('更换密钥').click()
                await expect(page.locator('#provider-key')).to_have_value('')
                await page.locator('#provider-key').fill('fixture-rotated')
                await page.locator('#provider-save').click()
                await expect(status).to_contain_text('已保存 Relay A')
                await row.locator('.provider-chevron').click()
                await page.locator('#provider-edit-actions').get_by_role('button', name='测试回复', exact=False).click()
                await expect(status).to_contain_text('连接成功')
                assert calls == ['Bearer fixture-rotated']
                await page.locator('#provider-back').click()
                await row.get_by_role('switch').click()
                await expect(status).to_contain_text('已停用')
                assert not (await rows())[0]['enabled']
                await row.locator('.provider-chevron').click()
                await page.locator('#provider-edit-actions').get_by_text('添加另一把密钥').click()
                await expect(page.locator('#provider-key')).to_have_value('')
                await expect(page.locator('#provider-url')).to_have_value(endpoint)
                await page.locator('#provider-key').fill('second-fixture')
                await page.locator('#provider-save').click()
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
                preset_search = page.locator('#provider-preset-search')
                preset = page.locator('#provider-preset')
                official = [
                    ('openrouter.ai', 'OpenRouter', 'openai', 'https://openrouter.ai/api/v1'),
                    ('inference-api.nousresearch.com', 'Nous Portal API', 'openai', 'https://inference-api.nousresearch.com/v1'),
                    ('api.x.ai', 'xAI Grok', 'responses', 'https://api.x.ai/v1'),
                    ('api.moonshot.ai', 'Kimi API', 'openai', 'https://api.moonshot.ai/v1'),
                    ('api.z.ai', 'Z.AI GLM API', 'openai', 'https://api.z.ai/api/paas/v4'),
                    ('claude', 'Claude (Anthropic)', 'anthropic', 'https://api.anthropic.com/v1'),
                    ('generativelanguage.googleapis.com', 'Gemini', 'openai', 'https://generativelanguage.googleapis.com/v1beta/openai/'),
                ]
                for query, label, protocol, url in official:
                    await preset_search.fill(query)
                    option = preset.get_by_role('option', name=label, exact=True)
                    await expect(option).to_have_count(1, timeout=1500)
                    await preset.select_option(label=label)
                    await expect(page.locator('#provider-protocol')).to_have_value(protocol)
                    await expect(page.locator('#provider-url')).to_have_value(url)
                    await expect(page.locator('#provider-key')).to_have_value('')

                gemini_help = page.locator('#provider-gemini-help')
                nous_help = page.locator('#provider-nous-help')
                await expect(gemini_help).to_be_visible(timeout=1500)
                await expect(gemini_help).to_contain_text('付费 Gemini API 密钥')
                await expect(gemini_help.get_by_role('link')).to_have_attribute('href', 'https://aistudio.google.com/docs/google-ai-plans')
                await preset_search.fill('nous')
                await preset.select_option(label='Nous Portal API')
                await expect(gemini_help).to_be_hidden()
                await expect(nous_help).to_contain_text('按用量扣除 API 额度')
                await expect(nous_help).to_contain_text('Hermes')

                page.once('dialog', lambda d: asyncio.create_task(d.accept()))
                await page.locator('#provider-back').click()
                await page.locator('[data-category="appearance"]').click()
                await page.locator('#ui-language').select_option('en')
                await page.locator('[data-category="providers"]').click()
                await page.locator('#provider-add').click()
                await preset.select_option(label='Nous Portal API')
                await expect(nous_help).to_contain_text('API credits')
                await preset.select_option(label='Gemini')
                await expect(nous_help).to_be_hidden()
                await expect(gemini_help).to_contain_text('eligible Google AI Pro and Ultra subscribers')
                await expect(gemini_help).to_contain_text('paid Gemini API key in external apps')
                assert len(calls) == 1 and not custom_calls

                await preset_search.fill('gemini')
                manual_option = preset.get_by_role('option', name='Custom API endpoint (manual entry)', exact=True)
                await expect(manual_option).to_have_count(1, timeout=1500)
                await preset.select_option('custom')
                custom_help = page.locator('#provider-custom-help')
                await expect(custom_help).to_be_visible()
                await expect(custom_help).to_contain_text('Load models')
                discover = page.locator('#provider-discover')
                await expect(discover).to_have_text('Load models')
                await expect(gemini_help).to_be_hidden()
                await expect(page.locator('#provider-url')).to_have_value('')

                await page.locator('#provider-back').click()
                await page.locator('[data-category="appearance"]').click()
                await page.locator('#ui-language').select_option('zh-CN')
                await page.locator('[data-category="providers"]').click()
                await page.locator('#provider-add').click()
                await expect(preset).to_have_value('custom')
                await expect(custom_help).to_contain_text('读取模型')
                protocol_field = page.locator('#provider-protocol')
                await expect(protocol_field.locator('option')).to_have_text([
                    'OpenAI Chat Completions', 'OpenAI Responses', 'Anthropic Messages',
                ])
                custom_endpoint = f'http://{relay_host}/manual/v1'
                address = page.locator('#provider-url')
                key_field = page.locator('#provider-key')
                model_field = page.locator('#provider-models')
                model_choice = page.get_by_role('checkbox', name='manual-fixture-model')
                await protocol_field.select_option('responses')
                await address.fill(custom_endpoint + '/responses')
                await discover.click()
                await expect(status).to_contain_text('请输入供应商密钥')
                assert not custom_calls

                before_discovery = await rows()
                provider_file = Path(tmp) / 'providers.json'
                disk_before = provider_file.read_bytes()
                await model_field.fill('manually-added-model')
                await key_field.fill('fixture-stale-credential')
                await discover.click()
                await asyncio.wait_for(stale_started.wait(), timeout=5)
                await expect(discover).to_be_disabled()
                await key_field.fill('fixture-custom-credential')
                await discover.click()
                await expect(model_choice).to_be_visible()
                async with page.expect_response(lambda response: response.url.endswith('/api/providers/discover')) as stale:
                    stale_release.set()
                assert (await stale.value).ok
                await (await stale.value).finished()
                await page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
                await expect(page.get_by_role('checkbox', name='stale-fixture-model')).to_have_count(0)
                await model_choice.check()
                await expect(model_field).to_have_value('manually-added-model\nmanual-fixture-model')
                assert 'fixture-custom-credential' not in await page.locator('#settings-providers').inner_text()
                assert await rows() == before_discovery and provider_file.read_bytes() == disk_before

                await model_field.fill('manual-fixture-model')
                await page.locator('#provider-name').fill('Manual Responses')
                await page.locator('#provider-save').click()
                await expect(status).to_contain_text('已保存 Manual Responses')
                manual = (await rows())[-1]
                assert (manual['base_url'], manual['protocol'], manual['models'], manual['has_key']) == (
                    custom_endpoint, 'responses', ['manual-fixture-model'], True,
                )

                manual_row = page.locator('.provider-row').filter(has_text='Manual Responses')
                await manual_row.locator('.provider-chevron').click()
                await expect(custom_help).to_be_hidden()
                await expect(key_field).to_have_value('')
                await discover.click()
                await expect(model_choice).to_be_checked()
                await address.fill(custom_endpoint + '/different')
                await expect(model_choice).to_have_count(0)
                await discover.click()
                await expect(status).to_contain_text('请输入供应商密钥')
                await address.fill(custom_endpoint)
                await key_field.fill('fixture-edit-credential')
                await discover.click()
                await expect(model_choice).to_be_checked()
                page.once('dialog', lambda d: asyncio.create_task(d.accept()))
                await page.locator('#provider-cancel').click()
                assert (await rows())[-1] == manual

                await manual_row.locator('.provider-chevron').click()
                await page.locator('#provider-edit-actions').get_by_role('button', name='测试回复', exact=False).click()
                await expect(status).to_contain_text('连接成功')
                await page.locator('#provider-back').click()
                assert custom_calls == [
                    ('GET', '/manual/v1/models', 'Bearer fixture-stale-credential'),
                    ('GET', '/manual/v1/models', 'Bearer fixture-custom-credential'),
                    ('GET', '/manual/v1/models', 'Bearer fixture-custom-credential'),
                    ('GET', '/manual/v1/models', 'Bearer fixture-edit-credential'),
                    ('POST', '/manual/v1/responses', 'Bearer fixture-custom-credential', {
                        'model': 'manual-fixture-model', 'input': [{'role': 'user', 'content': 'Reply OK.'}],
                        'max_output_tokens': 32, 'store': False,
                    }),
                ]

                await page.locator('#provider-add').click()
                await expect(page.locator('#provider-detail')).to_be_visible()
                await page.locator('#provider-back').click()
                await expect(page.locator('#provider-catalog')).to_be_visible()
                await expect(page.locator('#provider-mask-accounts')).to_be_checked()
                await expect(page.locator('#provider-quick-input')).to_be_visible()
                await page.set_viewport_size({'width': 380, 'height': 800})
                assert await page.locator('#provider-browser').evaluate('(el) => el.scrollWidth <= el.clientWidth + 1')
                assert not errors, errors
                print('PASS: import, key consent and rotation, relay probe, toggle, TOML, invalid file, official presets and bilingual help, draft and saved discovery, stale discovery response, Responses probe, mobile layout')
                await browser.close()
        finally:
            stale_release.set()
            await runner.cleanup()
            await upstream_runner.cleanup()


if __name__ == '__main__':
    asyncio.run(main())
