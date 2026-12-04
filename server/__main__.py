"""本机圆桌命令行。"""

from __future__ import annotations

import argparse
import secrets
import socket
import sqlite3
import sys
import threading
import webbrowser
from pathlib import Path

from aiohttp import web

from .local import create_app
from .store import database_startup_message


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='agent-roundtable', description='织雀 Weaver · 本机房间')
    commands = parser.add_subparsers(dest='command', required=True)
    local = commands.add_parser('local', help='启动本机网页服务')
    local.add_argument('--port', type=int, default=0, help='监听端口，0 表示自动选择')
    local.add_argument('--data-dir', type=Path, default=Path.home() / '.agent-roundtable', help='记录目录')
    local.add_argument('--no-browser', action='store_true', help='打印启动链接')
    browser_preview = sys.platform in ('linux', 'darwin')
    if browser_preview:
        local.add_argument('--workspace', type=Path, help='Authorise a folder for read-only work in this session')
    args = parser.parse_args(argv)
    workspace = None
    if browser_preview and args.workspace is not None:
        from .work_files import WorkspaceFiles
        try:
            workspace = WorkspaceFiles(args.workspace.absolute())
        except (OSError, ValueError):
            local.error('--workspace must be an accessible local directory')
    if not 0 <= args.port <= 65535:
        local.error('--port 必须介于 0 和 65535 之间。')

    token = secrets.token_urlsafe(32)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(('127.0.0.1', args.port))
            listener.listen(socket.SOMAXCONN)
            authority = f'127.0.0.1:{listener.getsockname()[1]}'
            url = f'http://{authority}/#token={token}'

            def launch(_banner):
                if args.no_browser:
                    print(url, flush=True)
                else:
                    threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()

            web.run_app(create_app(authority, token, args.data_dir, browser_preview=browser_preview,
                                   startup_workspace=workspace), sock=listener,
                        access_log=None, print=launch)
    except sqlite3.Error as exc:
            parser.exit(1, database_startup_message(exc, args.data_dir) + '\n')
    except OSError:
        parser.exit(1, '无法启动本机服务，请检查端口和记录目录。\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
