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
                {'id': 'qwen-cn/qwen-max'},
            ]
        })

    async def fake_chat(_request):
        return web.json_response({
            'choices': [{'message': {'content': 'ok'}}],
            'usage': {'prompt_tokens': 5, 'completion_tokens': 3},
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
            json.dumps({
                'seats': {
                    's1': {'model': 'deepseek/deepseek-chat', 'name': '一席'},
                    's2': {'model': 'google/gemini-2.5-pro', 'name': '二席'},
                    's3': {'model': ''},
                    's4': {'model': ''},
                }
            }),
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

                await page.locator('#settings').click()
                await page.locator('[data-category="routes"]').click()
                await expect(page.locator('#seat-list .seat')).to_have_count(3)

                # Open unified model picker on seat 1
                await page.locator('[data-seat-picker="0"]').click()
                pop = page.locator('.mp-popover')
                await expect(pop).to_be_visible()

                # Search filter
                await pop.locator('.mp-search').fill('qwen')
                await expect(pop.locator('.mp-item')).to_have_count(1)
                # Star favorite & persist
                async with page.expect_response(lambda r: r.url.endswith('/api/preferences') and r.request.method == 'PATCH' and r.status == 200):
                    await pop.locator('.mp-star').click()
                # Clear search, jump to Favorites group
                await pop.locator('.mp-search').fill('')
                await pop.locator('.mp-nav-btn[data-group="favorites"]').click()
                await expect(pop.locator('.mp-item')).to_have_count(1)
                await expect(pop.locator('.mp-item')).to_contain_text('qwen-max')

                # Keyboard selection (Enter selects focused item)
                async with page.expect_response(lambda r: r.url.endswith('/api/preferences') and r.request.method == 'PATCH' and r.status == 200):
                    await pop.locator('.mp-search').press('Enter')
                await expect(pop).to_have_count(0)
                await expect(page.locator('[data-seat-picker="0"]')).to_contain_text('qwen-max')

                # Reorder via move-up button (move seat 2 up to position 1)
                async with page.expect_response(lambda r: r.url.endswith('/api/preferences') and r.request.method == 'PATCH' and r.status == 200):
                    await page.locator('#seat-list .seat').nth(1).get_by_role('button', name='上移', exact=False).click()
                await expect(page.locator('#seat-list .seat').nth(0)).to_contain_text('二席')
                await expect(page.locator('#seat-list .seat').nth(1)).to_contain_text('一席')

                # Reload preserves favorites and new seat order
                await page.reload()
                await page.locator('#connection.online').wait_for(timeout=10000)
                await page.locator('#settings').click()
                await page.locator('[data-category="routes"]').click()
                await expect(page.locator('#seat-list .seat').nth(0)).to_contain_text('二席')
                await expect(page.locator('[data-seat-picker="0"]')).to_contain_text('gemini-2.5-pro')

                # 380px narrow viewport: popover must stay inside viewport
                await page.set_viewport_size({'width': 380, 'height': 640})
                await page.locator('[data-seat-picker="0"]').click()
                pop_narrow = page.locator('.mp-popover')
                await expect(pop_narrow).to_be_visible()
                box = await pop_narrow.bounding_box()
                assert box and box['x'] >= 0 and box['x'] + box['width'] <= 381, f'popover overflow at 380px: {box}'
                await pop_narrow.locator('.mp-search').press('Escape')
                await expect(pop_narrow).to_have_count(0)

                # Req 6: temporary unmask toggle in picker + account alias keyed by profile id
                await page.set_viewport_size({'width': 1280, 'height': 860})
                await page.evaluate("""() => {
                  const orig = window.chatgptPlan;
                  window.chatgptPlan = {
                    ...orig,
                    currentLabel: () => 'lian@gmail.com',
                    formatRouteAccount: (pid, opts = {}) => orig.formatLabel(pid, 'lian@gmail.com', opts),
                  };
                  window.weaverModelPicker.open({
                    anchor: document.querySelector('[data-seat-picker="0"]'),
                    routes: ['direct/chatgpt/prof1/gpt-5', 'deepseek/deepseek-chat'],
                    selected: 'direct/chatgpt/prof1/gpt-5',
                    onSelect: () => {},
                  });
                }""")
                pop_mask = page.locator('.mp-popover')
                await expect(pop_mask).to_be_visible()
                eye_btn = pop_mask.locator('.mp-unmask-btn')
                await expect(eye_btn).to_have_attribute('aria-pressed', 'false')
                await expect(pop_mask.locator('.mp-item[data-route="direct/chatgpt/prof1/gpt-5"] .mp-item-sub')).to_have_text('l***@gmail.com')
                # Click eye button -> unmasks for this open session without changing global #provider-mask-accounts
                await eye_btn.click()
                await expect(eye_btn).to_have_attribute('aria-pressed', 'true')
                await expect(pop_mask.locator('.mp-item[data-route="direct/chatgpt/prof1/gpt-5"] .mp-item-sub')).to_have_text('lian@gmail.com')
                assert await page.locator('#provider-mask-accounts').is_checked(), 'global mask setting must remain checked'
                # Close and reopen -> returns to masked state
                await pop_mask.locator('.mp-search').press('Escape')
                await expect(pop_mask).to_have_count(0)
                await page.evaluate("""() => {
                  window.weaverModelPicker.open({
                    anchor: document.querySelector('[data-seat-picker="0"]'),
                    routes: ['direct/chatgpt/prof1/gpt-5'],
                    selected: 'direct/chatgpt/prof1/gpt-5',
                    onSelect: () => {},
                  });
                }""")
                pop_mask2 = page.locator('.mp-popover')
                await expect(pop_mask2.locator('.mp-unmask-btn')).to_have_attribute('aria-pressed', 'false')
                await expect(pop_mask2.locator('.mp-item[data-route="direct/chatgpt/prof1/gpt-5"] .mp-item-sub')).to_have_text('l***@gmail.com')
                # Set account alias keyed by profile id 'prof1' -> visible even while masked
                async with page.expect_response(lambda r: r.url.endswith('/api/preferences') and r.request.method == 'PATCH' and r.status == 200):
                    await page.evaluate("() => window.chatgptPlan.setAlias('prof1', '工作号')")
                await pop_mask2.locator('.mp-search').press('Escape')
                await page.evaluate("""() => {
                  window.weaverModelPicker.open({
                    anchor: document.querySelector('[data-seat-picker="0"]'),
                    routes: ['direct/chatgpt/prof1/gpt-5'],
                    selected: 'direct/chatgpt/prof1/gpt-5',
                    onSelect: () => {},
                  });
                }""")
                pop_alias = page.locator('.mp-popover')
                await expect(pop_alias.locator('.mp-item[data-route="direct/chatgpt/prof1/gpt-5"] .mp-item-sub')).to_have_text('工作号 · l***@gmail.com')
                prefs = await page.evaluate("() => fetch('/api/preferences').then(r => r.json())")
                assert prefs.get('chatgptAliases') == {'prof1': '工作号'}, f'unexpected chatgptAliases: {prefs.get("chatgptAliases")}'
                assert 'lian@gmail.com' not in json.dumps(prefs.get('chatgptAliases', {})), 'alias must never be keyed by email'
                await pop_alias.locator('.mp-search').press('Escape')

                print('PASS: model picker search, group jump, favorites persistence, keyboard select, seat reorder, unmask toggle, aliases, and 380px bounds')
                await browser.close()
        finally:
            await runner.cleanup()
            await gw_runner.cleanup()


if __name__ == '__main__':
    asyncio.run(main())
