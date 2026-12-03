"""Real loopback, DPAPI, JWT signing and HTTP app; all remote services are substitutes."""
import base64
import hashlib
import http.client
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from aiohttp import CookieJar
from aiohttp.test_utils import TestClient, TestServer
from server import chatgpt_oauth as oauth
from server.chatgpt import ChatGPT
from server.direct import DirectSeat
from server.local import create_app
from server.providers import Providers, ProviderError
from agent_roundtable.seats import SeatError


@unittest.skipUnless(os.name == 'nt', 'Current-user DPAPI')
class ChatGPTTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.directory = Path(work.name)
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key())) | {'kid': 'fixture'}
        self.attempts = []
        self.subject = 'fixture-owner'
        self.client_id = 'test_client_one'
        self.scope = oauth.SCOPES
        self.revoked = []
        self.bad_nonce = False
        self.refreshes = 0
        self.openid = {'issuer': oauth.ISSUER, **{k: oauth.ISSUER + '/' + k for k in
                       ('authorization_endpoint', 'token_endpoint', 'jwks_uri', 'revocation_endpoint')}}
        for target, replacement in [('server.chatgpt_oauth.request', self.remote),
                        ('server.chatgpt_oauth.webbrowser.open', self.open_browser),
                        ('server.chatgpt_inference.models', self.models)]:
            mock = patch(target, side_effect=replacement)
            mock.start()
            self.addCleanup(mock.stop)
        authority = '127.0.0.1:8071'
        self.http = TestClient(TestServer(create_app(authority, 'boot', self.directory)),
            cookie_jar=CookieJar(unsafe=True), headers={'Host': authority, 'Origin': 'http://' + authority})
        await self.http.start_server()
        self.addAsyncCleanup(self.http.close)
        self.assertEqual((await self.http.post('/api/chatgpt/signin', json={})).status, 401)
        await self.http.post('/api/session', json={'token': 'boot'})

    def open_browser(self, address):
        parts = urlsplit(address)
        self.assertEqual(parts.netloc, 'auth.openai.com')
        params = {k: v[0] for k, v in parse_qs(parts.query).items()}
        self.assertEqual(params['code_challenge_method'], 'S256')
        self.assertEqual(params['resource'], oauth.RESOURCE)
        self.attempts.append(params)
        callback = urlsplit(params['redirect_uri'])
        self.assertEqual(callback.hostname, '127.0.0.1')
        self.assertEqual(callback.path, '/auth/callback')
        def send():
            for state in ['wrong-state', params['state']]:
                conn = http.client.HTTPConnection(callback.hostname, callback.port, timeout=4)
                query = dict(code='single-use', state=state)
                if params['client_id'] == oauth.DYNAMIC:
                    query['client_id'] = self.client_id
                conn.request('GET', callback.path + '?' + urlencode(query))
                with conn.getresponse() as reply:
                    reply.read()
                conn.close()
        threading.Thread(target=send, daemon=True).start()
        return True

    def models(self, access):
        self.assertTrue(access.startswith('fixture-access'))
        return ['gpt-fixture']

    def remote(self, path, form=None, *, empty=False):
        if path == '/.well-known/openid-configuration':
            return self.openid
        if path == '/jwks_uri':
            return {'keys': [self.jwk]}
        if path == '/revocation_endpoint':
            self.revoked.append(form['token'])
            return {}
        self.assertEqual(path, '/token_endpoint')
        self.assertEqual(form['client_id'], self.client_id)
        result = dict(scope=self.scope, token_type='Bearer', expires_in=3600,
                      access_token='fixture-access', refresh_token='fixture-refresh')
        if form['grant_type'] == 'refresh_token':
            self.refreshes += 1
            self.assertEqual(form['refresh_token'], 'fixture-refresh')
            return dict(result, refresh_token='fixture-successor')
        p = self.attempts[-1]
        self.assertEqual(p['redirect_uri'], form['redirect_uri'])
        proof = base64.urlsafe_b64encode(hashlib.sha256(form['code_verifier'].encode()).digest()).decode().rstrip('=')
        self.assertEqual(p['code_challenge'], proof)
        now = int(time.time())
        result['id_token'] = jwt.encode(dict(sub=self.subject, iss=oauth.ISSUER, aud=self.client_id,
            exp=now+3600, iat=now, nonce='invalid' if self.bad_nonce else p['nonce']),
            self.key, algorithm='RS256', headers={'kid': 'fixture'})
        return result

    async def post(self, action, **payload):
        result = await self.http.post('/api/chatgpt/' + action, json=payload)
        self.assertEqual(result.status, 200, await result.text())
        public = await result.json()
        self.assertNotIn('fixture-refresh', str(public))
        self.assertNotIn('fixture-access', str(public))
        return public

    async def test_registration_restart_rotation_disconnect_and_profile_binding(self):
        first = await self.post('signin')
        self.assertTrue(first['sharing'])
        self.assertEqual(first['models'], ['gpt-fixture'])
        host = self.attempts[0]['ext_agent_host_id']
        self.assertTrue(host.startswith('urn:uuid:'))
        restarted = Providers(self.directory)
        client = restarted.chatgpt
        route, = restarted.routes()
        self.assertEqual(route, f"direct/chatgpt/{first['active']}/gpt-fixture")
        self.assertNotIn(b'fixture-refresh', client.path.read_bytes())
        with client.locked():
            state = client.read()
            state['profiles'][first['active']]['grant']['expires'] = 0
            client.save(state)
        await self.post('models')
        self.assertEqual(self.refreshes, 1)
        await self.post('disconnect')
        self.assertEqual(self.revoked, ['fixture-successor'])
        self.assertFalse(restarted.routes())
        await self.post('signin')
        self.assertEqual(self.attempts[-1]['client_id'], self.client_id)
        self.assertEqual(self.attempts[-1]['ext_agent_host_id'], host)
        self.client_id = 'test_client_two'
        second = await self.post('add')
        self.assertNotEqual(second['active'], first['active'])
        seat = DirectSeat('s1', 'owner', 'seat', route, providers=restarted)
        with patch('server.chatgpt_inference.reply') as inference:
            with self.assertRaises(SeatError):
                seat.reply([], 100)
            inference.assert_not_called()
            await self.post('select', profile=first['active'])
            from agent_roundtable.seats import Reply
            inference.return_value = Reply('sample', 9, 2, False)
            reply = seat.reply([{'role':'user', 'content':'fixture'}], 100)
            self.assertEqual(reply.tokens_in, 9)
            self.assertEqual(inference.call_args.args[0], 'fixture-access')

    async def test_identity_only_and_mismatch(self):
        self.scope = 'openid profile email'
        active = (await self.post('signin'))['active']
        self.assertEqual((await self.post('status'))['models'], [])
        self.subject = 'wrong-owner'
        response = await self.http.post('/api/chatgpt/signin', json={'profile': active})
        self.assertEqual(response.status, 401)
        self.assertNotIn('wrong-owner', await response.text())
        self.assertEqual((await self.post('status'))['active'], active)
        self.bad_nonce = True
        self.client_id = 'new-test-client'
        response = await self.http.post('/api/chatgpt/add', json={})
        self.assertEqual(response.status, 401)
        self.assertEqual((await self.post('status'))['active'], active)
