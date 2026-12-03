import codecs
import hashlib
import importlib.util
import os
import tempfile
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from server import work_files
from server.work_files import WorkspaceFiles


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / 'selected'
        self.root.mkdir()
        self.ws = WorkspaceFiles(self.root)

    def test_utf8_compare_and_edit(self):
        (self.root / 'dir').mkdir()
        for path in ['a.py', 'dir/b.md', 'table.csv', 'data.json']:
            with self.subTest(path=path):
                saved = self.ws.apply(path, 'a\r\n文\n', None)
                self.assertEqual(saved, self.ws.read(path))
                self.assertEqual(saved['sha256'], hashlib.sha256((self.root / path).read_bytes()).hexdigest())
                with self.assertRaises(FileExistsError):
                    self.ws.apply(path, 'overwrite', None)
                (self.root / path).write_bytes(b'other')
                with self.assertRaises(ValueError):
                    self.ws.apply(path, 'overwrite', saved['sha256'])
                old = self.ws.read(path)
                self.assertEqual(old['text'], 'other')
                self.ws.apply(path, 'x', old['sha256'])
                self.assertEqual((self.root / path).read_bytes(), b'x')
        self.assertEqual(self.ws.list_files(), ['a.py', 'data.json', 'dir/b.md', 'table.csv'])

    def test_bom_text_preserves_encoding_and_checks_original_bytes(self):
        path = self.root / 'notes.txt'
        before, after = '现场\r\n原稿\r\n', '现场\r\n修订 🌱\r\n'
        for bom, encoding in ((codecs.BOM_UTF8, 'utf-8'), (codecs.BOM_UTF16_LE, 'utf-16-le'),
                              (codecs.BOM_UTF16_BE, 'utf-16-be')):
            with self.subTest(encoding=encoding):
                original = bom + before.encode(encoding)
                path.write_bytes(original)
                preview = self.ws.read('notes.txt')
                self.assertEqual(preview['text'], before)
                self.assertEqual(preview['sha256'], hashlib.sha256(original).hexdigest())
                path.write_bytes(before.encode('utf-8'))
                with self.assertRaises(ValueError):
                    self.ws.apply('notes.txt', after, preview['sha256'])
                self.assertEqual(path.read_bytes(), before.encode('utf-8'))
                path.write_bytes(original)
                result = self.ws.apply('notes.txt', after, preview['sha256'])
                self.assertEqual(path.read_bytes(), bom + after.encode(encoding))
                self.assertEqual(result, self.ws.read('notes.txt'))
                self.assertEqual(result['text'], after)
                if encoding != 'utf-8':
                    with self.assertRaises(ValueError):
                        self.ws.apply('notes.txt', 'a' * (work_files.MAX_TEXT // 2), result['sha256'])
                    self.assertEqual(path.read_bytes(), bom + after.encode(encoding))

    def test_concurrent_writers(self):
        for digest in (None, hashlib.sha256(b'old').hexdigest()):
            if digest:
                (self.root / 'x.md').write_bytes(b'old')
            def attempt(i):
                try:
                    return WorkspaceFiles(self.root).apply('x.md', str(i), digest)
                except (OSError, ValueError):
                    return None
            with ThreadPoolExecutor(max_workers=4) as pool:
                successes = list(filter(None, pool.map(attempt, range(8))))
            self.assertEqual(successes, [self.ws.read('x.md')])

    def test_rejected_paths_and_listing(self):
        for name in ['.env', 'Credentials.json', 'access_token.json', '.git', 'private-key.md', 'NUL.txt',
                     'COM¹.py', 'a.txt:stream', 'x/../p.txt', '/x.md', 'C:/a.txt', 'x\\a.md',
                     'dir./a.md', 'PRIVATE~1/a.md', 'dir /a.md', 'a//x.md', 'a.pdf']:
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.ws.apply(name, 'data', None)
        (self.root / 'client_secret.json').touch()
        (self.root / '.git').mkdir()
        (self.root / '.git' / 'a.md').touch()
        (self.root / 'unsupported.exe').touch()
        self.assertEqual(self.ws.list_files(), [])
        with self.assertRaises(ValueError):
            WorkspaceFiles('.')

    def test_directory_link_and_hardlink(self):
        outside = self.root.parent / 'external'
        outside.mkdir()
        original = outside / 'sample.txt'
        original.write_bytes(b'outside')
        link = self.root / 'dir'
        if os.name == 'nt':
            import _winapi
            _winapi.CreateJunction(str(outside), str(link))
        else:
            link.symlink_to(outside, target_is_directory=True)
        os.link(original, self.root / 'alias.txt')
        self.assertEqual(self.ws.list_files(), [])
        for name in ['dir/sample.txt', 'alias.txt']:
            with self.subTest(name=name), self.assertRaises((OSError, ValueError)):
                self.ws.read(name)
            with self.assertRaises((ValueError, OSError)):
                self.ws.apply(name, 'changed', hashlib.sha256(b'outside').hexdigest())
        with self.assertRaises((ValueError, OSError)):
            self.ws.apply('dir/new.txt', 'changed', None)
        self.assertEqual(list(outside.iterdir()), [original])
        self.assertEqual(original.read_bytes(), b'outside')

    def test_root_identity(self):
        self.root.rename(self.root.with_name('moved'))
        self.root.mkdir()
        with self.assertRaises(ValueError):
            self.ws.apply('x.md', 'x', None)

    def test_limits(self):
        path = self.root / 'big.md'
        path.write_bytes(b'a' * (work_files.MAX_TEXT + 1))
        with self.assertRaises(ValueError):
            self.ws.read(path.name)
        with self.assertRaises(ValueError):
            self.ws.apply('large.md', '文' * work_files.MAX_TEXT, None)
        self.assertEqual(self.ws.list_files(), [])
        with patch.object(work_files, 'MAX_ENTRIES', 0), self.assertRaises(ValueError):
            self.ws.list_files()

    def test_office_documents(self):
        samples = [('letter.docx', '报告\n<one> & two'), ('table.xlsx', 'name,value\n"a,b",=1+1')]
        if importlib.util.find_spec('pptx'):
            samples.append(('deck.pptx', 'One\n---\nTwo'))
        for name, text in samples:
            with self.subTest(name=name):
                saved = self.ws.apply(name, text, None)
                self.assertEqual(self.ws.read(name), saved)
                self.assertEqual(saved['text'], text)
                with zipfile.ZipFile(self.root / name) as z:
                    self.assertIsNone(z.testzip())
                    self.assertIn('[Content_Types].xml', z.namelist())
                with self.assertRaises(ValueError):
                    self.ws.apply(name, 'x', saved['sha256'])
        if importlib.util.find_spec('docx'):
            from docx import Document
            self.assertEqual(Document(self.root / 'letter.docx').paragraphs[1].text, '<one> & two')
        if importlib.util.find_spec('openpyxl'):
            from openpyxl import load_workbook
            wb = load_workbook(self.root / 'table.xlsx')
            self.assertEqual(wb.active['B2'].value, '=1+1')
            self.assertEqual(wb.active['B2'].data_type, 's')
            wb.close()
        if importlib.util.find_spec('pptx'):
            from pptx import Presentation
            self.assertEqual(Presentation(self.root / 'deck.pptx').slides[1].shapes[0].text, 'Two')

    def test_existing_spreadsheet_with_sparse_cells_and_shared_strings(self):
        name = 'sparse.xlsx'
        self.ws.apply(name, 'sample', None)
        path = self.root / name
        with zipfile.ZipFile(path) as z:
            parts = {n: z.read(n) for n in z.namelist()}
        ns = work_files._SCHEMA + 'spreadsheetml/2006/main'
        parts['xl/sharedStrings.xml'] = f'<sst xmlns="{ns}"><si><t>shared</t></si></sst>'
        parts['xl/worksheets/sheet1.xml'] = (f'<worksheet xmlns="{ns}"><sheetData><row r="2">'
            '<c r="C2" t="s"><v>0</v></c></row></sheetData></worksheet>')
        with zipfile.ZipFile(path, 'w') as z:
            for n, content in parts.items():
                z.writestr(n, content)
        self.assertEqual(self.ws.read(name)['text'], '\n,,shared')

    def test_word_run_tabs_and_breaks(self):
        xml = f'''<w:document xmlns:w="{work_files._SCHEMA}wordprocessingml/2006/main"><w:body>
          <w:p><w:pPr><w:tabs><w:tab w:val="left" w:pos="720"/></w:tabs></w:pPr>
            <w:r><w:t>left</w:t><w:tab/><w:t>right</w:t><w:br/></w:r>
            <w:hyperlink><w:r><w:t>linked</w:t><w:cr/></w:r></w:hyperlink></w:p>
          <w:p/><w:p><w:r><w:t>end</w:t></w:r></w:p></w:body></w:document>'''
        with zipfile.ZipFile(self.root / 'runs.docx', 'w') as z:
            z.writestr('word/document.xml', xml)
        self.assertEqual(self.ws.read('runs.docx')['text'], 'left\tright\nlinked\n\n\nend')

    def test_slide_paragraphs_tabs_and_soft_breaks(self):
        rel = work_files._REL
        drawing = work_files._SCHEMA + 'drawingml/2006/main'
        with zipfile.ZipFile(self.root / 'runs.pptx', 'w') as z:
            z.writestr('ppt/presentation.xml', f'<presentation xmlns:r="{rel}"><sldId r:id="rId1"/></presentation>')
            z.writestr('ppt/_rels/presentation.xml.rels', work_files._rels([('slide', 'slides/slide1.xml')]))
            z.writestr('ppt/slides/slide1.xml', f'''<sld xmlns:a="{drawing}"><txBody>
              <a:p><a:pPr><a:tabLst><a:tab pos="720"/></a:tabLst></a:pPr>
                <a:r><a:t>left&#9;right</a:t></a:r><a:br/><a:fld><a:t>1</a:t></a:fld></a:p>
              <a:p/><a:p><a:r><a:t>end</a:t></a:r></a:p></txBody></sld>''')
        self.assertEqual(self.ws.read('runs.pptx')['text'], 'left\tright\n1\n\nend')

    def test_spreadsheet_formula_and_cached_result(self):
        rel = work_files._REL
        with zipfile.ZipFile(self.root / 'formulas.xlsx', 'w') as z:
            z.writestr('xl/workbook.xml', f'<workbook xmlns:r="{rel}"><sheets><sheet r:id="rId1"/></sheets></workbook>')
            z.writestr('xl/_rels/workbook.xml.rels', work_files._rels([('worksheet', 'worksheets/sheet1.xml')]))
            z.writestr('xl/worksheets/sheet1.xml', '''<worksheet><sheetData><row r="2">
              <c r="B2"><f>SUM(A1,$A$2)</f><v/></c><c r="C2"><f>B2-1</f><v>0</v></c>
              <c r="D2"><f>C2+1</f></c></row><row r="3">
              <c r="A3"><f t="shared" si="0" ref="A3:B3">A2*2</f></c>
              <c r="B3"><f t="shared" si="0"/></c></row></sheetData></worksheet>''')
        self.assertEqual(self.ws.read('formulas.xlsx')['text'],
                         '\n,"=SUM(A1,$A$2)",=B2-1 [cached: 0],=C2+1\n'
                         '=A2*2 [shared formula 0],[shared formula 0]')

    def test_bounded_office_xml(self):
        for raw in [b'<!DOCTYPE a><a/>', b' ' * (2 * 1024 * 1024 + 1), b'<a>' * 65 + b'</a>' * 65]:
            with zipfile.ZipFile(self.root / 'x.docx', 'w', zipfile.ZIP_DEFLATED) as z:
                z.writestr('word/document.xml', raw)
            with self.assertRaises(ValueError):
                self.ws.read('x.docx')
