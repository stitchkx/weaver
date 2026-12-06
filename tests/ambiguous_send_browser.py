"""A lost post response must keep its receipt across a local service restart."""
import asyncio
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from playwright.async_api import async_playwright, expect
from browser_helper import launch_chromium
from history_navigation_browser import service


async def main():
    assert os.name == 'nt', 'Requires persistent Windows draft storage'
    model = 'codex/gpt-receipt-test'
    post = re.compile(r'/api/rooms/[a-f0-9]+/post$')
    message = 'Fixture ambiguous submission'
    reply = {'choices': [{'message': {'content': 'Fixture reply [WAIT]'}}],
             'usage': {'prompt_tokens': 3, 'completion_tokens': 3}}
    ids = []
    with (TemporaryDirectory() as tmp, patch('server.local.catalog', return_value=[model]),
          patch('server.local.read_catalog', return_value=[model]),
          patch('server.local.check_latest', return_value=None),
          patch('server.local.gateway_json', return_value=reply) as gateway):
        async with async_playwright() as pw:
            browser = await launch_chromium(pw)
            try:
                async with service(Path(tmp)) as url:
                    page = await browser.new_page()
                    await page.goto(url)
                    await expect(page.locator('#connection')).to_have_class('online')
                    await page.locator('#members').click()
                    await page.locator('#seat-list select').first.select_option(model)
                    await page.keyboard.press('Escape')
                    async def drop(route):
                        ids.append(route.request.post_data_json['client_id'])
                        response = await route.fetch()
                        assert response.ok
                        await route.abort('connectionreset')
                    await page.route(post, drop)
                    await page.locator('#message').fill(message)
                    await page.locator('#send').click()
                    await expect(page.locator('#timeline')).to_contain_text('Fixture reply')
                    await expect(page.locator('#send')).to_be_enabled()
                    assert gateway.call_count == 1
                    await page.close()
                async with service(Path(tmp)) as url:
                    page = await browser.new_page()
                    await page.goto(url)
                    await page.get_by_role('button', name=message, exact=True).click()
                    await expect(page.locator('#message')).to_have_value(message)
                    async with page.expect_request(post) as sent:
                        await page.locator('#send').click()
                    ids.append((await sent.value).post_data_json['client_id'])
                    await expect(page.locator('#message')).to_have_value('')
                    assert ids[0] == ids[1], ids
                    assert gateway.call_count == 1, gateway.call_count
                    await expect(page.locator('#timeline .human')).to_have_count(1)
            finally:
                await browser.close()
    print('PASS persisted receipt and draft prevent an extra model call after restart')


if __name__ == '__main__':
    asyncio.run(main())
