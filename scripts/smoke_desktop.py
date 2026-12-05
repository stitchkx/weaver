"""Smoke-test a Weaver desktop tarball from its native Linux or macOS GUI session."""
import argparse
from contextlib import contextmanager
from hashlib import file_digest
from http.server import ThreadingHTTPServer
import os
from pathlib import Path
import platform
import re
import signal
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
from threading import Thread

if __package__:
    from .smoke_browser import Gateway
else:
    from smoke_browser import Gateway


SYSTEMS = {'linux': 'linux', 'darwin': 'macos'}
ARCHITECTURES = {'x86_64': 'x64', 'aarch64': 'arm64', 'arm64': 'arm64'}
ARCHIVE_NAME = r'weaver-([0-9]+\.[0-9]+\.[0-9]+)-(linux|macos)-(x64|arm64)-desktop\.tar\.gz'
LAUNCHERS = {
    'linux': Path('Weaver/weaver-desktop'),
    'macos': Path('Weaver/Weaver.app/Contents/MacOS/weaver-desktop'),
}
ELF_MACHINES = {'x64': 0x3E, 'arm64': 0xB7}
MACH_O_CPUS = {'x64': 0x01000007, 'arm64': 0x0100000C}
SMOKE_TIMEOUT = 90


def unpack(archive, root):
    with archive.open('rb') as stream:
        digest = file_digest(stream, 'sha256').hexdigest()
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode='r:gz') as package:
            members = package.getmembers()
            for member in members:
                parts = member.name.split('/')
                if parts[0] != 'Weaver' or any(part in ('', '.', '..') for part in parts) or '\\' in member.name:
                    raise RuntimeError(f'Unexpected package member: {member.name!r}')
            package.extractall(root, members, filter='data')
    return digest


def check_launcher(launcher, system, arch):
    mode = launcher.lstat().st_mode
    if not stat.S_ISREG(mode) or not mode & stat.S_IXUSR:
        raise RuntimeError('The packaged desktop launcher must be a regular executable file')
    with launcher.open('rb') as stream:
        header = stream.read(64)
    if system == 'linux':
        if (len(header) < 64 or header[:7] != b'\x7fELF\x02\x01\x01' or header[7] not in (0, 3)
                or struct.unpack_from('<H', header, 16)[0] not in (2, 3)):
            raise RuntimeError('Expected a 64-bit Linux ELF executable')
        machine = struct.unpack_from('<H', header, 18)[0]
        expected = ELF_MACHINES[arch]
    else:
        if (len(header) < 32 or header[:4] != b'\xcf\xfa\xed\xfe'
                or struct.unpack_from('<I', header, 12)[0] != 2):
            raise RuntimeError('Expected a thin 64-bit macOS Mach-O executable')
        machine = struct.unpack_from('<I', header, 4)[0]
        expected = MACH_O_CPUS[arch]
    if machine != expected:
        raise RuntimeError(f'Desktop launcher machine is 0x{machine:x}, expected {arch} (0x{expected:x})')


@contextmanager
def loopback_gateway():
    with ThreadingHTTPServer(('127.0.0.1', 0), Gateway) as gateway:
        gateway.calls = 0
        thread = Thread(target=gateway.serve_forever, daemon=True)
        thread.start()
        try:
            yield gateway
        finally:
            gateway.shutdown()
            thread.join()


def workspace_state(project):
    directory = project.lstat()
    if not stat.S_ISDIR(directory.st_mode):
        raise RuntimeError('The fixture workspace ceased to be a directory')
    entries = {}
    for entry in project.iterdir():
        info = entry.lstat()
        content = entry.read_bytes() if stat.S_ISREG(info.st_mode) else None
        entries[entry.name] = (info.st_mode, info.st_ino, info.st_mtime_ns, content)
    return (directory.st_mode, directory.st_ino, directory.st_mtime_ns), entries


def smoke_environment(root, port):
    # Preserve the GUI transport and locale. Give the app a fresh home and no provider credentials.
    names = ('PATH', 'LANG', 'LC_ALL', 'LC_CTYPE', 'DISPLAY', 'XAUTHORITY', 'WAYLAND_DISPLAY', 'XDG_RUNTIME_DIR',
             'GDK_BACKEND', 'WEBKIT_DISABLE_COMPOSITING_MODE', 'WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS')
    env = {name: os.environ[name] for name in names if name in os.environ}
    home = root / 'home'
    home.mkdir(mode=0o700)
    tmp = root / 'tmp'
    tmp.mkdir(mode=0o700)
    return dict(env, HOME=str(home), XDG_CACHE_HOME=str(home / '.cache'),
                XDG_CONFIG_HOME=str(home / '.config'), XDG_DATA_HOME=str(home / '.local' / 'share'),
                XDG_STATE_HOME=str(home / '.local' / 'state'), TMPDIR=str(tmp),
                ROUNDTABLE_MAGPIE_PORT=str(port), WEAVER_SMOKE_ERROR_LOG=str(root / 'desktop-startup.log'))


def launch(launcher, root, project, port):
    env = smoke_environment(root, port)
    command = [str(launcher), '--smoke-test', '--data-dir', str(root / 'data'), '--workspace', str(project)]
    with (root / 'desktop-output.log').open('wb') as output:
        with subprocess.Popen(command, cwd=launcher.parent, env=env, stdin=subprocess.DEVNULL,
                              stdout=output, stderr=subprocess.STDOUT, start_new_session=True) as process:
            try:
                return process.wait(timeout=SMOKE_TIMEOUT)
            except subprocess.TimeoutExpired:
                raise RuntimeError(f'Desktop did not close within {SMOKE_TIMEOUT} seconds') from None
            finally:
                if process.returncode != 0:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass


def check_result(root, status, calls, project, original):
    if status != 0:
        raise RuntimeError(f'Desktop exited with status {status}')
    ready = root / 'desktop-ready'
    if not ready.is_file() or ready.read_bytes() != b'ready':
        raise RuntimeError('Desktop exited without the native window readiness marker')
    if calls != 1:
        raise RuntimeError(f'Expected one loopback model call, observed {calls}')
    if workspace_state(project) != original:
        raise RuntimeError('The read-only smoke task modified its fixture workspace')
    if not (root / 'data' / 'rooms.sqlite3').is_file():
        raise RuntimeError('Weaver did not create its database in the throwaway data directory')


def report_logs(root):
    for name in ('desktop-startup.log', 'desktop-output.log'):
        try:
            with (root / name).open(encoding='utf-8', errors='replace') as stream:
                details = stream.read(8000).strip()
        except OSError:
            continue
        if details:
            details = re.sub(r'(?<=#token=)[\w-]+', '[redacted]', details)
            print(f'{name}: {details}', file=sys.stderr, flush=True)


def run(archive, system, arch):
    with tempfile.TemporaryDirectory(prefix='weaver-desktop-smoke-') as directory:
        root = Path(directory).resolve()
        extracted = root / 'package'
        extracted.mkdir()
        digest = unpack(archive, extracted)
        launcher = extracted / LAUNCHERS[system]
        check_launcher(launcher, system, arch)
        project = root / 'project'
        project.mkdir()
        (project / 'sample.txt').write_bytes(b'Original\n')
        (project / 'token.txt').write_bytes(b'fake, never sent')
        original = workspace_state(project)
        try:
            with loopback_gateway() as gateway:
                status = launch(launcher, root, project, gateway.server_port)
                check_result(root, status, gateway.calls, project, original)
        except (OSError, RuntimeError):
            report_logs(root)
            raise
    with archive.open('rb') as stream:
        if file_digest(stream, 'sha256').hexdigest() != digest:
            raise RuntimeError('Package SHA-256 changed during the smoke test')
    print(f'PASS {archive.name} SHA-256 {digest}')


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog='On headless Linux, run under xvfb-run -a.')
    parser.add_argument('archive', type=Path)
    parser.add_argument('--arch', choices=ELF_MACHINES, help='expected architecture (defaults to archive name)')
    parser.add_argument('--platform', choices=LAUNCHERS, help='expected platform (defaults to archive name)')
    parser.add_argument('--version', help='expected version (defaults to archive name)')
    args = parser.parse_args()
    match = re.fullmatch(ARCHIVE_NAME, args.archive.name)
    if not match:
        parser.error('expected a weaver-<version>-<linux|macos>-<x64|arm64>-desktop.tar.gz archive')
    version, system, arch = match.groups()
    if ((args.arch and args.arch != arch) or (args.platform and args.platform != system)
            or (args.version and args.version != version)):
        parser.error(f'archive name reports {system}-{arch} and {version}, which do not match the requested target')
    host = SYSTEMS.get(sys.platform), ARCHITECTURES.get(platform.machine().lower())
    if host != (system, arch):
        parser.error(f'{system}-{arch} archive requires a matching native host (running {sys.platform}/{platform.machine()})')
    try:
        run(args.archive.resolve(strict=True), system, arch)
    except (OSError, RuntimeError, tarfile.TarError) as exc:
        sys.exit(f'FAIL {args.archive.name}: {exc}')


if __name__ == '__main__':
    main()
