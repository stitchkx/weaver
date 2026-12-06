"""Exercise startup recovery in Chromium against an isolated local service."""
import asyncio
import re
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from playwright.async_api import async_playwright, expect
from history_navigation_browser import service


async def main():
    model = 'codex/gpt-startup-fixture'
    attempts = {'models': 0, 'rooms': 0, 'session': 0}
    async def route_api(route):
        name = route.request.url.rsplit('/', 1)[1]
        attempts[name] += 1
        if name != 'session' and attempts[name] <= 2:
            await route.abort('connectionreset')
        else:
            await route.continue_()

    with TemporaryDirectory() as directory, patch('server.local.catalog', return_value=[model]), \
            patch('server.local.read_catalog', return_value=[model]), patch('server.local.check_latest', return_value=None):
        async with service(Path(directory)) as url, async_playwright() as pw:
            browser = await pw.chromium.launch(channel='chrome')
            try:
                page = await browser.new_page()
                await page.route(re.compile(r'/api/(models|rooms|session)$'), route_api)
                await page.goto(url)
                await expect(page.locator('#connection')).to_have_class('online', timeout=8000)
                assert attempts['session'] == 1, attempts
                await page.locator('#members').click()
                await page.locator('#seat-list select').first.select_option(model)
                await page.keyboard.press('Escape')
                await page.locator('#message').fill('Ready after transient startup error')
                await expect(page.locator('#send')).to_be_enabled()
            finally:
                await browser.close()
    print('PASS startup restored the authenticated connection with a single bootstrap')


async def single_failure(victim):
    model = 'codex/gpt-startup-fixture'
    reply = dict(choices=[dict(message=dict(content='Fixture reply [WAIT]'))],
                 usage=dict(prompt_tokens=3, completion_tokens=3))
    with (TemporaryDirectory() as directory, patch('server.local.catalog', return_value=[model]),
          patch('server.local.read_catalog', return_value=[model]), patch('server.local.check_latest', return_value=None),
          patch('server.local.gateway_json', return_value=reply) as gateway):
        async with service(Path(directory)) as url, async_playwright() as pw:
            browser = await pw.chromium.launch(channel='chrome')
            try:
                page = await browser.new_page()
                await page.goto(url)
                await expect(page.locator('#connection')).to_have_class('online')
                await page.locator('#members').click()
                await page.locator('#seat-list select').first.select_option(model)
                async with page.expect_response(lambda r: r.url.endswith('/api/preferences') and r.request.method == 'PATCH'):
                    await page.keyboard.press('Escape')
                attempts = 0

                async def fail_once(route):
                    nonlocal attempts
                    attempts += 1
                    if attempts == 1:
                        await route.abort('connectionreset')
                    else:
                        await route.continue_()

                await page.route('**/api/' + victim, fail_once)
                await page.reload()
                message = 'Recovered from ' + victim
                await page.locator('#message').fill(message)
                await expect(page.locator('#send')).to_be_enabled(timeout=8000)
                await page.locator('#send').click()
                await expect(page.locator('#timeline .human p')).to_have_text(message)
                await expect(page.locator('#timeline')).to_contain_text('Fixture reply')
                assert attempts >= 2, attempts
                assert gateway.call_count == 1, gateway.call_count
            finally:
                await browser.close()
    print(f'PASS recovered and sent after {victim}-only failure')


async def partial_catalog(case):
    model = 'codex/gpt-startup-fixture'
    direct = 'direct/fixture/other'
    reply = dict(choices=[dict(message=dict(content='Fixture reply [WAIT]'))],
                 usage=dict(prompt_tokens=3, completion_tokens=3))
    with (TemporaryDirectory() as directory, patch('server.local.catalog', return_value=[model]),
          patch('server.local.read_catalog', return_value=[model]), patch('server.local.check_latest', return_value=None),
          patch('server.local.gateway_json', return_value=reply) as gateway):
        async with service(Path(directory)) as url, async_playwright() as pw:
            browser = await pw.chromium.launch(channel='chrome')
            try:
                page = await browser.new_page()
                await page.goto(url)
                await expect(page.locator('#connection')).to_have_class('online')
                if case != 'unselected':
                    await page.locator('#members').click()
                    await page.locator('#seat-list select').first.select_option(model)
                    async with page.expect_response(lambda r: r.url.endswith('/api/preferences') and r.request.method == 'PATCH'):
                        await page.keyboard.press('Escape')
                await page.clock.install()
                attempts = []

                async def catalog(route):
                    attempts.append(await page.evaluate('Date.now()'))
                    routes = [direct, model] if case == 'partial' and len(attempts) > 1 else [direct]
                    await route.fulfill(json={'models': routes})

                await page.route('**/api/models', catalog)
                await page.reload()
                await expect(page.locator('#connection')).to_have_class('online')
                await page.locator('#message').fill('Recovered after partial catalog')
                await expect(page.locator('#send')).to_be_disabled()
                if case == 'partial':
                    await page.clock.fast_forward(1000)
                    await expect(page.locator('#send')).to_be_enabled(timeout=3000)
                    await page.locator('#send').click()
                    await expect(page.locator('#timeline .human p')).to_have_text('Recovered after partial catalog')
                    await expect(page.locator('#timeline')).to_contain_text('Fixture reply')
                    assert gateway.call_count == 1
                else:
                    for i, delay in enumerate([1000, 2000, 4000, 8000, 16000, 30000, 30000], 2):
                        if case == 'unselected':
                            await page.clock.fast_forward(delay)
                            continue
                        async with page.expect_response('**/api/models', timeout=3000) as response:
                            await page.clock.fast_forward(delay)
                        await (await response.value).finished()
                        # Let recovery consume the response before advancing time again.
                        await page.wait_for_function(f'models.length === 1 && recoveryDelay === {min(delay * 2, 30000)}')
                        assert len(attempts) == i, attempts
                        assert delay <= attempts[-1] - attempts[-2] <= delay + 1000, attempts
                    if case == 'unselected':
                        assert len(attempts) == 1, attempts
            finally:
                await browser.close()
    print(f'PASS catalog recovery: {case}; request timestamps: {attempts}')


if __name__ == '__main__':
    case = sys.argv[1] if len(sys.argv) > 1 else None
    asyncio.run(partial_catalog(case) if case in {'partial', 'backoff', 'unselected'}
                else single_failure(case) if case else main())
