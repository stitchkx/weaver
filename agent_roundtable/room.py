"""房间状态机。

一个「段」（segment）的生命周期：

    start ──► [盲答]（有任务卡时）──► open：人发言触发 AI 轮流发言
                                          │  预算 ≥ converge_at / 连续空转 / 达到 max_rounds / 人发 /收束
                                          ▼
                                     converging：每个席位给一次【终答】，然后
                                          ▼
                                     closed ──（人发 /续 N）──► 新的一段，回到 open

不变量（tests/test_roundtable.py 逐条断言）：
  * 已花 token 永远 ≤ 房间上限（调用前就检查，见 budget.Budget.check）
  * 单次调用输入 ≤ context_tokens（见 context.build）
  * 进入 converging 后不再有讨论发言，只有终答；closed 后没有任何 AI 调用
  * 只有群主 / 管理员能续费、收束、结束；AI 发言里写 /续 不会被当成命令（权限表见 roles.py）
  * 盲答阶段每个席位只看到任务本身，看不到别人的回答
"""

from __future__ import annotations

import json
from collections import deque
import re
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Callable

from . import context as ctxmod
from .budget import Budget, BudgetConfig
from .roles import Denied, Roles
from .seats import Seat, SeatError
from .tokens import estimate_messages

OPEN, CONVERGING, CLOSED = "open", "converging", "closed"
PASS = "[PASS]"
MAX_SEAT_ERRORS = 2


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Message:
    id: str
    ts: str
    kind: str                  # human | ai | system
    author: str
    text: str
    seat_id: str | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    estimated: bool = False
    phase: str = OPEN
    segment: int = 1
    novelty: float | None = None
    tag: str = ""              # topic | blind | final | pass | ""
    raw_text: str = ""         # 原文折叠保存（例如高度重复被转为 PASS 时）
    thinking: str = ""         # 服务商真实返回的推理摘要（仅展示，不进入其他成员上下文）


@dataclass
class RoomConfig:
    room_id: str
    topic: str
    budget: BudgetConfig = field(default_factory=BudgetConfig)
    mode: str = "round"                 # round：人发言后全体（或被 @ 的）轮流说；mention：只有被 @ 的说
    rounds_per_trigger: int = 1
    lead_writer: str | None = None         # 人每发一条，最多触发几轮 AI 发言
    task: dict | None = None            # 任务：{task_id, question, schema_json, rubric?}；有则先盲答、终答按 schema
    blind_prompt: str | None = None     # 可选：外部工具渲染好的盲答 prompt（保证与外部工具的题面逐字一致）
    final_chars: int = 300
    owner: str = ""                     # 群主（必填）：建房的人
    admins: list[str] = field(default_factory=list)
    max_admins: int = 3


def _grams(text: str) -> set[str]:
    t = re.sub(r"[\s\W_]+", "", text.lower())
    return {t[i:i + 3] for i in range(max(len(t) - 2, 0))}


class Room:
    modes = ("round", "mention")

    def __init__(self, cfg: RoomConfig, seats: list[Seat], on_event: Callable[[dict], None] | None = None):
        if not seats:
            raise ValueError("至少一个席位")
        ids = [s.id for s in seats]
        if len(set(ids)) != len(ids):
            raise ValueError(f"席位 id 重复: {ids}")
        if cfg.mode not in self.modes:
            raise ValueError(f"mode 只能是 {self.modes}")
        b = cfg.budget
        reserve = (1 - b.converge_at) * b.room_tokens
        if cfg.mode != "chat" and reserve < len(seats) * (b.reply_tokens + 200):
            raise ValueError(f"收束预留 {reserve:.0f} token 不够 {len(seats)} 个席位各终答一次；"
                             f"调低 converge_at 或 reply_tokens，或调高 room_tokens")
        self.cfg = cfg
        self.seats = seats
        self.by_id = {s.id: s for s in seats}
        self.budget = Budget(b, ids)
        self.roles = Roles(cfg.owner, set(cfg.admins), cfg.max_admins)
        self.muted: dict[str, str] = {}    # 席位 → 谁静音的（"self"=席位主人自己，"admin"=群主或管理员）
        self.on_event = on_event
        self.messages: list[Message] = []
        self.events: list[dict] = []
        self.phase = OPEN
        self.segment = 1
        self.round_no = 0
        self.stall_streak = 0
        self.converge_reason: str | None = None
        self.stop_reason: str | None = None
        self.blind: dict[str, str] = {}
        self.finals: dict[str, str] = {}
        self.history_segments: list[dict] = []
        self.errors: dict[str, int] = {s: 0 for s in ids}
        self.pinned: set[str] = set()
        self._recent_grams: deque[set[str]] = deque(maxlen=cfg.budget.novelty_window)
        self._started = False

    # ── 事件 ──
    def _emit(self, type_: str, **kw) -> dict:
        ev = {"type": type_, "ts": _now(), "room": self.cfg.room_id, "segment": self.segment, **kw}
        self.events.append(ev)
        if self.on_event:
            self.on_event(ev)
        return ev

    def _append(self, **kw) -> Message:
        m = Message(id=f"m{len(self.messages) + 1:04d}", ts=_now(), phase=self.phase, segment=self.segment, **kw)
        if m.kind == "ai" and m.tag != "pass":
            grams = _grams(m.text)
            recent = set().union(*self._recent_grams)
            m.novelty = round(len(grams - recent) / len(grams), 3) if grams else 0.0
            self._recent_grams.append(grams)
        self.messages.append(m)
        self._emit("message", message=asdict(m))
        return m

    def _phase(self, new: str, reason: str | None = None) -> None:
        old, self.phase = self.phase, new
        self._emit("phase", old=old, new=new, reason=reason, budget=self.budget.snapshot())

    # ── 提示词 ──
    def _others(self, me: Seat) -> str:
        return "、".join(f"{s.label}（{s.owner}）" for s in self.seats if s.id != me.id)

    def _talk_system(self, seat: Seat) -> str:
        b = self.budget
        return (
            f"你在一个多人、多 AI 的圆桌聊天室里。你是「{seat.label}」（属于 {seat.owner}，模型 {seat.model}）。\n"
            f"房间话题：{self.cfg.topic}\n同桌 AI：{self._others(seat) or '无'}\n"
            "规则：\n"
            f"1. 每条发言不超过 {int(b.cfg.reply_tokens * 0.8)} 字，只说新东西：新事实、新论点、对某人具体观点的反驳或修正。\n"
            "2. 不复述别人说过的话，不客套，不做全场总结。\n"
            f"3. 没有新东西可说时，只回复 {PASS}。\n"
            "4. 数字标来源：[引用:谁说的/题干] [推算] [假设]。\n"
            f"预算：本段已用 {b.ratio():.0%}，到 {b.cfg.converge_at:.0%} 进入收束。"
        )

    def _final_system(self, seat: Seat) -> str:
        head = (f"【终答】讨论结束（原因：{self.converge_reason}）。你是「{seat.label}」。"
                "请基于整场讨论给出你的最终立场，可以与盲答不同，但要说明为什么变。\n")
        if self.cfg.task:
            sch = json.dumps(self.cfg.task["schema_json"], ensure_ascii=False, sort_keys=True)
            return head + f"只输出一个 JSON 对象，不要任何其他文字，严格满足：\n{sch}"
        return head + f"不超过 {self.cfg.final_chars} 字，三行：\n结论：\n理由：\n仍不确定："

    def _blind_messages(self, seat: Seat) -> list[dict]:
        t = self.cfg.task or {}
        prompt = self.cfg.blind_prompt or (
            f"# 任务\n{t.get('question', self.cfg.topic)}\n\n# 输出契约\n"
            f"{json.dumps(t.get('schema_json', {}), ensure_ascii=False, sort_keys=True)}\n\n"
            + (f"# 判定规则\n{t['rubric']}\n\n" if t.get("rubric") else "")
            + "只输出一个 JSON 对象。")
        return [{"role": "system", "content": f"【盲答】你是「{seat.label}」。你在独立作答，看不到其他任何人的回答。"},
                {"role": "user", "content": prompt}]

    # ── 一次调用 ──
    def _call(self, seat: Seat, msgs: list[dict], est_in: int, kind: str):
        why = self.budget.check(seat.id, est_in, kind)
        if why:
            self._emit("refused", seat=seat.id, reason=why, est_in=est_in, budget=self.budget.snapshot())
            if why == "room":
                self._close("budget")
            return None
        try:
            r = seat.reply(msgs, self.budget.cfg.reply_tokens)
        except SeatError as e:
            # 失败的调用可能已消耗额度：按输入估算记账，防止「报错→重试」免费无限循环
            self.budget.charge(seat.id, est_in, 0, estimated=True)
            self.errors[seat.id] += 1
            self._emit("error", seat=seat.id, kind=kind, error=str(e)[:500],
                       muted=self.errors[seat.id] >= MAX_SEAT_ERRORS)
            return None
        self.errors[seat.id] = 0
        self.budget.charge(seat.id, r.tokens_in, r.tokens_out, r.estimated)
        return r

    def _turn(self, seat: Seat, kind: str, cap: int | None = None) -> Message | None:
        system = self._talk_system(seat) if kind == "talk" else self._final_system(seat)
        try:
            built = ctxmod.build(system, self.messages, seat.id, cap or self.budget.cfg.context_tokens, self.pinned)
        except ctxmod.ContextOverflow as e:
            self._emit("error", seat=seat.id, kind=kind, error=str(e), muted=False)
            return None
        r = self._call(seat, built.messages, built.est_tokens, kind)
        if r is None:
            return None
        text = r.text.strip()
        is_pass = kind == "talk" and (not text or text.upper().startswith(PASS))
        return self._append(kind="ai", author=seat.label, seat_id=seat.id, text=text or PASS,
                            tokens_in=r.tokens_in, tokens_out=r.tokens_out, estimated=r.estimated,
                            tag="pass" if is_pass else ("final" if kind == "final" else ""))

    def _muted(self, seat: Seat) -> bool:
        return seat.id in self.muted or self.errors[seat.id] >= MAX_SEAT_ERRORS

    # ── 阶段推进 ──
    def start(self) -> None:
        if self._started:
            return
        self._started = True
        b = self.budget
        # 开房先亮底：这个房间最多花多少、每个席位最多花多少。成品里最常见的抱怨是「不知道要花多少」
        self._emit("preview", max_room=b.limit, seat_caps=dict(b.seat_limit), reply_tokens=b.cfg.reply_tokens,
                   context_tokens=b.cfg.context_tokens, converge_at=b.cfg.converge_at,
                   min_calls_at_full_context=b.limit // (b.cfg.context_tokens + b.cfg.reply_tokens),
                   roles=self.roles.snapshot())
        m = self._append(kind="system", author="房间", text=f"话题：{self.cfg.topic}", tag="topic")
        self.pinned.add(m.id)
        if self.cfg.task:
            self._blind_round()

    def _blind_round(self) -> None:
        answers = []
        for seat in self.seats:                       # 全部答完再公布，保证互相看不到
            msgs = self._blind_messages(seat)
            r = self._call(seat, msgs, estimate_messages(msgs), "blind")
            if self.phase == CLOSED:
                return
            if r is not None:
                self.blind[seat.id] = r.text.strip()
                answers.append((seat, r))
        for seat, r in answers:
            self._append(kind="ai", author=seat.label, seat_id=seat.id, text=r.text.strip(),
                         tokens_in=r.tokens_in, tokens_out=r.tokens_out, estimated=r.estimated, tag="blind")

    def converge(self, reason: str) -> None:
        if self.phase == OPEN:
            self.converge_reason = reason
            self._phase(CONVERGING, reason)

    def _finals(self) -> None:
        pending = [s for s in self.seats if s.id not in self.finals and not self._muted(s)]
        for i, seat in enumerate(pending):
            if self.phase == CLOSED:
                return
            # 把剩余预算平分给还没终答的席位，保证每家都有机会说最后一句
            share = self.budget.remaining() // (len(pending) - i)
            cap = min(self.budget.cfg.context_tokens, share - self.budget.cfg.reply_tokens)
            m = self._turn(seat, "final", cap=cap) if cap > 0 else None
            if m is not None:
                self.finals[seat.id] = m.text
        if self.phase != CLOSED:
            self._close(f"converged:{self.converge_reason}")

    def _close(self, reason: str) -> None:
        if self.phase != CLOSED:
            self.stop_reason = reason
            self._phase(CLOSED, reason)

    def run_rounds(self, n: int, targets: list[Seat] | None = None) -> None:
        targets = targets or self.seats
        cfg = self.budget.cfg
        for _ in range(n):
            if self.phase != OPEN:
                break
            if cfg.max_rounds is not None and self.round_no >= cfg.max_rounds:
                self.converge("max_rounds")
                break
            self.round_no += 1
            spoke = quiet = 0
            for seat in targets:
                if self.phase != OPEN:
                    break
                if self._muted(seat):
                    continue
                m = self._turn(seat, "talk")
                if m is None:
                    continue
                spoke += 1
                if m.tag == "pass" or (m.novelty is not None and m.novelty < cfg.novelty_min):
                    quiet += 1
                if self.budget.converge_due():
                    self.converge("budget")
            if self.phase != OPEN:
                break
            if spoke == 0:
                self.converge("no_speaker")
            elif quiet == spoke:
                self.stall_streak += 1
                if self.stall_streak >= cfg.stall_rounds:
                    self.converge("stall")
            else:
                self.stall_streak = 0
            if self.phase == OPEN and cfg.max_rounds is not None and self.round_no >= cfg.max_rounds:
                self.converge("max_rounds")
        if self.phase == CONVERGING:
            self._finals()

    # ── 人的入口 ──
    def _mentioned(self, text: str) -> list[Seat]:
        return [s for s in self.seats if f"@{s.id}" in text or f"@{s.label}" in text]

    def post(self, user: str, text: str) -> None:
        """人类发言或命令。命令只在这里解析，AI 的发言永远不会被当成命令。"""
        self.start()
        t = text.strip()
        cmd = t.split()
        if cmd and cmd[0] in ('/role', '/rule'):
            cmd = t.split(maxsplit=2 if cmd[0] == '/role' else 1)
        if cmd and cmd[0].startswith("/"):
            try:
                if self._command(user, cmd):
                    return
            except Denied as e:
                self._emit("denied", user=user, command=cmd[0], reason=str(e))
                return
            except ValueError as e:
                self._emit("hint", text=str(e))
                return

        self._append(kind="human", author=user, text=t)
        if self.phase != OPEN:
            self._emit("hint", text=f"房间已{'收束' if self.phase == CONVERGING else '结束'}（{self.stop_reason or self.converge_reason}），"
                                    "AI 不再回复。要继续请群主或管理员 /续 <token 数>")
            return
        self._on_human_message(t)

    def _on_human_message(self, t: str) -> None:
        targets = self._mentioned(t)
        if self.cfg.mode == "mention" and not targets:
            return
        self.run_rounds(self.cfg.rounds_per_trigger, targets or None)

    def _seat_arg(self, arg: str) -> Seat:
        sid = arg.lstrip("@")
        seat = self.by_id.get(sid) or next((s for s in self.seats if s.label == sid), None)
        if seat is None:
            raise ValueError(f"没有席位 {sid}；席位 id：{', '.join(self.by_id)}")
        return seat

    def _update_mute(self, user, seat, on, muted):
        privileged = self.roles.can(user, "mute_any")
        if not privileged and seat.owner != user:
            self.roles.require(user, "mute_any")
        if not on and muted.get(seat.id) == "admin" and not privileged:
            raise Denied("这个席位是群主或管理员静音的，只有群主或管理员能解除")
        if on:
            # 群主 / 管理员的静音优先级更高，主人自己静音不会覆盖它
            if muted.get(seat.id) != "admin":
                muted[seat.id] = "admin" if privileged and seat.owner != user else "self"
        else:
            muted.pop(seat.id, None)

    def _command(self, user: str, cmd: list[str]) -> bool:
        """处理斜杠命令。返回 False 表示不是已知命令（按普通发言处理）。"""
        c, args = cmd[0], cmd[1:]
        R = self.roles
        if c in ("/stop", "/停"):
            R.require(user, "stop")
            self._close(f"human_stop:{user}")
        elif c in ("/converge", "/收束"):
            R.require(user, "converge")
            if self.phase == OPEN:
                self.converge(f"human:{user}")
                self._finals()
        elif c in ("/renew", "/续"):
            R.require(user, "renew")
            if len(args) != 1 or not args[0].isdigit():
                raise ValueError("用法：/续 <token 数>，如 /续 4000")
            r = self.budget.renew(int(args[0]), by=user)
            self._emit("renew", **r)
            if self.phase == CLOSED:
                self._new_segment()
        elif c in ("/status", "/状态"):
            self._emit("status", phase=self.phase, round=self.round_no, budget=self.budget.snapshot(),
                       roles=R.snapshot(), muted=dict(self.muted),
                       quotas={s.id: s.quota() for s in self.seats})
        elif c in ("/mute", "/静音", "/unmute", "/解除静音"):
            if len(args) != 1:
                raise ValueError(f"用法：{c} <席位id>")
            seat = self._seat_arg(args[0])
            on = c in ("/mute", "/静音")
            self._update_mute(user, seat, on, self.muted)
            self._emit("mute", by=user, seat=seat.id, muted=on)
        elif c in ("/seatcap", "/席位额度"):
            if len(args) != 2 or not (args[1].isdigit() or args[1] in ("不限", "none")):
                raise ValueError("用法：/席位额度 <席位id> <token 数|不限>")
            seat = self._seat_arg(args[0])
            if seat.owner != user:
                raise Denied(f"席位 {seat.id} 花的是 {seat.owner} 的套餐，只有 {seat.owner} 本人能改它的额度")
            r = self.budget.set_seat_limit(seat.id, int(args[1]) if args[1].isdigit() else None, by=user)
            self._emit("seat_cap", **r)
        elif c in ("/admin", "/设管理员"):
            if len(args) != 1:
                raise ValueError("用法：/设管理员 <名字>")
            self._emit("role", **R.add_admin(user, args[0].lstrip("@")))
        elif c in ("/unadmin", "/撤管理员"):
            if len(args) != 1:
                raise ValueError("用法：/撤管理员 <名字>")
            self._emit("role", **R.remove_admin(user, args[0].lstrip("@")))
        elif c in ("/transfer", "/转让"):
            if len(args) != 1:
                raise ValueError("用法：/转让 <名字>")
            self._emit("role", **R.transfer(user, args[0].lstrip("@")))
        else:
            return False
        return True

    def _new_segment(self) -> None:
        self.history_segments.append({"segment": self.segment, "finals": dict(self.finals),
                                      "stop_reason": self.stop_reason})
        self.segment += 1
        self.finals = {}
        self.round_no = 0
        self.stall_streak = 0
        self.converge_reason = self.stop_reason = None
        self.errors = {s: 0 for s in self.errors}
        self._phase(OPEN, "renewed")

    # ── 持久化 ──
    def save_jsonl(self, path: str) -> None:
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            for ev in self.events:
                f.write(json.dumps(ev, ensure_ascii=False) + "\n")
