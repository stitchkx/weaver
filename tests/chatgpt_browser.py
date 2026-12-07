"""UI check with an isolated app directory and a substitute authorization service."""
import asyncio
import socket
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from aiohttp import web
from playwright.async_api import async_playwright, expect
from browser_helper import launch_chromium

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.chatgpt import ChatGPT
from server.local import create_app


def fixture_signin(client, state, pid):
    state['active'] = pid
    state['profiles'][pid] = dict(client='fixture', subject='test-user', label='浏览器测试',
        grant=dict(access='synthetic', scopes=['chatgpt.tokens.use.direct'], expires=2**32), models=[])
    client.save(state)


async def main():
    with tempfile.TemporaryDirectory() as temp, socket.socket() as listener, \
         patch.object(ChatGPT, 'signin', fixture_signin), patch('server.local.catalog', return_value=[]), \
         patch('server.chatgpt_inference.models', return_value=['gpt-fixture']):
        listener.bind(('127.0.0.1', 0))
        authority = f'127.0.0.1:{listener.getsockname()[1]}'
        runner = web.AppRunner(create_app(authority, 'fixture', Path(temp)))
        await runner.setup()
        await web.SockSite(runner, listener).start()
        try:
            async with async_playwright() as pw:
                browser = await launch_chromium(pw)
                page = await browser.new_page()
                await page.goto('http://' + authority + '/#token=fixture')
                await page.locator('#settings').click()
                await page.locator('[data-category="providers"]').click()
                panel = page.locator('#chatgpt-plan')
                await page.locator('[data-catalog-key="chatgpt"]').click()
                await expect(panel.get_by_role('status')).to_have_text('尚未连接。')
                await panel.get_by_role('button', name='Continue with ChatGPT').click()
                await expect(panel.get_by_role('status')).to_contain_text('套餐模型 1 个')
                await expect(panel.locator('select option:checked')).to_have_text('浏览器测试')
                await panel.get_by_role('button', name='断开连接').click()
                await expect(panel.get_by_role('status')).to_have_text('尚未连接。')
                await browser.close()
        finally:
            await runner.cleanup()


if __name__ == '__main__':
    asyncio.run(main())
