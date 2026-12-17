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


async def check_resize(page, pop):
    await pop.evaluate('p => Promise.all(p.getAnimations().map(a => a.finished))')
    start = await pop.bounding_box()
    left = start['x'] > 240
    top = start['y'] > 100
    sign = -1 if left else 1
    vertical = -1 if top else 1

    async def drag(dx, dy):
        box = await pop.bounding_box()
        x = box['x'] + (3 if left else box['width'] - 3)
        y = box['y'] + ((3 if top else box['height'] - 3) if dy else box['height'] / 2)
        await page.mouse.move(x, y)
        await page.mouse.down()
        await page.mouse.move(x + dx * sign, y + dy * vertical, steps=6)
        await page.mouse.up()
        return await pop.bounding_box()

    wide = await drag(200, 0)
    assert wide and abs(wide['width'] - start['width'] - 200) <= 1, (start, wide)
    tall = await drag(40, 60)
    assert abs(tall['height'] - wide['height'] - 60) <= 1
    smaller = await drag(-60, -40)
    assert abs(smaller['width'] - wide['width'] + 20) <= 1
    assert abs(smaller['height'] - tall['height'] + 40) <= 1
    print('PASS resize', start, wide, tall, smaller)


async def main():
    gw_models = [
        {'id': 'deepseek/deepseek-chat'},
        {'id': 'google/gemini-2.5-pro'},
        {'id': 'qwen-cn/qwen-max'},
    ]

    async def fake_models(_request):
        return web.json_response({'data': list(gw_models)})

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

                await check_resize(page, pop)
                await page.keyboard.press('Escape')
                await page.locator('[data-seat-picker="0"]').click()
                await expect(pop).to_be_visible()
                await pop.evaluate('p => Promise.all(p.getAnimations().map(a => a.finished))')
                assert (await pop.bounding_box())['width'] >= 600
                await pop.locator('.mp-w').dblclick()
                assert (await pop.bounding_box())['width'] == 440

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

                # Req 4: fixed footer rows "刷新模型" & "编辑模型…", in-place refresh, per-group error, keyboard trigger
                dead_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                dead_sock.bind(('127.0.0.1', 0))
                dead_port = dead_sock.getsockname()[1]
                dead_sock.close()
                broken_id = await page.evaluate(f"""async () => {{
                  const res = await fetch('/api/providers', {{
                    method: 'POST',
                    headers: {{'Content-Type': 'application/json'}},
                    body: JSON.stringify({{
                      name: 'BrokenProv',
                      protocol: 'openai',
                      base_url: 'http://127.0.0.1:{dead_port}/v1',
                      models: ['broken-model-1'],
                      enabled: true,
                      api_key: 'sk-broken-test',
                    }}),
                  }});
                  const data = await res.json();
                  await providerSettings.refresh();
                  return (data.provider && data.provider.id) || data.id;
                }}""")
                await page.locator('[data-seat-picker="0"]').click()
                pop_r4 = page.locator('.mp-popover')
                await expect(pop_r4).to_be_visible()
                await expect(pop_r4.locator('[data-mp-action="refresh"]')).to_contain_text('刷新模型')
                await expect(pop_r4.locator('[data-mp-action="edit"]')).to_contain_text('编辑模型')

                # Gateway adds a new model; click "刷新模型" -> new model appears in-place, BrokenProv group shows error
                gw_models.append({'id': 'codex/gpt-5-fresh'})
                gw_models.append({'id': 'future-provider/lab/model@1m'})
                long_id = 'cursor/claude-opus-example@300k'
                gw_models.append({'id': long_id})
                await pop_r4.locator('[data-mp-action="refresh"]').click()
                await expect(pop_r4.locator('.mp-item[data-route="codex/gpt-5-fresh"]')).to_be_visible(timeout=8000)
                await expect(pop_r4.locator('.mp-item[data-route="future-provider/lab/model@1m"]')).to_be_visible()
                label = pop_r4.locator(f'.mp-item[data-route="{long_id}"] .mp-item-name')
                await expect(label).to_have_attribute('title', long_id)
                await check_resize(page, pop_r4)
                assert await label.evaluate('el => el.scrollWidth <= el.clientWidth')
                broken_header = pop_r4.locator(f'.mp-group-title[data-group-id="provider:{broken_id}"] .mp-group-err')
                await expect(broken_header).to_contain_text('刷新失败')
                assert await pop_r4.locator('.mp-group-title[data-group-id="magpie"] .mp-group-err').count() == 0

                # Keyboard: ArrowUp from first item wraps to "编辑模型…", Enter closes picker & opens Providers tab
                await pop_r4.locator('.mp-search').focus()
                await pop_r4.locator('.mp-search').press('ArrowUp')
                await expect(pop_r4.locator('[data-mp-action="edit"]')).to_have_class('mp-footer-btn is-focused')
                await pop_r4.locator('.mp-search').press('Enter')
                await expect(pop_r4).to_have_count(0)
                await expect(page.locator('#settings-providers')).to_be_visible()

                print('PASS: model picker search, group jump, favorites, keyboard, unmask, aliases, refresh/edit footer, and 380px bounds')
                await browser.close()
        finally:
            await runner.cleanup()
            await gw_runner.cleanup()


if __name__ == '__main__':
    asyncio.run(main())
