"""OpenAI public-client OAuth with OIDC validation and an IPv4 loopback callback."""
import base64
import hashlib
import hmac
import http.client
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import re
import secrets
import time
from urllib.parse import parse_qs, urlencode, urlsplit
import webbrowser

from .providers import ProviderError
from .chatgpt_transport import connection
from .chatgpt_transport import connection

ISSUER = 'https://auth.openai.com'
RESOURCE = 'https://api.openai.com/v1'
PLAN = 'chatgpt.tokens.use.direct'
SCOPES = 'openid profile email offline_access resource.invoke ' + PLAN
DYNAMIC = 'dynamic_agent_client'


class InvalidGrant(ProviderError):
    pass


def request(path, form=None, *, empty=False):
    conn = None
    try:
        conn = connection('auth.openai.com', timeout=20)
        headers = {'Accept': 'application/json'}
        if form is not None:
            headers['Content-Type'] = 'application/x-www-form-urlencoded'
        conn.request('POST' if form is not None else 'GET', path,
                     urlencode(form) if form is not None else None, headers)
        with conn.getresponse() as response:
            raw = response.read(1048577)
            if len(raw) > 1048576:
                raise ValueError
            if empty and response.status == 200:
                return {}
            if response.status != 200:
                if response.status in (400, 401):
                    try:
                        problem = json.loads(raw)
                    except ValueError:
                        problem = {}
                    code = problem.get('error') if isinstance(problem, dict) else None
                    if isinstance(code, dict):
                        code = code.get('code')
                    if code in ('invalid_grant', 'invalid_refresh_token', 'token_expired',
                                'refresh_token_expired', 'refresh_token_invalidated', 'refresh_token_reused'):
                        raise InvalidGrant('ChatGPT 授权已过期，请重新登录。', 401)
                raise ProviderError(f'ChatGPT 授权服务拒绝请求（HTTP {response.status}）。', 502)
            result = json.loads(raw)
            if not isinstance(result, dict):
                raise ValueError
            return result
    except (ValueError, OSError, http.client.HTTPException):
        raise ProviderError('无法读取 ChatGPT 授权服务的响应。', 502) from None
    finally:
        if conn is not None:
            conn.close()


def metadata():
    doc = request('/.well-known/openid-configuration')
    if doc.get('issuer') != ISSUER:
        raise ProviderError('ChatGPT 授权服务身份无效。', 502)
    endpoints = {}
    for key in ('authorization_endpoint', 'token_endpoint', 'jwks_uri', 'revocation_endpoint'):
        uri = urlsplit(doc.get(key, ''))
        if (uri.scheme, uri.netloc) != ('https', 'auth.openai.com') or not uri.path.startswith('/') or uri.query or uri.fragment:
            raise ProviderError('ChatGPT 授权端点无效。', 502)
        endpoints[key] = uri.path
    return endpoints


def identity(token, client, keys, nonce=None):
    import jwt
    try:
        header = jwt.get_unverified_header(token)
        if header.get('alg') != 'RS256' or not header.get('kid'):
            raise ValueError
        candidates = [k for k in keys['keys'] if k.get('kid') == header['kid'] and k.get('kty') == 'RSA'
                      and k.get('use', 'sig') == 'sig' and k.get('alg', 'RS256') == 'RS256']
        if len(candidates) != 1:
            raise ValueError
        key = jwt.PyJWK.from_dict(candidates[0], algorithm='RS256').key
        claims = jwt.decode(token, key, algorithms=['RS256'], issuer=ISSUER, audience=client,
                            options={'require': ['iss', 'aud', 'sub', 'iat', 'exp']})
        if isinstance(claims['aud'], list) and len(claims['aud']) > 1 and 'azp' not in claims:
            raise ValueError
        if not isinstance(claims['sub'], str) or not claims['sub'] or claims.get('azp', client) != client:
            raise ValueError
        if nonce is not None and not hmac.compare_digest(claims.get('nonce', ''), nonce):
            raise ValueError
        return claims
    except (jwt.PyJWTError, ValueError, KeyError, TypeError, AttributeError):
        raise ProviderError('ChatGPT 身份签名、账户或登录校验无效。', 401) from None


def authorize(host, client, endpoints, *, reconsent=False, opener=None):
    state, nonce, verifier = [secrets.token_urlsafe(48) for _ in range(3)]
    result = {}

    class Callback(BaseHTTPRequestHandler):
        timeout = 3

        def log_message(self, *_):
            pass  # Callback URLs contain single-use codes.

        def do_GET(self):
            uri = urlsplit(self.path)
            params = parse_qs(uri.query, keep_blank_values=True)
            valid = (self.headers.get_all('Host') == [authority] and uri.path == '/auth/callback'
                     and not uri.netloc and not uri.scheme and params.get('state') == [state])
            if valid:
                result.update(params)
            self.send_response(200 if valid else 400)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('Content-Type', 'text/plain; charset=utf-8')
            self.end_headers()
            self.wfile.write(b'Return to Weaver.' if valid else b'Invalid callback.')

    with HTTPServer(('127.0.0.1', 0), Callback) as server:
        authority = f'127.0.0.1:{server.server_port}'
        redirect = f'http://{authority}/auth/callback'
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
        params = dict(client_id=client or DYNAMIC, ext_agent_host_id=host, scope=SCOPES, resource=RESOURCE,
                      response_type='code', redirect_uri=redirect, state=state, nonce=nonce,
                      code_challenge=challenge, code_challenge_method='S256')
        if not client:
            params['agent_name_hint'] = 'Weaver'
        if reconsent:
            params['prompt'] = 'consent'
        if not (opener or webbrowser.open)(ISSUER + endpoints['authorization_endpoint'] + '?' + urlencode(params)):
            raise ProviderError('无法打开默认浏览器。')
        deadline = time.monotonic() + 300
        server.timeout = 1
        while not result and time.monotonic() < deadline:
            server.handle_request()
    if not result or 'error' in result:
        raise ProviderError('ChatGPT 登录超时或未获授权。')
    codes = result.get('code', [])
    ids = result.get('client_id', [client])
    if (len(codes) != 1 or not codes[0] or len(ids) != 1 or not isinstance(ids[0], str)
            or not re.fullmatch(r'[a-zA-Z0-9_-]{1,200}', ids[0]) or ids[0] == DYNAMIC or client and ids[0] != client):
        raise ProviderError('ChatGPT 返回的注册信息无效。')
    return ids[0], nonce, dict(grant_type='authorization_code', client_id=ids[0], code=codes[0],
                               code_verifier=verifier, redirect_uri=redirect, resource=RESOURCE)
