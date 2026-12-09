"""Private local ChatGPT plan profiles. Only public profile summaries reach the UI."""
import asyncio
from contextlib import contextmanager
from datetime import datetime
import json
import os
from pathlib import Path
import secrets
import tempfile
import threading
import time
import uuid

from aiohttp import web
from agent_roundtable.seats import SeatError
from . import chatgpt_oauth as oauth, provider_keys
from .providers import ProviderError, valid_model


def clear_session(profile):
    for key in ('grant', 'rotation', 'id_token'):
        profile.pop(key, None)
    profile['models'] = []


def sharing(profile):
    grant = profile.get('grant', {})
    return bool(grant.get('access') and oauth.PLAN in grant.get('scopes', []))


class ChatGPT:
    def __init__(self, directory, *, active_http=None):
        self.directory = Path(directory) / 'chatgpt'
        self.path = self.directory / 'profiles.dpapi'
        self.turns = threading.Lock()
        self.active_http = active_http

    @contextmanager
    def locked(self):
        if os.name != 'nt':
            raise ProviderError('本机 ChatGPT 登录需要 Windows DPAPI。', 503)
        import msvcrt
        self.directory.mkdir(exist_ok=True, parents=True)
        with (self.directory / 'profile.lock').open('a+b') as file:
            file.seek(0)
            try:
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                raise ProviderError('ChatGPT 正在处理另一项请求，请稍后重试。', 409) from None
            try:
                yield
            finally:
                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)

    def read(self):
        try:
            sealed = self.path.read_bytes()
        except FileNotFoundError:
            return {'host': 'urn:uuid:' + str(uuid.uuid4()), 'active': None, 'profiles': {}}
        try:
            return json.loads(provider_keys.transform(sealed, b'Roundtable/ChatGPT/1', decrypt=True))
        except (OSError, ValueError):
            raise ProviderError('无法解密本机 ChatGPT 连接。请使用原 Windows 账户。', 503) from None

    def save(self, state):
        sealed = provider_keys.transform(json.dumps(state).encode(), b'Roundtable/ChatGPT/1', decrypt=False)
        file = tempfile.NamedTemporaryFile(dir=self.directory, delete=False)
        temp = Path(file.name)
        try:
            with file:
                file.write(sealed)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temp, self.path)
        finally:
            temp.unlink(missing_ok=True)

    @property
    def routes(self):
        if not self.path.exists() or os.name != 'nt':
            return ()
        try:
            state = self.read()
        except (ProviderError, OSError):
            return ()  # Opening account settings reports the storage error.
        profile = state['profiles'].get(state['active'], {})
        return [f"direct/chatgpt/{state['active']}/{model}" for model in profile.get('models', [])] if sharing(profile) else ()

    def accept(self, profile, raw, endpoints, nonce=None, *, renewing=False):
        token = raw.get('id_token')
        claims = None
        if token is not None or not renewing:
            claims = oauth.identity(token, profile['client'], oauth.request(endpoints['jwks_uri']), nonce)
            if profile.get('subject', claims['sub']) != claims['sub']:
                raise ProviderError('ChatGPT 账户与已保存的注册不符。', 401)
        previous = profile.get('grant', {})
        scopes = previous.get('scopes', []) if renewing else []
        if 'scope' in raw:
            if not isinstance(raw['scope'], str):
                raise ProviderError('ChatGPT 授权范围无效。')
            scopes = raw['scope'].split()
        access, refresh = raw.get('access_token'), raw.get('refresh_token')
        expires = raw.get('expires_in')
        if access is not None or oauth.PLAN in scopes or 'offline_access' in scopes:
            if (not isinstance(access, str) or not access or str(raw.get('token_type')).lower() != 'bearer'
                    or type(expires) is not int or expires <= 0 or ('offline_access' in scopes or renewing) and
                    (not isinstance(refresh, str) or not refresh)):
                raise ProviderError('ChatGPT 授权凭证字段无效。')
        earliest = raw.get('earliest_refresh_at', 0)
        try:
            if isinstance(earliest, str):
                earliest = datetime.fromisoformat(earliest.replace('Z', '+00:00')).timestamp()
            earliest = float(earliest or 0)
        except (ValueError, TypeError, OverflowError):
            raise ProviderError('ChatGPT 刷新时间无效。') from None
        received = profile.get('rotation', {}).get('received', time.time()) if renewing else time.time()
        profile['grant'] = dict(access=access, refresh=refresh, expires=received + (expires or 0),
                                earliest=earliest, scopes=scopes)
        if claims:
            profile.update(subject=claims['sub'], id_token=token)
            if isinstance(claims.get('email'), str):
                profile['email'] = claims['email']
        profile.pop('rotation', None)

    def access(self, state, profile):
        if not sharing(profile):
            raise ProviderError('请登录 ChatGPT 并允许使用套餐。', 401)
        grant = profile['grant']
        if 'rotation' not in profile and grant['expires'] > time.time() + 60:
            return grant['access']
        if 'rotation' not in profile and grant['earliest'] > time.time():
            if grant['expires'] > time.time():
                return grant['access']
            raise ProviderError('ChatGPT 凭证尚不能续期，请稍后重试。', 409)
        endpoints = oauth.metadata()
        if 'rotation' not in profile:
            if not grant['refresh']:
                raise ProviderError('请重新登录 ChatGPT。', 401)
            try:
                raw = oauth.request(endpoints['token_endpoint'], dict(grant_type='refresh_token',
                    client_id=profile['client'], refresh_token=grant['refresh'], resource=oauth.RESOURCE))
            except oauth.InvalidGrant:
                clear_session(profile)
                self.save(state)
                raise
            profile['rotation'] = {'raw': raw, 'received': time.time()}
            self.save(state)
        try:
            self.accept(profile, profile['rotation']['raw'], endpoints, renewing=True)
        except ProviderError as exc:
            if exc.status in (400, 401):
                clear_session(profile)
                self.save(state)
            raise
        self.save(state)
        if not sharing(profile) or profile['grant']['expires'] <= time.time():
            raise ProviderError('ChatGPT 凭证已更新，请检查授权并重试。', 401)
        return profile['grant']['access']

    def signin(self, state, pid):
        endpoints = oauth.metadata()
        profile = state['profiles'].get(pid, {})
        self.save(state)  # Persist the host before browser registration.
        for attempt in range(2):
            client, nonce, form = oauth.authorize(state['host'], profile.get('client'), endpoints,
                reconsent=bool(profile.get('grant') and not sharing(profile)))
            if not profile:
                if any(p['client'] == client for p in state['profiles'].values()):
                    raise ProviderError('此 ChatGPT 注册已保存，请选择已有账户。')
                profile = {'client': client, 'label': f"连接 {len(state['profiles']) + 1}", 'models': []}
                state['profiles'][pid] = profile
                self.save(state)
            try:
                raw = oauth.request(endpoints['token_endpoint'], form)
            except oauth.InvalidGrant:
                if attempt == 0:
                    continue
                raise
            self.accept(profile, raw, endpoints, nonce)
            profile['models'] = []
            state['active'] = pid
            self.save(state)
            return

    def disconnect(self, state, profile):
        refresh = profile.get('rotation', {}).get('raw', {}).get('refresh_token') or profile.get('grant', {}).get('refresh')
        try:
            if refresh:
                for attempt in range(2):
                    try:
                        url = oauth.metadata()['revocation_endpoint']
                        oauth.request(url, dict(token=refresh, client_id=profile['client'], token_type_hint='refresh_token'), empty=True)
                        break
                    except ProviderError:
                        if attempt:
                            raise ProviderError('已清除本机凭证，远程撤销未确认。请在 ChatGPT 设置中断开。', 502) from None
                        time.sleep(0.3)
        finally:
            clear_session(profile)
            self.save(state)

    def control(self, action, selected=None):
        with self.locked():
            state = self.read()
            profiles = state['profiles']
            pid = selected or state['active']
            if selected and selected not in profiles:
                raise ProviderError('ChatGPT 注册不存在。')
            if action in ('signin', 'add'):
                if action == 'add' or not pid:
                    pid = secrets.token_hex(12)
                self.signin(state, pid)
            if action == 'select':
                if not selected or not profiles[selected].get('subject'):
                    raise ProviderError('请先完成该注册的登录。')
                state['active'] = selected
                self.save(state)
            profile = profiles.get(state['active'], {})
            if action == 'disconnect' and profile:
                self.disconnect(state, profile)
            if action in ('signin', 'add', 'models') and sharing(profile):
                from . import chatgpt_inference
                try:
                    profile['models'] = [m for m in chatgpt_inference.models(self.access(state, profile)) if valid_model(m)]
                except SeatError as exc:
                    raise ProviderError(str(exc), 502) from None
                self.save(state)
            return dict(status='connected' if 'grant' in profile else 'disconnected', sharing=sharing(profile),
                        models=profile.get('models', []), active=state['active'], profiles=[
                            {'id': ident, 'label': p['label'] + (' · ' + p['email'] if p.get('email') else ''),
                             'pending': not bool(p.get('subject'))} for ident, p in profiles.items()])

    def reply(self, profile_id, model, messages, limit, *, on_delta=None):
        from . import chatgpt_inference
        try:
            with self.turns, self.locked():
                state = self.read()
                profile = state['profiles'].get(state['active'], {})
                if state['active'] != profile_id:
                    raise ProviderError('该席位绑定的 ChatGPT 账户已切换，请切回原账户或新建对话。')
                if model not in profile.get('models', []):
                    raise ProviderError('请重新选择已授权的 ChatGPT 模型。')
                access_token = self.access(state, profile)
            kwargs = {}
            if self.active_http is not None and chatgpt_inference.reply is chatgpt_inference._DEFAULT_REPLY:
                kwargs['active_http'] = self.active_http
            if on_delta is not None and chatgpt_inference.reply is chatgpt_inference._DEFAULT_REPLY:
                kwargs['on_delta'] = on_delta
            return chatgpt_inference.reply(access_token, model, messages, limit, **kwargs)
        except ProviderError as exc:
            raise SeatError(str(exc)) from None


def register(app, get_client):
    async def handle(request):
        try:
            data = await request.json()
        except ValueError:
            raise ProviderError('无效的 ChatGPT 请求。') from None
        if not isinstance(data, dict) or data.keys() - {'profile'} or 'profile' in data and not isinstance(data['profile'], str):
            raise ProviderError('无效的 ChatGPT 账户。')
        return web.json_response(await asyncio.to_thread(get_client().control, request.match_info['action'], data.get('profile')))
    app.router.add_post('/api/chatgpt/{action:status|signin|add|select|disconnect|models}', handle)
