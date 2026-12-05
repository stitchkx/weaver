"""预算：防止 AI 一直聊下去。

记账口径：AI 调用的 输入 + 输出 token（这才是消耗套餐额度的东西）。人类发言不计费。

三个硬保证：
  1. 一次调用开始前必须能证明「已花 + 本次输入估算 + 回复上限 ≤ 房间上限」，否则不发。
     因此实际超支最多是「网关实际 usage 与估算之差」，不会是一整轮。
  2. 席位上限同理（可选，只管讨论阶段）：一个话痨 AI 用完自己的份额就闭嘴，不拖累别人。
     终答不受席位上限约束，只受房间上限约束——否则席位一用完，房间就拿不到任何人的最终立场。
  3. 续费只能由人发起，并留痕（谁、何时、加多少）。AI 无法给自己续命。
     续费只加房间总额度，不动任何席位额度：席位花的是主人自己的套餐，只有主人能改（set_seat_limit）。
     谁有权续费由 roles.py 决定（群主 / 管理员），这里只管记账。
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone


@dataclass
class BudgetConfig:
    room_tokens: int = 20000            # 房间总预算（一个「段」内）
    seat_tokens: int | None = None      # 每个席位讨论阶段的默认预算；None = 不单独限
    seat_overrides: dict[str, int] = field(default_factory=dict)   # 席位 id → 预算：主人自己决定给这个房间多少额度
    reply_tokens: int = 400             # 每条 AI 回复的最大输出 token（发给网关的 max_tokens）
    context_tokens: int = 3000          # 每次调用的输入上限（系统提示 + 历史），见 context.py
    converge_at: float = 0.8            # 花到这个比例进入收束阶段
    max_rounds: int | None = 6          # 一个段内最多几轮讨论；None = 只看预算
    stall_rounds: int = 2               # 连续几轮「没有新东西」就收束
    novelty_window: int = 8            # 仅与最近的 AI 发言比较
    novelty_min: float = 0.15           # 一条消息的新颖度低于它算「没有新东西」

    def validate(self) -> None:
        if type(self.novelty_window) is not int or self.novelty_window < 1:
            raise ValueError("novelty_window 必须是正整数")
        if self.room_tokens <= 0 or self.reply_tokens <= 0 or self.context_tokens <= 0:
            raise ValueError("room_tokens / reply_tokens / context_tokens 必须为正")
        if not 0 < self.converge_at <= 1:
            raise ValueError("converge_at 必须在 (0, 1]")
        if self.context_tokens + self.reply_tokens > self.room_tokens:
            raise ValueError("单次调用上限（context_tokens + reply_tokens）大于房间预算，一次都发不出去")
        one_call = self.context_tokens + self.reply_tokens
        if self.seat_tokens is not None and self.seat_tokens < one_call:
            raise ValueError("seat_tokens 小于单次调用上限，该席位一次都发不出去")
        bad = {k: v for k, v in self.seat_overrides.items() if v < one_call}
        if bad:
            raise ValueError(f"seat_overrides 小于单次调用上限 {one_call}：{bad}")


@dataclass
class Charge:
    seat: str
    tokens_in: int
    tokens_out: int
    estimated: bool                     # True = 网关没给 usage，用了估算
    ts: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))

    @property
    def total(self) -> int:
        return self.tokens_in + self.tokens_out


class Budget:
    def __init__(self, cfg: BudgetConfig, seat_ids: list[str]):
        cfg.validate()
        self.cfg = cfg
        self.limit = cfg.room_tokens
        self.spent = 0
        unknown = set(cfg.seat_overrides) - set(seat_ids)
        if unknown:
            raise ValueError(f"seat_overrides 里有不存在的席位：{sorted(unknown)}")
        self.seat_limit = {s: cfg.seat_overrides.get(s, cfg.seat_tokens) for s in seat_ids}
        self.by_seat = {s: 0 for s in seat_ids}
        self.charges: list[Charge] = []
        self.renewals: list[dict] = []

    # ── 查询 ──
    def remaining(self) -> int:
        return max(self.limit - self.spent, 0)

    def ratio(self) -> float:
        return self.spent / self.limit if self.limit else 1.0

    def converge_due(self) -> bool:
        return self.spent >= self.cfg.converge_at * self.limit

    def check(self, seat: str, est_in: int, kind: str = "talk") -> str | None:
        """能不能发这次调用。返回拒绝原因（'room' / 'seat'），None = 可以发。kind='final' 不查席位上限。"""
        need = est_in + self.cfg.reply_tokens
        if self.spent + need > self.limit:
            return "room"
        if kind == "final":
            return None
        cap = self.seat_limit.get(seat)
        if cap is not None and self.by_seat.get(seat, 0) + need > cap:
            return "seat"
        return None

    # ── 记账 ──
    def charge(self, seat: str, tokens_in: int, tokens_out: int, estimated: bool) -> Charge:
        c = Charge(seat, int(tokens_in), int(tokens_out), estimated)
        self.charges.append(c)
        self.spent += c.total
        self.by_seat[seat] = self.by_seat.get(seat, 0) + c.total
        return c

    def renew(self, extra: int, by: str) -> dict:
        """人工续费：只加房间总额度。"""
        if not by:
            raise PermissionError("续费必须由人发起（by 不能为空）")
        if extra <= 0:
            raise ValueError("续费额度必须为正")
        self.limit += extra
        r = {"by": by, "extra": extra, "new_limit": self.limit,
             "ts": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        self.renewals.append(r)
        return r

    def set_seat_limit(self, seat: str, value: int | None, by: str) -> dict:
        """席位主人调整自己席位的额度（None = 不单独限）。权限由调用方检查。"""
        if seat not in self.seat_limit:
            raise ValueError(f"没有席位 {seat}")
        one_call = self.cfg.context_tokens + self.cfg.reply_tokens
        if value is not None and value < one_call:
            raise ValueError(f"席位额度至少 {one_call}（一次调用的上限）")
        old = self.seat_limit[seat]
        self.seat_limit[seat] = value
        return {"by": by, "seat": seat, "old": old, "new": value,
                "ts": datetime.now(timezone.utc).isoformat(timespec="seconds")}

    def snapshot(self) -> dict:
        return {
            "limit": self.limit, "spent": self.spent, "remaining": self.remaining(),
            "ratio": round(self.ratio(), 3), "by_seat": dict(self.by_seat),
            "seat_limit": dict(self.seat_limit),
            "estimated_charges": sum(1 for c in self.charges if c.estimated),
            "renewals": list(self.renewals), "config": asdict(self.cfg),
        }
