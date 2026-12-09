"""Browser test for Round 4 Req 3: work message actions, export, fork, @member, highlights, and C7 thread usage."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestServer
from playwright.async_api import async_playwright, expect

from server.local import create_app
from tests.browser_helper import launch_chromium


async def main():
    models = ['codex/gpt-first', 'codex/gpt-second']
    gw_called_models = []

    async def gw_models(_request):
        return web.json_response({'data': [{'id': m} for m in models]})

    async def gw_chat(request):
        body = await request.json()
        model = body.get('model', models[0])
        gw_called_models.append(model)
        msgs = body.get('messages') or []
        sys_txt = str(msgs[0].get('content', '')) if msgs else ''
        if 'synthesis' in sys_txt.lower() or '汇总' in sys_txt or 'shared conclusion' in sys_txt.lower():
            content = json.dumps({'summary': '【总结】这是最终共同结论。【/总结】', 'changes': []}, ensure_ascii=False)
        else:
            content = json.dumps({
                'summary': f'【总结】{model} 给出的结构化分析。【/总结】\n\n详细说明来自 {model}。',
                'changes': [{'path': 'readme.md', 'text': f'Updated by {model}\n'}],
            }, ensure_ascii=False)
        return web.json_response({
            'choices': [{'message': {'content': content}}],
            'usage': {'prompt_tokens': 110, 'completion_tokens': 40},
        })

    gw_app = web.Application()
    gw_app.router.add_get('/v1/models', gw_models)
    gw_app.router.add_post('/v1/chat/completions', gw_chat)
    gw_server = TestServer(gw_app)
    await gw_server.start_server()

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td).resolve()
        data_dir = tmp / 'data'
        data_dir.mkdir()
        proj = tmp / 'ParityProject'
        proj.mkdir()
        (proj / 'readme.md').write_text('ORIGINAL_BODY_FOR_PARITY\n', encoding='utf-8')

        import os, socket
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(('127.0.0.1', 0))
        sock.listen(16)
        port = sock.getsockname()[1]
        authority = f'127.0.0.1:{port}'
        url = f'http://{authority}/#token=fixture'

        with patch.dict(os.environ, {'ROUNDTABLE_MAGPIE_PORT': str(gw_server.port)}), \
             patch('server.work_picker.pick_directory', return_value=str(proj)):
            app = create_app(authority, 'fixture', data_dir)
            runner = web.AppRunner(app)
            await runner.setup()
            await web.SockSite(runner, sock).start()
            try:
                async with async_playwright() as p:
                    browser = await launch_chromium(p)
                    context = await browser.new_context(viewport={'width': 1280, 'height': 840})
                    page = await context.new_page()
                    await page.goto(url)
                    await page.locator('#connection.online').wait_for(timeout=10000)

                    # Enable redaction via preferences API so we verify work redaction badge too
                    await page.evaluate("() => json('/api/preferences', {redaction: {enabled: true}}, 'PATCH')")
                    await page.reload()
                    await page.locator('#connection.online').wait_for(timeout=10000)

                    await page.locator('#mode-work').click()
                    await expect(page.locator('#work-redaction-badge')).to_be_visible()

                    await page.locator('#work-get-started').click()
                    trust_btn = page.locator('#work-trust-confirm')
                    await trust_btn.wait_for(state='visible', timeout=5000)
                    await trust_btn.click()
                    await trust_btn.wait_for(state='hidden', timeout=5000)

                    # 1. Verify lead writer label is 主笔 (not 汇总模型) & select both models
                    await page.locator('#work-members').click()
                    await expect(page.locator('#work-members-panel')).to_contain_text('主笔')
                    await expect(page.locator('#work-members-panel')).not_to_contain_text('汇总模型')
                    for m in models:
                        cb = page.locator(f'#work-routes input[value="{m}"]')
                        if not await cb.is_checked():
                            await cb.check()
                    await page.keyboard.press('Escape')

                    # 2. Send @gpt-second task -> only gpt-second should be called!
                    gw_called_models.clear()
                    await page.locator('#work-task').fill('@gpt-second 检查一下 readme.md')
                    await page.locator('#work-run').click()
                    await expect(page.locator('#work-progress')).to_contain_text('已完成', timeout=10000)
                    assert gw_called_models == ['codex/gpt-second'], gw_called_models

                    # 3. Verify category highlights (.msg-hl) rendered on work member reply
                    await expect(page.locator('#work-agents .msg-hl').first).to_be_visible()

                    # 4. Verify C7 current-thread usage in topbar
                    await expect(page.locator('#work-thread-usage')).to_be_visible()
                    await expect(page.locator('#work-thread-usage')).to_contain_text('110')
                    await expect(page.locator('#work-thread-usage')).to_contain_text('1 次调用')

                    # 5. Verify work message actions: Copy / Quote / Save as Artifact / Pin
                    actions = page.locator('#work-agents .work-call .message-actions').first
                    await expect(actions).to_be_visible()
                    await actions.get_by_role('button', name='引用').click()
                    assert '>' in await page.locator('#work-task').input_value()

                    pin_btn = actions.get_by_role('button', name='置顶')
                    await pin_btn.click()
                    await expect(page.locator('#work-agents .work-call .message-actions button[aria-pressed="true"]').first).to_have_text('取消置顶')

                    await actions.get_by_role('button', name='保存为作品').click()
                    await expect(page.locator('#artifacts')).to_be_visible()
                    await page.locator('#artifact-body').get_by_role('button', name='保存', exact=True).click()
                    await expect(page.locator('#artifact-body')).to_contain_text('下载')
                    await page.locator('#artifact-close').click()

                    # 6. Verify Export Markdown button fetches /api/work/export cleanly
                    export_reqs = []
                    page.on('response', lambda r: export_reqs.append(r.status) if '/api/work/export' in r.url else None)
                    await page.locator('#work-export').click()
                    await expect(page.locator('#work-message')).to_contain_text('已导出 Markdown')
                    assert 200 in export_reqs, export_reqs

                    # 7. Verify Fork (换模型继续) opens modal, creates new thread with 接续自：
                    await page.locator('#work-fork').click()
                    await expect(page.locator('#fork-model-dialog')).to_be_visible()
                    await page.locator('#fork-model-confirm').click()
                    await expect(page.locator('#fork-model-dialog')).not_to_be_visible()
                    await expect(page.locator('#work-title')).to_contain_text('接续自：')

                    await browser.close()
            finally:
                await runner.cleanup()
        await gw_server.close()

    print('PASS: work message actions, export, fork, @member, highlights, lead writer label, redaction badge, and C7 usage')


if __name__ == '__main__':
    asyncio.run(main())
