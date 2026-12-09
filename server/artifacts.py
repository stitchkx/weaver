"""Local, room-owned snapshots of AI replies."""
import asyncio
import html
import json
import re
import secrets
import sqlite3
from html.parser import HTMLParser

from aiohttp import web


def install(db):
    db.execute('''CREATE TABLE IF NOT EXISTS artifact_versions (
        id TEXT NOT NULL, version INTEGER NOT NULL, room TEXT NOT NULL,
        message_index INTEGER NOT NULL, title TEXT NOT NULL, language TEXT NOT NULL,
        content TEXT NOT NULL, PRIMARY KEY(id, version))''')
    db.execute('CREATE INDEX IF NOT EXISTS artifacts_room ON artifact_versions(room)')
    db.execute('''CREATE TRIGGER IF NOT EXISTS delete_room_artifacts AFTER DELETE ON rooms
        BEGIN DELETE FROM artifact_versions WHERE room=OLD.id; END''')


class StaticHTML(HTMLParser):
    tags = frozenset('article section main header footer h1 h2 h3 h4 h5 h6 p div span strong em b i br hr ul ol li pre code blockquote table thead tbody tr th td'.split())

    def __init__(self):
        super().__init__()
        self.output = []
        self.hidden = None

    def handle_starttag(self, tag, attrs):
        if self.hidden:
            return
        if tag in ('style', 'script', 'title', 'template'):
            self.hidden = tag
        elif tag in self.tags:
            self.output.append(f'<{tag}>')

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden:
                self.hidden = None
        elif tag in self.tags:
            self.output.append(f'</{tag}>')

    def handle_data(self, data):
        if not self.hidden:
            self.output.append(html.escape(data))


def parts(text):
    result = [('markdown', text)]
    fence = None
    lines = []
    for line in text.splitlines(keepends=True):
        if fence:
            marker = line.strip()
            if len(marker) >= len(fence) and set(marker) == {fence[0]}:
                result.append((language, ''.join(lines)))
                fence = None
            else:
                lines.append(line)
        else:
            match = re.fullmatch(r' {0,3}(`{3,}|~{3,})([^\r\n]*)', line.rstrip('\r\n'))
            if match:
                fence, info = match.groups()
                label = info.strip().split()
                language = label[0].lower() if label and re.fullmatch(r'[\w+#.-]{1,32}', label[0]) else 'text'
                lines = []
    if fence:
        result.append((language, ''.join(lines)))
    return result


def register_artifacts(app, store, object_body, problem):
    def source(db, room, index):
        row = db.execute('SELECT snapshot FROM rooms WHERE id=?', (room,)).fetchone()
        if not row:
            raise problem(404, '来源对话已删除。')
        if db.execute('SELECT 1 FROM temporary_rooms WHERE id=?', (room,)).fetchone():
            raise problem(403, '临时对话无法保存作品。')
        messages = json.loads(row[0])['messages']
        if type(index) is not int or not 0 <= index < len(messages) or messages[index]['kind'] != 'ai':
            raise problem(404, '未找到 AI 发言。')
        return parts(messages[index]['text'])

    def listing(db):
        return [dict(row) for row in db.execute('''SELECT id, room, title, MAX(version) AS version
            FROM artifact_versions GROUP BY id ORDER BY MAX(rowid) DESC''')]

    def options(db, room, index):
        return [lang for lang, _ in source(db, room, index)]

    def save(db, data):
        db.execute('BEGIN IMMEDIATE')
        room, index, part = (data.get(k) for k in ('room','message_index','part'))
        if not isinstance(room, str):
            raise problem(400, '缺少来源对话。')
        choices = source(db, room, index)
        if type(part) is not int or not 0 <= part < len(choices):
            raise problem(400, '请选择回复或代码块。')
        identifier = data.get('id')
        if identifier is None:
            title = data.get('title')
            if not isinstance(title, str) or not 1 <= len(title.strip()) <= 100:
                raise problem(400, '请输入 1 至 100 字的作品名称。')
            title, identifier, version = title.strip(), secrets.token_hex(16), 1
        else:
            if not isinstance(identifier, str):
                raise problem(400, '无效的作品。')
            row = db.execute('SELECT title, version FROM artifact_versions WHERE id=? AND room=? ORDER BY version DESC LIMIT 1', (identifier, room)).fetchone()
            if not row:
                raise problem(404, '本对话中没有这份作品。')
            title, version = row['title'], row['version'] + 1
        try:
            title.encode('utf-8')
        except UnicodeEncodeError:
            raise problem(400, '作品名称包含无效字符。') from None
        language, content = choices[part]
        db.execute('INSERT INTO artifact_versions VALUES (?,?,?,?,?,?,?)',
                   (identifier, version, room, index, title, language, content))
        return {'id': identifier, 'version': version}

    def save_work(db, data):
        db.execute('BEGIN IMMEDIATE')
        thread_id = data.get('thread_id')
        text_val = data.get('text')
        part = data.get('part', 0)
        if not isinstance(thread_id, str) or not re.fullmatch('[a-f0-9]{32}', thread_id):
            raise problem(400, '缺少有效的工作对话标识。')
        if not isinstance(text_val, str) or not text_val.strip() or len(text_val.encode('utf-8', errors='replace')) > 2 * 1024 * 1024:
            raise problem(400, '作品内容无效或过大。')
        choices = parts(text_val)
        if type(part) is not int or not 0 <= part < len(choices):
            raise problem(400, '请选择回复或代码块。')
        room_key = f'work:{thread_id}'
        identifier = data.get('id')
        if identifier is None:
            title = data.get('title')
            if not isinstance(title, str) or not 1 <= len(title.strip()) <= 100:
                raise problem(400, '请输入 1 至 100 字的作品名称。')
            title, identifier, version = title.strip(), secrets.token_hex(16), 1
        else:
            if not isinstance(identifier, str):
                raise problem(400, '无效的作品。')
            row = db.execute('SELECT title, version FROM artifact_versions WHERE id=? AND room=? ORDER BY version DESC LIMIT 1', (identifier, room_key)).fetchone()
            if not row:
                raise problem(404, '本工作对话中没有这份作品。')
            title, version = row['title'], row['version'] + 1
        try:
            title.encode('utf-8')
        except UnicodeEncodeError:
            raise problem(400, '作品名称包含无效字符。') from None
        language, content = choices[part]
        db.execute('INSERT INTO artifact_versions VALUES (?,?,?,?,?,?,?)',
                   (identifier, version, room_key, 0, title, language, content))
        return {'id': identifier, 'version': version}

    def detail(db, identifier, version):
        row = db.execute('SELECT * FROM artifact_versions WHERE id=? AND version=?', (identifier, version)).fetchone()
        if not row:
            raise problem(404, '作品版本不存在。')
        result = dict(row)
        if row['language'] in ('html', 'htm'):
            parser = StaticHTML()
            try:
                parser.feed(row['content'])
                parser.close()
            except (AssertionError, ValueError):
                pass  # Malformed declarations can only be viewed as source.
            else:
                result['static_html'] = ''.join(parser.output)
        return result

    def remove(db, identifier):
        if not db.execute('DELETE FROM artifact_versions WHERE id=?', (identifier,)).rowcount:
            raise problem(404, '作品不存在。')
        return {'ok': True}

    async def run(fn, *args):
        def work():
            with store().connection() as db:
                db.row_factory = sqlite3.Row
                return fn(db, *args)
        return web.json_response(await asyncio.to_thread(work))

    async def list_items(request):
        return await run(listing)

    async def source_options(request):
        return await run(options, request.match_info['room'], int(request.match_info['index']))

    async def save_item(request):
        return await run(save, await object_body(request))

    async def read_item(request):
        return await run(detail, request.match_info['id'], request.match_info['version'])

    async def delete_item(request):
        return await run(remove, request.match_info['id'])

    async def save_work_item(request):
        return await run(save_work, await object_body(request))

    async def text_parts(request):
        data = await object_body(request)
        text_val = data.get('text')
        if not isinstance(text_val, str):
            raise problem(400, '缺少内容。')
        return web.json_response([lang for lang, _ in parts(text_val)])

    app.router.add_routes([web.get('/api/artifacts', list_items), web.post('/api/artifacts', save_item),
        web.post('/api/artifacts/work', save_work_item),
        web.post('/api/artifact-parts/text', text_parts),
        web.get(r'/api/artifact-parts/{room}/{index:[0-9]{1,9}}', source_options),
        web.get('/api/artifacts/{id}/{version}', read_item), web.delete('/api/artifacts/{id}', delete_item)])
