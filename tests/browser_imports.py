"""Run with uv run --no-project --with playwright --with aiohttp python tests/browser_imports.py."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def check():
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
        proc = subprocess.Popen([sys.executable, '-m', 'server', 'local', '--no-browser', '--data-dir', directory],
                                cwd=root, stdout=subprocess.PIPE, text=True)
        try:
            url = proc.stdout.readline().strip()
            assert url.startswith('http://127.0.0.1:')
            browser = pw.chromium.launch(channel='chrome')
            page = browser.new_page()
            errors, posts = [], []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.on('request', lambda req: posts.append(urlsplit(req.url).path) if req.method == 'POST' else None)
            page.goto(url)
            expect(page.locator('#connection')).to_have_text('实时连接')
            page.get_by_role('button', name='导入对话', exact=True).click()
            picker = page.get_by_label('选择文件')
            picker.set_input_files(dict(name='bad.json', mimeType='application/json', buffer=b'{bad'))
            expect(page.get_by_role('button', name='确认导入')).to_be_disabled()
            expect(page.get_by_role('dialog').get_by_role('status')).to_contain_text('无法读取')
            records = [dict(name='Ignore', chat_messages=[dict(sender='human', text='unselected')]),
                       dict(name='Second', chat_messages=[dict(sender='human', text='needle <button>'),
                                                          dict(sender='assistant', text='x'*7000+'END')])]
            fixture = json.dumps(records).encode()
            picker.set_input_files(dict(name='claude.json', mimeType='application/json', buffer=fixture))
            page.get_by_label('选择对话').select_option('1')
            expect(page.get_by_label('归档标题')).to_have_value('Second')
            expect(page.locator('dialog pre')).to_contain_text('needle <button>')
            page.get_by_label('归档标题').fill('Selected archive')
            assert '/api/imports' not in posts
            page.get_by_role('button', name='确认导入').click()
            expect(page.locator('#room-title')).to_have_text('Selected archive')
            expect(page.locator('#timeline .bubble')).to_have_count(2)
            expect(page.locator('#archived-state')).to_contain_text('Claude · claude.json')
            page.locator('#search-toggle').click()
            page.locator('#search-query').fill('Claude')
            expect(page.locator('#search-results button')).to_have_count(2)
            page.locator('#search-query').fill('needle')
            page.locator('#search-results button').click()
            with page.expect_download() as result:
                page.locator('#export').click()
            md = result.value.path().read_text(encoding='utf-8')
            assert 'Claude · claude.json' in md and 'needle <button>' in md and 'unselected' not in md
            page.reload()
            page.get_by_role('button', name='Selected archive').click()
            page.get_by_role('button', name='用导入记录新开草稿').click()
            draft = page.locator('#message').input_value()
            assert '仅含末尾 6,000 字符' in draft and draft.endswith('END') and 'needle' not in draft
            assert posts.count('/api/imports') == 1 and '/api/rooms' not in posts and not any(p.endswith('/post') for p in posts)
            assert not errors, errors
            browser.close()
            print('Chrome passed: preview, selection, title, archive reload, source search, export, bounded unsent draft.')
        finally:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == '__main__':
    check()
