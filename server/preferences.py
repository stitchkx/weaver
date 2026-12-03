"""Local owner UI settings, shared across random loopback ports."""
import asyncio
import json
import os
import tempfile
from pathlib import Path

from aiohttp import web


def contains_credential_field(value):
    if isinstance(value, dict):
        sensitive = {'apikey', 'authorization', 'accesstoken', 'refreshtoken', 'clientsecret'}
        return any(key.lower().replace('_', '').replace('-', '') in sensitive or contains_credential_field(item)
                   for key, item in value.items())
    return isinstance(value, list) and any(contains_credential_field(item) for item in value)


def merge_fields(current, changes):
    result = dict(current) if isinstance(current, dict) else {}
    for key, value in changes.items():
        if value is None:
            result.pop(key, None)
        elif isinstance(value, dict):
            result[key] = merge_fields(result.get(key), value)
        else:
            result[key] = value
    return result


class Preferences:
    def __init__(self, directory: Path):
        self.path = directory / 'appearance.json'
        self.lock = asyncio.Lock()

    def read(self):
        try:
            value = json.loads(self.path.read_text(encoding='utf-8'))
        except (FileNotFoundError, ValueError):
            return {}
        return value if isinstance(value, dict) else {}

    def save(self, raw):
        handle = tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False)
        temp = Path(handle.name)
        try:
            with handle:
                handle.write(raw)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, self.path)
        finally:
            temp.unlink(missing_ok=True)

    async def get(self, request):
        return web.json_response(await asyncio.to_thread(self.read))

    async def put(self, request):
        raw = await request.read()
        if len(raw) > 48 * 1024:
            raise web.HTTPRequestEntityTooLarge(max_size=48 * 1024, actual_size=len(raw))
        try:
            data = json.loads(raw.decode('utf-8'))
            if not isinstance(data, dict) or contains_credential_field(data):
                raise ValueError()
            canonical = json.dumps(data, ensure_ascii=False, allow_nan=False).encode('utf-8')
        except (UnicodeError, ValueError, RecursionError):
            raise web.HTTPBadRequest(reason='Invalid preferences') from None
        async with self.lock:
            if request.method == 'PATCH':
                data = merge_fields(await asyncio.to_thread(self.read), data)
                canonical = json.dumps(data, ensure_ascii=False, allow_nan=False).encode('utf-8')
            if len(canonical) > 48 * 1024:
                raise web.HTTPRequestEntityTooLarge(max_size=48 * 1024, actual_size=len(canonical))
            await asyncio.to_thread(self.save, canonical)
        return web.json_response(data)


def register_preferences(app, directory):
    prefs = Preferences(directory)
    app.router.add_get('/api/preferences', prefs.get)
    app.router.add_put('/api/preferences', prefs.put)
    app.router.add_patch('/api/preferences', prefs.put)
