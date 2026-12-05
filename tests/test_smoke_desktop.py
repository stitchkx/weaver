"""Exercise native archive validation on any Python host."""
from contextlib import redirect_stderr
from hashlib import sha256
from io import BytesIO, StringIO
import os
from pathlib import Path
import struct
import tarfile
import tempfile
import unittest

from scripts import smoke_desktop


class NativeSmokeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def test_launcher_headers_match_the_declared_architecture(self):
        launcher = self.root / 'launcher.exe'  # Windows exposes execute bits for this extension.
        for arch, elf_machine, mach_cpu in [('x64', 0x3E, 0x01000007), ('arm64', 0xB7, 0x0100000C)]:
            elf = bytearray(64)
            elf[:7] = b'\x7fELF\x02\x01\x01'
            struct.pack_into('<HH', elf, 16, 3, elf_machine)
            mach = bytearray(32)
            struct.pack_into('<4sIII', mach, 0, b'\xcf\xfa\xed\xfe', mach_cpu, 0, 2)
            for system, header in [('linux', elf), ('macos', mach)]:
                with self.subTest(system=system, arch=arch):
                    launcher.write_bytes(header)
                    launcher.chmod(0o700)
                    smoke_desktop.check_launcher(launcher, system, arch)
                    other_arch = 'arm64' if arch == 'x64' else 'x64'
                    with self.assertRaisesRegex(RuntimeError, f'expected {other_arch}'):
                        smoke_desktop.check_launcher(launcher, system, other_arch)
                    other_system = 'macos' if system == 'linux' else 'linux'
                    with self.assertRaisesRegex(RuntimeError, 'Expected a .*executable'):
                        smoke_desktop.check_launcher(launcher, other_system, arch)

    def test_unpack_hashes_the_archive_bytes(self):
        archive = self.root / 'fixture.tar.gz'
        data = b'fixture'
        with tarfile.open(archive, 'w:gz') as package:
            entry = tarfile.TarInfo('Weaver/weaver-desktop')
            entry.size = len(data)
            entry.mode = 0o755
            package.addfile(entry, BytesIO(data))
        extracted = self.root / 'package'
        extracted.mkdir()
        digest = smoke_desktop.unpack(archive, extracted)
        self.assertEqual(digest, sha256(archive.read_bytes()).hexdigest())
        self.assertEqual((extracted / 'Weaver' / 'weaver-desktop').read_bytes(), data)

    @unittest.skipUnless(os.name == 'posix', 'Native bundles use POSIX symlinks')
    def test_unpack_preserves_relative_app_bundle_links(self):
        archive = self.root / 'bundle.tar.gz'
        bundle = 'Weaver/Weaver.app/Contents'
        with tarfile.open(archive, 'w:gz') as package:
            target = tarfile.TarInfo(f'{bundle}/Frameworks/payload')
            target.size = 7
            package.addfile(target, BytesIO(b'payload'))
            link = tarfile.TarInfo(f'{bundle}/Resources/payload')
            link.type = tarfile.SYMTYPE
            link.linkname = '../Frameworks/payload'
            package.addfile(link)
        extracted = self.root / 'package'
        extracted.mkdir()
        smoke_desktop.unpack(archive, extracted)
        linked_payload = extracted / link.name
        self.assertTrue(linked_payload.is_symlink())
        self.assertEqual(linked_payload.read_bytes(), b'payload')

    def test_unpack_rejects_paths_outside_the_package_tree(self):
        archive = self.root / 'fixture.tar.gz'
        extracted = self.root / 'package'
        extracted.mkdir()
        with tarfile.open(archive, 'w:gz') as package:
            package.addfile(tarfile.TarInfo('Weaver/../escape'))
        with self.assertRaisesRegex(RuntimeError, 'Unexpected package member'):
            smoke_desktop.unpack(archive, extracted)
        with tarfile.open(archive, 'w:gz') as package:
            link = tarfile.TarInfo('Weaver/escape')
            link.type = tarfile.SYMTYPE
            link.linkname = '../../escape'
            package.addfile(link)
        with self.assertRaises(tarfile.FilterError):
            smoke_desktop.unpack(archive, extracted)
        self.assertFalse((self.root / 'escape').exists())

    def test_success_requires_a_clean_exit_marker_one_call_and_unchanged_workspace(self):
        project = self.root / 'project'
        project.mkdir()
        sample = project / 'sample.txt'
        sample.write_bytes(b'Original\n')
        before = smoke_desktop.workspace_state(project)
        result = smoke_desktop.check_result
        ready = self.root / 'desktop-ready'
        ready.write_bytes(b'ready\n')
        data = self.root / 'data'
        data.mkdir()
        (data / 'rooms.sqlite3').touch()
        with self.assertRaisesRegex(RuntimeError, 'exited with status 3'):
            result(self.root, 3, 1, project, before)
        with self.assertRaisesRegex(RuntimeError, 'readiness marker'):
            result(self.root, 0, 1, project, before)
        ready.write_bytes(b'ready')
        with self.assertRaisesRegex(RuntimeError, 'one loopback model call'):
            result(self.root, 0, 0, project, before)
        result(self.root, 0, 1, project, before)
        sample.write_bytes(b'Changed')
        with self.assertRaisesRegex(RuntimeError, 'modified its fixture workspace'):
            result(self.root, 0, 1, project, before)

    def test_failure_logs_redact_the_bootstrap_token(self):
        bootstrap = '-'.join(('example', '01_ab'))
        (self.root / 'desktop-startup.log').write_text(
            f'Could not load http://127.0.0.1:1234/#token={bootstrap}', encoding='utf-8')
        errors = StringIO()
        with redirect_stderr(errors):
            smoke_desktop.report_logs(self.root)
        self.assertIn('Could not load http://127.0.0.1:1234/#token=[redacted]', errors.getvalue())
        self.assertNotIn(bootstrap, errors.getvalue())


if __name__ == '__main__':
    unittest.main()
