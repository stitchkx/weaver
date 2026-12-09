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
    async def fake_models(_request):
        return web.json_response({'data': [{'id': 'deepseek/deepseek-chat'}]})

    async def fake_chat(request):
        body = await request.json()
        if 'Select up to' in body['messages'][0]['content']:
            return web.json_response({
                'choices': [{'message': {'content': json.dumps({'files': ['note.md']})}}],
                'usage': {'prompt_tokens': 5, 'completion_tokens': 5},
            })
        return web.json_response({
            'choices': [{'message': {'content': json.dumps({
                'summary': '已自动更新 note.md',
                'changes': [{'path': 'note.md', 'text': 'updated by auto_all'}],
            }, ensure_ascii=False)}}],
            'usage': {'prompt_tokens': 10, 'completion_tokens': 10},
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
        root = Path(tmp).resolve()
        proj = root / 'proj'
        proj.mkdir()
        note = proj / 'note.md'
        note.write_text('original note', encoding='utf-8')
        data_dir = root / 'data'
        data_dir.mkdir()
        ws = WorkspaceFiles(proj)

        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(('127.0.0.1', 0))
        sock.listen(16)
        port = sock.getsockname()[1]
        authority = f'127.0.0.1:{port}'
        app = create_app(authority, 'fixture', data_dir, startup_workspace=ws)
        runner = web.AppRunner(app)
        await runner.setup()
        await web.SockSite(runner, sock).start()
        try:
            async with async_playwright() as pw:
                browser = await launch_chromium(pw)
                page = await browser.new_page(viewport={'width': 1280, 'height': 860})
                await page.goto(f'http://{authority}/#token=fixture')
                await page.locator('#connection.online').wait_for(timeout=10000)
                await page.locator('#mode-work').click()
                await page.locator('#work-trust-confirm').click()

                # File tree has no checkboxes
                await expect(page.locator('#work-tree input[type="checkbox"]')).to_have_count(0)

                # Select model
                await page.locator('#work-members').click()
                await page.locator('#work-routes input[value="deepseek/deepseek-chat"]').check()
                await page.locator('#work-members').click()

                # Switch to auto_all -> confirm dialog appears and is accepted
                dialogs = []
                async def on_dialog(d):
                    dialogs.append(d.message)
                    await d.accept()
                page.on('dialog', on_dialog)
                await page.locator('#work-approval').click()
                await page.locator('#work-permission-auto-all').click()
                assert dialogs and '不再逐项询问' in dialogs[0], dialogs
                await expect(page.locator('#work-approval')).to_contain_text('全部自动')

                # Run task -> auto-selects note.md and auto-writes it
                await page.locator('#work-task').fill('更新 note.md')
                await page.locator('#work-run').click()
                await expect(page.locator('.work-undo-btn')).to_be_visible(timeout=10000)
                assert note.read_text(encoding='utf-8') == 'updated by auto_all'

                # Click 撤销 -> file restored on disk
                await page.locator('.work-undo-btn').click()
                await expect(page.locator('#work-message')).to_contain_text('已撤销', timeout=8000)
                assert note.read_text(encoding='utf-8') == 'original note'

                print('PASS: review tier switch, auto_all confirm dialog, auto-write, and undo restore')
                await browser.close()
        finally:
            await runner.cleanup()
            await gw_runner.cleanup()


if __name__ == '__main__':
    asyncio.run(main())
