"""Smoke-test a Weaver desktop ZIP on Windows with aiohttp and pywin32 installed."""
import argparse
import asyncio
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
from time import monotonic, sleep
from urllib.parse import urlsplit
import zipfile

import aiohttp
import win32api
import win32con
import win32event
import win32gui
import win32job
import win32process


MACHINES = {'x64': 0x8664, 'arm64': 0xAA64}
ARCHIVE_NAME = r'weaver-([0-9]+\.[0-9]+\.[0-9]+)-windows-(x64|arm64)-desktop\.zip'


def check_exe(exe, arch, version):
    with exe.open('rb') as stream:
        dos = stream.read(64)
        if len(dos) != 64 or dos[:2] != b'MZ':
            raise RuntimeError('Weaver.exe is missing its DOS header')
        stream.seek(struct.unpack_from('<I', dos, 60)[0])
        pe = stream.read(6)
    if len(pe) != 6 or pe[:4] != b'PE\0\0':
        raise RuntimeError('Weaver.exe is missing its PE header')
    machine = struct.unpack_from('<H', pe, 4)[0]
    if machine != MACHINES[arch]:
        raise RuntimeError(f'Weaver.exe PE machine is 0x{machine:04X}, expected {arch} (0x{MACHINES[arch]:04X})')

    path = str(exe)
    fixed = win32api.GetFileVersionInfo(path, '\\')
    major, minor, patch = map(int, version.split('.'))
    expected_version = ((major << 16) | minor, patch << 16)
    for prefix in ('FileVersion', 'ProductVersion'):
        if (fixed[prefix + 'MS'], fixed[prefix + 'LS']) != expected_version:
            raise RuntimeError(f'Weaver.exe fixed {prefix} does not match {version}.0')

    language, codepage = win32api.GetFileVersionInfo(path, r'\VarFileInfo\Translation')[0]
    table = f'\\StringFileInfo\\{language:04x}{codepage:04x}\\'
    expected = {'ProductName': 'Weaver', 'FileDescription': 'Weaver',
                'OriginalFilename': 'Weaver.exe', 'ProductVersion': version, 'FileVersion': version + '.0'}
    for key, value in expected.items():
        actual = win32api.GetFileVersionInfo(path, table + key)
        if actual != value:
            raise RuntimeError(f'Weaver.exe {key} is {actual!r}, expected {value!r}')


@contextmanager
def cleanup_after(action):
    try:
        yield
    except BaseException:
        try:
            action()
        except Exception as error:
            print(f'Cleanup also failed: {error}', file=sys.stderr, flush=True)
        raise
    else:
        action()


def remove_smoke_directory(directory):
    deadline = monotonic() + 2
    while True:
        try:
            directory.cleanup()
            return
        except PermissionError as error:
            if getattr(error, 'winerror', None) not in (32, 33) or monotonic() >= deadline:
                raise
            sleep(0.1)


def stop_job(job, process):
    win32job.TerminateJobObject(job, 1)
    if win32event.WaitForSingleObject(process, 5000) != win32event.WAIT_OBJECT_0:
        raise RuntimeError('Weaver.exe was still running after terminating its job')
    deadline = monotonic() + 5
    while win32job.QueryInformationJobObject(job, win32job.JobObjectBasicAccountingInformation)['ActiveProcesses']:
        if monotonic() >= deadline:
            raise RuntimeError('Weaver desktop process tree did not exit')
        sleep(0.05)


def stop_unassigned_process(process):
    win32api.TerminateProcess(process, 1)
    if win32event.WaitForSingleObject(process, 5000) != win32event.WAIT_OBJECT_0:
        raise RuntimeError('Weaver.exe was still running after terminating the unassigned process')


@contextmanager
def launch(exe, data, profile):
    env = dict(os.environ, WEBVIEW2_USER_DATA_FOLDER=str(profile),
               WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS='--remote-debugging-port=0 --remote-debugging-address=127.0.0.1',
               WEAVER_SMOKE_ERROR_LOG=str(profile.parent / 'desktop-startup.log'))
    command = subprocess.list2cmdline([str(exe), '--data-dir', str(data)])
    # Assign the suspended process so the job also owns its WebView2 children.
    with ExitStack() as handles:
        job = win32job.CreateJobObject(None, '')
        handles.callback(job.Close)
        limits = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
        limits['BasicLimitInformation']['LimitFlags'] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, limits)
        process, thread, pid, _ = win32process.CreateProcess(
            str(exe), command, None, None, False, win32con.CREATE_SUSPENDED,
            env, str(exe.parent), win32process.STARTUPINFO())
        handles.callback(process.Close)
        handles.callback(thread.Close)
        try:
            win32job.AssignProcessToJobObject(job, process)
        except BaseException:
            with cleanup_after(lambda: stop_unassigned_process(process)):
                raise
        with cleanup_after(lambda: stop_job(job, process)):
            win32process.ResumeThread(thread)
            yield process, pid


def close_window(process, pid):
    def close(hwnd, _):
        if (win32process.GetWindowThreadProcessId(hwnd)[1] == pid
                and win32gui.IsWindowVisible(hwnd) and 'Weaver' in win32gui.GetWindowText(hwnd)):
            win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
        return True

    win32gui.EnumWindows(close, None)
    if win32event.WaitForSingleObject(process, 10000) != win32event.WAIT_OBJECT_0:
        raise RuntimeError('Weaver desktop did not exit after closing its window')
    code = win32process.GetExitCodeProcess(process)
    if code != 0:
        raise RuntimeError(f'Weaver desktop exited with status {code}')


async def check_webview(process, profile):
    startup_log = profile.parent / 'desktop-startup.log'
    ready = profile.parent / 'desktop-ready'
    stage = 'WebView2 debugging endpoint'
    async def probe():
        nonlocal stage
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=2)) as session:
            while win32event.WaitForSingleObject(process, 0) == win32event.WAIT_TIMEOUT:
                if startup_log.is_file():
                    stage = 'authenticated Weaver page in WebView2'
                    if ready.is_file() and ready.read_text(encoding='ascii') == 'ready':
                        print('WebView2 loopback UI and authenticated WebSocket passed (in-window probe)')
                        return
                    await asyncio.sleep(0.25)
                    continue
                for active_port in profile.glob('**/DevToolsActivePort'):
                    try:
                        port = int(active_port.read_text(encoding='ascii').splitlines()[0])
                        endpoint = f'127.0.0.1:{port}'
                        async with session.get(f'http://{endpoint}/json/list') as response:
                            targets = await response.json()
                        stage = 'authenticated Weaver page and WebSocket'
                        for target in targets:
                            page = urlsplit(target['url'])
                            debug = urlsplit(target.get('webSocketDebuggerUrl', ''))
                            if (target['type'] != 'page' or page.scheme != 'http'
                                    or page.hostname != '127.0.0.1' or not page.port or page.path != '/'
                                    or debug.scheme != 'ws' or debug.netloc != endpoint):
                                continue
                            async with session.ws_connect(debug.geturl()) as ws:
                                # The application sets .online only after its authenticated WebSocket opens.
                                await ws.send_json({'id': 1, 'method': 'Runtime.evaluate', 'params': {
                                    'expression': "Boolean(window.chrome?.webview && !location.hash && "
                                                  "document.querySelector('#connection.online') && "
                                                  "document.querySelector('#composer'))",
                                    'returnByValue': True,
                                }})
                                result = await ws.receive_json(timeout=2)
                                if result.get('id') == 1 and result.get('result', {}).get('result', {}).get('value') is True:
                                    print(f'WebView2 loopback UI and authenticated WebSocket passed on port {page.port}')
                                    return
                    except (OSError, IndexError, ValueError, aiohttp.ClientError):
                        continue
                await asyncio.sleep(0.25)
        raise RuntimeError(f'Weaver.exe exited with status {win32process.GetExitCodeProcess(process)} before {stage}')

    try:
        await asyncio.wait_for(probe(), 45)
    except asyncio.TimeoutError:
        raise RuntimeError(f'Timed out waiting for {stage}. Use a desktop session with WebView2 Runtime.') from None



def run(archive, arch, version):
    directory = tempfile.TemporaryDirectory(prefix='weaver-smoke-')
    with cleanup_after(lambda: remove_smoke_directory(directory)):
        root = Path(directory.name)
        with zipfile.ZipFile(archive) as package:
            for name in package.namelist():
                if (not name.startswith('Weaver/') or '\\' in name or ':' in name
                        or any(part in ('', '.', '..') for part in name.rstrip('/').split('/'))):
                    raise RuntimeError(f'Unexpected package member: {name!r}')
            package.extractall(root)
        exe = root / 'Weaver' / 'Weaver.exe'
        check_exe(exe, arch, version)
        print(f'PE machine and Weaver {version} version metadata passed ({arch})')
        data, profile = root / 'data', root / 'webview'
        with launch(exe, data, profile) as (process, pid):
            try:
                asyncio.run(check_webview(process, profile))
            except RuntimeError:
                startup_log = root / 'desktop-startup.log'
                try:
                    with startup_log.open(encoding='utf-8', errors='replace') as stream:
                        details = stream.read(8000).strip()
                    if details:
                        details = re.sub(r'(?<=#token=)[A-Za-z0-9_-]+', '[redacted]', details)
                        print(details, file=sys.stderr, flush=True)
                except OSError:
                    pass
                raise
            if not (data / 'rooms.sqlite3').is_file():
                raise RuntimeError('Weaver did not create its database in the throwaway data directory')
            close_window(process, pid)
    digest = sha256()
    with archive.open('rb') as stream:
        for chunk in iter(lambda: stream.read(128 * 1024), b''):
            digest.update(chunk)
    print(f'PASS {archive.name} SHA-256 {digest.hexdigest()}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--arch', choices=MACHINES, help='expected architecture (defaults to archive name)')
    parser.add_argument('--version', help='expected product version (defaults to archive name)')
    args = parser.parse_args()
    match = re.fullmatch(ARCHIVE_NAME, args.archive.name)
    if not match:
        parser.error('expected a weaver-<version>-windows-<x64|arm64>-desktop.zip archive')
    version, arch = match.groups()
    if (args.arch and args.arch != arch) or (args.version and args.version != version):
        parser.error(f'archive name reports {arch} and {version}, which do not match the requested target')
    try:
        run(args.archive.resolve(strict=True), arch, version)
    except (OSError, RuntimeError, zipfile.BadZipFile, win32api.error) as exc:
        sys.exit(f'FAIL {args.archive.name}: {exc}')


if __name__ == '__main__':
    main()
