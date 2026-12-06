"""Drafts scoped to local chats and authorized work conversation identifiers."""
import asyncio
import re
from threading import Lock

from aiohttp import web

from .preferences import Preferences
from .work_files import _parts
from .work_history import _ProtectedRecords


_ID = r'[0-9a-f]{32}'
_KEY = re.compile(rf'chat:(?:new|{_ID})|work:{_ID}:(?:new|{_ID})')
_EMPTY = {'text': '', 'files': []}


class Drafts(_ProtectedRecords):
    def __init__(self, directory, store, problem):
        super().__init__(b'weaver/composer-drafts/v1')
        self.path = directory / 'drafts.dpapi'
        self.preferences = Preferences(directory)
        self.store = store
        self.problem = problem
        self.lock = Lock()
        self.temporary = {}

    def _is_temporary(self, key):
        if key == 'chat:new':
            return self.preferences.read().get('temporaryChats') is True
        if key.startswith('chat:'):
            snapshot = self.store().get(key.split(':', 1)[1])
            if snapshot is None:
                raise self.problem(404, 'Draft conversation was not found.')
            return snapshot.get('temporary') is True
        return False

    def access(self, key, draft=None):
        with self.lock:
            transient = self._is_temporary(key)
            entries = self.temporary if transient else self._read(self.path) or {}
            if draft is None:
                return entries.get(key, _EMPTY)
            previous = entries.pop(key, None)
            prior = previous or _EMPTY
            if not {'text', 'files'} <= draft.keys():
                draft = {**prior, **draft}
                if draft['text'] != prior['text']:
                    draft.pop('client_id', None)
            if draft != _EMPTY:
                entries[key] = draft
                if len(entries) > 100:
                    del entries[next(iter(entries))]
            if not transient and (previous is not None or draft != _EMPTY):
                self._write(self.path, entries)
            return draft

    def delete_chat(self, room_id, delete_room):
        key = f'chat:{room_id}'
        with self.lock:
            self.temporary.pop(key, None)
            entries = self._read(self.path) or {}
            if entries.pop(key, None) is not None:
                self._write(self.path, entries)
            return delete_room(room_id)

    def validate_key(self, key):
        if not isinstance(key, str) or not _KEY.fullmatch(key):
            raise self.problem(400, 'Invalid draft identifier.')
        return key


def register_drafts(app, directory, store, object_body, problem):
    drafts = Drafts(directory, store, problem)

    async def get(request):
        key = drafts.validate_key(request.query.get('key'))
        return web.json_response(await asyncio.to_thread(drafts.access, key))

    async def put(request):
        data = await object_body(request)
        fields = data.keys() - {'key'}
        if 'key' not in data or not fields or fields - {'text', 'files', 'client_id'} or (request.method == 'PUT' and not {'text', 'files'} <= fields):
            raise problem(400, 'Invalid draft payload.')
        key = drafts.validate_key(data['key'])
        text, files = data.get('text', ''), data.get('files', [])
        if (not isinstance(text, str) or len(text) > 12000 or '\x00' in text or not isinstance(files, list)
                or len(files) > 12 or (key.startswith('chat:') and files)):
            raise problem(400, 'Invalid draft text or file list.')
        try:
            text.encode('utf-8')
            for path in files:
                _parts(path)
        except ValueError:
            raise problem(400, 'Invalid draft text or file list.') from None
        if 'files' in data:
            data['files'] = list(dict.fromkeys(files))
        if 'client_id' in data:
            client_id = data['client_id']
            if (not key.startswith('chat:') or key == 'chat:new' or request.method != 'PUT'
                    or not text.strip() or not isinstance(client_id, str) or not re.fullmatch(_ID, client_id)):
                raise problem(400, 'Invalid draft submission identifier.')
        del data['key']
        return web.json_response(await asyncio.to_thread(drafts.access, key, data))

    app.router.add_get('/api/drafts', get, allow_head=False)
    app.router.add_put('/api/drafts', put)
    app.router.add_patch('/api/drafts', put)
    return drafts
