# 导出格式：`*.answers.json`

房间配置了任务（`task`）时，结束后用 `--out` 导出。代码：`agent_roundtable/export.py`。
织雀不对接任何特定的下游工具，下游读这份 JSON 自己处理。

## 任务文件（输入）

```json
{
  "task_id": "example.metric_compare",
  "question": "题目正文",
  "rubric": "判定规则（可选）",
  "schema_json": { "type": "object", "required": ["comparable"], "properties": { "comparable": { "enum": ["能", "不能", null] } } }
}
```

房间配置里写 `"task": "task.json"`。可选 `"blind_prompt_file": "prompt.txt"`：用外部工具渲染好的题面作为盲答题目，
保证和外部工具的题目逐字一致。

## 导出（输出），版本 1

```json
{
  "format": "agent_roundtable.answers",
  "version": 1,
  "exported_at": "2026-11-30T12:00:00+00:00",
  "room_id": "compare-metric-01",
  "topic": "房间话题",
  "task": { "task_id": "...", "question": "...", "schema_json": { } },
  "blind_prompt_sha256": "64 位十六进制；没有用 blind_prompt_file 时为 null",
  "seats": [
    { "seat_id": "me-codex", "owner": "我", "label": "Codex", "model": "...", "kind": "gateway" }
  ],
  "blind": [ { "seat_id": "me-codex", "raw": "模型原文", "json": { "comparable": "不能" } } ],
  "final": [ { "seat_id": "me-codex", "raw": "模型原文", "json": null } ],
  "segments": [],
  "stop_reason": "converged:budget",
  "budget": { "limit": 30000, "spent": 24110, "by_seat": { }, "estimated_charges": 0, "renewals": [] }
}
```

| 字段 | 说明 |
|---|---|
| `seats[].kind` | `gateway`（真实模型）/ `remote`（联网版的成员席位）/ `mock`（模拟器）。**`mock` 的答案不能当证据** |
| `blind` | 讨论前、互相看不到时的回答。各席位独立 |
| `final` | 讨论后的回答。互相影响过，**不要和 `blind` 混在一起统计** |
| `*.json` | 从回答里取出的 JSON 对象；取不出时为 `null`，原文仍在 `raw` 里。织雀不按 `schema_json` 校验，校验由下游做 |
| `budget.estimated_charges` | 有几次调用拿不到网关的真实用量、用了估算 |

格式有不兼容的改动时，`version` 加一。
