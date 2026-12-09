"""Exercise startup recovery in Chromium against an isolated local service."""
import asyncio
import re
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from playwright.async_api import async_playwright, expect
from browser_helper import launch_chromium, safe_reload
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
            browser = await launch_chromium(pw)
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
            browser = await launch_chromium(pw)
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
                await safe_reload(page)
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
            browser = await launch_chromium(pw)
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
                await safe_reload(page)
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
                    for i, delay in enumerate([1000, 2000, 4000, 8000, 16000, 30000], 2):
                        if case == 'unselected':
                            await page.clock.fast_forward(delay)
                            continue
                        async with page.expect_response('**/api/models', timeout=3000) as response:
                            await page.clock.fast_forward(delay)
                        await (await response.value).finished()
                        expected_delay = min(delay * 2, 30000)
                        await page.wait_for_function(f'models.length === 1 && recoveryDelay === {expected_delay}')
                        assert len(attempts) == i, attempts
                        assert delay <= attempts[-1] - attempts[-2] <= delay + 1000, attempts
                    if case == 'unselected':
                        assert len(attempts) == 1, attempts
                    else:
                        # After 6 consecutive identical 200 responses, background polling must stop.
                        await page.wait_for_function('recoveryTimer === null')
                        await page.clock.fast_forward(300000)
                        assert len(attempts) == 7, f'Expected polling to stop after 6 retries, got {len(attempts)}: {attempts}'
                        # Opening settings restarts recovery and fetches /api/models immediately.
                        recover_now = True
                        async def catalog_recover(route):
                            attempts.append(await page.evaluate('Date.now()'))
                            routes = [direct, model] if recover_now else [direct]
                            await route.fulfill(json={'models': routes})
                        await page.unroute('**/api/models', catalog)
                        await page.route('**/api/models', catalog_recover)
                        async with page.expect_response('**/api/models', timeout=3000) as response:
                            await page.locator('#members').click()
                        await (await response.value).finished()
                        await page.keyboard.press('Escape')
                        await expect(page.locator('#send')).to_be_enabled(timeout=3000)
                        assert len(attempts) == 8, attempts
            finally:
                await browser.close()
    print(f'PASS catalog recovery: {case}; request timestamps: {attempts}')


async def f2_stop_and_resume_cases():
    direct_present = 'direct/fixture/present'
    direct_missing = 'direct/fixture/missing'
    magpie_missing = 'codex/gpt-f2-missing'
    magpie_other = 'codex/gpt-f2-other'
    with (TemporaryDirectory() as directory,
          patch('server.local.catalog', return_value=[magpie_missing]),
          patch('server.local.read_catalog', return_value=[magpie_missing]),
          patch('server.local.check_latest', return_value=None)):
        root = Path(directory)
        async with async_playwright() as pw:
            browser = await launch_chromium(pw)
            try:
                # 1. Missing only a direct/ route with HTTP 200 catalog must not poll in background.
                (root / 'direct').mkdir()
                async with service(root / 'direct') as url:
                    page = await browser.new_page()
                    await page.goto(url)
                    await expect(page.locator('#connection')).to_have_class('online')
                    await page.evaluate(
                        '''route => fetch('/api/preferences', {method:'PATCH', headers:{'Content-Type':'application/json'},
                        body:JSON.stringify({seats:{s1:{model:route}}})})''',
                        direct_missing,
                    )
                    await page.clock.install()
                    direct_attempts = []

                    async def direct_catalog(route):
                        direct_attempts.append(await page.evaluate('Date.now()'))
                        await route.fulfill(json={'models': [direct_present]})

                    await page.route('**/api/models', direct_catalog)
                    await safe_reload(page)
                    await expect(page.locator('#connection')).to_have_class('online')
                    await page.wait_for_function('prefsReady && recoveryTimer === null')
                    await page.clock.fast_forward(300000)
                    assert len(direct_attempts) == 1, f'direct-only missing should not poll: {direct_attempts}'
                    await page.close()

                # 2. Catalog content change resets the 6-retry stable counter; throttled visibilitychange recovers.
                (root / 'change').mkdir()
                async with service(root / 'change') as url:
                    page = await browser.new_page()
                    await page.goto(url)
                    await expect(page.locator('#connection')).to_have_class('online')
                    await page.evaluate(
                        '''route => fetch('/api/preferences', {method:'PATCH', headers:{'Content-Type':'application/json'},
                        body:JSON.stringify({seats:{s1:{model:route}}})})''',
                        magpie_missing,
                    )
                    await page.clock.install()
                    change_attempts = []
                    restore_on_visible = False

                    async def changing_catalog(route):
                        change_attempts.append(await page.evaluate('Date.now()'))
                        if restore_on_visible:
                            routes = [direct_present, magpie_missing]
                        elif len(change_attempts) >= 3:
                            routes = [direct_present, magpie_other]
                        else:
                            routes = [direct_present]
                        await route.fulfill(json={'models': routes})

                    await page.route('**/api/models', changing_catalog)
                    await safe_reload(page)
                    await expect(page.locator('#connection')).to_have_class('online')
                    # Initial (1: [direct]), retry 1 (2: [direct], stable=1), retry 2 (3: [direct, other], reset stable=0),
                    # then 6 identical retries (4..9) before stopping.
                    for expected_count, delay in enumerate([1000, 2000, 4000, 8000, 16000, 30000, 30000, 30000], 2):
                        async with page.expect_response('**/api/models', timeout=3000) as response:
                            await page.clock.fast_forward(delay)
                        await (await response.value).finished()
                        assert len(change_attempts) == expected_count, change_attempts
                    await page.wait_for_function('recoveryTimer === null')
                    await page.clock.fast_forward(10000)
                    # < 30s since last fetch: visibilitychange must be throttled.
                    await page.evaluate('''() => {
                        Object.defineProperty(document, 'hidden', {configurable: true, get: () => false});
                        document.dispatchEvent(new Event('visibilitychange'));
                    }''')
                    assert len(change_attempts) == 9, f'visibilitychange was not throttled: {change_attempts}'
                    # Advance past 30s throttle and dispatch visibilitychange -> must re-fetch and recover.
                    restore_on_visible = True
                    await page.clock.fast_forward(25000)
                    async with page.expect_response('**/api/models', timeout=3000) as response:
                        await page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
                    await (await response.value).finished()
                    await page.locator('#message').fill('Recovered via visibilitychange')
                    await expect(page.locator('#send')).to_be_enabled(timeout=3000)
                    assert len(change_attempts) == 10, change_attempts
                    await page.close()

                # 3. Failing /api/models backs off up to 300s and stops after bounded retries.
                (root / 'fail').mkdir()
                async with service(root / 'fail') as url:
                    page = await browser.new_page()
                    await page.goto(url)
                    await expect(page.locator('#connection')).to_have_class('online')
                    await page.clock.install()
                    fail_attempts = []

                    async def failing_catalog(route):
                        fail_attempts.append(await page.evaluate('Date.now()'))
                        await route.fulfill(status=502, json={'error': 'Synthetic catalog failure'})

                    await page.route('**/api/models', failing_catalog)
                    await safe_reload(page)
                    await expect(page.locator('#connection')).to_have_class('online')
                    fail_delays = [1000, 2000, 4000, 8000, 16000, 32000, 64000, 128000, 256000, 300000]
                    for expected_count, delay in enumerate(fail_delays, 2):
                        async with page.expect_response('**/api/models', timeout=3000) as response:
                            await page.clock.fast_forward(delay)
                        await (await response.value).finished()
                        assert len(fail_attempts) == expected_count, fail_attempts
                        assert delay <= fail_attempts[-1] - fail_attempts[-2] <= delay + 1000, fail_attempts
                    await page.wait_for_function('recoveryTimer === null')
                    await page.clock.fast_forward(600000)
                    assert len(fail_attempts) == 11, f'Expected failure backoff to stop after 10 retries: {fail_attempts}'
                    await page.close()

                # 4. Desktop Alt-Tab window focus event reuses the same >=30s throttle and recovers.
                (root / 'focus').mkdir()
                async with service(root / 'focus') as url:
                    page = await browser.new_page()
                    await page.goto(url)
                    await expect(page.locator('#connection')).to_have_class('online')
                    await page.evaluate(
                        '''route => fetch('/api/preferences', {method:'PATCH', headers:{'Content-Type':'application/json'},
                        body:JSON.stringify({seats:{s1:{model:route}}})})''',
                        magpie_missing,
                    )
                    await page.clock.install()
                    focus_attempts = []
                    restore_on_focus = False

                    async def focus_catalog(route):
                        focus_attempts.append(await page.evaluate('Date.now()'))
                        routes = [direct_present, magpie_missing] if restore_on_focus else [direct_present]
                        await route.fulfill(json={'models': routes})

                    await page.route('**/api/models', focus_catalog)
                    await safe_reload(page)
                    await expect(page.locator('#connection')).to_have_class('online')
                    for expected_count, delay in enumerate([1000, 2000, 4000, 8000, 16000, 30000], 2):
                        async with page.expect_response('**/api/models', timeout=3000) as response:
                            await page.clock.fast_forward(delay)
                        await (await response.value).finished()
                        assert len(focus_attempts) == expected_count, focus_attempts
                    await page.wait_for_function('recoveryTimer === null')
                    await page.clock.fast_forward(10000)
                    # < 30s since last fetch: window focus must be throttled.
                    await page.evaluate("window.dispatchEvent(new Event('focus'))")
                    assert len(focus_attempts) == 7, f'window focus was not throttled: {focus_attempts}'
                    # Advance past 30s throttle and dispatch window focus -> must re-fetch and recover.
                    restore_on_focus = True
                    await page.clock.fast_forward(25000)
                    async with page.expect_response('**/api/models', timeout=3000) as response:
                        await page.evaluate("window.dispatchEvent(new Event('focus'))")
                    await (await response.value).finished()
                    await page.locator('#message').fill('Recovered via window focus')
                    await expect(page.locator('#send')).to_be_enabled(timeout=3000)
                    assert len(focus_attempts) == 8, focus_attempts
                    await page.close()
            finally:
                await browser.close()
    print('PASS F2 direct-only no-poll, catalog-change reset, throttled visibilitychange/focus, and 300s failure stop')


if __name__ == '__main__':
    case = sys.argv[1] if len(sys.argv) > 1 else None
    if case == 'backoff':
        async def run_backoff():
            await partial_catalog('backoff')
            await f2_stop_and_resume_cases()
        asyncio.run(run_backoff())
    elif case == 'f2':
        asyncio.run(f2_stop_and_resume_cases())
    elif case in {'partial', 'unselected'}:
        asyncio.run(partial_catalog(case))
    elif case:
        asyncio.run(single_failure(case))
    else:
        asyncio.run(main())
