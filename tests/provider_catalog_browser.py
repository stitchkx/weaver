"""Browser regression for Round 3 Req 5: provider catalog overflow, brand icons, grouping, and added badge."""
import asyncio
from pathlib import Path
import socket
import tempfile

from aiohttp import web
from playwright.async_api import async_playwright

from server.local import create_app
from browser_helper import launch_chromium


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


async def run():
    with tempfile.TemporaryDirectory() as tmp:
        port = free_port()
        authority = f'127.0.0.1:{port}'
        app = create_app(authority, 'fixture', Path(tmp) / 'data')
        runner = web.AppRunner(app)
        await runner.setup()
        await web.TCPSite(runner, '127.0.0.1', port).start()
        try:
            async with async_playwright() as p:
                browser = await launch_chromium(p)
                context = await browser.new_context(viewport={'width': 1280, 'height': 860})
                page = await context.new_page()
                await page.goto(f'http://{authority}/#token=fixture')
                await page.locator('#connection.online').wait_for(timeout=10000)

                # Seed one configured OpenAI provider via API so we can test the "已添加" badge
                await page.evaluate("""async () => {
                  const res = await fetch('/api/providers', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({
                      name: 'OpenAI',
                      protocol: 'openai',
                      base_url: 'https://api.openai.com/v1',
                      models: ['gpt-4o-mini'],
                      enabled: true,
                      api_key: 'sk-test-catalog-1234',
                    }),
                  });
                  if (!res.ok) throw new Error('seed provider failed: ' + res.status);
                }""")

                await page.locator('#settings').click()
                await page.locator('[data-category="providers"]').click()
                await page.locator('.provider-catalog-card').first.wait_for(timeout=5000)

                # 1. Group order: 订阅登录 -> API 密钥 (国际 / 国内) -> 第三方中转
                group_titles = await page.locator('#provider-catalog .provider-group > h5').all_inner_texts()
                assert group_titles == ['订阅登录', 'API 密钥', '第三方中转'], f'unexpected group order: {group_titles}'
                sub_titles = await page.locator('#provider-catalog .provider-subgroup-title').all_inner_texts()
                assert sub_titles == ['国际', '国内'], f'unexpected API subgroup titles: {sub_titles}'

                # 2. Brand icons loaded via <img> (not inline <svg>) and complete
                icon_check = await page.evaluate("""async () => {
                  const imgs = [...document.querySelectorAll('#provider-catalog .brand-icon-img, #provider-list .brand-icon-img')];
                  await Promise.all(imgs.map(img => img.complete ? null : new Promise(r => { img.onload = r; img.onerror = r; })));
                  const inlineSvgs = document.querySelectorAll('#provider-catalog .brand-icon-wrap svg, #provider-list .brand-icon-wrap svg').length;
                  return {
                    count: imgs.length,
                    broken: imgs.filter(img => !img.complete || img.naturalWidth === 0).map(img => img.getAttribute('src')),
                    inlineSvgs,
                  };
                }""")
                assert icon_check['count'] >= 10, f'expected >=10 brand imgs, got {icon_check}'
                assert not icon_check['broken'], f'broken brand imgs: {icon_check["broken"]}'
                assert icon_check['inlineSvgs'] == 0, 'brand icons must not be inline SVGs'

                # 3. Overflow check across 380px, 1280px, 1920px and 100%/125%/150% UI scale
                for width, scale in [(380, '100'), (380, '150'), (1280, '100'), (1280, '125'), (1920, '150')]:
                    await page.set_viewport_size({'width': width, 'height': 860})
                    await page.evaluate(f"() => {{ document.documentElement.style.fontSize = '{int(scale)}%'; }}")
                    await page.wait_for_timeout(80)
                    overflow = await page.evaluate("""() => {
                      const issues = [];
                      for (const card of document.querySelectorAll('#provider-catalog .provider-catalog-card')) {
                        const rect = card.getBoundingClientRect();
                        if (card.scrollWidth > card.clientWidth + 1) {
                          issues.push({key: card.dataset.catalogKey, reason: 'card-scroll', sw: card.scrollWidth, cw: card.clientWidth});
                        }
                        const info = card.querySelector('.provider-catalog-info');
                        if (!info) {
                          issues.push({key: card.dataset.catalogKey, reason: 'missing-info'});
                          continue;
                        }
                        for (const el of info.querySelectorAll('strong, small')) {
                          const r = el.getBoundingClientRect();
                          if (r.right > rect.right + 1) {
                            issues.push({key: card.dataset.catalogKey, reason: 'child-overflow', text: el.textContent, er: r.right, cr: rect.right});
                          }
                          if (!el.getAttribute('title') || el.getAttribute('title') !== el.textContent) {
                            issues.push({key: card.dataset.catalogKey, reason: 'missing-title', text: el.textContent});
                          }
                        }
                      }
                      return issues;
                    }""")
                    assert not overflow, f'overflow at {width}px @ {scale}%: {overflow}'

                # 4. Already-configured OpenAI card shows "已添加" and opens modal dialog on click
                await page.set_viewport_size({'width': 1280, 'height': 860})
                await page.evaluate("() => { document.documentElement.style.fontSize = '100%'; }")
                openai_card = page.locator('#provider-catalog .provider-catalog-card[data-catalog-key="OpenAI"]')
                badge_text = await openai_card.locator('.provider-added-badge').inner_text()
                assert badge_text == '已添加', f'expected 已添加 badge, got {badge_text}'
                await openai_card.click()
                dlg = page.locator('dialog#provider-detail[open]')
                await dlg.wait_for(state='visible', timeout=5000)
                assert await page.locator('#provider-name').input_value() == 'OpenAI'
                assert await page.locator('#provider-delete').is_visible()

                # 5. Unsaved change confirm prompt: dismiss keeps modal open, accept closes and restores focus
                await page.locator('#provider-name').fill('OpenAI Edited')
                dismissed = []
                page.once('dialog', lambda d: (dismissed.append(d.message), asyncio.create_task(d.dismiss())))
                await page.keyboard.press('Escape')
                await page.wait_for_timeout(120)
                assert dismissed and '放弃修改' in dismissed[0], f'expected discard prompt, got {dismissed}'
                assert await dlg.is_visible(), 'modal should remain open after dismissing discard prompt'

                accepted = []
                page.once('dialog', lambda d: (accepted.append(d.message), asyncio.create_task(d.accept())))
                await page.keyboard.press('Escape')
                await dlg.wait_for(state='hidden', timeout=5000)
                assert accepted and '放弃修改' in accepted[0]

                # 6. Unified Magpie row in #provider-list opens modal detail and Esc restores focus
                assert await page.locator('#provider-list details').count() == 0, 'Magpie should not be a <details> block in list'
                magpie_chevron = page.locator('#provider-list .provider-row[data-provider-type="magpie"] .provider-chevron')
                await magpie_chevron.click()
                await dlg.wait_for(state='visible', timeout=5000)
                await page.locator('#magpie-detail').wait_for(state='visible', timeout=5000)
                await page.keyboard.press('Escape')
                await dlg.wait_for(state='hidden', timeout=5000)
                focused_aria = await page.evaluate("() => document.activeElement?.getAttribute('aria-label') || ''")
                assert 'Magpie' in focused_aria, f'expected focus restored to Magpie chevron, got {focused_aria!r}'

                # 7. ChatGPT catalog card opens ChatGPT modal without any fabricated quota percentage
                chatgpt_card = page.locator('#provider-catalog .provider-catalog-card[data-catalog-key="chatgpt"]')
                await chatgpt_card.click()
                await dlg.wait_for(state='visible', timeout=5000)
                await page.locator('#chatgpt-plan').wait_for(state='visible', timeout=5000)
                chatgpt_text = await page.locator('#chatgpt-plan').inner_text()
                assert '%' not in chatgpt_text, f'ChatGPT modal must not fabricate quota percentages: {chatgpt_text}'
                await page.keyboard.press('Escape')
                await dlg.wait_for(state='hidden', timeout=5000)

                await browser.close()
            print('PASS: provider catalog layout, brand icons, overflow, unified rows, and modal detail dialog')
        finally:
            await runner.cleanup()


if __name__ == '__main__':
    asyncio.run(run())
