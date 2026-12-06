"""Verify cooperative <3s shutdown on real blocking HTTP/HTTPS servers without losing usage."""
import asyncio
from datetime import datetime, timedelta, timezone
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
from pathlib import Path
import socket
import ssl
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import uuid

from aiohttp import ClientSession, CookieJar, web
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from server.local import create_app
from server.work_files import WorkspaceFiles


def _create_loopback_cert(directory: Path) -> tuple[Path, Path]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, '127.0.0.1')])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(x509.KeyUsage(
            digital_signature=True, content_commitment=False, key_encipherment=True,
            data_encipherment=False, key_agreement=False, key_cert_sign=True,
            crl_sign=False, encipher_only=False, decipher_only=False,
        ), critical=True)
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.IPv4Address('127.0.0.1'))]), critical=False)
        .sign(key, hashes.SHA256())
    )
    cert_path = directory / 'server.crt'
    key_path = directory / 'server.key'
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    ))
    return cert_path, key_path


def _start_mock_server(*, use_tls: bool, cert_dir: Path | None, release: threading.Event,
                       arrived: threading.Event, response_body: dict | None = None):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get('Content-Length') or 0)
            if length:
                self.rfile.read(length)
            arrived.set()
            if not release.wait(15):
                return
            if response_body is None:
                return
            data = json.dumps(response_body).encode('utf-8')
            try:
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except OSError:
                pass

        def log_message(self, format, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    client_ctx = None
    if use_tls:
        assert cert_dir is not None
        cert_path, key_path = _create_loopback_cert(cert_dir)
        server_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        server_ctx.load_cert_chain(str(cert_path), str(key_path))
        server.socket = server_ctx.wrap_socket(server.socket, server_side=True)
        client_ctx = ssl.create_default_context(cafile=str(cert_path))

    thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
    thread.start()
    return server, thread, client_ctx


def _worker_threads() -> set[int]:
    return {t.ident for t in threading.enumerate()
            if t.is_alive() and t.name.startswith(('work-seat', 'chat-gateway', 'roundtable'))}


class ShutdownExitTests(unittest.IsolatedAsyncioTestCase):
    async def _start_weaver(self, data_dir: Path, workspace: Path | None = None):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(('127.0.0.1', 0))
        authority = f'127.0.0.1:{sock.getsockname()[1]}'
        token = 'shutdown-bootstrap'
        app = create_app(
            authority,
            token,
            data_dir,
            startup_workspace=WorkspaceFiles(workspace) if workspace else None,
        )
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        await web.SockSite(runner, sock).start()
        headers = {'Host': authority, 'Origin': f'http://{authority}'}
        session = ClientSession(cookie_jar=CookieJar(unsafe=True), headers=headers)
        async with session.post(f'http://{authority}/api/session', json={'token': token}) as resp:
            self.assertEqual(resp.status, 200)
        return authority, runner, session

    async def _read_usage_after_reopen(self, data_dir: Path) -> list[dict]:
        authority, runner, session = await self._start_weaver(data_dir)
        try:
            async with session.get(f'http://{authority}/api/usage?days=1') as resp:
                self.assertEqual(resp.status, 200)
                return (await resp.json())['rows']
        finally:
            await session.close()
            await runner.cleanup()

    async def _exercise_blocking_shutdown(self, *, use_tls: bool):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve(strict=True)
            data_dir = root / 'data'
            data_dir.mkdir()
            workspace = root / 'workspace'
            workspace.mkdir()
            (workspace / 'note.md').write_text('hello', encoding='utf-8')

            release = threading.Event()
            arrived = threading.Event()
            mock_server, mock_thread, client_ctx = _start_mock_server(
                use_tls=use_tls, cert_dir=root if use_tls else None, release=release, arrived=arrived
            )
            scheme = 'https' if use_tls else 'http'
            port = mock_server.server_address[1]
            before_threads = _worker_threads()

            patch_ctx = (
                patch('http.client.ssl._create_default_https_context', return_value=client_ctx)
                if use_tls else patch('server.local.catalog', return_value=[])
            )
            try:
                with patch_ctx:
                    authority, runner, session = await self._start_weaver(data_dir, workspace)
                    cleaned = False
                    try:
                        async with session.post(f'http://{authority}/api/providers', json=dict(
                            name='hang', protocol='openai', enabled=True, models=['hang-model'],
                            base_url=f'{scheme}://127.0.0.1:{port}/v1', api_key='test-hang-key',
                        )) as resp:
                            self.assertEqual(resp.status, 200, await resp.text())
                            pid = (await resp.json())['provider']['id']
                        async with session.get(f'http://{authority}/api/work/status') as resp:
                            wid = (await resp.json())['workspace']['id']
                        async with session.post(f'http://{authority}/api/work/run', json=dict(
                            workspace_id=wid, task='Block forever', files=['note.md'],
                            models=[f'direct/{pid}/hang-model'], client_id=uuid.uuid4().hex,
                        )) as resp:
                            self.assertEqual(resp.status, 200, await resp.text())

                        self.assertTrue(await asyncio.to_thread(arrived.wait, 5), 'mock upstream never received request')
                        await session.close()
                        started = time.monotonic()
                        await runner.cleanup()
                        cleaned = True
                        elapsed = time.monotonic() - started
                    finally:
                        if not session.closed:
                            await session.close()
                        if not cleaned:
                            release.set()
                            await runner.cleanup()

                self.assertLess(elapsed, 3.0, f'{scheme.upper()} shutdown took {elapsed:.2f}s (must be < 3.0s)')
                self.assertGreaterEqual(elapsed, 1.3, f'{scheme.upper()} shutdown aborted before 1.5s grace ({elapsed:.2f}s)')
                self.assertEqual(_worker_threads() - before_threads, set(), 'worker threads leaked after cleanup')

                rows = await self._read_usage_after_reopen(data_dir)
                self.assertEqual(sum(r['calls'] for r in rows), 1, rows)
                self.assertEqual(sum(r['reported'] for r in rows), 0, rows)
                self.assertEqual(sum(r['input'] for r in rows), 0, rows)
                self.assertEqual(sum(r['output'] for r in rows), 0, rows)
                self.assertGreaterEqual(sum(r['elapsed'] for r in rows), 1000, rows)
            finally:
                release.set()
                mock_server.shutdown()
                mock_server.server_close()
                mock_thread.join(2)

    async def test_blocking_http_shutdown_exits_within_3s_and_records_failed_usage(self):
        await self._exercise_blocking_shutdown(use_tls=False)

    async def test_blocking_https_shutdown_exits_within_3s_and_records_failed_usage(self):
        await self._exercise_blocking_shutdown(use_tls=True)

    async def test_fast_inflight_reply_within_grace_records_exact_tokens(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve(strict=True)
            data_dir = root / 'data'
            data_dir.mkdir()
            workspace = root / 'workspace'
            workspace.mkdir()
            (workspace / 'note.md').write_text('hello', encoding='utf-8')

            release = threading.Event()
            arrived = threading.Event()
            reply_payload = {
                'choices': [{'message': {'content': json.dumps({'summary': 'done', 'changes': []})}}],
                'usage': {'prompt_tokens': 11, 'completion_tokens': 7},
            }
            mock_server, mock_thread, _ = _start_mock_server(
                use_tls=False, cert_dir=None, release=release, arrived=arrived, response_body=reply_payload
            )
            port = mock_server.server_address[1]
            before_threads = _worker_threads()
            try:
                authority, runner, session = await self._start_weaver(data_dir, workspace)
                try:
                    async with session.post(f'http://{authority}/api/providers', json=dict(
                        name='fast', protocol='openai', enabled=True, models=['fast-model'],
                        base_url=f'http://127.0.0.1:{port}/v1', api_key='test-fast-key',
                    )) as resp:
                        self.assertEqual(resp.status, 200, await resp.text())
                        pid = (await resp.json())['provider']['id']
                    async with session.get(f'http://{authority}/api/work/status') as resp:
                        wid = (await resp.json())['workspace']['id']
                    async with session.post(f'http://{authority}/api/work/run', json=dict(
                        workspace_id=wid, task='Finish within grace', files=['note.md'],
                        models=[f'direct/{pid}/fast-model'], client_id=uuid.uuid4().hex,
                    )) as resp:
                        self.assertEqual(resp.status, 200, await resp.text())

                    self.assertTrue(await asyncio.to_thread(arrived.wait, 5))
                    await session.close()
                    threading.Timer(0.25, release.set).start()
                    started = time.monotonic()
                    await runner.cleanup()
                    elapsed = time.monotonic() - started
                finally:
                    if not session.closed:
                        await session.close()

                self.assertLess(elapsed, 1.4, f'graceful shutdown took too long: {elapsed:.2f}s')
                self.assertEqual(_worker_threads() - before_threads, set())
                rows = await self._read_usage_after_reopen(data_dir)
                self.assertEqual(sum(r['calls'] for r in rows), 1, rows)
                self.assertEqual(sum(r['reported'] for r in rows), 1, rows)
                self.assertEqual(sum(r['input'] for r in rows), 11, rows)
                self.assertEqual(sum(r['output'] for r in rows), 7, rows)
            finally:
                release.set()
                mock_server.shutdown()
                mock_server.server_close()
                mock_thread.join(2)

    def test_aborted_connections_reject_before_connect_and_oauth_is_excluded(self):
        from server.inflight_http import ActiveConnections, ShutdownAborted
        from server import direct, chatgpt_inference, local

        active = ActiveConnections()
        active.abort_all()

        # 1. Direct transport rejects before opening socket.
        with patch('server.direct.http.client.HTTPConnection.connect') as mock_connect:
            with self.assertRaises(Exception):
                direct.request_json(('openai', 'http://127.0.0.1:9', 'm', 'k'), 'POST', '/chat/completions',
                                    {'model': 'm'}, active_http=active)
            mock_connect.assert_not_called()

        # 2. Magpie gateway transport rejects before opening socket.
        with patch('server.local.http.client.HTTPConnection.connect') as mock_connect:
            with self.assertRaises(Exception):
                local.gateway_json('POST', '/v1/chat/completions', {'model': 'm'}, port=9, active_http=active)
            mock_connect.assert_not_called()

        # 3. ChatGPT inference transport rejects before opening socket.
        with patch('server.chatgpt_inference.connection') as mock_conn_factory:
            fake_conn = http.client.HTTPConnection('127.0.0.1', 9)
            with patch.object(fake_conn, 'connect') as mock_connect:
                mock_conn_factory.return_value = fake_conn
                with self.assertRaises(Exception):
                    chatgpt_inference.reply('tok', 'm', [{'role': 'user', 'content': 'hi'}], 16, active_http=active)
                mock_connect.assert_not_called()

        # 4. Track directly raises ShutdownAborted when already aborted.
        with self.assertRaises(ShutdownAborted):
            with active.track(http.client.HTTPConnection('127.0.0.1', 9)):
                pass

        # 5. chatgpt_oauth.py must NOT be wired into ActiveConnections / abort_all.
        oauth_src = (Path(__file__).resolve().parents[1] / 'server/chatgpt_oauth.py').read_text(encoding='utf-8')
        self.assertNotIn('ActiveConnections', oauth_src)
        self.assertNotIn('active_http', oauth_src)
        self.assertNotIn('inflight_http', oauth_src)

        # 6. English translation for closing message exists in web/work.js.
        work_js = (Path(__file__).resolve().parents[1] / 'web/work.js').read_text(encoding='utf-8')
        self.assertIn("'工作服务正在关闭。':", work_js)


if __name__ == '__main__':
    unittest.main()
