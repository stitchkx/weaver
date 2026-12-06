"""Local direct-provider configuration and credential resolution."""
import base64
import hmac
import ipaddress
import json
import os
import re
import secrets
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlsplit

from . import provider_keys

PROTOCOLS = ('openai', 'responses', 'anthropic')


class ProviderError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def endpoint(value):
    try:
        if (not isinstance(value, str) or not value.isascii() or len(value) > 2048
                or re.search(r'[\x00-\x20\x7f\\?#@]', value)):
            raise ValueError
        url = urlsplit(value)
        host, port = url.hostname, url.port
        if not host or url.scheme not in ('https', 'http') or port == 0 or '%' in host:
            raise ValueError
        if url.scheme == 'http' and host != 'localhost' and not ipaddress.ip_address(host).is_loopback:
            raise ValueError
        return url
    except ValueError:
        raise ProviderError('服务地址须为 HTTPS 或本机回环 HTTP 地址，且不能包含凭证、查询或片段。') from None


def valid_model(model):
    return (isinstance(model, str) and re.fullmatch(r'[A-Za-z0-9_.:-][A-Za-z0-9_./:@+-]{0,254}', model)
            and not model.endswith('/'))


def _validate_key(key):
    if not isinstance(key, str) or len(key) > 8192 or key and not re.fullmatch(r'[!-~]+', key):
        raise ProviderError('密钥格式无效。')


def discover_draft(data):
    """Read the catalog with the credentials supplied for this request only."""
    from agent_roundtable.seats import SeatError
    from .direct import discovered_models

    if data.keys() != {'protocol', 'base_url', 'api_key'} or data['protocol'] not in PROTOCOLS:
        raise ProviderError('服务商字段或接口协议无效。')
    address, key = data['base_url'], data['api_key']
    endpoint(address)
    _validate_key(key)
    if not key:
        raise ProviderError('请输入供应商密钥以读取模型。')
    if key in address:
        raise ProviderError('服务地址不能包含密钥。')
    try:
        return {'models': discovered_models((data['protocol'], address.rstrip('/'), None, key))}
    except SeatError:
        raise ProviderError('无法读取模型目录，可手动输入模型 ID。', 502) from None


class Providers:
    def __init__(self, directory, *, active_http=None):
        from .chatgpt import ChatGPT
        self.active_http = active_http
        self.chatgpt = ChatGPT(directory, active_http=active_http)
        self.path = Path(directory) / 'providers.json'
        self.storage = 'windows-dpapi' if os.name == 'nt' else 'memory-only'
        self.lock = threading.RLock()
        self.memory = {}
        try:
            self.rows = json.loads(self.path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            self.rows = {}

    def _commit(self, rows):
        out = tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.path.parent, delete=False)
        path = Path(out.name)
        try:
            with out:
                json.dump(rows, out)
                out.flush()
                os.fsync(out.fileno())
            os.replace(path, self.path)
        finally:
            path.unlink(missing_ok=True)
        self.rows = rows

    def _get(self, pid):
        if pid not in self.rows:
            raise ProviderError('服务商不存在。', 404)
        return self.rows[pid]

    @staticmethod
    def _binding(row):
        return json.dumps([row[k] for k in ('id', 'base_url', 'protocol')]).encode()

    def _key(self, row):
        if self.storage == 'memory-only':
            return self.memory.get(row['id'], '')
        if not row.get('sealed'):
            return ''
        try:
            return provider_keys.transform(base64.b64decode(row['sealed']), self._binding(row), decrypt=True).decode()
        except (OSError, ValueError):
            raise ProviderError('无法读取密钥，请重新输入。') from None

    def _public(self, row):
        return {k: row[k] for k in ('id', 'name', 'protocol', 'base_url', 'models', 'enabled')} | {
            'source': row.get('source', 'key'),
            'has_key': bool(self.memory.get(row['id']) if self.storage == 'memory-only' else row.get('sealed'))}

    def listing(self):
        with self.lock:
            return {'providers': [self._public(row) for row in self.rows.values()], 'key_storage': self.storage}

    def save(self, data, pid=None):
        with self.lock:
            previous = self._get(pid) if pid is not None else {}
            fields = {'name', 'protocol', 'base_url', 'models', 'enabled'}
            if data.keys() - fields - {'api_key', 'source'} or not previous and fields - data.keys():
                raise ProviderError('服务商字段无效。')
            row = {**previous, **{k: data[k] for k in fields & data.keys()}}
            pid = row['id'] = pid or secrets.token_hex(16)
            row['source'] = data.get('source', previous.get('source', 'key'))
            if row['source'] not in ('key', 'subscription'):
                raise ProviderError('未知的接入方式。')
            if row['protocol'] not in PROTOCOLS or type(row['enabled']) is not bool:
                raise ProviderError('协议或启用状态无效。')
            if not isinstance(row['name'], str) or not 1 <= len(row['name'].strip()) <= 100 or not row['name'].isprintable():
                raise ProviderError('服务商名称无效。')
            models = row['models']
            if (not isinstance(models, list) or len(models) > 256 or
                    any(not valid_model(m) for m in models)):
                raise ProviderError('请输入有效的模型 ID。')
            row['models'] = list(dict.fromkeys(models))
            url = endpoint(row['base_url'])
            row['base_url'] = row['base_url'].rstrip('/')
            if previous and self._binding(previous) != self._binding(row):
                row['source'] = 'key'
            key = data.get('api_key', '')
            _validate_key(key)
            if previous and self._binding(row) != self._binding(previous) and self._public(previous)['has_key']:
                if not key:
                    raise ProviderError('更换服务地址或协议须输入新的密钥。')
                try:
                    old_key = self._key(previous)
                except ProviderError:
                    old_key = ''
                if hmac.compare_digest(old_key, key):
                    raise ProviderError('新地址需要不同的密钥。')
            active_key = key or (self._key(previous) if previous else '')
            minimax_plan = (row['source'] == 'subscription' and url.scheme == 'https'
                            and url.port in (None, 443)
                            and url.hostname.rstrip('.') in ('api.minimax.cn', 'api.minimax.io'))
            if minimax_plan and active_key and not active_key.startswith('sk-cp-'):
                raise ProviderError('请使用 MiniMax M Plan 控制台提供的订阅密钥（以 sk-cp- 开头）。')
            if active_key and any(active_key in value for value in [row['name'], row['base_url'], *models]):
                raise ProviderError('公开设置不能包含密钥。')
            if key and self.storage == 'windows-dpapi':
                sealed = provider_keys.transform(key.encode(), self._binding(row), decrypt=False)
                row['sealed'] = base64.b64encode(sealed).decode('ascii')
            self._commit({**self.rows, pid: row})
            if key and self.storage == 'memory-only':
                self.memory[pid] = key
            return self._public(row)

    def delete(self, pid):
        with self.lock:
            self._get(pid)
            self._commit({k: v for k, v in self.rows.items() if k != pid})
            self.memory.pop(pid, None)
        return {'ok': True}

    def routes(self):
        with self.lock:
            return [f'direct/{pid}/{model}' for pid, row in self.rows.items()
                    if row['enabled'] and self._public(row)['has_key'] for model in row['models']] + list(self.chatgpt.routes)

    def resolve(self, pid, model=None, *, probe=False):
        with self.lock:
            row = self._get(pid)
            if not probe and (not row['enabled'] or model not in row['models']):
                raise ProviderError('直连模型已停用或移除。')
            key = self._key(row)
            if not key:
                raise ProviderError('请先设置此服务商的密钥。')
            return row['protocol'], row['base_url'], model or next(iter(row['models']), None), key
