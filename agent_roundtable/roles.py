"""房间角色与权限，参照微信群：群主 / 管理员 / 成员。

| 操作                         | 群主 | 管理员 | 成员 | 说明 |
|------------------------------|:---:|:-----:|:---:|------|
| 发言、@席位、/状态             |  ✓  |   ✓   |  ✓  | |
| /续 N（加房间总额度）          |  ✓  |   ✓   |     | 只加房间上限，不动任何人的席位额度 |
| /收束、/停                     |  ✓  |   ✓   |     | |
| /静音 席位、/解除静音 席位       |  ✓  |   ✓   | 自己的席位 | 相当于禁言某个 AI |
| /席位额度 席位 N               |     |       | 自己的席位 | 席位花的是主人自己的套餐，只有主人能改，群主也不能替他加 |
| /设管理员 名字、/撤管理员 名字   |  ✓  |       |     | 管理员人数有上限 |
| /转让 名字（转让群主）          |  ✓  |       |     | 原群主变成员 |
| 发邀请码、撤销邀请码（服务端）   |  ✓  |   ✓   |     | |
| 移出成员（服务端）              |  ✓  | 只能移出普通成员 |  | 管理员不能移出群主或其他管理员 |

身份（user）由调用方保证真实：引擎不做认证。联网版里它来自登录会话，绝不能取客户端自报的名字（见 docs/PROTOCOL.md）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

OWNER, ADMIN, MEMBER = "owner", "admin", "member"

RULES = {
    "renew": {OWNER, ADMIN},
    "converge": {OWNER, ADMIN},
    "chat_preferences": {OWNER, ADMIN},
    "stop": {OWNER, ADMIN},
    "mute_any": {OWNER, ADMIN},
    "set_admin": {OWNER},
    "transfer": {OWNER},
    "invite": {OWNER, ADMIN},
    "kick": {OWNER, ADMIN},
}


class Denied(PermissionError):
    pass


@dataclass
class Roles:
    owner: str
    admins: set[str] = field(default_factory=set)
    max_admins: int = 3
    log: list[dict] = field(default_factory=list)

    def __post_init__(self):
        if not self.owner:
            raise ValueError("房间必须有群主（owner）")
        self.admins = set(self.admins) - {self.owner}
        if len(self.admins) > self.max_admins:
            raise ValueError(f"管理员最多 {self.max_admins} 人")

    def role(self, user: str) -> str:
        if user == self.owner:
            return OWNER
        return ADMIN if user in self.admins else MEMBER

    def can(self, user: str, action: str) -> bool:
        return self.role(user) in RULES[action]

    def require(self, user: str, action: str) -> None:
        if not self.can(user, action):
            names = {"renew": "续费", "converge": "收束", "stop": "结束房间", "mute_any": "静音别人的席位",
                     "set_admin": "设置管理员", "transfer": "转让群主", "invite": "邀请成员", "kick": "移出成员"}
            names['chat_preferences'] = '修改群规或成员角色'
            who = "群主或管理员" if ADMIN in RULES[action] else "群主"
            raise Denied(f"只有{who}能{names[action]}（你是{self._cn(self.role(user))}）")

    @staticmethod
    def _cn(role: str) -> str:
        return {OWNER: "群主", ADMIN: "管理员", MEMBER: "成员"}[role]

    def _audit(self, by: str, action: str, target: str) -> dict:
        r = {"by": by, "action": action, "target": target,
             "ts": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        self.log.append(r)
        return r

    def add_admin(self, by: str, user: str) -> dict:
        self.require(by, "set_admin")
        if user == self.owner:
            raise ValueError("群主不需要设为管理员")
        if user not in self.admins and len(self.admins) >= self.max_admins:
            raise ValueError(f"管理员最多 {self.max_admins} 人")
        self.admins.add(user)
        return self._audit(by, "add_admin", user)

    def remove_admin(self, by: str, user: str) -> dict:
        self.require(by, "set_admin")
        if user not in self.admins:
            raise ValueError(f"{user} 不是管理员")
        self.admins.discard(user)
        return self._audit(by, "remove_admin", user)

    def transfer(self, by: str, user: str) -> dict:
        self.require(by, "transfer")
        if not user or user == self.owner:
            raise ValueError("要转让给另一个人")
        self.admins.discard(user)
        self.owner = user
        return self._audit(by, "transfer", user)

    def kick(self, by: str, user: str) -> dict:
        """移出成员。引擎只做权限判断和记录；断开连接、作废会话、撤下他的席位由服务端完成。"""
        self.require(by, "kick")
        if user == by:
            raise ValueError("不能移出自己")
        target = self.role(user)
        if target == OWNER:
            raise Denied("群主不能被移出")
        if target == ADMIN and self.role(by) != OWNER:
            raise Denied("管理员不能移出其他管理员")
        self.admins.discard(user)
        return self._audit(by, "kick", user)

    def snapshot(self) -> dict:
        return {"owner": self.owner, "admins": sorted(self.admins), "max_admins": self.max_admins,
                "log": list(self.log)}
