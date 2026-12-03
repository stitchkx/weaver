"""结构化导出：把一个房间的盲答、终答写成一份通用 JSON。

圆桌不对接任何特定的下游工具。下游（一致率统计、评测、笔记）读这份 JSON 自己处理。格式见 docs/EXPORT.md。

为什么盲答和终答分开存：
  盲答在讨论前、互相看不到，各席位的答案是独立的；终答在讨论后，互相影响过。
  把两者混在一起算「几家同意」会虚高。分开存，下游可以对比：讨论让哪些字段趋同、谁改了立场。
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone

from .room import Room

FORMAT = "agent_roundtable.answers"
VERSION = 1


def _parse(text: str | None):
    """从回答里取出 JSON 对象；取不出返回 None（原文仍保留在 raw 里）。"""
    if not text:
        return None
    i, j = text.find("{"), text.rfind("}")
    if i < 0 or j <= i:
        return None
    try:
        obj = json.loads(text[i:j + 1])
    except json.JSONDecodeError:
        return None
    return obj if isinstance(obj, dict) else None


def _answers(room: Room, texts: dict[str, str]) -> list[dict]:
    out = []
    for seat in room.seats:
        if seat.id in texts:
            raw = texts[seat.id]
            out.append({"seat_id": seat.id, "raw": raw, "json": _parse(raw)})
    return out


def build(room: Room) -> dict:
    cfg = room.cfg
    return {
        "format": FORMAT,
        "version": VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "room_id": cfg.room_id,
        "topic": cfg.topic,
        "task": cfg.task,
        "blind_prompt_sha256": (hashlib.sha256(cfg.blind_prompt.encode("utf-8")).hexdigest()
                                if cfg.blind_prompt else None),
        "seats": [{"seat_id": s.id, "owner": s.owner, "label": s.label, "model": s.model, "kind": s.kind}
                  for s in room.seats],
        "blind": _answers(room, room.blind),
        "final": _answers(room, room.finals),
        "segments": room.history_segments,
        "stop_reason": room.stop_reason,
        "budget": room.budget.snapshot(),
    }


def write(room: Room, path: str) -> dict:
    data = build(room)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return data
