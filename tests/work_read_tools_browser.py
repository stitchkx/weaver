"""Exercise the workspace tool loop through the browser with local fixtures."""
import asyncio
import json
import socket
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestServer
from playwright.async_api import async_playwright, expect

from browser_helper import launch_chromium

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.local import create_app
from server.work_files import WorkspaceFiles


async def main():
    route = 'codex/gpt-fixture'
    repo = 'https://api.github.com/repos/fixture/synthetic'
    first = ['【需要查询：github synthetic】', f'【需要读网页：{repo}】',
             '【需要查询：github another】', '{"summary":"多步回答","changes":[]}']
    second = ['【需要查文件：fixture】'] * 4 + ['{"summary":"达到上限后的回答","changes":[]}']
    counts = [0, 0]
    visits = []

    async def catalog(_request):
        return web.json_response({'data': [{'id': route}]})

    async def gateway(request):
        body = await request.json()
        messages = body['messages']
        system = messages[0]['content']
        if 'standalone marker' not in system:
            reply = '{"weather":[],"queries":[],"files":[]}'
        else:
            task = json.loads(messages[-1]['content'])['task']
            i = 0 if '多步工具任务' in task else 1
            n = counts[i]
            counts[i] += 1
            if i == 1 and n == 4:
                assert '工具调用次数已用完' in system
            reply = (first, second)[i][n]
        return web.json_response({'choices': [{'message': {'content': reply}}],
                                  'usage': {'prompt_tokens': 6, 'completion_tokens': 2}})

    def fetch(url, **_kwargs):
        visits.append(url)
        if url == repo:
            payload = {'description': 'public synthetic data'}
        elif url.startswith('https://api.github.com/search/repositories?'):
            payload = {'items': [{'full_name': 'fixture/synthetic', 'url': repo}]}
        else:
            raise AssertionError(f'Unexpected mock fetch: {url}')
        encoded = json.dumps(payload)
        return dict(content_type='application/json', truncated=False, raw_text=encoded, text=encoded)

    upstream = web.Application()
    upstream.router.add_get('/v1/models', catalog)
    upstream.router.add_post('/v1/chat/completions', gateway)
    async with TestServer(upstream) as gateway_server:
        with TemporaryDirectory() as tmp, socket.socket() as sock:
            root = Path(tmp).resolve()
            workspace = root / 'workspace'
            workspace.mkdir()
            (workspace / 'notes.md').write_text('fixture', encoding='utf-8')
            data_dir = root / 'data'
            data_dir.mkdir()
            sock.bind(('127.0.0.1', 0))
            authority = f'127.0.0.1:{sock.getsockname()[1]}'
            with patch('server.local.GATEWAY', ('127.0.0.1', gateway_server.port)), \
                    patch('server.web_research.safe_fetch', side_effect=fetch):
                app = create_app(authority, 'fixture', data_dir, startup_workspace=WorkspaceFiles(workspace))
                runner = web.AppRunner(app)
                await runner.setup()
                await web.SockSite(runner, sock).start()
                try:
                    async with async_playwright() as playwright:
                        browser = await launch_chromium(playwright)
                        page = await browser.new_page(viewport={'width': 1280, 'height': 860}, reduced_motion='no-preference')
                        await page.goto(f'http://{authority}/#token=fixture')
                        await page.locator('#connection.online').wait_for(timeout=10000)
                        await page.locator('#mode-work').click()
                        await page.locator('#work-trust-confirm').click()
                        await expect(page.locator('#work-trust-dialog')).not_to_be_visible()
                        await page.locator('#work-members').click()
                        model = page.locator(f'#work-routes input[value="{route}"]')
                        if not await model.is_checked():
                            await model.check()
                        await page.keyboard.press('Escape')
                        await page.locator('#work-web-search').click()
                        await expect(page.locator('#work-web-search')).to_have_attribute('aria-pressed', 'true')
                        await page.evaluate("document.documentElement.dataset.uiAnimations = 'false'")
                        await page.locator('#work-task').fill('多步工具任务')
                        await page.locator('#work-run').click()
                        await expect(page.locator('#work-agents')).to_contain_text('多步回答', timeout=15000)
                        timeline = page.locator('#work-step-timeline .step-item')
                        expected = ['查询网页：github synthetic', f'读取网页：{repo}', '查询网页：github another']
                        rows = [text for text in await timeline.all_text_contents() if any(label in text for label in expected)]
                        assert len(rows) == 3 and all(label in row for label, row in zip(expected, rows)), rows
                        assert await timeline.filter(has_text=expected[0]).evaluate('(row) => getComputedStyle(row).animationName') == 'none'
                        assert visits[1] == repo and len(visits) == 3, visits
                        web_toggle = page.locator('#work-web-search')
                        if await web_toggle.get_attribute('aria-pressed') == 'true':
                            await web_toggle.click()
                        await expect(web_toggle).to_have_attribute('aria-pressed', 'false')
                        await page.locator('#work-task').fill('工具上限任务')
                        await page.locator('#work-run').click()
                        await expect(page.locator('#work-agents')).to_contain_text('达到上限后的回答', timeout=15000)
                        await expect(timeline.filter(has_text='查找文件：fixture')).to_have_count(4)
                        await expect(timeline.filter(has_text='工具调用次数已用完')).to_have_count(1)
                        assert counts == [4, 5], counts
                        assert len(visits) == 3, visits
                        await browser.close()
                finally:
                    await runner.cleanup()
    print('PASS: workspace tools, ordered steps, enforced limit and reduced motion override')


if __name__ == '__main__':
    asyncio.run(main())
