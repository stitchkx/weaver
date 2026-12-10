"""Check computed CSS motion on the real frontend under both motion controls."""
import asyncio
import socket
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from aiohttp import web
from playwright.async_api import async_playwright, expect

from browser_helper import launch_chromium

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.local import create_app


async def check_motion(page, disabled):
    styles = await page.evaluate('''() => {
      const selectors = ['.message', '.step-item', '#scroll', '#work-scroll',
        '#work-tree-pane', '#sidebar', '#send', '#work-approval-panel', '.mp-popover'];
      const result = Object.fromEntries(selectors.map(selector => {
        const style = getComputedStyle(document.querySelector(selector));
        return [selector, [style.animationName, style.transitionProperty]];
      }));
      const backdrop = getComputedStyle(document.querySelector('#work-approval-panel'), '::backdrop');
      result.backdrop = [backdrop.animationName, backdrop.transitionProperty];
      return result;
    }''')
    if disabled:
        assert all(value == ['none', 'none'] for value in styles.values()), styles
    else:
        assert styles['.message'][0] == 'arrive', styles
        for selector in ('.step-item', '#scroll', '#work-scroll'):
            assert styles[selector][0] == 'content-enter', styles
        for selector in ('#work-approval-panel', '.mp-popover'):
            assert styles[selector][0] == 'panel-enter', styles
        assert styles['backdrop'][0] == 'backdrop-enter', styles
        for selector in ('#work-tree-pane', '#sidebar'):
            assert 'transform' in styles[selector][1], styles
        assert 'scale' in styles['#send'][1], styles


async def main():
    with TemporaryDirectory() as tmp, socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        authority = f'127.0.0.1:{listener.getsockname()[1]}'
        runner = web.AppRunner(create_app(authority, 'fixture', Path(tmp)))
        await runner.setup()
        await web.SockSite(runner, listener).start()
        try:
            async with async_playwright() as playwright:
                browser = await launch_chromium(playwright)
                page = await browser.new_page(viewport={'width': 380, 'height': 850}, reduced_motion='no-preference')
                await page.goto(f'http://{authority}/#token=fixture')
                await expect(page.locator('#connection')).to_have_class('online')
                await page.locator('#mode-work').click()
                await page.locator('#work-approval').click()
                await expect(page.locator('#work-approval-panel:popover-open')).to_be_visible()
                # Neutral nodes let us check CSS without model calls or provider credentials.
                await page.evaluate('''() => {
                  for (const name of ['message', 'step-item', 'mp-popover']) {
                    const node = document.createElement('div');
                    node.className = name;
                    document.body.append(node);
                  }
                  document.querySelector('#send').disabled = false;
                  document.documentElement.dataset.uiAnimations = 'true';
                }''')
                await check_motion(page, disabled=False)
                step_motion = await page.evaluate('''async () => {
                  const host = document.createElement('div');
                  document.body.append(host);
                  const controller = window.weaverStepTimeline.createController(host);
                  const first = { id: 'one', state: 'running', text: '一' };
                  controller.upsert(first);
                  const original = host.querySelector('.step-item');
                  const entry = row => row.getAnimations().find(a => a.animationName === 'content-enter');
                  await entry(original).finished;
                  controller.upsert({ ...first, text: '二' });
                  const repeatedOnUpdate = Boolean(entry(original));
                  controller.upsert({ id: 'two', state: 'running', text: '三' });
                  const rows = host.querySelectorAll('.step-item');
                  const result = [rows.length, rows[0] === original, repeatedOnUpdate,
                    Boolean(entry(original)), Boolean(entry(rows[1]))];
                  controller.clear();
                  host.remove();
                  return result;
                }''')
                assert step_motion == [2, True, False, False, True], step_motion
                await page.evaluate("document.documentElement.dataset.uiAnimations = 'false'")
                await check_motion(page, disabled=True)
                await page.evaluate("document.documentElement.dataset.uiAnimations = 'true'")
                await page.emulate_media(reduced_motion='reduce')
                await check_motion(page, disabled=True)
                await page.locator('#work-title').click()
                await expect(page.locator('#work-approval-panel')).to_be_hidden()
                await browser.close()
        finally:
            await runner.cleanup()
    print('PASS CSS motion enabled, disabled by preference, and disabled by reduced motion')


if __name__ == '__main__':
    asyncio.run(main())
