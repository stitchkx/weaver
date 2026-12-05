"""Build a native Linux or macOS Weaver package in an isolated venv.

Install `pip install . pyinstaller` in the venv before invoking with `python -I`.
Build and smoke-test on the target OS and architecture. On Linux, use an older
supported glibc distribution with binutils installed for wider compatibility.
For either desktop preview, also install `pywebview==6.2.1`. For Linux desktop,
use Debian 12's /usr/bin/python3 and install the distro's python3-gi, GTK 3 and
WebKitGTK 4.1 introspection packages.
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
SYSTEM_GI = Path('/usr/lib/python3/dist-packages')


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
    parser.add_argument('--desktop', action='store_true', help='build a native desktop preview')
    args = parser.parse_args()
    system = {'linux': 'linux', 'darwin': 'macos'}.get(sys.platform)
    architecture = {'x86_64': 'x64', 'aarch64': 'arm64', 'arm64': 'arm64'}.get(platform.machine().lower())
    if not system or not architecture:
        parser.error('Use a 64-bit Linux or macOS build host.')
    if (not sys.flags.isolated or sys.prefix == sys.base_prefix or
            'include-system-site-packages = true' in Path(sys.prefix, 'pyvenv.cfg').read_text().lower()):
        parser.error('Run with python -I in a venv without system site packages.')
    linux_desktop = args.desktop and system == 'linux'
    macos_desktop = args.desktop and system == 'macos'
    if linux_desktop:
        suffix = sysconfig.get_config_var('EXT_SUFFIX')
        if not (SYSTEM_GI / 'gi' / f'_gi{suffix}').is_file():
            parser.error('Install Debian 12 python3-gi and build with a venv created by /usr/bin/python3.')
    sys.path.insert(0, str(ROOT))
    from agent_roundtable import __version__

    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    edition = 'desktop' if args.desktop else 'browser'
    archive = output / f'weaver-{__version__}-{system}-{architecture}-{edition}.tar.gz'
    if archive.exists():
        parser.error(f'Output already exists: {archive.name}')
    with tempfile.TemporaryDirectory() as scratch:
        tmp = Path(scratch)
        name = 'weaver-desktop' if args.desktop else 'weaver'
        entry = tmp / f'weaver_{edition}.py'
        if args.desktop:
            startup = '    from server.desktop import main\n    raise SystemExit(main())\n'
            if linux_desktop:
                # The distro owns PyGObject and its native dependencies. Import only at runtime.
                startup = f'    import sys\n    sys.path.append({SYSTEM_GI.as_posix()!r})\n' + startup
        else:
            startup = ('    import sys\n'
                       '    from server.__main__ import main\n'
                       '    raise SystemExit(main(["local", *sys.argv[1:]]))\n')
        entry.write_text('if __name__ == "__main__":\n'
                         '    from multiprocessing import freeze_support\n'
                         '    freeze_support()\n' + startup, encoding='utf-8')
        options = ['--exclude-module', 'webview']
        if macos_desktop:
            options = ['--windowed', '--osx-bundle-identifier', 'io.github.stitchkx.weaver',
                       '--icon', str(ROOT / 'web' / 'weaver.ico'),
                       '--hidden-import', 'webview.platforms.cocoa']
        elif linux_desktop:
            options = ['--hidden-import', 'webview.platforms.gtk', '--exclude-module', 'gi']
        subprocess.run([
            sys.executable, '-I', '-m', 'PyInstaller.utils.cliutils.makespec', '--onedir',
            '--name', name, '--paths', str(ROOT), '--specpath', str(tmp),
            '--add-data', f'{ROOT / "web"}:web', '--add-data', f'{ROOT / "server" / "CHATGPT-LOCAL.md"}:server',
            '--collect-data', 'pptx', '--copy-metadata', 'python-pptx',
            '--exclude-module', 'tkinter', *options, str(entry),
        ], check=True, cwd=ROOT)
        spec = tmp / f'{name}.spec'
        if system == 'linux':
            # Keep distro libraries under the distribution's package management.
            boundary = '\npyz = PYZ('
            replace_spec(spec, boundary, '\na.exclude_system_libraries()\n' + boundary)
        elif macos_desktop:
            replace_spec(spec, "    name='weaver-desktop.app',\n",
                         f"    name='Weaver.app',\n    version={__version__!r},\n"
                         "    info_plist={'CFBundleName': 'Weaver', 'CFBundleDisplayName': 'Weaver',\n"
                         f"                'CFBundleVersion': {__version__!r},\n"
                         "                'NSAppTransportSecurity': {'NSAllowsLocalNetworking': True}},\n")
        subprocess.run([sys.executable, '-I', '-m', 'PyInstaller', '--noconfirm', '--clean',
                        '--distpath', str(tmp / 'dist'), '--workpath', str(tmp / 'build'), str(spec)],
                       check=True, cwd=ROOT)
        app = tmp / 'dist' / name
        if macos_desktop:
            # Keep notices beside the app so its ad-hoc signature covers the final bundle.
            app = tmp / 'Weaver'
            app.mkdir()
            (tmp / 'dist' / 'Weaver.app').rename(app / 'Weaver.app')
        copy_notices(app)
        readme = 'DESKTOP-PREVIEW.md' if args.desktop else 'BROWSER-EDITION.md'
        shutil.copyfile(ROOT / 'docs' / readme, app / 'README.md')
        with tempfile.NamedTemporaryFile(dir=output, delete=False) as stream:
            archive_tmp = Path(stream.name)
        try:
            with tarfile.open(archive_tmp, 'w:gz') as package:
                package.add(app, arcname='Weaver', filter=public_entry)
            archive_tmp.replace(archive)
        finally:
            archive_tmp.unlink(missing_ok=True)
    print(archive)


def replace_spec(spec, boundary, replacement):
    content = spec.read_text(encoding='utf-8')
    if content.count(boundary) != 1:
        raise RuntimeError('PyInstaller spec template changed.')
    spec.write_text(content.replace(boundary, replacement), encoding='utf-8')


def public_entry(entry):
    parts = Path(entry.name).parts
    if 'Weaver.app' not in parts and ('__pycache__' in parts or entry.name.endswith('.pyc')):
        return None
    entry.uid = entry.gid = 0
    entry.uname = entry.gname = ''
    return entry


if __name__ == '__main__':
    main()
