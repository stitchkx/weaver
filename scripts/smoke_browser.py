"""Exercise the extracted browser package using an isolated profile and model fixture."""
import argparse
from contextlib import closing
from hashlib import sha256
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
from threading import Thread
from time import monotonic, sleep
from urllib.parse import urlsplit


MODEL = 'codex/gpt-platform-test'


class Gateway(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, data):
        raw = json.dumps(data).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        assert self.path == '/v1/models'
        self.respond({'data': [{'id': MODEL}]})

    def do_POST(self):
        assert self.path == '/v1/chat/completions'
        request = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        assert request['model'] == MODEL and 'tools' not in request
        context = json.loads(request['messages'][-1]['content'])
        assert context['files'] == {'sample.txt': 'Original\n'}
        self.server.calls += 1
        result = json.dumps({'summary': 'Reviewed', 'changes': [{'path': 'sample.txt', 'text': 'Changed'}]})
        self.respond({'choices': [{'message': {'content': result}}], 'usage': {'prompt_tokens': 5, 'completion_tokens': 5}})


def run(archive):
    with tempfile.TemporaryDirectory() as directory, ThreadingHTTPServer(('127.0.0.1', 0), Gateway) as gateway:
        root = Path(directory).resolve(strict=True)
        with tarfile.open(archive, 'r:gz') as package:
            for member in package.getmembers():
                assert member.name == 'Weaver' or member.name.startswith('Weaver/')
                assert (member.uid, member.gid, member.uname, member.gname) == (0, 0, '', '')
            package.extractall(root, filter='data')
        app = root / 'Weaver' / 'weaver'
        project = root / 'project'
        project.mkdir()
        sample = project / 'sample.txt'
        sample.write_bytes(b'Original\n')
        (project / 'token.txt').write_text('fake, never sent', encoding='utf-8')
        assert (root / 'Weaver' / 'Third-party-licenses' / 'Python-LICENSE.txt').is_file()
        gateway.calls = 0
        Thread(target=gateway.serve_forever, daemon=True).start()
        env = dict(os.environ, ROUNDTABLE_MAGPIE_PORT=str(gateway.server_port))
        proc = subprocess.Popen([str(app), '--workspace', str(project), '--data-dir', str(root / 'data'), '--no-browser'],
                                env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            check(proc, gateway, sample)
            assert (root/'data'/'rooms.sqlite3').exists()
        finally:
            if proc.poll() is None:
                proc.terminate()
            try:
                _, stderr = proc.communicate(timeout=12)
            except subprocess.TimeoutExpired:
                proc.kill()
                _, stderr = proc.communicate(timeout=5)
            if proc.returncode not in (0, -15):
                raise RuntimeError(f'Launcher exited {proc.returncode}: {stderr}')
            gateway.shutdown()
    digest = sha256()
    with archive.open('rb') as stream:
        for chunk in iter(lambda: stream.read(128 * 1024), b''):
            digest.update(chunk)
    print(f'PASS {archive.name} SHA-256 {digest.hexdigest()}')


def check(proc, gateway, sample):
    lines = []
    reader = Thread(target=lambda: lines.append(proc.stdout.readline()), daemon=True)
    reader.start()
    reader.join(25)
    assert lines and lines[0], 'Launcher did not print a loopback URL'
    url = urlsplit(lines[0].strip())
    assert url.scheme == 'http' and url.hostname == '127.0.0.1' and url.fragment.startswith('token=')
    origin = f'{url.scheme}://{url.netloc}'
    cookie = ''

    def request(path, data=None, expected=200):
        headers = {'Origin': origin, 'Cookie': cookie}
        if data is not None:
            headers['Content-Type'] = 'application/json'
        with closing(HTTPConnection(url.hostname, url.port, timeout=5)) as connection:
            connection.request('GET' if data is None else 'POST', path, None if data is None else json.dumps(data), headers)
            response = connection.getresponse()
            raw = response.read()
            assert response.status == expected, (path, expected, response.status, raw[:300])
            return response, raw

    assert b'<!doctype html>' in request('/')[1].lower()
    assert b'browserPreview' in request('/work.js')[1]
    request('/api/work/status', expected=401)
    authorised, _ = request('/api/session', {'token': url.fragment.removeprefix('token=')})
    cookie = authorised.getheader('Set-Cookie').split(';', 1)[0]
    assert json.loads(request('/api/providers')[1]) == {'providers': [], 'key_storage': 'memory-only'}
    assert json.loads(request('/api/rooms')[1]) == {'rooms': []}
    assert json.loads(request('/api/models')[1]) == {'models': [MODEL]}
    work = json.loads(request('/api/work/status')[1])
    assert work['browser_preview'] is True and work['job'] is None and gateway.calls == 0
    wid = work['workspace']['id']
    assert json.loads(request(f'/api/work/read?workspace_id={wid}&path=sample.txt')[1])['text'] == 'Original\n'
    request(f'/api/work/read?workspace_id={wid}&path=token.txt', expected=400)
    request('/api/work/pick', {}, expected=403)
    body = dict(workspace_id=wid, client_id='platform-smoke-test', task='Review sample.', models=[MODEL], files=['sample.txt'])
    request('/api/work/run', dict(body, permission='confirm_write'), expected=403)
    job = json.loads(request('/api/work/run', body)[1])
    end = monotonic() + 15
    while job['status'] in {'queued', 'running'} and monotonic() < end:
        sleep(.1)
        job = json.loads(request(f'/api/work/jobs/{job["id"]}')[1])
    assert job['status'] == 'completed' and job['permission'] == 'read_only' and job['changes'] == [], job
    request('/api/work/apply', dict(workspace_id=wid, job_id=job['id'], change_id='fake'), expected=403)
    assert sample.read_bytes() == b'Original\n' and gateway.calls == 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    run(parser.parse_args().archive.resolve(strict=True))
