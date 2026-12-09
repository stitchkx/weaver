"""每次调用的上下文裁剪：聊再久，单次调用的输入也不会超过 context_tokens。

策略（M1，确定性，不调模型）：
  系统提示（必留）+ 置顶消息（必留，通常是话题）+ 从最新往前塞，塞满为止。
  被挤掉的条数会写进系统提示末尾，让模型知道它看到的不是全部。
  M3 计划：被挤掉的部分由主持席位生成滚动摘要，作为一条置顶消息塞回来（见 docs/HANDOFF.md）。

角色映射：本席位自己说过的话 → assistant；其他所有人（人类与其他 AI）→ user，并带上发言人前缀。
相邻同角色消息会合并：Anthropic 系接口要求 user / assistant 交替，合并后对所有网关都安全。
"""

from __future__ import annotations

from dataclasses import dataclass

from .tokens import PER_MESSAGE_OVERHEAD, estimate


class ContextOverflow(ValueError):
    """系统提示 + 置顶消息本身就超过上限：这是配置错误，不是运行时可恢复的情况。"""


@dataclass
class BuiltContext:
    messages: list[dict]
    est_tokens: int
    kept: int
    dropped: int


def _render(m, me: str) -> dict:
    if m.seat_id is not None and m.seat_id == me:
        return {"role": "assistant", "content": m.text}
    return {"role": "user", "content": f"[{m.author}] {m.text}"}


def _merge(msgs: list[dict]) -> list[dict]:
    out: list[dict] = []
    for m in msgs:
        if out and out[-1]["role"] == m["role"] and m["role"] != "system":
            out[-1] = {"role": m["role"], "content": out[-1]["content"] + "\n\n" + m["content"]}
        else:
            out.append(dict(m))
    if len(out) > 1 and out[1]["role"] == "assistant":          # 系统提示后第一条必须是 user
        out.insert(1, {"role": "user", "content": "（以下为讨论记录）"})
    return out


def build(system: str, history: list, me: str, cap: int, pinned_ids: set[str] | None = None) -> BuiltContext:
    pinned_ids = pinned_ids or set()
    cost = lambda d: estimate(d["content"]) + PER_MESSAGE_OVERHEAD   # noqa: E731
    reserve = 40                                                      # 给「已省略 N 条」提示留位置
    base = cost({"content": system}) + reserve
    pinned = [m for m in history if m.id in pinned_ids]
    used = base + sum(cost(_render(m, me)) for m in pinned)
    if used > cap:
        raise ContextOverflow(f"系统提示 + 置顶消息约 {used} token，超过单次上限 {cap}")

    chosen = {m.id for m in pinned}
    for m in reversed(history):
        if m.id in chosen:
            continue
        c = cost(_render(m, me))
        if used + c > cap:
            break
        chosen.add(m.id)
        used += c

    kept = [m for m in history if m.id in chosen]
    dropped = len(history) - len(kept)
    sys_text = system + (f"\n\n（更早的 {dropped} 条消息因上下文上限未提供给你。）" if dropped else "")
    msgs = _merge([{"role": "system", "content": sys_text}] + [_render(m, me) for m in kept])
    est = sum(cost(m) for m in msgs)
    return BuiltContext(msgs, est, len(kept), dropped)


WEB_DATA_START = '【联网资料·开始】'
WEB_DATA_END = '【联网资料·结束】'


def sanitize_web_boundary(text: str) -> str:
    """Neutralize boundary markers inside untrusted web text so it cannot prematurely close the block."""
    if not isinstance(text, str):
        return ''
    return (text
            .replace(WEB_DATA_START, '[联网资料·开始]')
            .replace(WEB_DATA_END, '[联网资料·结束]'))


def format_web_data_user_message(web_data: str) -> dict[str, str]:
    """Wrap untrusted web research data in a bounded user-role message."""
    return {
        'role': 'user',
        'content': f'{WEB_DATA_START}\n{sanitize_web_boundary(web_data)}\n{WEB_DATA_END}',
    }


def truncate_web_data(web_data: str, max_tokens: int) -> str:
    """Truncate untrusted web data so its bounded user message stays within max_tokens."""
    if not web_data or max_tokens <= 0:
        return ''
    msg_cost = lambda s: estimate(format_web_data_user_message(s)['content']) + 4
    if msg_cost(web_data) <= max_tokens:
        return web_data
    suffix = '\n…（已按上下文上限截断）'
    if msg_cost(suffix) > max_tokens:
        return ''
    lo, hi = 0, len(web_data)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if msg_cost(web_data[:mid] + suffix) <= max_tokens:
            lo = mid
        else:
            hi = mid - 1
    return (web_data[:lo].rstrip() + suffix) if lo > 0 else ''


def inject_web_context(
    messages: list[dict[str, str]],
    *,
    system_notice: str = '',
    web_data: str = '',
) -> list[dict[str, str]]:
    """Attach a brief notice to system and place untrusted web data as a bounded user message before the user's question."""
    out = [dict(m) for m in messages]
    if system_notice and out and out[0].get('role') == 'system':
        out[0]['content'] = f"{out[0]['content']}\n\n{system_notice}"
    if web_data and web_data.strip():
        data_msg = format_web_data_user_message(web_data)
        insert_at = len(out)
        for i in range(len(out) - 1, -1, -1):
            if out[i].get('role') == 'user':
                insert_at = i
                break
        out.insert(insert_at, data_msg)
    return out
