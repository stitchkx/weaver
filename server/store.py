"""SQLite 房间快照。每次提交都包含一个完整的房间状态。"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path


from .artifacts import install as install_artifacts


def _valid_utf8(raw):
    # SQLite's JSON functions accept invalid UTF-8 inside quoted strings.
    try:
        raw.decode('utf-8')
    except (UnicodeError, AttributeError):
        return False
    return True


def database_startup_message(error, directory):
    name = getattr(error, 'sqlite_errorname', '')
    if name.startswith(('SQLITE_BUSY', 'SQLITE_LOCKED')) or str(error) in (
            'database is locked', 'database table is locked', 'database schema is locked'):
        return '记录目录正在使用中。请先关闭使用此目录的织雀窗口，再重试。'
    return (f'无法打开聊天记录目录 {directory}。请检查目录权限和剩余空间。'
            f'如需恢复记录，请先备份整个目录。\n\nSQLite：{error}')


class Store:
    def __init__(self, data_dir: Path):
        directory = Path(data_dir).expanduser()
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = directory / 'rooms.sqlite3'
        # 单独的锁库防止两个服务同时使用一个数据目录。
        self._lease = sqlite3.connect(directory / 'local-lock.sqlite3', timeout=0, check_same_thread=False)
        try:
            self._lease.execute('BEGIN IMMEDIATE')
            with self.connection() as db:
                db.execute('PRAGMA journal_mode=WAL').fetchone()
                db.execute('''
                    CREATE TABLE IF NOT EXISTS rooms (
                        id TEXT PRIMARY KEY,
                        topic TEXT NOT NULL,
                        phase TEXT NOT NULL,
                        snapshot TEXT NOT NULL,
                        archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1))
                    )
                ''')
                db.execute('BEGIN IMMEDIATE')
                db.execute('CREATE TABLE IF NOT EXISTS temporary_rooms (id TEXT PRIMARY KEY)')
                install_artifacts(db)
                self._clear_temporary(db)
                columns = {row[1] for row in db.execute('PRAGMA table_info(rooms)')}
                if 'engine' not in columns:
                    db.execute('ALTER TABLE rooms ADD COLUMN engine TEXT')
                if 'user_archived' not in columns:
                    db.execute('ALTER TABLE rooms ADD COLUMN user_archived INTEGER NOT NULL DEFAULT 0')
                    # Only old startup autoarchives with an open chat snapshot are resumable.
                    db.execute("""UPDATE rooms SET archived=0 WHERE phase='open'
                                  AND CASE WHEN json_valid(snapshot) THEN json_extract(snapshot,'$.mode')='chat'
                                      AND coalesce(json_extract(snapshot,'$.archived'),0)=0 END""")
                if 'system_archived' not in columns:
                    db.execute('ALTER TABLE rooms ADD COLUMN system_archived INTEGER NOT NULL DEFAULT 0')
                db.execute("""UPDATE rooms SET archived=1 WHERE archived=0 AND
                              (phase!='open' OR CASE WHEN json_valid(snapshot) THEN
                               coalesce(json_extract(snapshot,'$.mode'),'')!='chat' ELSE 1 END)""")
        except BaseException:
            self._lease.close()
            raise

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.create_function('valid_utf8', 1, _valid_utf8, deterministic=True)
            yield db

    def close(self) -> None:
        try:
            with self.connection() as db:
                self._clear_temporary(db)
        finally:
            self._lease.close()

    @staticmethod
    def _clear_temporary(db):
        db.execute('DELETE FROM rooms WHERE id IN (SELECT id FROM temporary_rooms)')
        db.execute('DELETE FROM temporary_rooms')

    def mark_temporary(self, room_id):
        with self.connection() as db:
            db.execute('INSERT OR IGNORE INTO temporary_rooms VALUES (?)', (room_id,))

    def delete(self, room_id):
        with self.connection() as db:
            db.execute('DELETE FROM temporary_rooms WHERE id=?', (room_id,))
            return db.execute('DELETE FROM rooms WHERE id=?', (room_id,)).rowcount > 0

    def put(self, snapshot: dict, engine=None) -> None:
        body = json.dumps(snapshot, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
        with self.connection() as db:
            cursor = db.execute('''
                INSERT INTO rooms (id, topic, phase, snapshot, engine) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET topic = excluded.topic, phase = excluded.phase,
                    snapshot = excluded.snapshot, engine = coalesce(excluded.engine, rooms.engine) WHERE rooms.archived = 0
            ''', (snapshot['id'], snapshot['topic'], snapshot['phase'], body, json.dumps(engine, ensure_ascii=False, allow_nan=False) if engine is not None else None))
            if cursor.rowcount != 1:
                raise sqlite3.OperationalError('房间已归档')

    def archive(self, room_id: str) -> None:
        with self.connection() as db:
            db.execute('UPDATE rooms SET archived = 1, system_archived = 1 WHERE id = ?', (room_id,))

    def set_user_archived(self, room_id, archived, *, keep_archived=False):
        with self.connection() as db:
            if keep_archived:
                db.execute('UPDATE rooms SET user_archived=?, archived=1, system_archived=1 WHERE id=?', (int(bool(archived)), room_id))
            else:
                db.execute('UPDATE rooms SET user_archived=?, archived=? WHERE id=?', (int(bool(archived)), int(bool(archived)), room_id))

    def engine(self, room_id):
        with self.connection() as db:
            row = db.execute('SELECT cast(engine AS BLOB) FROM rooms WHERE id=?', (room_id,)).fetchone()
        return json.loads(row[0]) if row and row[0] is not None else None

    def get(self, room_id: str) -> dict | None:
        with self.connection() as db:
            row = db.execute('SELECT cast(snapshot AS BLOB), archived, user_archived, system_archived, EXISTS(SELECT 1 FROM temporary_rooms WHERE id=rooms.id) FROM rooms WHERE id = ?', (room_id,)).fetchone()
        if row is None:
            return None
        body, archived, user_archived, system_archived, temporary = row
        try:
            result = json.loads(body)
        except (TypeError, ValueError, RecursionError):
            return None
        if not isinstance(result, dict):
            return None
        if temporary:
            result['temporary'] = True
        result['archived'] = bool(archived)
        result['user_archived'] = bool(user_archived)
        if system_archived or (archived and not user_archived):
            result['system_archived'] = True
        if archived and 'thinking' in result:
            result['thinking'] = ''
        return result

    def list(self) -> list[dict]:
        with self.connection() as db:
            rows = db.execute("""SELECT id, topic, phase, cast(json_extract(snapshot,'$.mode') AS blob), archived,
                                        user_archived, EXISTS(SELECT 1 FROM temporary_rooms WHERE id=rooms.id)
                                 FROM rooms WHERE valid_utf8(cast(snapshot AS blob)) AND
                                 CASE WHEN json_valid(snapshot) THEN json_type(snapshot)='object' END
                                 ORDER BY rowid DESC""").fetchall()
        return [dict(id=rid, topic=topic, phase=phase, mode=mode.decode('utf-8', 'replace') if mode else None, archived=bool(archived),
                     user_archived=bool(manual), temporary=bool(temp))
                for rid, topic, phase, mode, archived, manual, temp in rows]
