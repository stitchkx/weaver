"""Run with uv run --no-project --with playwright --with aiohttp tests/intent_assist_browser.py."""
import asyncio
import json
from pathlib import Path
import socket
import sys
import tempfile
from unittest.mock import patch

from aiohttp import web
from playwright.async_api import async_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.local import create_app


async def main():
    models = ['codex/gpt-first', 'codex/gpt-second']
    calls = []
    def gateway(method, path, payload):
        calls.append(payload['model'])
        return {'choices':[{'message':{'content':json.dumps(dict(skip=['s2'], only=[], mute=[], unmute=[]))}}],
                'usage':{'prompt_tokens':13,'completion_tokens':6}}
    with socket.socket() as sock, tempfile.TemporaryDirectory() as tmp, patch('server.local.catalog', return_value=models), patch('server.local.gateway_json', side_effect=gateway):
        sock.bind(('127.0.0.1',0))
        host = '127.0.0.1:' + str(sock.getsockname()[1])
        runner = web.AppRunner(create_app(host,'demo',Path(tmp)))
        await runner.setup()
        await web.SockSite(runner,sock).start()
        try:
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(channel='chrome')
                page = await browser.new_page()
                errors, posts = [], []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.on('request', lambda req: posts.append(req.url) if req.url.endswith('/post') else None)
                await page.goto('http://' + host + '/#token=demo')
                await expect(page.get_by_role('button', name='设置', exact=True).first).to_be_visible()
                await page.evaluate("""async models => {await json('/api/rooms', {topic:'Intent demo',mode:'chat',models,room_tokens:50000,reply_tokens:300,context_tokens:4000,converge_at:.8,max_rounds:4,blind:false}); await refresh();}""", models)
                await page.get_by_role('button', name='Intent demo', exact=True).click()
                draft = '第二位这回把舞台交给搭档。怎样确认价格？'
                field = page.locator('#message')
                await field.fill(draft)
                await page.locator('#group-tools summary').click()
                await page.get_by_role('button', name='智能识别发言安排').click()
                await page.locator('#intent-seat').select_option('s2')
                await expect(page.locator('#intent-cost')).to_contain_text('gpt-second')
                await expect(page.locator('#intent-run')).to_be_enabled()
                assert 'token' in await page.locator('#intent-cost').inner_text() and not calls
                await page.locator('#intent-run').click()
                await page.locator('#intent-dialog').wait_for(state='hidden')
                assert await field.input_value() == '这轮跳过@gpt-second\n\n> ' + draft
                assert calls == [models[1]] and not posts and not errors, (calls, posts, errors)
                await field.fill(draft)
                await page.locator('#group-tools summary').click()
                await page.locator('#intent-open').click()
                await expect(page.locator('#intent-run')).to_be_enabled()
                async def edit_during_response(route):
                    response = await route.fetch()
                    await field.evaluate("el => { el.value = '刚刚修改的草稿'; el.dispatchEvent(new Event('input')); }")
                    await route.fulfill(response=response)
                await page.route('**/intent/interpret', edit_during_response)
                await page.locator('#intent-run').click()
                await expect(page.locator('#intent-cost')).to_contain_text('提案已丢弃')
                assert await field.input_value() == '刚刚修改的草稿' and len(calls) == 2 and not posts
                await browser.close()
                print('PASS: free wording, selected model and cost preview, single metered call, readable editable draft, zero sends')
        finally:
            await runner.cleanup()


if __name__ == '__main__':
    asyncio.run(main())
