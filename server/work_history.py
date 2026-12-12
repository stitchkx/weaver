"""Workspace history and the project registry, protected by current-user DPAPI."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import tempfile

from .provider_keys import transform


def workspace_binding(canonical, stat):
    identity = f'{os.path.normcase(str(canonical))}\n{stat.st_dev}:{stat.st_ino}'
    return hashlib.sha256(identity.encode()).digest()


def thread_record(job):
    first = (job.get('turns') or [job])[0]
    return dict(id=job.get('thread_id', job['id']), title=first['task'].strip().splitlines()[0][:80])


class _ProtectedRecords:
    def __init__(self, binding):
        self.binding = binding
        self.memory = {}

    def _write(self, path, value):
        raw = json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
        if len(raw) > 8 * 1024 * 1024:
            raise ValueError('工作对话超过保存上限。')
        if os.name != 'nt':
            self.memory[path] = raw
            return
        path.parent.mkdir(exist_ok=True, parents=True)
        sealed = transform(raw, self.binding, decrypt=False)
        tmp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
        try:
            with tmp:
                tmp.write(sealed)
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)

    def _read(self, path):
        if os.name != 'nt':
            return json.loads(self.memory[path]) if path in self.memory else None
        if not path.exists():
            return None
        if path.stat().st_size > 9 * 1024 * 1024:
            raise ValueError('工作记录过大。')
        return json.loads(transform(path.read_bytes(), self.binding, decrypt=True))


class WorkProjects(_ProtectedRecords):
    def __init__(self, directory):
        super().__init__(b'weaver/work-projects/v1')
        self.directory = Path(directory)
        self.file = self.directory / 'work-projects.dpapi'
        self.default_file = self.directory / 'work-default-project.dpapi'
        self.memory_histories = {}

    def records(self):
        return self._read(self.file) or {}

    def default_project(self):
        return self._read(self.default_file)

    def set_default_project(self, project_id):
        self._write(self.default_file, project_id)

    def register(self, root, binding):
        records = self.records()
        binding = binding.hex()
        for project_id, project in records.items():
            if project['binding'] == binding:
                return project_id, project
        project_id = secrets.token_hex(16)
        project = dict(root=str(root), name=root.name or str(root), binding=binding, pins=[])
        records[project_id] = project
        self._write(self.file, records)
        return project_id, project

    def history(self, project):
        binding = bytes.fromhex(project['binding'])
        if os.name == 'nt':
            return WorkHistory(self.directory, binding=binding)
        if binding not in self.memory_histories:
            self.memory_histories[binding] = WorkHistory(self.directory, binding=binding)
        return self.memory_histories[binding]

    def set_pin(self, project_id, thread_id, pinned):
        records = self.records()
        pins = records[project_id]['pins']
        if pinned != (thread_id in pins):
            if pinned:
                pins.append(thread_id)
            else:
                pins.remove(thread_id)
            self._write(self.file, records)

    def rename(self, project_id, name):
        clean = str(name or '').strip()
        if not clean or len(clean) > 80 or any(c in clean for c in '\r\n\x00'):
            raise ValueError('项目名称无效（1–80 字符）。')
        records = self.records()
        if project_id not in records:
            raise KeyError(project_id)
        records[project_id]['name'] = clean
        self._write(self.file, records)
        return dict(records[project_id])

    def set_archived(self, project_id, archived):
        records = self.records()
        if project_id not in records:
            raise KeyError(project_id)
        records[project_id]['archived'] = bool(archived)
        self._write(self.file, records)
        return dict(records[project_id])

    def remove(self, project_id):
        records = self.records()
        if project_id not in records:
            raise KeyError(project_id)
        project = records.pop(project_id)
        binding_hex = project.get('binding', '')
        if isinstance(binding_hex, str) and re.fullmatch('[a-f0-9]{64}', binding_hex):
            if os.name == 'nt':
                hist_dir = self.directory / 'work-history'
                (hist_dir / (binding_hex + '.dpapi')).unlink(missing_ok=True)
                archive_dir = hist_dir / binding_hex
                if archive_dir.is_dir() and not archive_dir.is_symlink():
                    shutil.rmtree(archive_dir, ignore_errors=True)
            else:
                self.memory_histories.pop(bytes.fromhex(binding_hex), None)
        self._write(self.file, records)
        if self.default_project() == project_id:
            if os.name == 'nt':
                self.default_file.unlink(missing_ok=True)
            else:
                self.memory.pop(self.default_file, None)
        return project


class WorkHistory(_ProtectedRecords):
    def __init__(self, directory, root=None, *, binding=None):
        if binding is None:
            canonical = Path(root).resolve(strict=True)
            binding = workspace_binding(canonical, canonical.stat())
        super().__init__(binding)
        self.directory = Path(directory) / 'work-history'
        self.file = self.directory / (binding.hex() + '.dpapi')
        self.archive = self.directory / binding.hex()

    def save(self, job):
        self._write(self.file, self._persistent_job(job))
        return os.name == 'nt'

    @staticmethod
    def _persistent_job(job):
        if job is None or 'splits' not in job:
            return job
        return {key: value for key, value in job.items() if key != 'splits'}

    def clear_current(self):
        if os.name == 'nt':
            self.file.unlink(missing_ok=True)
        else:
            self.memory.pop(self.file, None)

    def threads(self):
        return self._read(self.archive / 'index.dpapi') or []

    def remember(self, job, pins=()):
        if not job:
            return
        record = thread_record(job)
        tid = record['id']
        if not re.fullmatch('[a-f0-9]{32}', tid):
            raise ValueError('工作对话标识无效。')
        rows = self.threads()
        existing = next((r for r in rows if r['id'] == tid), None)
        if existing and existing.get('archived'):
            record['archived'] = True
        path = self.archive / (tid + '.dpapi')
        self._write(path, self._persistent_job(job))
        rows = [record] + [r for r in rows if r['id'] != tid]
        active_rows = [r for r in rows if not r.get('archived')]
        archived_rows = [r for r in rows if r.get('archived')]
        kept_active = active_rows[:24] + [row for row in active_rows[24:] if row['id'] in pins]
        kept_ids = {row['id'] for row in kept_active} | {row['id'] for row in archived_rows}
        keep = [row for row in rows if row['id'] in kept_ids]
        self._write(self.archive / 'index.dpapi', keep)
        for old in active_rows[24:]:
            if old['id'] in pins:
                continue
            obsolete = self.archive / (old['id'] + '.dpapi')
            if os.name == 'nt':
                obsolete.unlink(missing_ok=True)
            else:
                self.memory.pop(obsolete, None)

    def set_archived(self, thread_id, archived, *, job=None, pins=()):
        if not isinstance(thread_id, str) or not re.fullmatch('[a-f0-9]{32}', thread_id):
            raise ValueError('工作对话标识无效。')
        if job is not None and job.get('thread_id', job['id']) == thread_id:
            self.remember(job, pins=pins)
        rows = self.threads()
        found = False
        changed = False
        target_state = bool(archived)
        for row in rows:
            if row['id'] == thread_id:
                if bool(row.get('archived')) != target_state:
                    row['archived'] = target_state
                    changed = True
                found = True
                break
        if not found:
            return False
        if changed:
            self._write(self.archive / 'index.dpapi', rows)
        return True

    def delete_thread(self, thread_id, *, clear_current=False):
        if not isinstance(thread_id, str) or not re.fullmatch('[a-f0-9]{32}', thread_id):
            raise ValueError('工作对话标识无效。')
        target = self.archive / (thread_id + '.dpapi')
        if os.name == 'nt':
            target.unlink(missing_ok=True)
        else:
            self.memory.pop(target, None)
        rows = self.threads()
        remaining = [row for row in rows if row['id'] != thread_id]
        if len(remaining) != len(rows):
            self._write(self.archive / 'index.dpapi', remaining)
        if clear_current:
            self.clear_current()

    def load(self, workspace_id, thread_id=None):
        if thread_id is None:
            path = self.file
        else:
            if not isinstance(thread_id, str) or not re.fullmatch('[a-f0-9]{32}', thread_id):
                raise ValueError('工作对话标识无效。')
            path = self.archive / (thread_id + '.dpapi')
        job = self._read(path)
        if not job:
            return None
        job['workspace_id'] = workspace_id
        job['restored'] = True
        if job['status'] in ('running', 'cancelling'):
            job['status'] = 'interrupted'
            job['decision'] = None
            for row in job['calls']:
                if row['status'] in ('running', 'queued'):
                    row.update(status='interrupted', error='上次退出时任务尚未完成。')
        return job

    def search(self, query, *, limit=30):
        needle = str(query or '').strip().lower()
        if not needle:
            return []
        hits = []
        for row in self.threads():
            tid = row.get('id')
            if not isinstance(tid, str) or not re.fullmatch('[a-f0-9]{32}', tid):
                continue
            job = self._read(self.archive / (tid + '.dpapi'))
            if not isinstance(job, dict):
                continue
            all_turns = list(job.get('turns') or []) + [job]
            matched_field = ''
            snippet = ''
            for turn in all_turns:
                candidates = [('task', turn.get('task') or '')]
                concl = turn.get('conclusion')
                if isinstance(concl, dict) and concl.get('text'):
                    candidates.append(('conclusion', str(concl['text'])))
                for call in turn.get('calls') or []:
                    if isinstance(call, dict) and call.get('summary'):
                        candidates.append(('member', str(call['summary'])))
                for kind, text in candidates:
                    low = text.lower()
                    pos = low.find(needle)
                    if pos >= 0:
                        matched_field = kind
                        start = max(0, pos - 30)
                        end = min(len(text), pos + len(needle) + 60)
                        snippet = text[start:end].replace('\n', ' ').strip()
                        break
                if matched_field:
                    break
            if matched_field:
                hits.append({
                    'id': tid,
                    'title': row.get('title') or tid[:8],
                    'archived': bool(row.get('archived')),
                    'match_in': matched_field,
                    'snippet': snippet,
                })
                if len(hits) >= limit:
                    break
        return hits
