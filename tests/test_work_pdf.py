import io
import multiprocessing
import os
import tempfile
import time
import unittest
from contextlib import suppress
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
from server import work_pdf
from server.work_files import WorkspaceFiles


def _oversized_worker(channel):
    try:
        size = 600 * 1024**2
        buf = bytearray(size)
        buf[::4096] = b'\x01' * (size // 4096)
        time.sleep(30)
    finally:
        channel.close()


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

    def test_rlimit_as_failure_falls_back_and_still_extracts_and_rejects_bad_pdf(self):
        calls = []

        def fake_setrlimit(kind, values):
            calls.append((kind, values))
            if kind == 'AS':
                raise ValueError('current limit exceeds maximum limit')

        fake_resource = SimpleNamespace(
            RLIMIT_AS='AS',
            RLIMIT_DATA='DATA',
            RLIM_INFINITY=-1,
            getrlimit=lambda kind: (-1, -1),
            setrlimit=fake_setrlimit,
        )
        mode = work_pdf._limit_memory(resource_mod=fake_resource)
        self.assertEqual(mode, 'rlimit_data')
        self.assertEqual(calls, [('AS', (work_pdf.MEMORY_LIMIT, work_pdf.MEMORY_LIMIT)),
                                 ('DATA', (work_pdf.MEMORY_LIMIT, work_pdf.MEMORY_LIMIT))])

        os_calls = []

        def os_fail(kind, values):
            os_calls.append((kind, values))
            if kind == 'AS':
                raise OSError('unsupported')

        os_resource = SimpleNamespace(
            RLIMIT_AS='AS',
            RLIMIT_DATA='DATA',
            RLIM_INFINITY=-1,
            getrlimit=lambda kind: (-1, -1),
            setrlimit=os_fail,
        )
        self.assertEqual(work_pdf._limit_memory(resource_mod=os_resource), 'rlimit_data')
        self.assertEqual([kind for kind, _ in os_calls], ['AS', 'DATA'])

        always_fail = SimpleNamespace(
            RLIMIT_AS='AS',
            RLIMIT_DATA='DATA',
            RLIM_INFINITY=-1,
            getrlimit=lambda kind: (-1, -1),
            setrlimit=lambda kind, values: (_ for _ in ()).throw(OSError('unsupported')),
        )
        with self.assertRaises(OSError):
            work_pdf._limit_memory(resource_mod=always_fail, parent_monitored=False)
        self.assertEqual(work_pdf._limit_memory(resource_mod=always_fail, parent_monitored=True), 'parent_rss')

        buf = io.BytesIO()
        writer = PdfWriter()
        page = writer.add_blank_page(width=300, height=300)
        font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
        stream = DecodedStreamObject(); stream.set_data(b'BT /F1 18 Tf 10 20 Td (Site report) Tj ET')
        page[NameObject('/Contents')] = writer._add_object(stream)
        writer.write(buf)

        calls.clear()
        with patch.object(work_pdf, '_limit_memory', side_effect=lambda *a, **kw: work_pdf._apply_posix_limit(fake_resource)):
            reader, pipe_writer = multiprocessing.Pipe(duplex=False)
            try:
                work_pdf._worker(buf.getvalue(), pipe_writer)
                response = reader.recv_bytes(work_pdf.MAX_BYTES + 1)
            finally:
                reader.close()
            self.assertEqual(response[:1], b'1')
            self.assertIn('Site report', response[1:].decode())
            self.assertEqual([kind for kind, _ in calls], ['AS', 'DATA'])

            calls.clear()
            reader, pipe_writer = multiprocessing.Pipe(duplex=False)
            try:
                work_pdf._worker(b'not a valid pdf', pipe_writer)
                bad = reader.recv_bytes(work_pdf.MAX_BYTES + 1)
            finally:
                reader.close()
            self.assertEqual(bad[:1], b'0')
            self.assertEqual([kind for kind, _ in calls], ['AS', 'DATA'])

    def test_parent_rss_monitor_rejects_oversized_child_memory(self):
        fake_reader = SimpleNamespace(poll=lambda _timeout: False)
        fake_child = SimpleNamespace(pid=12345, is_alive=lambda: True)
        with patch.object(work_pdf, '_child_rss_bytes', return_value=work_pdf.MEMORY_LIMIT + 1024):
            with self.assertRaises(ValueError):
                work_pdf._wait_for_result(fake_reader, fake_child, timeout=1.0, check_rss=True)

    @unittest.skipUnless(os.name != 'nt', 'POSIX parent RSS monitor')
    def test_parent_rss_monitor_stops_real_oversized_child(self):
        if work_pdf._child_rss_bytes(os.getpid()) is None:
            self.skipTest('ps unavailable for parent RSS monitoring')
        ctx = multiprocessing.get_context('spawn')
        reader, writer = ctx.Pipe(duplex=False)
        child = ctx.Process(target=_oversized_worker, args=(writer,), daemon=True)
        try:
            child.start()
            writer.close()
            with self.assertRaises(ValueError) as exc:
                work_pdf._wait_for_result(reader, child, timeout=10, check_rss=True)
            self.assertEqual(str(exc.exception), 'PDF 解析超出内存限制。')
        finally:
            reader.close()
            writer.close()
            if child.pid:
                if child.is_alive():
                    with suppress(OSError):
                        child.terminate()
                child.join(5)
        self.assertFalse(child.is_alive())
