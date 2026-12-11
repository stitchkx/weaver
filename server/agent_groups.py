"""Local workspace member templates, protected like the project registry."""
from datetime import datetime, timezone
from pathlib import Path
import secrets

from .work_history import _ProtectedRecords


_UNSET = object()


def valid_role_prompt(value):
    return isinstance(value, str) and len(value) <= 2000 and '\x00' not in value


class AgentGroups(_ProtectedRecords):
    def __init__(self, directory):
        super().__init__(b'weaver/agent-groups/v1')
        self.directory = Path(directory)
        self.file = self.directory / 'agent-groups.dpapi'

    def records(self):
        return self._read(self.file) or {}

    @staticmethod
    def _name(name):
        if (not isinstance(name, str) or not 1 <= len(name.strip()) <= 80
                or any(c in name for c in '\r\n\x00')):
            raise ValueError('群组名称无效（1–80 字符）。')
        return name.strip()

    @staticmethod
    def _members(members):
        if not isinstance(members, list) or not 1 <= len(members) <= 5:
            raise ValueError('群组需要 1–5 位成员。')
        cleaned = []
        for member in members:
            if not isinstance(member, dict) or set(member) - {'model', 'role_label', 'role_prompt'}:
                raise ValueError('群组成员字段无效。')
            model = member.get('model')
            label = member.get('role_label', '')
            prompt = member.get('role_prompt', '')
            if not isinstance(model, str) or not model.strip() or '\x00' in model:
                raise ValueError('群组成员的模型无效。')
            if not isinstance(label, str) or len(label) > 40 or '\x00' in label:
                raise ValueError('角色名称无效（最多 40 字符）。')
            if not valid_role_prompt(prompt):
                raise ValueError('角色提示词无效（最多 2000 字符）。')
            cleaned.append(dict(model=model, role_label=label, role_prompt=prompt))
        return cleaned

    def register(self, name, members):
        group = dict(name=self._name(name), members=self._members(members),
                     created_at=datetime.now(timezone.utc).isoformat(timespec='seconds'))
        records = self.records()
        group_id = secrets.token_hex(16)
        records[group_id] = group
        self._write(self.file, records)
        return group_id, group

    def update(self, group_id, *, name=_UNSET, members=_UNSET):
        if name is _UNSET and members is _UNSET:
            raise ValueError('请提供要修改的群组名称或成员。')
        records = self.records()
        group = records[group_id]
        if name is not _UNSET:
            group['name'] = self._name(name)
        if members is not _UNSET:
            group['members'] = self._members(members)
        self._write(self.file, records)
        return group

    def rename(self, group_id, name):
        return self.update(group_id, name=name)

    def update_members(self, group_id, members):
        return self.update(group_id, members=members)

    def remove(self, group_id):
        records = self.records()
        records.pop(group_id)
        self._write(self.file, records)
