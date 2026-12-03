import tempfile
import unittest
from pathlib import Path

from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
from server.work_files import WorkspaceFiles


def example_pdf(path):
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=300)
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
    stream = DecodedStreamObject(); stream.set_data(b'BT /F1 18 Tf 10 20 Td (Site report) Tj ET')
    page[NameObject('/Contents')] = writer._add_object(stream)
    writer.write(str(path))


class PDFWorkspaceTests(unittest.TestCase):
    def test_pdf_preview_and_read_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            example_pdf(root / 'site.pdf')
            files = WorkspaceFiles(root)
            self.assertIn('site.pdf', files.list_files())
            self.assertIn('Site report', files.read('site.pdf')['text'])
            with self.assertRaises(ValueError):
                files.apply('copy.pdf', 'text', None)
