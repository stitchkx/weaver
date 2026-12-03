"""token 估算。

只在网关没返回 usage 时兜底使用，凡是用了估算的记账都会标 estimated=True。
规则（粗略、偏保守）：CJK 字符 1 字 ≈ 1 token；其余字符 4 个 ≈ 1 token。
"""

from __future__ import annotations

import math
import re

_CJK = re.compile(r"[　-〿぀-ヿ㐀-䶿一-鿿가-힯＀-￯]")
PER_MESSAGE_OVERHEAD = 4          # role / 分隔符的固定开销


def estimate(text: str | None) -> int:
    if not text:
        return 0
    cjk = len(_CJK.findall(text))
    return cjk + math.ceil((len(text) - cjk) / 4)


def estimate_messages(messages: list[dict]) -> int:
    return sum(estimate(m.get("content", "")) + PER_MESSAGE_OVERHEAD for m in messages)
