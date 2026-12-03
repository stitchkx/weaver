"""终端里开一个房间（M1：单机，所有席位都在这台电脑上）。

  python -m agent_roundtable.cli --demo                          # 3 个 mock 席位，不联网
  python -m agent_roundtable.cli --config examples/room.example.json
  python -m agent_roundtable.cli --config ... --auto "第一句话"   # 不进交互，发一句话后跑到收束为止

交互命令：/续 N  /收束  /stop  /状态  /静音 席位  /席位额度 席位 N  /设管理员 名字  /转让 名字
直接输入文字 = 以 --user 身份发言（--user 默认是群主）；@席位id 点名
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from .budget import BudgetConfig
from .room import Room, RoomConfig
from .seats import GatewaySeat, MockSeat, Seat


def _print_event(ev: dict) -> None:
    t = ev["type"]
    if t == "message":
        m = ev["message"]
        tag = f"[{m['tag']}] " if m["tag"] else ""
        cost = f"  ({m['tokens_in']}+{m['tokens_out']} tok{'*' if m['estimated'] else ''})" if m["kind"] == "ai" else ""
        print(f"\n{tag}{m['author']}：{m['text']}{cost}")
    elif t == "phase":
        b = ev["budget"]
        print(f"\n—— 阶段 {ev['old']} → {ev['new']}（{ev['reason']}）已用 {b['spent']}/{b['limit']} ——")
    elif t in ("refused", "error", "hint", "renew", "denied", "role", "mute", "seat_cap", "preview"):
        print(f"\n· {t}: " + json.dumps({k: v for k, v in ev.items() if k not in ('type', 'ts', 'room', 'budget')},
                                       ensure_ascii=False))
    elif t == "status":
        print("\n· 状态: " + json.dumps({"phase": ev["phase"], "round": ev["round"],
                                        "spent": ev["budget"]["spent"], "limit": ev["budget"]["limit"],
                                        "by_seat": ev["budget"]["by_seat"]}, ensure_ascii=False))


def seat_from_conf(c: dict) -> Seat:
    kind = c.get("type", "gateway")
    common = dict(id=c["id"], owner=c["owner"], label=c.get("label", c["id"]))
    if kind == "mock":
        return MockSeat(**common, replies=c.get("replies", []), final=c.get("final"))
    if kind == "gateway":
        key = os.environ.get(c["api_key_env"], "") if c.get("api_key_env") else ""
        return GatewaySeat(**common, model=c["model"], base_url=c.get("base_url", "http://127.0.0.1:3425/v1"),
                           api_key=key or "magpie", temperature=c.get("temperature", 0.7),
                           max_tokens_param=c.get("max_tokens_param", "max_tokens"))
    raise ValueError(f"未知席位类型 {kind}")


def demo_seats() -> list[Seat]:
    return [
        MockSeat(id="alice-codex", owner="Alice", label="Alice 的 Codex", final="结论：以 7 日留存为主指标。理由：播放量受投放影响太大。仍不确定：12 集样本能否分层。",
                 replies=["先定义清楚什么叫「成功」：以 7 日留存为准，而不是播放量。",
                          "补充：样本只有 12 集，任何分层后的结论都不稳。"]),
        MockSeat(id="bob-claude", owner="Bob", label="Bob 的 Claude", final="结论：留存为主、完播为辅。理由：被说服——完播受时长影响，跨集不可比。仍不确定：前 10 秒切镜的效应量。",
                 replies=["反对只看留存：完播率对短剧更敏感，前 10 秒的切镜密度是主要变量。"]),
        MockSeat(id="carol-cursor", owner="Carol", label="Carol 的 Cursor", final="结论：先剔除切分失败的集再谈指标。理由：否则比较的是算法。仍不确定：剔除后还剩几集。",
                 replies=["两者都要，但先查数据：自动切分失败、退回等分的集必须先剔除，否则比较的是算法不是剪辑。"]),
    ]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="织雀 Weaver · 终端房间")
    ap.add_argument("--config", help="房间配置 JSON（见 examples/room.example.json）")
    ap.add_argument("--demo", action="store_true", help="用 3 个 mock 席位演示，不联网")
    ap.add_argument("--user", default="我")
    ap.add_argument("--auto", default=None, help="发这一句后自动跑到收束，不进交互")
    ap.add_argument("--out", default=None, help="把事件流写成 JSONL；有任务时同时导出盲答 / 终答 JSON")
    args = ap.parse_args(argv)

    if args.demo:
        cfg = RoomConfig(room_id="demo", topic="短剧的下一季，该优化留存还是完播？",
                         budget=BudgetConfig(room_tokens=8000, reply_tokens=200, context_tokens=1500,
                                             max_rounds=4, stall_rounds=1),
                         rounds_per_trigger=3, owner=args.user)
        seats = demo_seats()
        auto = args.auto or "请各位先给立场。"
    elif args.config:
        with open(args.config, "r", encoding="utf-8") as f:
            conf = json.load(f)
        base = os.path.dirname(os.path.abspath(args.config))
        task, blind = None, None
        if conf.get("task"):                         # 任务文件：{task_id, question, schema_json, rubric?}
            with open(os.path.join(base, conf["task"]), "r", encoding="utf-8") as f:
                task = json.load(f)
            missing = [k for k in ("task_id", "question", "schema_json") if k not in task]
            if missing:
                ap.error(f"任务文件缺字段 {missing}")
        if conf.get("blind_prompt_file"):            # 可选：外部工具渲染好的盲答题面
            with open(os.path.join(base, conf["blind_prompt_file"]), "r", encoding="utf-8") as f:
                blind = f.read()
        cfg = RoomConfig(room_id=conf["room_id"], topic=conf["topic"],
                         budget=BudgetConfig(**conf.get("budget", {})),
                         mode=conf.get("mode", "round"), rounds_per_trigger=conf.get("rounds_per_trigger", 1),
                         task=task, blind_prompt=blind, final_chars=conf.get("final_chars", 300),
                         owner=conf.get("owner", args.user), admins=conf.get("admins", []))
        seats = [seat_from_conf(c) for c in conf["seats"]]
        auto = args.auto
    else:
        ap.error("需要 --config 或 --demo")

    room = Room(cfg, seats, on_event=_print_event)
    room.start()
    if auto is not None:
        room.post(args.user, auto)
    else:
        print("输入发言；命令：/续 N  /收束  /stop  /状态  /静音 席位  /设管理员 名字；Ctrl+D / Ctrl+Z 退出")
        while True:
            try:
                line = input(f"\n{args.user}> ")
            except EOFError:
                break
            if line.strip():
                room.post(args.user, line)

    if args.out:
        os.makedirs(args.out, exist_ok=True)
        room.save_jsonl(os.path.join(args.out, f"{cfg.room_id}.events.jsonl"))
        if cfg.task:
            from .export import write
            p = os.path.join(args.out, f"{cfg.room_id}.answers.json")
            d = write(room, p)
            print(f"\n导出：{p}（盲答 {len(d['blind'])} 份，终答 {len(d['final'])} 份）")
    print(f"\n结束：{room.stop_reason or room.phase}，已用 {room.budget.spent}/{room.budget.limit} token")
    return 0


if __name__ == "__main__":
    sys.exit(main())
