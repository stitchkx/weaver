"""织雀桌面版：在本程序自己的窗口里运行，不打开浏览器。

内部仍是同一个只监听 127.0.0.1 的本机服务（同样的启动令牌、Origin 检查和会话），
窗口由 Windows 自带的 Edge WebView2 绘制。关闭窗口即停止服务。
"""

from __future__ import annotations

import argparse
import asyncio
import ctypes
import json
import logging
import os
import secrets
import socket
import sqlite3
import sys
import tempfile
import threading
from pathlib import Path
from time import monotonic, sleep

from aiohttp import web

from .local import create_app
from .store import database_startup_message

TITLE = '织雀 Weaver'
WINDOW_STATE_FILE = 'window-state.json'
DEFAULT_WIDTH = 1280
DEFAULT_HEIGHT = 860
MIN_WIDTH = 380
MIN_HEIGHT = 560


def _monitor_rects() -> list[tuple[int, int, int, int]]:
    if os.name != 'nt':
        return []
    rects: list[tuple[int, int, int, int]] = []
    try:
        from ctypes import wintypes

        class RECT(ctypes.Structure):
            _fields_ = [('left', wintypes.LONG), ('top', wintypes.LONG),
                        ('right', wintypes.LONG), ('bottom', wintypes.LONG)]

        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
                                           ctypes.POINTER(RECT), wintypes.LPARAM)

        def _enum_proc(_hmon, _hdc, lprect, _lparam):
            r = lprect.contents
            rects.append((int(r.left), int(r.top), int(r.right), int(r.bottom)))
            return True

        ctypes.windll.user32.EnumDisplayMonitors(None, None, callback_type(_enum_proc), 0)
    except Exception:
        return []
    return rects


def _rect_on_screens(x: int, y: int, width: int, height: int,
                     screens: list[tuple[int, int, int, int]]) -> bool:
    if not screens:
        return True
    for left, top, right, bottom in screens:
        ix = min(x + width, right) - max(x, left)
        iy = min(y + height, bottom) - max(y, top)
        if ix >= min(120, width) and iy >= min(60, height):
            return True
    return False


def load_window_state(data_dir: Path, screens: list[tuple[int, int, int, int]] | None = None) -> dict:
    default = {'width': DEFAULT_WIDTH, 'height': DEFAULT_HEIGHT, 'x': None, 'y': None, 'maximized': False}
    path = data_dir / WINDOW_STATE_FILE
    try:
        raw = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default
    if not isinstance(raw, dict):
        return default
    w, h = raw.get('width'), raw.get('height')
    if not (isinstance(w, int) and not isinstance(w, bool) and MIN_WIDTH <= w <= 10000):
        return default
    if not (isinstance(h, int) and not isinstance(h, bool) and MIN_HEIGHT <= h <= 10000):
        return default
    x, y = raw.get('x'), raw.get('y')
    valid_pos = (isinstance(x, int) and not isinstance(x, bool)
                 and isinstance(y, int) and not isinstance(y, bool))
    active_screens = _monitor_rects() if screens is None else screens
    if valid_pos and _rect_on_screens(x, y, w, h, active_screens):
        pos_x, pos_y = x, y
    else:
        pos_x, pos_y = None, None
    return {
        'width': w,
        'height': h,
        'x': pos_x,
        'y': pos_y,
        'maximized': bool(raw.get('maximized', False)),
    }


def save_window_state(data_dir: Path, state: dict) -> None:
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({
            'width': max(MIN_WIDTH, int(state.get('width') or DEFAULT_WIDTH)),
            'height': max(MIN_HEIGHT, int(state.get('height') or DEFAULT_HEIGHT)),
            'x': int(state['x']) if isinstance(state.get('x'), int) and not isinstance(state.get('x'), bool) else None,
            'y': int(state['y']) if isinstance(state.get('y'), int) and not isinstance(state.get('y'), bool) else None,
            'maximized': bool(state.get('maximized', False)),
        }, ensure_ascii=False).encode('utf-8')
        handle = tempfile.NamedTemporaryFile(dir=data_dir, delete=False)
        temp = Path(handle.name)
        try:
            with handle:
                handle.write(payload)
            os.replace(temp, data_dir / WINDOW_STATE_FILE)
        finally:
            temp.unlink(missing_ok=True)
    except Exception:
        pass


def _alert(text: str) -> None:
    if os.name == 'nt':
        ctypes.windll.user32.MessageBoxW(None, text, TITLE, 0x10)
    else:
        print(text, file=sys.stderr)


class Server:
    """在后台线程里运行本机服务，主线程留给窗口。"""

    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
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
            app = create_app(authority, self.token, self.data_dir)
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
        self.loop.call_soon(self.ready.set)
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
            # Cleanup owns SQLite and waits for model workers that can still write.
            self.thread.join()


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


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='Weaver', description=TITLE)
    parser.add_argument('--data-dir', type=Path, default=Path.home() / '.agent-roundtable', help='记录目录')
    parser.add_argument('--debug', action='store_true', help='打开开发者工具')
    args = parser.parse_args(argv)

    window_logger = logging.getLogger('pywebview')
    smoke_log = os.environ.get('WEAVER_SMOKE_ERROR_LOG')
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

    server = Server(args.data_dir)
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
    win_state = load_window_state(args.data_dir)
    window = webview.create_window(
        TITLE, server.url,
        width=win_state['width'], height=win_state['height'],
        x=win_state['x'], y=win_state['y'],
        maximized=win_state['maximized'],
        min_size=(MIN_WIDTH, MIN_HEIGHT),
        text_select=True, background_color='#F7F4EE',
    )

    def _on_resized(width, height):
        if not win_state['maximized'] and isinstance(width, int) and isinstance(height, int):
            if width >= MIN_WIDTH and height >= MIN_HEIGHT:
                win_state['width'] = width
                win_state['height'] = height

    def _on_moved(x, y):
        if not win_state['maximized'] and isinstance(x, int) and isinstance(y, int):
            win_state['x'] = x
            win_state['y'] = y

    def _on_maximized():
        win_state['maximized'] = True

    def _on_restored():
        win_state['maximized'] = False

    def _on_closing():
        save_window_state(args.data_dir, win_state)

    try:
        window.events.resized += _on_resized
        window.events.moved += _on_moved
        window.events.maximized += _on_maximized
        window.events.restored += _on_restored
        window.events.closing += _on_closing
    except Exception:
        pass
    try:
        webview.start(func=_verify_smoke_window if smoke_log else None,
                      args=(window, Path(smoke_log)) if smoke_log else (),
                      gui='edgechromium', debug=args.debug, private_mode=True,
                      icon=str(Path(__file__).resolve().parents[1] / 'web' / 'weaver.ico'))
    except Exception as exc:
        if smoke_log:
            window_logger.exception('Could not open the desktop window')
        _alert('无法打开窗口。织雀需要 Microsoft Edge WebView2 运行库（Windows 10/11 通常已自带）。\n\n'
               f'{type(exc).__name__}')
        return 1
    finally:
        server.stop()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
