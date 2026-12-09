"""席位：房间里的一个 AI，属于某个人，花这个人自己的额度。

  Seat         接口
  MockSeat     确定性假席位，测试与演示用（kind="mock"，导出时会标明，下游工具应拒收其答案当证据）
  GatewaySeat  任何 OpenAI Chat Completions 兼容网关。默认指向本机 magpie（http://127.0.0.1:3425/v1）

为什么默认走本机 magpie 而不是直接驱动 codex / claude / cursor CLI：
  magpie 已经把「各家套餐 → 统一网关」这件事做完了（订阅登录、多账号切换、额度读取），
  而且网关在本机回环地址上，凭证不出这台电脑。圆桌只需要会说 OpenAI Chat 协议。
  magpie 的接口细节以其 docs/reference.md 为准，接手者须对着运行中的 magpie 核对（见 docs/HANDOFF.md）。
"""

from __future__ import annotations

import json
import math
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from .tokens import estimate, estimate_messages


class SeatError(RuntimeError):
    pass


class UpstreamError(SeatError):
    """A safe message and structured metadata for a failed model request."""

    def __init__(self, message, code, *, status=None, retry_after_s=None):
        super().__init__(message)
        self.code = code
        self.status = status
        self.retry_after_s = retry_after_s

    @classmethod
    def http(cls, service, status, retry_after=None):
        code, detail = {
            400: ('invalid_request', '请检查模型与服务商的协议设置。'),
            401: ('auth_failure', '请在服务设置中检查登录状态或 API 凭证。'),
            402: ('quota_exceeded', '请检查账户用量或余额。'),
            403: ('permission_denied', '请检查账户使用此模型的权限。'),
            404: ('model_unavailable', '请检查所选模型和服务地址是否仍可用。'),
            408: ('timeout', '请稍后重试。'),
            429: ('rate_limited', '请求受限，请检查账户用量，稍后重试。'),
            504: ('timeout', '服务响应超时，请稍后重试。'),
        }.get(status, ('upstream_unavailable', '服务暂不可用，请稍后重试。') if 500 <= status < 600
              else ('http_error', '请检查服务设置后重试。'))
        delay = _retry_delay(retry_after) if status in (429, 503) else None
        if delay is not None and delay > 0:
            detail += f' 建议等待 {delay} 秒。'
        return cls(f'{service}请求失败（HTTP {status}）。{detail}', code, status=status, retry_after_s=delay)


def _retry_delay(value):
    if not value or len(value) > 64:
        return None
    value = value.strip()
    if re.fullmatch('[0-9]{1,15}', value):
        return int(value)
    try:
        when = parsedate_to_datetime(value)
        if when.tzinfo is not None:
            return max(0, math.ceil((when - datetime.now(timezone.utc)).total_seconds()))
    except (ValueError, OverflowError):
        pass
    return None


@dataclass
class Reply:
    text: str
    tokens_in: int
    tokens_out: int
    estimated: bool
    model: str | None = None
    thinking: str = ""


@dataclass
class Seat:
    id: str                    # 房间内唯一，如 "alice-codex"
    owner: str                 # 这个 AI 属于谁（人名 / 账号）
    label: str                 # 显示名，如 "Alice 的 Codex"
    model: str = "?"
    kind = "abstract"          # 导出时标明席位类型：mock / gateway / remote

    def reply(self, messages: list[dict], max_tokens: int) -> Reply:   # pragma: no cover - 接口
        raise NotImplementedError

    def quota(self) -> dict | None:
        """该席位背后套餐的剩余额度；拿不到返回 None（不编）。"""
        return None


@dataclass
class MockSeat(Seat):
    replies: list[str] = field(default_factory=list)   # 依次返回；用完后返回 [PASS]
    final: str | None = None                            # 终答 / 盲答（收到「终答」「盲答」提示时返回）
    seen: list[list[dict]] = field(default_factory=list)  # 记录每次收到的上下文，测试用
    model: str = "mock-1"
    _i: int = 0
    kind = "mock"

    def reply(self, messages: list[dict], max_tokens: int) -> Reply:
        self.seen.append(messages)
        sys = messages[0]["content"] if messages else ""
        if ("【终答】" in sys or "【盲答】" in sys) and self.final is not None:
            text = self.final
        elif self._i < len(self.replies):
            text = self.replies[self._i]
            self._i += 1
        else:
            text = "[PASS]"
        return Reply(text, estimate_messages(messages), estimate(text), estimated=False, model=self.model)


@dataclass
class GatewaySeat(Seat):
    base_url: str = "http://127.0.0.1:3425/v1"   # 本机 magpie
    api_key: str = "magpie"                       # 本机回环访问 magpie 时任意 token 均可；走局域网须用 gateway key
    temperature: float = 0.7
    timeout: int = 120
    max_tokens_param: str = "max_tokens"          # 个别模型要 max_completion_tokens
    kind = "gateway"

    def _post(self, path: str, payload: dict) -> dict:
        req = urllib.request.Request(self.base_url.rstrip("/") + path,
                                     data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                     method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Authorization", f"Bearer {self.api_key}")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            with e:                                   # 关闭错误响应，避免句柄泄漏
                body = e.read().decode("utf-8", "replace")[:500]
            # magpie 的 gateway key 额度用完会返回 429（带 Retry-After），原样上抛给房间
            raise SeatError(f"HTTP {e.code}: {body}") from e
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            raise SeatError(f"{type(e).__name__}: {e}") from e

    def reply(self, messages: list[dict], max_tokens: int) -> Reply:
        data = self._post("/chat/completions", {
            "model": self.model, "messages": messages,
            self.max_tokens_param: max_tokens, "temperature": self.temperature, "tool_choice": "none",
        })
        choices = data.get("choices") or []
        if not choices:
            raise SeatError(f"网关返回无 choices: {str(data)[:300]}")
        text = (choices[0].get("message") or {}).get("content") or ""
        usage = data.get("usage") or {}
        if "prompt_tokens" in usage and "completion_tokens" in usage:
            return Reply(text, usage["prompt_tokens"], usage["completion_tokens"], False, data.get("model"))
        return Reply(text, estimate_messages(messages), estimate(text), True, data.get("model"))

    def quota(self) -> dict | None:
        """magpie 额度卡片：GET /v1/magpie/quotas/cards（字段结构未核对，原样返回，由 UI 只做展示）。"""
        root = self.base_url.rstrip("/")
        root = root[:-3] if root.endswith("/v1") else root
        req = urllib.request.Request(root + "/v1/magpie/quotas/cards")
        req.add_header("Authorization", f"Bearer {self.api_key}")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:
            return None
