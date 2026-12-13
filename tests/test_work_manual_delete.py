import codecs
import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server.work_files import MAX_TEXT, WorkspaceFiles


class ManualDeleteTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / 'workspace'
        self.root.mkdir()
        self.files = WorkspaceFiles(self.root)

    def test_delete_and_restore_exact_bytes(self):
        folder = self.root / 'docs'
        folder.mkdir()
        target = folder / 'notes.txt'
        path = 'docs/notes.txt'
        text = '稿 🌱\r\nsecond\nlast\r\ufeff'
        samples = {
            'utf-8': text.encode('utf-8'),
            'utf-8-sig': codecs.BOM_UTF8 + text.encode('utf-8'),
            'utf-16-le': codecs.BOM_UTF16_LE + text.encode('utf-16-le'),
            'utf-16-be': codecs.BOM_UTF16_BE + text.encode('utf-16-be'),
        }
        for encoding, original in samples.items():
            with self.subTest(encoding=encoding):
                target.write_bytes(original)
                preview = self.files.preview_delete(path)
                self.assertEqual(preview, {
                    'text': text, 'sha256': hashlib.sha256(original).hexdigest(), 'encoding': encoding,
                })
                self.assertIsNone(self.files.delete_existing(path, preview['sha256']))
                self.assertFalse(target.exists())
                self.assertIsNone(self.files.restore_deleted(path, preview['text'], preview['encoding']))
                self.assertEqual(target.read_bytes(), original)
                self.assertEqual(list(folder.iterdir()), [target])

    def test_delete_rejects_a_stale_byte_digest(self):
        target = self.root / 'notes.txt'
        target.write_bytes(b'note')
        preview = self.files.preview_delete(target.name)
        modified = codecs.BOM_UTF8 + b'note'
        target.write_bytes(modified)
        for digest in (preview['sha256'], None, ''):
            with self.subTest(digest=digest), self.assertRaises(ValueError):
                self.files.delete_existing(target.name, digest)
        self.assertEqual(target.read_bytes(), modified)

    def test_restore_refuses_a_recreated_destination(self):
        target = self.root / 'notes.txt'
        target.write_bytes(b'delete me')
        preview = self.files.preview_delete(target.name)
        self.files.delete_existing(target.name, preview['sha256'])
        target.write_bytes(b'keep me')
        with self.assertRaises(FileExistsError):
            self.files.restore_deleted(target.name, preview['text'], preview['encoding'])
        self.assertEqual(target.read_bytes(), b'keep me')
        self.assertEqual(list(self.root.iterdir()), [target])

    def test_office_and_pdf_are_outside_manual_delete_scope(self):
        for name in ('drawing.pdf', 'report.docx', 'budget.xlsx', 'slides.pptx', '../escape.txt'):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    self.files.preview_delete(name)
                with self.assertRaises(ValueError):
                    self.files.delete_existing(name, hashlib.sha256(b'data').hexdigest())
                with self.assertRaises(ValueError):
                    self.files.restore_deleted(name, 'data', 'utf-8')

    def test_delete_refuses_oversized_or_invalid_text_even_with_matching_digest(self):
        target = self.root / 'notes.txt'
        for data in (b'\x00', b'\xff', b'a' * (MAX_TEXT + 1),
                     codecs.BOM_UTF16_LE + '界'.encode('utf-16-le') * (MAX_TEXT // 2 - 1)):
            with self.subTest(size=len(data)):
                target.write_bytes(data)
                with self.assertRaises(ValueError):
                    self.files.preview_delete(target.name)
                with self.assertRaises(ValueError):
                    self.files.delete_existing(target.name, hashlib.sha256(data).hexdigest())
                self.assertEqual(target.read_bytes(), data)

    def test_restore_rejects_invalid_metadata(self):
        for text, encoding in (('data', 'latin1'), ('data', None), (b'data', 'utf-8'),
                               ('\0', 'utf-8'), ('a' * (MAX_TEXT // 2), 'utf-16-le')):
            with self.subTest(encoding=encoding, size=len(text)), self.assertRaises(ValueError):
                self.files.restore_deleted('notes.txt', text, encoding)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_hardlinked_file_is_refused(self):
        outside = self.root.parent / 'outside.txt'
        outside.write_bytes(b'outside')
        alias = self.root / 'notes.txt'
        os.link(outside, alias)
        with self.assertRaises((OSError, ValueError)):
            self.files.preview_delete(alias.name)
        with self.assertRaises((OSError, ValueError)):
            self.files.delete_existing(alias.name, hashlib.sha256(b'outside').hexdigest())
        self.assertEqual(alias.read_bytes(), b'outside')
        self.assertEqual(outside.read_bytes(), b'outside')

    def test_redirected_parent_is_refused(self):
        outside = self.root.parent / 'outside'
        outside.mkdir()
        target = outside / 'notes.txt'
        target.write_bytes(b'outside')
        inside = self.root / 'inside'
        if os.name == 'nt':
            import _winapi
            _winapi.CreateJunction(str(outside), str(inside))
        else:
            inside.symlink_to(outside, target_is_directory=True)
        with self.assertRaises((OSError, ValueError)):
            self.files.preview_delete('inside/notes.txt')
        with self.assertRaises((OSError, ValueError)):
            self.files.delete_existing('inside/notes.txt', hashlib.sha256(b'outside').hexdigest())
        with self.assertRaises((OSError, ValueError)):
            self.files.restore_deleted('inside/new.txt', 'data', 'utf-8')
        self.assertEqual(list(outside.iterdir()), [target])
        self.assertEqual(target.read_bytes(), b'outside')

    @unittest.skipUnless(os.name == 'nt', 'Windows uses an exclusive file handle')
    def test_windows_holds_exact_file_until_deletion(self):
        parent = self.root / 'docs'
        parent.mkdir()
        target = parent / 'notes.txt'
        target.write_bytes(b'original')
        path = 'docs/notes.txt'
        preview = self.files.preview_delete(path)
        verify_directory = self.files.verify_directory

        def attempt_replace(parts, expected):
            with self.assertRaises(PermissionError):
                target.write_bytes(b'changed')
            with self.assertRaises(PermissionError):
                target.rename(target.with_name('moved.txt'))
            with self.assertRaises(PermissionError):
                parent.rename(parent.with_name('moved'))
            verify_directory(parts, expected)

        with patch.object(self.files, 'verify_directory', side_effect=attempt_replace) as verify:
            self.files.delete_existing(path, preview['sha256'])
            verify.assert_called_once()
        self.assertEqual(list(parent.iterdir()), [])

    @unittest.skipUnless(os.name == 'nt', 'Windows opens the restore temp file by path')
    def test_windows_pins_ancestors_before_creating_restore_temp(self):
        parent = self.root / 'docs'
        parent.mkdir()
        original_open = os.open
        attempts = []

        def attempt_move(name, flags, mode, **kwargs):
            for ancestor in (self.root, parent):
                with self.assertRaises(PermissionError):
                    ancestor.rename(ancestor.with_name('moved'))
                attempts.append(ancestor)
            return original_open(name, flags, mode, **kwargs)

        with patch('server.work_files.os.open', side_effect=attempt_move):
            self.files.restore_deleted('docs/notes.txt', 'data', 'utf-8')
        self.assertEqual(attempts, [self.root, parent])
        self.assertEqual((parent / 'notes.txt').read_bytes(), b'data')

    @unittest.skipIf(os.name == 'nt', 'Windows pins each parent against rename')
    def test_posix_revalidates_parent_before_deletion(self):
        parent = self.root / 'docs'
        parent.mkdir()
        target = parent / 'notes.txt'
        target.write_bytes(b'original')
        preview = self.files.preview_delete('docs/notes.txt')
        detached = self.root / 'moved'
        verify_directory = self.files.verify_directory

        def replace_parent(parts, expected):
            parent.rename(detached)
            parent.mkdir()
            target.write_bytes(b'replacement')
            verify_directory(parts, expected)

        with patch.object(self.files, 'verify_directory', side_effect=replace_parent):
            with self.assertRaisesRegex(ValueError, 'directory changed'):
                self.files.delete_existing('docs/notes.txt', preview['sha256'])
        self.assertEqual(target.read_bytes(), b'replacement')
        self.assertEqual((detached / target.name).read_bytes(), b'original')

    @unittest.skipIf(os.name == 'nt', 'Windows pins each parent against rename')
    def test_posix_revalidates_parent_before_publishing_restore(self):
        parent = self.root / 'docs'
        parent.mkdir()
        detached = self.root / 'moved'
        verify_directory = self.files.verify_directory

        def replace_parent(parts, expected):
            parent.rename(detached)
            parent.mkdir()
            verify_directory(parts, expected)

        with patch.object(self.files, 'verify_directory', side_effect=replace_parent):
            with self.assertRaisesRegex(ValueError, 'directory changed'):
                self.files.restore_deleted('docs/notes.txt', 'data', 'utf-8')
        self.assertEqual(list(parent.iterdir()), [])
        self.assertEqual(list(detached.iterdir()), [])
