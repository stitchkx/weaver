"""Validate user-selected transcripts and insert read-only local archives."""
import json
from uuid import uuid4

SOURCES = ('ChatGPT', 'Claude', 'Claude Code', 'Codex', 'Hermes', 'JSON')


def field(value, maximum):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError('记录缺少文本或超过长度限制。')
    try:
        value.encode('utf-8')
    except UnicodeError:
        raise ValueError('文本包含无效 Unicode 字符。') from None
    return value


def save_archive(store, data):
    source = data.get('source')
    if source not in SOURCES:
        raise ValueError('不支持的来源。')
    filename = field(data.get('filename'), 255)
    if any(char in filename for char in '/\\\r\n\x00'):
        raise ValueError('文件名无效。')
    topic = field(data.get('title'), 200).strip()
    entries = data.get('messages')
    if not isinstance(entries, list) or not 1 <= len(entries) <= 500:
        raise ValueError('每份记录需要 1 至 500 条文本消息。')
    messages = []
    for entry in entries:
        if not isinstance(entry, dict) or entry.get('role') not in ('user', 'assistant', 'system'):
            raise ValueError('消息角色无效。')
        messages.append(dict(kind={'user':'human', 'assistant':'ai', 'system':'system'}[entry['role']],
                             author=field(entry.get('author'), 120), text=field(entry.get('text'), 64000), tag=source))
    rid = uuid4().hex
    snapshot = dict(id=rid, topic=topic, mode='import', phase='closed', seats=[], spent=0, limit=0,
                    import_source=source, import_file=filename, messages=messages)
    with store.connection() as db:
        db.execute('INSERT INTO rooms (id, topic, phase, snapshot, archived) VALUES (?, ?, ?, ?, 1)',
                   (rid, topic, 'closed', json.dumps(snapshot, ensure_ascii=False)))
    return rid
