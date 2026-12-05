import io
import os
from pathlib import Path
from types import SimpleNamespace
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from agent_roundtable import __version__
from scripts import build_browser


def isolated_flags():
    flags = vars(type(build_browser.sys.flags))
    return SimpleNamespace(**{name: getattr(build_browser.sys.flags, name)
                             for name in flags if not name.startswith('_')} | {'isolated': True})


class BuildBrowserTests(unittest.TestCase):
    def test_opt_in_macos_desktop_packages_app_without_modifying_bundle(self):
        def pyinstaller(command, **kwargs):
            if 'PyInstaller.utils.cliutils.makespec' in command:
                self.assertIn('--windowed', command)
                self.assertIn('webview.platforms.cocoa', command)
                self.assertNotIn('webview', command)
                entry = Path(command[-1])
                self.assertIn('from server.desktop import main', entry.read_text(encoding='utf-8'))
                spec = Path(command[command.index('--specpath') + 1]) / 'weaver-desktop.spec'
                spec.write_text("app = BUNDLE(\n    coll,\n    name='weaver-desktop.app',\n)\n", encoding='utf-8')
            else:
                spec = Path(command[-1]).read_text(encoding='utf-8')
                self.assertIn("name='Weaver.app'", spec)
                self.assertIn(f'version={__version__!r}', spec)
                dist = Path(command[command.index('--distpath') + 1])
                app = dist / 'Weaver.app' / 'Contents' / 'MacOS'
                app.mkdir(parents=True)
                (app / 'weaver-desktop').write_bytes(b'app fixture')
                if os.name != 'nt':
                    (app / 'launcher-link').symlink_to('weaver-desktop')

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'pyvenv.cfg').write_text('include-system-site-packages = false\n', encoding='utf-8')
            stdlib = root / 'stdlib'
            stdlib.mkdir()
            (stdlib / 'LICENSE.txt').write_text('Python license fixture', encoding='utf-8')
            output = root / 'dist'
            with (patch.object(build_browser.sys, 'argv', ['build_browser.py', str(output), '--desktop']),
                  patch.object(build_browser.sys, 'platform', 'darwin'),
                  patch.object(build_browser.sys, 'flags', isolated_flags()),
                  patch.object(build_browser.sys, 'prefix', str(root)),
                  patch.object(build_browser.sys, 'path', build_browser.sys.path[:]),
                  patch.object(build_browser.platform, 'machine', return_value='arm64'),
                  patch.object(build_browser.sysconfig, 'get_path', return_value=str(stdlib)),
                  patch.object(build_browser.importlib.metadata, 'distributions', return_value=[]),
                  patch.object(build_browser.subprocess, 'run', side_effect=pyinstaller),
                  patch('sys.stdout', new_callable=io.StringIO)):
                build_browser.main()
            [archive] = output.iterdir()
            self.assertEqual(archive.name, f'weaver-{__version__}-macos-arm64-desktop.tar.gz')
            with tarfile.open(archive) as package:
                expected = {
                    'Weaver', 'Weaver/LICENSE.md', 'Weaver/NOTICE', 'Weaver/README.md',
                    'Weaver/Third-party-licenses', 'Weaver/Third-party-licenses/Python-LICENSE.txt',
                    'Weaver/Weaver.app', 'Weaver/Weaver.app/Contents',
                    'Weaver/Weaver.app/Contents/MacOS', 'Weaver/Weaver.app/Contents/MacOS/weaver-desktop',
                }
                if os.name != 'nt':
                    name = 'Weaver/Weaver.app/Contents/MacOS/launcher-link'
                    expected.add(name)
                    link = package.getmember(name)
                    self.assertTrue(link.issym())
                    self.assertEqual(link.linkname, 'weaver-desktop')
                self.assertEqual(set(package.getnames()), expected)
                for member in package.getmembers():
                    self.assertEqual((member.uid, member.gid, member.uname, member.gname), (0, 0, '', ''))
                readme = package.extractfile('Weaver/README.md')
                self.assertEqual(readme.read(), (build_browser.ROOT / 'docs' / 'DESKTOP-PREVIEW.md').read_bytes())

    def test_linux_desktop_requires_system_gi_for_the_build_python_abi(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'pyvenv.cfg').write_text('include-system-site-packages = false\n', encoding='utf-8')
            system_packages = root / 'dist-packages'
            (system_packages / 'gi').mkdir(parents=True)
            (system_packages / 'gi' / '_gi.cpython-311-x86_64-linux-gnu.so').touch()
            with (patch.object(build_browser.sys, 'argv', ['build_browser.py', str(root / 'dist'), '--desktop']),
                  patch.object(build_browser.sys, 'platform', 'linux'),
                  patch.object(build_browser.sys, 'flags', isolated_flags()),
                  patch.object(build_browser.sys, 'prefix', str(root)),
                  patch.object(build_browser, 'SYSTEM_GI', system_packages),
                  patch.object(build_browser.platform, 'machine', return_value='x86_64'),
                  patch.object(build_browser.sysconfig, 'get_config_var', return_value='.cpython-313-x86_64-linux-gnu.so'),
                  patch('sys.stderr', new_callable=io.StringIO) as stderr,
                  self.assertRaises(SystemExit) as error):
                build_browser.main()
            self.assertEqual(error.exception.code, 2)
            self.assertFalse((root / 'dist').exists())
            self.assertIn('Install Debian 12 python3-gi and build with a venv created by /usr/bin/python3.',
                          stderr.getvalue())


if __name__ == '__main__':
    unittest.main()
