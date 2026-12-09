"""Browser regression for Round 3 Req 2: web research toggle, mocked weather lookup, and UI query record."""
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
from server.work_files import WorkspaceFiles


async def main():
    def fake_fetch(url, **_kw):
        if 'zh.wikipedia.org/w/api.php' in url and 'list=search' in url:
            return {
                'url': url, 'status': 200, 'content_type': 'application/json',
                'raw_text': json.dumps({'query': {'search': [{'title': '张衡'}]}}),
                'text': '', 'truncated': False, 'fetched_at': '2026-12-09T00:00:00+00:00',
            }
        if 'zh.wikipedia.org/w/api.php' in url and 'prop=extracts' in url:
            return {
                'url': url, 'status': 200, 'content_type': 'application/json',
                'raw_text': json.dumps({'query': {'pages': {'1': {'title': '张衡', 'extract': '张衡（78年—139年），东汉天文学家，发明浑天仪与候风地动仪。'}}}}),
                'text': '', 'truncated': False, 'fetched_at': '2026-12-09T00:00:00+00:00',
            }
        if 'geocoding-api.open-meteo.com' in url:
            return {
                'url': url, 'status': 200, 'content_type': 'application/json',
                'raw_text': json.dumps({'results': [{'name': '北京', 'latitude': 39.904, 'longitude': 116.407}]}),
                'text': '', 'truncated': False, 'fetched_at': '2026-12-08T00:00:00+00:00',
            }
        return {
            'url': url, 'status': 200, 'content_type': 'application/json',
            'raw_text': json.dumps({'daily': {
                'time': ['2026-12-05', '2026-12-06', '2026-12-07', '2026-12-08'],
                'weather_code': [0, 1, 2, 0],
                'temperature_2m_min': [-4.0, -3.5, -5.0, -4.2],
                'temperature_2m_max': [5.0, 6.2, 4.1, 5.5],
                'precipitation_sum': [0.0, 0.0, 0.2, 0.0],
            }}),
            'text': '', 'truncated': False, 'fetched_at': '2026-12-08T00:00:00+00:00',
        }

    async def fake_models(_req):
        return web.json_response({'data': [
            {'id': 'deepseek/deepseek-chat'},
            {'id': 'google/gemini-2.5-pro'},
            {'id': 'qwen-cn/qwen-max'},
        ]})

    chat_member_prompts = []

    async def fake_chat(req):
        body = await req.json()
        sys_msg = body['messages'][0]['content']
        user_msg = body['messages'][-1]['content']
        if 'web and weather lookup queries' in sys_msg:
            if '张衡' in user_msg:
                return web.json_response({
                    'choices': [{'message': {'content': json.dumps({'weather': [], 'queries': ['张衡']})}}],
                    'usage': {'prompt_tokens': 10, 'completion_tokens': 10},
                })
            return web.json_response({
                'choices': [{'message': {'content': json.dumps({
                    'weather': [{'place': '北京', 'start': '2026-12-05', 'end': '2026-12-08'}],
                    'queries': [],
                })}}],
                'usage': {'prompt_tokens': 10, 'completion_tokens': 10},
            })
        if '"files": [' in user_msg:
            return web.json_response({
                'choices': [{'message': {'content': json.dumps({'paths': []})}}],
                'usage': {'prompt_tokens': 10, 'completion_tokens': 5},
            })
        all_user_msgs = [m.get('content', '') for m in body.get('messages', []) if m.get('role') == 'user']
        all_user_text = '\n'.join(all_user_msgs)
        # Work mode JSON reply vs Chat mode plain reply
        if 'Return one JSON object' in sys_msg or '"task":' in user_msg:
            assert '2026-12-05' not in sys_msg and '6.2' not in sys_msg, f'weather body leaked into work system prompt: {sys_msg[:300]}'
            assert '【联网资料·开始】' in all_user_text and '2026-12-05' in all_user_text and '6.2' in all_user_text, f'weather data missing in bounded user msg: {all_user_text[:400]}'
            return web.json_response({
                'choices': [{'message': {'content': json.dumps({
                    'summary': '已根据北京 12 月 5–8 日天气（最高 6.2°C）生成 Excel 表格。',
                    'changes': [{'path': 'beijing-weather.xlsx', 'text': 'Date,Low,High\n2026-12-05,-4.0,5.0\n2026-12-06,-3.5,6.2\n'}],
                })}}],
                'usage': {'prompt_tokens': 25, 'completion_tokens': 20},
            })
        chat_member_prompts.append((sys_msg, all_user_text))
        if '张衡' in all_user_text:
            return web.json_response({
                'choices': [{'message': {'content': '据维基百科资料，张衡（78年—139年）是东汉天文学家。'}}],
                'usage': {'prompt_tokens': 20, 'completion_tokens': 12},
            })
        return web.json_response({
            'choices': [{'message': {'content': '对话成员已收到北京天气 6.2°C 资料。'}}],
            'usage': {'prompt_tokens': 20, 'completion_tokens': 12},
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

    with tempfile.TemporaryDirectory() as tmp, \
            patch('server.local.GATEWAY', ('127.0.0.1', gw_port)), \
            patch('server.web_research.safe_fetch', side_effect=fake_fetch):
        ws_dir = Path(tmp).resolve() / 'ws'
        ws_dir.mkdir()
        (ws_dir / 'readme.txt').write_text('weather workspace\n', encoding='utf-8')
        data_dir = Path(tmp) / 'data'
        data_dir.mkdir()
        (data_dir / 'appearance.json').write_text(json.dumps({
            'seats': {
                's1': {'model': 'deepseek/deepseek-chat'},
                's2': {'model': 'google/gemini-2.5-pro'},
                's3': {'model': 'qwen-cn/qwen-max'},
            },
            'chatDiscussionRounds': 1,
        }), encoding='utf-8')
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(('127.0.0.1', 0))
        sock.listen(16)
        port = sock.getsockname()[1]
        authority = f'127.0.0.1:{port}'
        app = create_app(authority, 'fixture', data_dir, startup_workspace=WorkspaceFiles(ws_dir))
        runner = web.AppRunner(app)
        await runner.setup()
        await web.SockSite(runner, sock).start()
        try:
            async with async_playwright() as pw:
                browser = await launch_chromium(pw)
                page = await browser.new_page(viewport={'width': 1280, 'height': 860})
                await page.goto(f'http://{authority}/#token=fixture')
                await page.locator('#connection.online').wait_for(timeout=10000)

                await page.get_by_role('button', name='工作', exact=True).click()
                trust_btn = page.locator('#work-trust-confirm')
                await trust_btn.wait_for(state='visible', timeout=5000)
                await trust_btn.click()
                await expect(page.locator('#work-trust-dialog')).not_to_be_visible()

                # Select a model
                await page.locator('#work-members').click()
                cb = page.locator('#work-routes input[type="checkbox"]').first
                if not await cb.is_checked():
                    await cb.check()
                await page.keyboard.press('Escape')

                # Turn on 🌐 联网 toggle -> hint appears
                web_btn = page.locator('#work-web-search')
                await expect(web_btn).to_have_attribute('aria-pressed', 'false')
                await web_btn.click()
                await expect(web_btn).to_have_attribute('aria-pressed', 'true')
                await expect(page.locator('#work-web-hint')).to_be_visible()

                # Send weather Excel request
                await page.locator('#work-task').fill('北京 12 月 5–8 日天气做成 Excel')
                await page.locator('#work-run').click()

                # Verify research banner and member proposal containing weather data
                await expect(page.locator('#work-web-research')).to_be_visible(timeout=10000)
                await expect(page.locator('#work-web-research')).to_contain_text('已联网查询：搜索词 ×1、网页 ×1')
                await expect(page.locator('#work-agents')).to_contain_text('6.2°C', timeout=10000)

                # Switch to chat mode: verify no-provider card appears, then ask historical figure (Wikipedia)
                await page.locator('#mode-chat').click()
                chat_web_btn = page.locator('#chat-web-search')
                await expect(chat_web_btn).to_be_visible()
                await chat_web_btn.click()
                await expect(chat_web_btn).to_have_attribute('aria-pressed', 'true')
                await expect(page.locator('#chat-web-card')).to_be_visible()
                await expect(page.locator('#chat-web-card')).to_contain_text('天气、维基百科、你贴的链接')
                await page.locator('#message').fill('介绍一下张衡')
                await expect(page.locator('#send')).to_be_enabled(timeout=5000)
                await page.locator('#send').click()
                await expect(page.locator('#timeline')).to_contain_text('张衡（78年—139年）', timeout=10000)
                await expect(page.locator('#chat-web-research')).to_be_visible()
                await expect(page.locator('#chat-web-research')).to_contain_text('已联网查询：维基百科 ×1')
                assert len(chat_member_prompts) >= 1, 'expected at least 1 chat member call'
                first_sys, first_users = chat_member_prompts[0]
                assert '织雀已经替你联网查询' in first_sys and '78年—139年' not in first_sys, (
                    f'chat system prompt should have brief notice only: {first_sys[:300]}'
                )
                assert '【联网资料·开始】' in first_users and '张衡' in first_users and '【联网资料·结束】' in first_users, (
                    f'first chat member missing bounded wiki data in user msg: {first_users[:300]}'
                )

                # H1: Verify streaming follow-up reset clears bubble and never shows 需要查询 in live stream
                await page.evaluate("""() => {
                    window.__h1SeenMarker = false;
                    window.__h1SawResetNote = false;
                    const live = document.getElementById('chat-stream-live');
                    const txt = document.getElementById('chat-stream-text');
                    const note = document.getElementById('chat-stream-note');
                    const obs = new MutationObserver(() => {
                        if (txt && txt.textContent.includes('需要查询')) window.__h1SeenMarker = true;
                        if (note && !note.hidden && note.textContent.includes('正在补充查询')) window.__h1SawResetNote = true;
                    });
                    if (live) obs.observe(live, {childList: true, subtree: true, characterData: true, attributes: true});
                    handleChatLiveEvent({id: selected, stream: {seat_id: 's1', label: 'deepseek/deepseek-chat', delta: '初稿内容'}});
                    handleChatLiveEvent({id: selected, stream: {seat_id: 's1', label: 'deepseek/deepseek-chat', reset: true, note: '正在补充查询…'}});
                    window.__h1SawResetNote = Boolean(note && !note.hidden && note.textContent.includes('正在补充查询'));
                    window.__h1AfterResetText = txt ? txt.textContent : 'MISSING';
                    handleChatLiveEvent({id: selected, stream: {seat_id: 's1', label: 'deepseek/deepseek-chat', delta: '第二版回答'}});
                    window.__h1SecondText = txt ? txt.textContent : 'MISSING';
                    handleChatLiveEvent({id: selected, stream: {seat_id: 's1', done: true}});
                }""")
                h1_res = await page.evaluate("""() => ({
                    seenMarker: window.__h1SeenMarker,
                    sawResetNote: window.__h1SawResetNote,
                    afterResetText: window.__h1AfterResetText,
                    secondText: window.__h1SecondText,
                })""")
                assert not h1_res['seenMarker'], h1_res
                assert h1_res['sawResetNote'], h1_res
                assert h1_res['afterResetText'] == '', h1_res
                assert h1_res['secondText'] == '第二版回答', h1_res

                await browser.close()
            print('PASS: web research toggle, mocked Open-Meteo weather lookup (work + chat first member), and query record UI')
        finally:
            await runner.cleanup()
            await gw_runner.cleanup()


if __name__ == '__main__':
    asyncio.run(main())
