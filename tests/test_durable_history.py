"""Exercise migration and restart through the real local CLI, isolated from user data."""
import http.cookiejar
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


MODEL = 'codex/gpt-fixture'
LEGACY = '1' * 32
BOUND = 'direct/chatgpt/synthetic-profile/test-model'


class HistoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.calls = []
        self.release = threading.Event()
        self.started = threading.Event()
        calls, release, started = self.calls, self.release, self.started

        class Gateway(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def respond(self, data):
                body = json.dumps(data).encode()
                self.send_response(200)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except OSError:
                    pass

            def do_GET(self):
                self.respond({'data': [{'id': MODEL}]})

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                calls.append(payload)
                if 'interrupted-fixture' in str(payload):
                    started.set()
                    release.wait(10)
                self.respond({'choices': [{'message': {'content': 'fixture answer'}}],
                              'usage': {'prompt_tokens': 23, 'completion_tokens': 2}})

        self.gateway = ThreadingHTTPServer(('127.0.0.1', 0), Gateway)
        threading.Thread(target=self.gateway.serve_forever, daemon=True).start()
        self.addCleanup(self.gateway.server_close)
        self.addCleanup(self.gateway.shutdown)
        self.addCleanup(release.set)
        self.process = None
        self.addCleanup(self.stop)

    def start(self):
        self.process = subprocess.Popen([sys.executable, '-m', 'server', 'local', '--no-browser',
                                         '--data-dir', str(self.directory)], cwd=Path(__file__).resolve().parents[1],
                                        env=dict(os.environ, ROUNDTABLE_MAGPIE_PORT=str(self.gateway.server_port)),
                                        stdout=subprocess.PIPE, text=True)
        url, token = self.process.stdout.readline().strip().split('/#token=')
        self.url = url
        self.client = urllib.request.build_opener(urllib.request.ProxyHandler({}),
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.api('/api/session', {'token': token})

    def stop(self):
        if self.process:
            self.process.kill()
            self.process.wait(10)
            self.process.stdout.close()
            self.process = None

    def api(self, path, data=None, expected=200):
        request = urllib.request.Request(self.url + path, None if data is None else json.dumps(data).encode(),
                                         {'Content-Type': 'application/json', 'Origin': self.url})
        try:
            response = self.client.open(request, timeout=5)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            body = response.read()
            self.assertEqual(response.status, expected, body)
            return json.loads(body)

    def idle(self, path):
        for _ in range(100):
            state = self.api(path)
            if not state['thinking']:
                return state
            time.sleep(.03)
        self.fail('room still busy')

    def create(self):
        config = dict(topic='fixture topic', models=[MODEL], mode='chat', room_tokens=30000,
                      reply_tokens=129, context_tokens=2000, converge_at=.75, max_rounds=3, blind=False)
        return '/api/rooms/' + self.api('/api/rooms', config)['id']

    def test_temporary_chat_rejects_explicit_archive(self):
        (self.directory / 'appearance.json').write_text('{"temporaryChats":true}')
        self.start()
        path = self.create()
        self.api(path + '/archive', {'archived': True}, 409)
        row, = self.api('/api/rooms')['rooms']
        self.assertTrue(row['temporary'])
        self.assertFalse(self.api(path)['archived'])
        self.stop()
        self.start()
        self.assertEqual(self.api('/api/rooms')['rooms'], [])

    def test_durable_chat_archive_and_interrupted_call(self):
        self.start()
        path = self.create()
        self.api(path + '/post', {'text': '/rule keep examples short'})
        post = {'text': 'first fixture', 'client_id': 'a' * 32}
        self.api(path + '/post', post)
        first = self.idle(path)
        mid = first['messages'][-1]['message_id']
        self.api(path + '/pin', dict(message_id=mid, pinned=True))
        self.stop()
        self.start()
        state = self.api(path)
        self.assertFalse(state['archived'])
        self.assertTrue(state['messages'][-1]['pinned'])
        self.assertEqual(state['spent'], 25)
        self.assertEqual(state['chat_rule'], 'keep examples short')
        self.assertEqual(state['messages'][-1]['seat_id'], 's1')
        self.api(path + '/post', post)
        self.assertEqual(len(self.calls), 1)
        self.api(path + '/archive', {'archived': 1}, 400)
        self.assertTrue(self.api(path + '/archive', {'archived': True})['user_archived'])
        self.stop()
        self.start()
        self.assertTrue(self.api('/api/rooms')['rooms'][0]['user_archived'])
        self.api(path + '/post', {'text': 'blocked'}, 409)
        self.assertFalse(self.api(path + '/archive', {'archived': False})['archived'])
        self.assertEqual(len(self.calls), 1)
        self.api(path + '/post', {'text': 'interrupted-fixture'})
        self.assertTrue(self.started.wait(2))
        self.api(path + '/archive', {'archived': True}, 409)
        self.assertEqual(self.calls[-1]['max_completion_tokens'], 129)
        self.assertIn({'role': 'assistant', 'content': 'fixture answer'}, self.calls[-1]['messages'])
        self.stop()
        self.release.set()
        self.start()
        recovered = self.api(path)
        self.assertFalse(recovered['thinking'])
        self.assertGreater(recovered['spent'], state['spent'])
        self.stop()
        self.start()
        self.assertEqual(self.api(path)['spent'], recovered['spent'])
        self.assertEqual(len(self.calls), 2)

    def test_migrate_legacy_autoarchive_and_keep_read_only_history(self):
        seats = [dict(id='s1', label='old label', model=MODEL, spent=17, cap=4000, muted=False),
                 dict(id='s2', label='bound', model=BOUND, spent=5, cap=2000, muted=True)]
        messages = [dict(kind='system', author='room', text='fixture topic', tag='topic'),
                    dict(kind='human', author='owner', text='old question', tag=''),
                    dict(kind='ai', author='old label', text='old answer', tag='', message_id='m0003', pinned=True),
                    dict(kind='system', author='房间', text='legacy notice', tag='hint')]
        with closing(sqlite3.connect(self.directory / 'rooms.sqlite3')) as db, db:
            db.execute('CREATE TABLE rooms (id TEXT PRIMARY KEY, topic TEXT, phase TEXT, snapshot TEXT, archived INTEGER DEFAULT 0)')
            db.execute('CREATE TABLE temporary_rooms (id TEXT PRIMARY KEY)')
            for digit, mode, phase in [('1', 'chat', 'open'), ('2', 'chat', 'closed'), ('3', 'round', 'open'),
                                       ('4', 'import', 'closed'), ('5', 'chat', 'open')]:
                state = dict(id=digit*32, topic='fixture topic', seats=seats, spent=22, limit=9000,
                             phase=phase, mode=mode, thinking='old label', messages=messages, archived=False)
                db.execute('INSERT INTO rooms VALUES (?,?,?,?,1)', (state['id'], state['topic'], phase, json.dumps(state)))
            damaged = b'{"mode":"chat","incomplete":'
            db.execute('INSERT INTO rooms VALUES (?,?,?,cast(? as text),1)', ('6'*32, 'broken', 'open', damaged))
            invalid_utf8 = b'{"mode":"\xff"}'
            db.execute('INSERT INTO rooms VALUES (?,?,?,cast(? as text),0)', ('7'*32, 'invalid encoding', 'open', invalid_utf8))
            db.execute('INSERT INTO temporary_rooms VALUES (?)', ('5'*32,))
        self.start()
        api = '/api/rooms/'
        self.assertEqual({row['id'] for row in self.api('/api/rooms')['rooms']}, {d*32 for d in '1234'})
        self.api(api + '6'*32, expected=404)
        with closing(sqlite3.connect(self.directory / 'rooms.sqlite3')) as db:
            self.assertEqual(db.execute('SELECT cast(snapshot AS BLOB) FROM rooms WHERE id=?', ('6'*32,)).fetchone(), (damaged,))
            self.assertEqual(db.execute('SELECT cast(snapshot AS BLOB) FROM rooms WHERE id=?', ('7'*32,)).fetchone(), (invalid_utf8,))
        before = self.api(api + LEGACY)
        self.assertFalse(before['archived'])
        self.assertFalse(before['thinking'])
        self.assertEqual(before['spent'], 22)
        self.assertEqual(before['seats'][1]['model'], BOUND)
        self.assertTrue(before['seats'][1]['muted'])
        self.assertEqual(before['messages'][2]['message_id'], 'm0003')
        self.assertTrue(before['messages'][2]['pinned'])
        for digit in ('2', '3', '4'):
            path = api + digit*32
            self.assertTrue(self.api(path)['archived'])
            self.assertFalse(self.api(path)['user_archived'])
            self.api(path + '/archive', {'archived': False}, 409)
        self.api(api + '5'*32, expected=404)
        self.assertEqual(self.calls, [])
        self.api(api + LEGACY + '/post', {'text': '@s1 next question'})
        after = self.idle(api + LEGACY)
        self.assertEqual(after['spent'], 47)
        self.assertEqual(after['seats'][0]['spent'], 42)
        self.assertEqual(after['messages'][:len(messages)], before['messages'])
        self.assertIn({'role': 'assistant', 'content': 'old answer'}, self.calls[0]['messages'])
        self.assertTrue(any('old question' in m['content'] for m in self.calls[0]['messages']))
        self.stop()
        self.start()
        self.assertEqual(self.api(api + LEGACY), after)
        self.assertEqual(len(self.calls), 1)

    def test_read_only_legacy_records_archive_stay_read_only_and_delete(self):
        seats = [dict(id='s1', label='old label', model=MODEL, spent=10, cap=4000, muted=False)]
        messages = [dict(kind='system', author='room', text='legacy topic', tag='topic'),
                    dict(kind='human', author='owner', text='q', tag='')]
        with closing(sqlite3.connect(self.directory / 'rooms.sqlite3')) as db, db:
            db.execute('CREATE TABLE rooms (id TEXT PRIMARY KEY, topic TEXT, phase TEXT, snapshot TEXT, archived INTEGER DEFAULT 0)')
            db.execute('CREATE TABLE temporary_rooms (id TEXT PRIMARY KEY)')
            for digit, mode, phase, snap_archived in [
                ('2', 'chat', 'closed', False),
                ('3', 'round', 'open', False),
                ('4', 'import', 'closed', False),
                ('8', 'chat', 'open', True),
            ]:
                state = dict(id=digit * 32, topic=f'legacy-{digit}', seats=seats, spent=10, limit=9000,
                             phase=phase, mode=mode, thinking='', messages=messages, archived=snap_archived)
                db.execute('INSERT INTO rooms VALUES (?,?,?,?,1)', (state['id'], state['topic'], phase, json.dumps(state)))
        self.start()
        api = '/api/rooms/'
        for digit in ('2', '3', '4', '8'):
            rid = digit * 32
            path = api + rid
            # Archive read-only record: moves to user_archived while staying archived (read-only).
            archived = self.api(path + '/archive', {'archived': True})
            self.assertTrue(archived['user_archived'])
            self.assertTrue(archived['archived'])
            self.api(path + '/post', {'text': 'blocked'}, 409)
            # Restore from user_archived: returns to recent list, STILL read-only!
            restored = self.api(path + '/archive', {'archived': False})
            self.assertFalse(restored['user_archived'])
            self.assertTrue(restored['archived'])
            self.api(path + '/post', {'text': 'still blocked'}, 409)
            # Delete read-only record.
            req = urllib.request.Request(self.url + path, method='DELETE', headers={'Origin': self.url})
            with self.client.open(req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
        self.stop()
        self.start()
        self.assertEqual(self.api('/api/rooms')['rooms'], [])

    def test_delete_rejected_while_model_replying(self):
        self.start()
        path = self.create()
        self.api(path + '/post', {'text': 'interrupted-fixture'})
        self.assertTrue(self.started.wait(2))
        req = urllib.request.Request(self.url + path, method='DELETE', headers={'Origin': self.url})
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.client.open(req, timeout=5)
        self.assertEqual(ctx.exception.code, 409)
        ctx.exception.close()
        self.release.set()
        self.idle(path)
        req = urllib.request.Request(self.url + path, method='DELETE', headers={'Origin': self.url})
        with self.client.open(req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
        self.stop()
        self.start()
        self.assertEqual(self.api('/api/rooms')['rooms'], [])
