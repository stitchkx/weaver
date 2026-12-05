"""Weaver desktop window and its authenticated loopback server."""

from __future__ import annotations

import argparse
import asyncio
import ctypes
import logging
import os
import secrets
import socket
import sqlite3
import sys
import threading
from pathlib import Path
from time import monotonic, sleep

from aiohttp import web

from .local import create_app
from .store import database_startup_message
from .work_files import WorkspaceFiles

TITLE = '织雀 Weaver'
WINDOWS_RUNTIME = 'Microsoft Edge WebView2'
DESKTOP_RUNTIME = {
    'win32': ('edgechromium', WINDOWS_RUNTIME),
    'darwin': ('cocoa', 'macOS WKWebView'),
    'linux': ('gtk', 'GTK 3 / WebKitGTK'),
}


def _alert(text: str) -> None:
    if os.name == 'nt':
        ctypes.windll.user32.MessageBoxW(None, text, TITLE, 0x10)
    else:
        print(text, file=sys.stderr)


class Server:
    """在后台线程里运行本机服务，主线程留给窗口。"""

    def __init__(self, data_dir: Path, *, read_only=False, workspace=None):
        self.data_dir = data_dir
        self.read_only = read_only
        self.workspace = workspace
        self.token = secrets.token_urlsafe(32)
        self.loop = asyncio.new_event_loop()
        self.ready = threading.Event()
        self.error: BaseException | None = None
        self.url = ''
        self.runner: web.AppRunner | None = None

    def _run(self):
        asyncio.set_event_loop(self.loop)
        listener = self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            listener.bind(('127.0.0.1', 0))
            listener.listen(socket.SOMAXCONN)
            authority = f'127.0.0.1:{listener.getsockname()[1]}'
            app = create_app(authority, self.token, self.data_dir, read_only=self.read_only,
                             startup_workspace=self.workspace)
            self.runner = web.AppRunner(app, access_log=None, handle_signals=False)
            self.loop.run_until_complete(self.runner.setup())
            self.loop.run_until_complete(web.SockSite(self.runner, listener).start())
            self.url = f'http://{authority}/#token={self.token}'
        except BaseException as exc:
            self.error = exc
            listener.close()                  # 启动失败时立刻释放端口
            if self.runner is not None:
                try:
                    self.loop.run_until_complete(self.runner.cleanup())
                except Exception:
                    pass
            self.loop.close()
            self.ready.set()
            return
        self.ready.set()
        self.loop.run_forever()
        self.loop.run_until_complete(self.runner.cleanup())
        self.loop.close()

    def start(self):
        self.thread = threading.Thread(target=self._run, name='roundtable-server', daemon=True)
        self.thread.start()
        self.ready.wait(30)
        return self.error is None and bool(self.url)

    def stop(self):
        if self.loop.is_running():
            self.loop.call_soon_threadsafe(self.loop.stop)
            self.thread.join(30)


def _verify_smoke_window(window, log_path: Path) -> None:
    deadline = monotonic() + 38
    logger = logging.getLogger('pywebview')
    try:
        if not window.events.loaded.wait(30):
            logger.error('Desktop page did not load (window shown: %s)', window.events.shown.is_set())
            return
        while monotonic() < deadline:
            if window.evaluate_js(
                "Boolean(window.chrome?.webview && location.hostname === '127.0.0.1' && "
                "!location.hash && document.querySelector('#connection.online') && "
                "document.querySelector('#composer'))"
            ) is True:
                log_path.with_name('desktop-ready').write_text('ready', encoding='ascii')
                return
            sleep(0.25)
        logger.error('Desktop page loaded without an authenticated Weaver connection')
    except Exception:
        logger.exception('Could not verify the desktop page')


PREVIEW_READY = """location.hostname === '127.0.0.1' && !location.hash &&
    document.querySelector('#connection.online') && document.querySelector('#composer') ? 'ready' : 'loading'"""

PREVIEW_CHECK = """
(async () => {
  const request = async (path, body, status = 200) => {
    const response = await fetch(path, body === undefined ? undefined : {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
    });
    if (response.status !== status) throw Error(`HTTP ${response.status}`);
    return response.json();
  };
  const model = 'codex/gpt-platform-test';
  const [work, catalog, providers, rooms] = await Promise.all([
    request('/api/work/status'), request('/api/models'), request('/api/providers'), request('/api/rooms'),
  ]);
  if (!work.workspace || !work.read_only || work.browser_preview || work.job ||
      catalog.models.length !== 1 || catalog.models[0] !== model ||
      providers.key_storage !== 'memory-only' || providers.providers.length || rooms.rooms.length) throw Error();
  document.querySelector('#mode-work').click();
  const permission = document.querySelector('#work-permission-confirm');
  const picker = document.querySelector('#work-pick');
  for (let i = 0; i < 50 && (!permission.disabled || picker.disabled); i++) {
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  if (!permission.disabled || picker.disabled) throw Error();
  const workspace_id = work.workspace.id;
  const source = await request(`/api/work/read?workspace_id=${workspace_id}&path=sample.txt`);
  if (source.text !== 'Original\\n') throw Error();
  const input = {workspace_id, client_id: 'desktop-preview-smoke', task: 'Review sample.', models: [model], files: ['sample.txt']};
  await request('/api/work/run', {...input, permission: 'confirm_write'}, 403);
  let job = await request('/api/work/run', input);
  for (let i = 0; (job.status === 'running' || job.status === 'queued') && i < 100; i++) {
    await new Promise(resolve => setTimeout(resolve, 100));
    job = await request(`/api/work/jobs/${job.id}`);
  }
  if (job.status !== 'completed' || job.permission !== 'read_only' || job.changes.length !== 0) throw Error();
  await request('/api/work/apply', {workspace_id, job_id: job.id, change_id: 'unused'}, 403);
  window.weaverSmokeResult = 'passed';
})().catch(() => { window.weaverSmokeResult = 'failed'; });
'checking';
"""


def _verify_preview_window(window, log_path: Path) -> None:
    logger = logging.getLogger('pywebview')
    try:
        if not window.events.loaded.wait(20):
            raise RuntimeError('Desktop page did not load')
        deadline = monotonic() + 15
        while window.run_js(PREVIEW_READY) != 'ready':
            if monotonic() >= deadline:
                raise RuntimeError('Desktop window did not authenticate and connect')
            sleep(0.2)
        window.run_js(PREVIEW_CHECK)
        deadline = monotonic() + 20
        while monotonic() < deadline:
            result = window.run_js("window.weaverSmokeResult || 'checking'")
            if result == 'passed':
                log_path.with_name('desktop-ready').write_text('ready', encoding='ascii')
                return
            if result == 'failed':
                raise RuntimeError('Desktop read-only task failed')
            sleep(0.2)
        raise RuntimeError('Desktop read-only task timed out')
    except Exception:
        logger.exception('Could not verify the desktop preview window')
    finally:
        window.destroy()


def main(argv=None) -> int:
    platform = DESKTOP_RUNTIME.get(sys.platform)
    if platform is None:
        _alert('当前系统不支持织雀桌面窗口。')
        return 1
    backend, runtime = platform
    preview = sys.platform != 'win32'
    parser = argparse.ArgumentParser(prog='Weaver', description=TITLE)
    parser.add_argument('--data-dir', type=Path, default=Path.home() / '.agent-roundtable', help='记录目录')
    parser.add_argument('--debug', action='store_true', help='打开开发者工具')
    if preview:
        parser.add_argument('--workspace', type=Path, help='选择一个只读工作目录')
        parser.add_argument('--smoke-test', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    window_logger = logging.getLogger('pywebview')
    smoke_path = os.environ.get('WEAVER_SMOKE_ERROR_LOG')
    smoke_test = preview and args.smoke_test
    if smoke_test and (args.workspace is None or not smoke_path or not Path(smoke_path).is_absolute()):
        parser.error('--smoke-test requires --workspace and an absolute WEAVER_SMOKE_ERROR_LOG path')
    smoke_log = Path(smoke_path) if smoke_path and (smoke_test or not preview) else None
    workspace = None
    if preview and args.workspace is not None:
        try:
            workspace = WorkspaceFiles(args.workspace)
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
    if smoke_log:
        handler = logging.FileHandler(smoke_log, mode='w', encoding='utf-8')
        handler.setLevel(logging.ERROR)
        window_logger.addHandler(handler)

    try:
        import webview
    except ImportError:
        if smoke_log:
            window_logger.exception('Could not import the desktop window component')
        _alert('缺少窗口组件（pywebview）。')
        return 1

    server = Server(args.data_dir, read_only=preview, workspace=workspace)
    if not server.start():
        if smoke_log:
            window_logger.error('Could not start the local server: %s', server.error or 'timeout')
        if isinstance(server.error, sqlite3.Error):
            _alert(database_startup_message(server.error, args.data_dir))
        elif isinstance(server.error, OSError):
            _alert(f'无法启动织雀。请检查本机端口和记录目录 {args.data_dir} 的访问权限。\n\n{server.error}')
        else:
            _alert(f'无法启动织雀：{server.error or "启动超时"}')
        return 1

    webview.settings['ALLOW_DOWNLOADS'] = True                 # 导出 Markdown、下载作品
    webview.settings['OPEN_EXTERNAL_LINKS_IN_BROWSER'] = True  # 供应商文档、ChatGPT 登录在系统浏览器打开
    try:
        window = webview.create_window(TITLE, server.url, width=1280, height=860, min_size=(380, 560),
                                       text_select=True, background_color='#F7F4EE')
        probe = (_verify_preview_window if smoke_test else _verify_smoke_window) if smoke_log else None
        icon = None if preview else str(Path(__file__).resolve().parents[1] / 'web' / 'weaver.ico')
        webview.start(func=probe, args=(window, smoke_log) if probe else (),
                      gui=backend, debug=args.debug, private_mode=True, icon=icon)
        if smoke_test:
            expected_renderer = 'wkwebview' if backend == 'cocoa' else 'gtkwebkit2'
            if webview.renderer != expected_renderer:
                window_logger.error('Unexpected desktop renderer: %s', webview.renderer)
                return 1
            if not smoke_log.with_name('desktop-ready').is_file():
                return 1
    except Exception as exc:
        if smoke_log:
            window_logger.exception('Could not open the desktop window')
        _alert(f'无法打开窗口。织雀需要 {runtime}。\n\n{type(exc).__name__}')
        return 1
    finally:
        server.stop()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
