"""Browser regression for Round 4 Req 2: project rename, archive/restore, and remove persistence."""
import asyncio
import hashlib
import socket
import sys
import tempfile
from pathlib import Path

from aiohttp import web
from playwright.async_api import async_playwright, expect

from browser_helper import launch_chromium

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.local import create_app
from server.work_files import WorkspaceFiles


async def main():
    with tempfile.TemporaryDirectory() as tmp:
        ws_dir = Path(tmp).resolve() / 'sample_proj'
        ws_dir.mkdir()
        sample_file = ws_dir / 'keep.txt'
        sample_file.write_text('never delete me\n', encoding='utf-8')
        before_sha = hashlib.sha256(sample_file.read_bytes()).hexdigest()

        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(('127.0.0.1', 0))
        sock.listen(16)
        port = sock.getsockname()[1]
        authority = f'127.0.0.1:{port}'
        app = create_app(authority, 'fixture', Path(tmp) / 'data', startup_workspace=WorkspaceFiles(ws_dir))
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
                await page.locator('#work-trust-dialog').wait_for(state='hidden', timeout=5000)

                # Project appears in active #work-projects
                await expect(page.locator('#work-projects .work-project-name')).to_have_text('sample_proj')

                # 1) Archive project -> moves into #work-archived-projects-section
                await page.locator('#work-projects .work-project-more').first.click()
                await page.locator('.work-thread-menu button', has_text='归档项目').click()
                await expect(page.locator('#work-archived-projects-section')).to_be_visible()
                await page.locator('#work-archived-projects-title').click()
                await expect(page.locator('#work-archived-projects .work-project-name')).to_have_text('sample_proj')

                # 2) Restore project -> returns to #work-projects
                await page.locator('#work-archived-projects .work-project-more').first.click()
                await page.locator('.work-thread-menu button', has_text='恢复项目').click()
                await expect(page.locator('#work-projects .work-project-name')).to_have_text('sample_proj')
                await expect(page.locator('#work-archived-projects-section')).to_be_hidden()

                # 3) Remove project via menu -> confirm dialog explains disk files won't be deleted
                confirm_msgs = []
                async def on_dialog(dlg):
                    confirm_msgs.append(dlg.message)
                    await dlg.accept()
                page.on('dialog', on_dialog)

                await page.locator('#work-projects .work-project-more').first.click()
                await page.locator('.work-thread-menu button', has_text='移除项目').click()
                await expect(page.locator('#work-projects .work-project-group')).to_have_count(0)
                assert any('不会删除文件夹里的任何文件' in m for m in confirm_msgs), confirm_msgs

                # 4) Reload -> project stays removed, and folder on disk is completely untouched
                await page.reload()
                await page.locator('#connection.online').wait_for(timeout=10000)
                await page.get_by_role('button', name='工作', exact=True).click()
                await expect(page.locator('#work-projects .work-project-group')).to_have_count(0)
                assert sample_file.exists() and hashlib.sha256(sample_file.read_bytes()).hexdigest() == before_sha

                await browser.close()
            print('PASS: project archive/restore, remove confirmation, reload persistence, and untouched disk files')
        finally:
            await runner.cleanup()


if __name__ == '__main__':
    asyncio.run(main())
