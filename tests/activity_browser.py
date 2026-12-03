"""Run: uv run --no-project --with playwright --with aiohttp --with "pyjwt[crypto]" tests/activity_browser.py"""
import asyncio
import argparse
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
import socket
import sys
import tempfile
from threading import Event
from unittest.mock import patch

from aiohttp import web
from playwright.async_api import async_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.local import create_app
from server.store import Store
from server.usage import UsageLedger


@asynccontextmanager
async def service(directory):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        host = '127.0.0.1:' + str(sock.getsockname()[1])
        runner = web.AppRunner(create_app(host, 'test', directory))
        await runner.setup()
        await web.SockSite(runner, sock).start()
        try:
            yield 'http://' + host + '/#token=test'
        finally:
            await runner.cleanup()


async def main(evidence):
    if evidence:
        evidence.mkdir(parents=True, exist_ok=True)
    models = ['codex/gpt-first', 'codex/gpt-second']
    gate = Event()
    invoked = []

    def gateway(method, path, payload):
        invoked.append(payload['model'])
        if not gate.wait(25):
            raise TimeoutError('Browser did not release test call')
        return {'choices':[{'message':{'content':'Test reply'}}], 'usage':{'prompt_tokens':13, 'completion_tokens':6}}

    with tempfile.TemporaryDirectory() as tmp, patch('server.local.catalog', return_value=models), patch('server.local.gateway_json', side_effect=gateway):
        storage = Path(tmp)
        store = Store(storage)
        UsageLedger(store).record(dict(timestamp=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat(),
                                   durationMs=1200, usage=None, pathKind='direct', providerId='test-provider', model='test-model'))
        store.close()
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(channel='chrome')
            page = await browser.new_page(viewport={'width':1160,'height':850})
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            async with service(storage) as url:
                await page.goto(url)
                await page.wait_for_function('ready')
                await page.evaluate("""async models => {const {id} = await json('/api/rooms', {topic:'Route test',mode:'chat',models:[models[0]],room_tokens:50000,reply_tokens:300,context_tokens:4000,converge_at:.8,max_rounds:4,blind:false}); await openRoom(id);}""", models)
                await page.locator('#seat-settings').click()
                field = page.get_by_label('切换席位 s1 的模型')
                await field.select_option(models[1]); await field.focus()
                await page.evaluate('refresh()'); await expect(field).to_be_focused(); await expect(field).to_have_value(models[1])
                apply = page.locator('.route-switch button')
                await apply.click(); await expect(page.locator('.route-switch')).to_contain_text('路由已切换'); await expect(apply).to_be_focused()
                await expect(page.locator('.model-node')).to_contain_text(models[1]); assert not invoked
                await page.evaluate("async () => {await json(roomPath()+'/post',{text:'Test request'}); await refresh()}")
                wire = page.locator('.route-lane[data-active=true] .route-line').first
                await expect(wire).to_be_visible()
                animation = "e => getComputedStyle(e,'::before').animationName"
                assert await wire.evaluate(animation) == 'weaver-route-packet'
                if evidence:
                    await page.locator('#preferences').screenshot(path=evidence/'routes.png')
                await page.emulate_media(reduced_motion='reduce'); assert await wire.evaluate(animation) == 'none'
                await expect(page.locator('.model-node')).to_contain_text('调用中')
                await page.emulate_media(reduced_motion='no-preference')
                await page.evaluate("document.documentElement.dataset.chatMotion='reduce'")
                assert await wire.evaluate(animation) == 'none'
                await page.evaluate("document.documentElement.dataset.chatMotion='system'")
                gate.set()
                search = page.get_by_label('搜索模型、来源、席位或结果'); await search.fill('成功')
                await expect(page.locator('.activity-recent')).to_contain_text(models[1]); await expect(search).to_be_focused()
                await search.fill('失败'); await expect(page.locator('.activity-recent')).to_contain_text('没有匹配')
                assert invoked == [models[1]]
                await page.locator('[data-category=usage]').click()
                await expect(page.locator('#usage-dashboard')).to_contain_text('1/2 次调用报告了 Token')
                assert await page.locator('.usage-column').count() == 7
                if evidence:
                    await page.locator('#preferences').screenshot(path=evidence/'usage.png')
                await page.get_by_label('用量分组').select_option('provider'); await expect(page.locator('.usage-breakdown')).to_contain_text('test-provider')
                await page.get_by_label('用量时间范围').select_option('1'); await expect(page.locator('#usage-dashboard')).to_contain_text('1/1 次调用报告了 Token')
                assert await page.locator('.usage-column').count() == 24
                assert (await page.locator('.usage-metrics strong').all_text_contents())[:4] == ['1','19','13','6']
                assert await page.locator('.usage-bar').evaluate_all('els => els.some(el => el.getBoundingClientRect().height > 0)')
                await page.close()
            async with service(storage) as url:
                page = await browser.new_page(); await page.goto(url); await page.wait_for_function('ready')
                data = await page.evaluate("json('/api/usage?days=7')"); assert sum(r['calls'] for r in data['rows']) == 2
                assert (await page.evaluate("json('/api/activity')"))['recentCalls'] == []
                await page.close()
            await browser.close()
            assert not errors, errors
    print('PASS route switch and focus, selected gateway, in-flight motion and reduced motion, searchable outcomes, daily/weekly chart, token totals, source grouping, SQLite restart')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--evidence', type=Path, help='Optional directory for Chrome screenshots')
    asyncio.run(main(parser.parse_args().evidence))
