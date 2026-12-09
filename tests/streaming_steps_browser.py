"""Browser regression for Round 4 Req 6: live SSE streaming growth, step timeline collapse, thinking block, and reduced-motion."""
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
    async def fake_models(_req):
        return web.json_response({'data': [{'id': 'deepseek/deepseek-chat'}]})

    async def fake_chat(req):
        body = await req.json()
        if body.get('stream'):
            resp = web.StreamResponse(status=200, headers={'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache'})
            await resp.prepare(req)
            chunks = [
                {'choices': [{'delta': {'reasoning_content': '逐步推理中'}}]},
                {'choices': [{'delta': {'content': '第一段'}}]},
                {'choices': [{'delta': {'content': '，第二段'}}]},
                {'choices': [{'delta': {'content': '，第三段'}}]},
                {'choices': [{'delta': {'content': '，第四段'}}]},
                {'choices': [{'delta': {'content': '，第五段完成。'}}]},
                {'choices': [], 'usage': {'prompt_tokens': 18, 'completion_tokens': 24}},
            ]
            for c in chunks:
                await resp.write(f"data: {json.dumps(c, ensure_ascii=False)}\n\n".encode('utf-8'))
                await asyncio.sleep(0.18)
            await resp.write(b"data: [DONE]\n\n")
            await resp.write_eof()
            return resp
        return web.json_response({
            'choices': [{'message': {'content': '第一段，第二段，第三段，第四段，第五段完成。'}}],
            'usage': {'prompt_tokens': 18, 'completion_tokens': 24},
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
        data_dir = Path(tmp) / 'data'
        data_dir.mkdir()
        (data_dir / 'appearance.json').write_text(json.dumps({
            'chatSeatCount': 1,
            'chatDiscussionRounds': 1,
            'seats': {'s1': {'model': 'deepseek/deepseek-chat'}},
        }), encoding='utf-8')
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(('127.0.0.1', 0))
        sock.listen(16)
        port = sock.getsockname()[1]
        authority = f'127.0.0.1:{port}'
        app = create_app(authority, 'fixture', data_dir)
        runner = web.AppRunner(app)
        await runner.setup()
        await web.SockSite(runner, sock).start()
        try:
            async with async_playwright() as pw:
                browser = await launch_chromium(pw)
                ctx = await browser.new_context(viewport={'width': 1280, 'height': 860}, reduced_motion='reduce')
                page = await ctx.new_page()
                await page.goto(f'http://{authority}/#token=fixture')
                await page.locator('#connection.online').wait_for(timeout=10000)

                await page.locator('#message').fill('请分五段流式回答')
                await page.locator('#send').click()

                # Observe live streaming bubble growing before completion
                live_text = page.locator('#chat-stream-text')
                await expect(live_text).to_contain_text('第一段', timeout=5000)
                mid_val = await live_text.inner_text()
                assert len(mid_val) < len('第一段，第二段，第三段，第四段，第五段完成。'), f'expected incremental growth, got {mid_val!r}'

                # Final bubble contains complete text + real thinking block
                await expect(page.locator('#timeline')).to_contain_text('第五段完成。', timeout=10000)
                think = page.locator('#timeline .thinking-block')
                await expect(think).to_have_count(1)
                await expect(think).to_contain_text('逐步推理中')

                # Step timeline auto-collapses on completion with summary "已完成 · 用时 ... · ... 步"
                step_details = page.locator('#chat-step-timeline details.step-timeline')
                await expect(step_details).to_be_visible()
                await expect(step_details).not_to_have_attribute('open', '')
                await expect(step_details.locator('summary')).to_contain_text('已完成 · 用时')
                await expect(step_details.locator('summary')).to_contain_text('步')

                await browser.close()
            print('PASS: 5-chunk SSE streaming growth, real thinking block, step timeline auto-collapse, and reduced-motion')
        finally:
            await runner.cleanup()
            await gw_runner.cleanup()


if __name__ == '__main__':
    asyncio.run(main())
