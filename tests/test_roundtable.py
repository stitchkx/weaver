"""圆桌引擎的不变量测试。不联网：GatewaySeat 用本地假网关测。

运行：python -m unittest discover -s tests -v   （在 agent_roundtable/ 目录下）
"""

from __future__ import annotations

import json
import os
import random
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from agent_roundtable import context as ctxmod                     # noqa: E402
from agent_roundtable.budget import Budget, BudgetConfig           # noqa: E402
from agent_roundtable.export import write                          # noqa: E402
from agent_roundtable.room import CLOSED, CONVERGING, OPEN, Message, Room, RoomConfig  # noqa: E402
from agent_roundtable.seats import GatewaySeat, MockSeat, SeatError  # noqa: E402


def talkative(id_, n=50):
    return MockSeat(id=id_, owner=id_.upper(), label=id_,
                    replies=[f"{id_} 的第 {i} 个独立观点：编号{i * 7919 % 1000}的论据与反例{i}" for i in range(n)])


def cfg(**kw):
    b = dict(room_tokens=8000, reply_tokens=200, context_tokens=1500, max_rounds=None, stall_rounds=2)
    b.update(kw.pop("budget", {}))
    kw.setdefault("owner", "u")
    return RoomConfig(room_id="t", topic="测试话题", budget=BudgetConfig(**b), **kw)


class BudgetTests(unittest.TestCase):
    def test_never_exceeds_room_limit(self):
        room = Room(cfg(rounds_per_trigger=100), [talkative("a"), talkative("b"), talkative("c")])
        room.post("u", "开始")
        self.assertEqual(room.phase, CLOSED)
        self.assertLessEqual(room.budget.spent, room.budget.limit)
        self.assertTrue(room.stop_reason.startswith("converged:budget"), room.stop_reason)

    def test_converging_gives_each_seat_one_final_then_closes(self):
        seats = [talkative("a"), talkative("b")]
        room = Room(cfg(rounds_per_trigger=100), seats)
        room.post("u", "开始")
        finals = [m for m in room.messages if m.tag == "final"]
        self.assertEqual(sorted(m.seat_id for m in finals), ["a", "b"])
        after = [m for m in room.messages if m.kind == "ai" and m.phase == CONVERGING and m.tag != "final"]
        self.assertEqual(after, [], "收束阶段不应再有讨论发言")

    def test_stall_converges_early(self):
        seats = [MockSeat(id="a", owner="A", label="a"), MockSeat(id="b", owner="B", label="b")]   # 只会 [PASS]
        room = Room(cfg(rounds_per_trigger=10), seats)
        room.post("u", "说点什么")
        self.assertEqual(room.stop_reason, "converged:stall")
        self.assertEqual(room.round_no, 2)

    def test_progress_with_shared_vocabulary_does_not_stall(self):
        rng = random.Random(2)
        words = 'cache queue lease timeout audit metrics index retention verify schema token policy restart network retry confirm archive write read thread worker project draft'.split()
        replies = [' '.join(rng.sample(words, 12)) for _ in range(20)]
        room = Room(cfg(rounds_per_trigger=20, budget={'room_tokens': 100000}),
                    [MockSeat(id='a', owner='A', label='a', replies=replies)])
        room.post('u', '开始')
        self.assertEqual(room.round_no, 20)
        self.assertIsNone(room.stop_reason)

    def test_repetition_counts_as_stall(self):
        same = "我认为应该先看留存再看完播，因为留存更稳定"
        seats = [MockSeat(id="a", owner="A", label="a", replies=[same] * 9),
                 MockSeat(id="b", owner="B", label="b", replies=[same] * 9)]
        room = Room(cfg(rounds_per_trigger=10), seats)
        room.post("u", "开始")
        self.assertEqual(room.stop_reason, "converged:stall")

    def test_seat_cap_silences_only_that_seat(self):
        # a 的主人只给这个房间 1800 token；a 用完后被拒，b 照常发言，最后两人都有终答
        room = Room(cfg(rounds_per_trigger=8, budget={"room_tokens": 40000, "seat_overrides": {"a": 1800}}),
                    [talkative("a"), talkative("b")])
        room.post("u", "开始")
        refused = [e for e in room.events if e["type"] == "refused" and e["reason"] == "seat"]
        self.assertTrue(refused, room.budget.by_seat)
        first_a = next(i for i, e in enumerate(room.events) if e["type"] == "refused" and e["seat"] == "a")
        b_after = [e for e in room.events[first_a:] if e["type"] == "message" and e["message"]["seat_id"] == "b"
                   and e["message"]["tag"] != "final"]
        self.assertTrue(b_after, "a 被拒后 b 应继续发言（席位上限不拖累别人）")
        self.assertEqual({e["seat"] for e in refused}, {"a"})
        talk_a = sum(c.total for c in room.budget.charges if c.seat == "a")
        room.post("u", "/收束")
        self.assertLessEqual(talk_a, 1800)
        self.assertEqual(sorted(room.finals), ["a", "b"], "席位上限不应挡住终答")

    def test_overrides_validated(self):
        with self.assertRaises(ValueError):
            Room(cfg(budget={"seat_overrides": {"zzz": 5000}}), [talkative("a")])
        with self.assertRaises(ValueError):
            BudgetConfig(seat_overrides={"a": 100}).validate()

    def test_max_rounds(self):
        room = Room(cfg(rounds_per_trigger=10, budget={"room_tokens": 50000, "max_rounds": 3}),
                    [talkative("a")])
        room.post("u", "开始")
        self.assertEqual(room.stop_reason, "converged:max_rounds")
        self.assertEqual(room.round_no, 3)

    def test_renew_requires_human_and_opens_new_segment(self):
        b = Budget(BudgetConfig(room_tokens=8000, context_tokens=1500, reply_tokens=200), ["a"])
        with self.assertRaises(PermissionError):
            b.renew(1000, by="")
        room = Room(cfg(rounds_per_trigger=100), [talkative("a"), talkative("b")])
        room.post("u", "开始")
        self.assertEqual(room.phase, CLOSED)
        n_ai = sum(m.kind == "ai" for m in room.messages)
        room.post("u", "还有问题吗")              # 关闭后发言：AI 不回
        self.assertEqual(sum(m.kind == "ai" for m in room.messages), n_ai)
        room.post("u", "/续 4000")
        self.assertEqual((room.phase, room.segment), (OPEN, 2))
        self.assertEqual(room.budget.renewals[0]["by"], "u")
        room.post("u", "继续")
        self.assertGreater(sum(m.kind == "ai" for m in room.messages), n_ai)

    def test_ai_cannot_issue_commands(self):
        seats = [MockSeat(id="a", owner="A", label="a", replies=["/续 99999", "/stop"])]
        room = Room(cfg(rounds_per_trigger=2, budget={"room_tokens": 9000}), seats)
        room.post("u", "开始")
        self.assertEqual(room.budget.renewals, [])
        self.assertNotIn("human_stop", room.stop_reason or "")

    def test_config_validation(self):
        with self.assertRaises(ValueError):
            BudgetConfig(room_tokens=1000, context_tokens=1500).validate()
        with self.assertRaises(ValueError):       # 收束预留不够每个席位终答
            Room(cfg(budget={"room_tokens": 3000, "converge_at": 0.95}), [talkative(c) for c in "abcd"])


class RoleTests(unittest.TestCase):
    """群主 / 管理员 / 成员，参照微信群。"""

    def room(self, **kw):
        a = MockSeat(id="a", owner="u", label="群主的 AI", replies=["x"] * 9)
        b = MockSeat(id="b", owner="m", label="成员的 AI", replies=["y"] * 9)
        return Room(cfg(rounds_per_trigger=1, budget={"room_tokens": 20000}, **kw), [a, b])

    def denied(self, room, user, text):
        n = len(room.events)
        room.post(user, text)
        return any(e["type"] == "denied" and e["user"] == user for e in room.events[n:])

    def test_owner_required(self):
        with self.assertRaises(ValueError):
            Room(cfg(owner=""), [talkative("a")])

    def test_member_cannot_renew_converge_stop(self):
        r = self.room()
        for cmd in ("/续 1000", "/收束", "/停"):
            self.assertTrue(self.denied(r, "m", cmd), cmd)
        self.assertEqual((r.budget.renewals, r.phase), ([], OPEN))

    def test_owner_appoints_admin_who_can_renew(self):
        r = self.room()
        self.assertTrue(self.denied(r, "m", "/设管理员 m"))
        r.post("u", "/设管理员 @m")
        self.assertEqual(r.roles.role("m"), "admin")
        r.post("m", "/续 1000")
        self.assertEqual(r.budget.renewals[-1]["by"], "m")
        self.assertTrue(self.denied(r, "m", "/设管理员 x"), "管理员不能再设管理员")
        r.post("u", "/撤管理员 m")
        self.assertTrue(self.denied(r, "m", "/续 1000"))

    def test_admin_cap(self):
        r = self.room(max_admins=2)
        r.post("u", "/设管理员 x")
        r.post("u", "/设管理员 y")
        r.post("u", "/设管理员 z")
        self.assertEqual(r.roles.admins, {"x", "y"})

    def test_transfer(self):
        r = self.room(admins=["m"])
        r.post("u", "/转让 v")
        self.assertEqual((r.roles.owner, r.roles.role("u")), ("v", "member"))
        self.assertTrue(self.denied(r, "u", "/续 1000"))
        r.post("v", "/续 1000")
        self.assertEqual(r.budget.renewals[-1]["by"], "v")

    def test_renew_does_not_touch_seat_caps(self):
        r = Room(cfg(budget={"room_tokens": 20000, "seat_overrides": {"b": 3000}}),
                 [talkative("a"), MockSeat(id="b", owner="m", label="b")])
        r.post("u", "/续 5000")
        self.assertEqual(r.budget.seat_limit["b"], 3000, "续费不能替别人花他的套餐")

    def test_seat_cap_only_by_seat_owner(self):
        r = self.room()
        self.assertTrue(self.denied(r, "u", "/席位额度 b 9000"), "群主也不能改别人的席位额度")
        r.post("m", "/席位额度 b 9000")
        self.assertEqual(r.budget.seat_limit["b"], 9000)
        r.post("m", "/席位额度 b 不限")
        self.assertIsNone(r.budget.seat_limit["b"])

    def test_mute(self):
        r = self.room(admins=["x"])
        self.assertTrue(self.denied(r, "m", "/静音 a"), "成员不能静音别人的席位")
        r.post("x", "/静音 b")
        self.assertTrue(self.denied(r, "m", "/解除静音 b"), "管理员的静音，成员自己解不开")
        r.post("u", "开始")
        self.assertFalse(any(m.seat_id == "b" for m in r.messages))
        r.post("x", "/解除静音 b")
        r.post("m", "/静音 b")                       # 主人可以静音自己的席位（省额度）
        r.post("m", "/解除静音 b")
        r.post("u", "再来")
        self.assertTrue(any(m.seat_id == "b" for m in r.messages))

    def test_invite_and_kick(self):
        from agent_roundtable.roles import Denied, Roles
        r = Roles("u", {"x", "y"})
        self.assertTrue(r.can("x", "invite"))
        self.assertFalse(r.can("m", "invite"))
        with self.assertRaises(Denied):
            r.kick("m", "z")                          # 成员不能移人
        with self.assertRaises(Denied):
            r.kick("x", "u")                          # 管理员不能移群主
        with self.assertRaises(Denied):
            r.kick("x", "y")                          # 管理员不能移管理员
        r.kick("x", "m")                              # 管理员能移普通成员
        r.kick("u", "y")                              # 群主能移管理员，且被移出后不再是管理员
        self.assertEqual(r.admins, {"x"})
        self.assertEqual([e["action"] for e in r.log], ["kick", "kick"])

    def test_preview_on_start(self):
        r = self.room()
        r.start()
        pv = [e for e in r.events if e["type"] == "preview"]
        self.assertEqual(pv[0]["max_room"], 20000)
        self.assertEqual(pv[0]["roles"]["owner"], "u")


class ContextTests(unittest.TestCase):
    def test_cap_and_pinned(self):
        hist = [Message(id="m0", ts="", kind="system", author="房间", text="话题：X", tag="topic")]
        hist += [Message(id=f"m{i}", ts="", kind="ai", author="b", seat_id="b", text="很长的发言" * 40)
                 for i in range(1, 60)]
        built = ctxmod.build("系统提示", hist, "a", cap=1200, pinned_ids={"m0"})
        self.assertLessEqual(built.est_tokens, 1200)
        self.assertIn("话题：X", json.dumps(built.messages, ensure_ascii=False))
        self.assertGreater(built.dropped, 0)
        self.assertIn(f"更早的 {built.dropped} 条", built.messages[0]["content"])

    def test_roles_alternate(self):
        hist = [Message(id="1", ts="", kind="ai", author="me", seat_id="a", text="我说的"),
                Message(id="2", ts="", kind="ai", author="b", seat_id="b", text="b 说的"),
                Message(id="3", ts="", kind="human", author="u", text="人说的")]
        roles = [m["role"] for m in ctxmod.build("s", hist, "a", 2000).messages]
        self.assertEqual(roles[0], "system")
        self.assertEqual(roles[1], "user")
        self.assertTrue(all(x != y for x, y in zip(roles[1:], roles[2:])), roles)

    def test_overflow_is_config_error(self):
        with self.assertRaises(ctxmod.ContextOverflow):
            ctxmod.build("很长" * 2000, [], "a", 100)

    def test_every_call_within_context_cap(self):
        seats = [talkative("a"), talkative("b")]
        room = Room(cfg(rounds_per_trigger=100, budget={"room_tokens": 30000, "context_tokens": 900}), seats)
        room.post("u", "开始")
        from agent_roundtable.tokens import estimate_messages
        for s in seats:
            for msgs in s.seen:
                self.assertLessEqual(estimate_messages(msgs), 900)


class BlindAndModeTests(unittest.TestCase):
    TASK = {"task_id": "demo.t", "domain": "video", "title": "t", "question": "能否比较？",
            "schema_json": {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}}

    def test_blind_round_isolated(self):
        a = MockSeat(id="a", owner="A", label="a", final='{"ok": true}', replies=["讨论一"])
        b = MockSeat(id="b", owner="B", label="b", final='{"ok": false}', replies=["讨论二"])
        room = Room(cfg(task=self.TASK), [a, b])
        room.start()
        self.assertEqual(room.blind, {"a": '{"ok": true}', "b": '{"ok": false}'})
        blind_ctx_b = json.dumps(b.seen[0], ensure_ascii=False)
        self.assertNotIn('"ok": true', blind_ctx_b, "盲答时不应看到别人的回答")
        self.assertEqual([m.tag for m in room.messages], ["topic", "blind", "blind"])

    def test_mention_mode(self):
        a, b = talkative("a"), talkative("b")
        room = Room(cfg(mode="mention"), [a, b])
        room.post("u", "没有点名")
        self.assertEqual([m for m in room.messages if m.kind == "ai"], [])
        room.post("u", "@b 你怎么看")
        self.assertEqual({m.seat_id for m in room.messages if m.kind == "ai"}, {"b"})


class _FakeGateway(BaseHTTPRequestHandler):
    usage = True

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).last = body
        if body["model"] == "boom":
            self.send_response(429)
            self.end_headers()
            self.wfile.write(b'{"error":"limit"}')
            return
        out = {"model": body["model"], "choices": [{"message": {"role": "assistant", "content": "网关回复"}}]}
        if type(self).usage:
            out["usage"] = {"prompt_tokens": 111, "completion_tokens": 22}
        data = json.dumps(out, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


class GatewayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), _FakeGateway)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_port}/v1"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def seat(self, model="p/m"):
        return GatewaySeat(id="g", owner="O", label="g", model=model, base_url=self.url, timeout=5)

    def test_usage_from_gateway(self):
        _FakeGateway.usage = True
        r = self.seat().reply([{"role": "user", "content": "hi"}], 50)
        self.assertEqual((r.text, r.tokens_in, r.tokens_out, r.estimated), ("网关回复", 111, 22, False))
        self.assertEqual(_FakeGateway.last["max_tokens"], 50)

    def test_missing_usage_is_estimated(self):
        _FakeGateway.usage = False
        r = self.seat().reply([{"role": "user", "content": "hi"}], 50)
        self.assertTrue(r.estimated)
        _FakeGateway.usage = True

    def test_errors_charge_and_mute(self):
        with self.assertRaises(SeatError):
            self.seat("boom").reply([{"role": "user", "content": "x"}], 10)
        room = Room(cfg(rounds_per_trigger=5), [self.seat("boom"), talkative("a")])
        room.post("u", "开始")
        errs = [e for e in room.events if e["type"] == "error"]
        self.assertEqual(len(errs), 2)                      # 两次失败后静音，不再重试
        self.assertGreater(room.budget.by_seat["g"], 0)     # 失败的调用也按估算记账


class ExportTests(unittest.TestCase):
    TASK = {"task_id": "demo.compare", "question": "能否跨集比较？", "rubric": "看不出来填 null",
            "schema_json": {"type": "object", "properties": {"ok": {"type": ["boolean", "null"]}}, "required": ["ok"]}}

    def test_generic_json_export(self):
        a = MockSeat(id="a", owner="A", label="a", final='好的：{"ok": true}', replies=["观点一"])
        b = MockSeat(id="b", owner="B", label="b", final="我拒绝用 JSON 回答", replies=["观点二"])
        room = Room(cfg(task=self.TASK, blind_prompt="外部渲染的题面", rounds_per_trigger=1), [a, b])
        room.post("u", "讨论")
        room.post("u", "/收束")
        path = os.path.join(tempfile.mkdtemp(prefix="rt-export-"), "x.answers.json")
        write(room, path)
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        self.assertEqual((d["format"], d["version"]), ("agent_roundtable.answers", 1))
        self.assertEqual(d["task"]["task_id"], "demo.compare")
        self.assertEqual(len(d["blind_prompt_sha256"]), 64)
        self.assertEqual({s["kind"] for s in d["seats"]}, {"mock"})        # 下游据此拒收模拟答案
        blind = {x["seat_id"]: x for x in d["blind"]}
        self.assertEqual(blind["a"]["json"], {"ok": True})                  # 前后有废话也能取出 JSON
        self.assertIsNone(blind["b"]["json"])                               # 取不出就是 null，原文保留
        self.assertEqual(blind["b"]["raw"], "我拒绝用 JSON 回答")
        self.assertEqual(sorted(x["seat_id"] for x in d["final"]), ["a", "b"])
        self.assertLessEqual(d["budget"]["spent"], d["budget"]["limit"])

    def test_no_private_names_in_public_files(self):
        """公开文件里不能出现内部名字（内部项目、站点、账号）。名单在 internal/private-names.txt，不进公开仓库。"""
        names_file = os.path.join(ROOT, "internal", "private-names.txt")
        if not os.path.exists(names_file):
            self.skipTest("没有 internal/private-names.txt（公开仓库里本来就没有）")
        with open(names_file, encoding="utf-8") as f:
            names = [x.strip().lower() for x in f if x.strip()]
        hits = []
        for d, dirs, files in os.walk(ROOT):
            dirs[:] = [x for x in dirs if x not in ("internal", "__pycache__", ".git", "out", "rooms")]
            for fn in files:
                if fn.endswith((".py", ".md", ".json", ".txt", ".toml", ".yml", ".yaml")):
                    with open(os.path.join(d, fn), encoding="utf-8", errors="replace") as f:
                        text = f.read().lower()
                    hits += [f"{os.path.relpath(os.path.join(d, fn), ROOT)}: {n}" for n in names if n in text]
        self.assertEqual(hits, [], "公开文件里出现了内部名字")


if __name__ == "__main__":
    unittest.main()
