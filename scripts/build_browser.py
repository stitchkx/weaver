"""Build a native Linux or macOS browser-edition package in an isolated venv.

Install `pip install . pyinstaller` in the venv before invoking with `python -I`.
Build and smoke-test on the target OS and architecture. On Linux, use an older
supported glibc distribution with binutils installed for wider compatibility.
"""
import argparse
import importlib.metadata
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import sysconfig
import tarfile
import tempfile


ROOT = Path(__file__).resolve().parents[1]


def copy_notices(app):
    for name in ('LICENSE.md', 'NOTICE'):
        shutil.copyfile(ROOT / name, app / name)
    licenses = app / 'Third-party-licenses'
    licenses.mkdir()
    shutil.copyfile(Path(sysconfig.get_path('stdlib')) / 'LICENSE.txt', licenses / 'Python-LICENSE.txt')
    build_tools = {'agent-roundtable', 'pip', 'setuptools', 'wheel'}
    for dist in importlib.metadata.distributions():
        if dist.metadata['Name'].lower().replace('_', '-') in build_tools:
            continue
        for path in dist.files or ():
            if len(path.parts) < 2 or not path.parts[0].endswith('.dist-info'):
                continue
            if path.parts[1] == 'licenses' or path.name.upper().startswith(('LICENSE', 'COPYING', 'NOTICE')):
                output = licenses.joinpath(*path.parts)
                output.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(dist.locate_file(path), output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    system = {'linux': 'linux', 'darwin': 'macos'}.get(sys.platform)
    architecture = {'x86_64': 'x64', 'aarch64': 'arm64', 'arm64': 'arm64'}.get(platform.machine().lower())
    if not system or not architecture:
        parser.error('Use a 64-bit Linux or macOS build host.')
    if (not sys.flags.isolated or sys.prefix == sys.base_prefix or
            'include-system-site-packages = true' in Path(sys.prefix, 'pyvenv.cfg').read_text().lower()):
        parser.error('Run with python -I in a venv without system site packages.')
    sys.path.insert(0, str(ROOT))
    from agent_roundtable import __version__

    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    archive = output / f'weaver-{__version__}-{system}-{architecture}-browser.tar.gz'
    if archive.exists():
        parser.error(f'Output already exists: {archive.name}')
    with tempfile.TemporaryDirectory() as scratch:
        tmp = Path(scratch)
        entry = tmp / 'weaver_browser.py'
        entry.write_text('if __name__ == "__main__":\n'
                         '    from multiprocessing import freeze_support\n'
                         '    freeze_support()\n'
                         '    import sys\n'
                         '    from server.__main__ import main\n'
                         '    raise SystemExit(main(["local", *sys.argv[1:]]))\n', encoding='utf-8')
        subprocess.run([
            sys.executable, '-I', '-m', 'PyInstaller.utils.cliutils.makespec', '--onedir',
            '--name', 'weaver', '--paths', str(ROOT), '--specpath', str(tmp),
            '--add-data', f'{ROOT / "web"}:web', '--add-data', f'{ROOT / "server" / "CHATGPT-LOCAL.md"}:server',
            '--collect-data', 'pptx', '--copy-metadata', 'python-pptx',
            '--exclude-module', 'webview', '--exclude-module', 'tkinter', str(entry),
        ], check=True, cwd=ROOT)
        spec = tmp / 'weaver.spec'
        if system == 'linux':
            # Keep distro libraries under the distribution's package management.
            content = spec.read_text(encoding='utf-8')
            boundary = '\npyz = PYZ('
            if content.count(boundary) != 1:
                raise RuntimeError('PyInstaller spec template changed.')
            spec.write_text(content.replace(boundary, '\na.exclude_system_libraries()\n' + boundary), encoding='utf-8')
        subprocess.run([sys.executable, '-I', '-m', 'PyInstaller', '--noconfirm', '--clean',
                        '--distpath', str(tmp / 'dist'), '--workpath', str(tmp / 'build'), str(spec)],
                       check=True, cwd=ROOT)
        app = tmp / 'dist' / 'weaver'
        copy_notices(app)
        shutil.copyfile(ROOT / 'docs' / 'BROWSER-EDITION.md', app / 'README.md')
        with tempfile.NamedTemporaryFile(dir=output, delete=False) as stream:
            archive_tmp = Path(stream.name)
        try:
            with tarfile.open(archive_tmp, 'w:gz') as package:
                package.add(app, arcname='Weaver', filter=public_entry)
            archive_tmp.replace(archive)
        finally:
            archive_tmp.unlink(missing_ok=True)
    print(archive)


def public_entry(entry):
    if '__pycache__' in Path(entry.name).parts or entry.name.endswith('.pyc'):
        return None
    entry.uid = entry.gid = 0
    entry.uname = entry.gname = ''
    return entry


if __name__ == '__main__':
    main()
