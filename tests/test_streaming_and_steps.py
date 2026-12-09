import io
import json
import socket
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

from agent_roundtable.budget import BudgetConfig
from agent_roundtable.chat import ChatRoom
from agent_roundtable.room import RoomConfig
from agent_roundtable.seats import Reply, Seat
from agent_roundtable.sse import (
    extract_anthropic_delta,
    extract_openai_delta,
    extract_partial_json_summary,
    extract_responses_delta,
    iter_sse_events,
)
from server.inflight_http import ActiveConnections, ShutdownAborted
from server.local import LocalSeat
from server.redaction import StreamRestorer


class StreamingAndStepsUnitTests(unittest.TestCase):
    def test_sse_parser_normal_heartbeat_multiline_and_eof(self):
        raw = (
            b": keep-alive ping\n"
            b"event: message\n"
            b"data: line1\n"
            b"data: line2\n"
            b"\n"
            b": another heartbeat\n"
            b"data: {\"ok\": true}\n"
            b"\n"
            b"data: [DONE]\n\n"
            b"data: ignored-after-done\n\n"
        )
        buf = io.BytesIO(raw)
        events = list(iter_sse_events(buf.readline))
        self.assertEqual(events, [
            ('message', 'line1\nline2'),
            ('', '{"ok": true}'),
        ])

        # Abrupt disconnect (EOF without trailing blank line) still flushes last event
        abrupt = io.BytesIO(b"data: partial-end")
        self.assertEqual(list(iter_sse_events(abrupt.readline)), [('', 'partial-end')])

        # Provider delta extractors
        self.assertEqual(
            extract_openai_delta({'choices': [{'delta': {'content': 'hi', 'reasoning_content': 'step1'}}],
                                  'usage': {'prompt_tokens': 10, 'completion_tokens': 5}}),
            ('hi', 'step1', (10, 5)),
        )
        self.assertEqual(
            extract_anthropic_delta('content_block_delta', {'type': 'content_block_delta', 'delta': {'type': 'thinking_delta', 'thinking': 'hmm'}}),
            ('', 'hmm', None, None),
        )
        self.assertEqual(
            extract_responses_delta({'type': 'response.output_text.delta', 'delta': 'abc'}),
            ('abc', '', None, None),
        )
        # Incremental JSON summary extractor for work mode
        self.assertEqual(extract_partial_json_summary('{"summary": "正在分析第 1 步'), '正在分析第 1 步')
        self.assertEqual(extract_partial_json_summary('{"summary": "完成\\n下一行", "changes": []}'), '完成\n下一行')

    def test_stream_restorer_cross_chunk_placeholder(self):
        mapping = {'⟦邮箱1⟧': 'alice@example.com', '⟦手机1⟧': '13800138000'}
        restorer = StreamRestorer(mapping)
        chunks = ['请联系 ⟦邮', '箱1', '⟧ 或拨打 ⟦手', '机1⟧ 确认。']
        out = [restorer.feed(c) for c in chunks]
        out.append(restorer.flush())
        self.assertEqual(''.join(out), '请联系 alice@example.com 或拨打 13800138000 确认。')

    def test_streaming_usage_fallback_and_abort_within_1s(self):
        mode = {'kind': 'sse'}
        gate = threading.Event()

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_a):
                pass

            def do_POST(self):
                length = int(self.headers.get('Content-Length', 0))
                body = json.loads(self.rfile.read(length).decode('utf-8'))
                if mode['kind'] == 'sse':
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/event-stream')
                    self.end_headers()
                    for chunk in [
                        {'choices': [{'delta': {'reasoning_content': '先分析'}}]},
                        {'choices': [{'delta': {'content': '你好'}}]},
                        {'choices': [{'delta': {'content': '，世界'}}]},
                        {'choices': [], 'usage': {'prompt_tokens': 12, 'completion_tokens': 7}},
                    ]:
                        self.wfile.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode('utf-8'))
                        self.wfile.flush()
                    self.wfile.write(b"data: [DONE]\n\n")
                    self.wfile.flush()
                elif mode['kind'] == 'fallback':
                    if body.get('stream'):
                        self.send_response(400)
                        self.send_header('Content-Type', 'application/json')
                        self.end_headers()
                        self.wfile.write(b'{"error":"stream unsupported"}')
                        return
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/json')
                    self.end_headers()
                    self.wfile.write(json.dumps({
                        'choices': [{'message': {'content': '回退非流式成功'}}],
                        'usage': {'prompt_tokens': 9, 'completion_tokens': 4},
                    }, ensure_ascii=False).encode('utf-8'))
                elif mode['kind'] == 'hang':
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/event-stream')
                    self.end_headers()
                    self.wfile.write(b": heartbeat\n\n")
                    self.wfile.flush()
                    gate.wait(5.0)

        srv = HTTPServer(('127.0.0.1', 0), Handler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with patch('server.local.GATEWAY', ('127.0.0.1', port)):
                # 1) SSE streaming with real thinking + usage
                active = ActiveConnections()
                seat = LocalSeat(id='s1', owner='owner', label='DS', model='deepseek/deepseek-chat', active_http=active)
                got_text, got_think = [], []
                r = seat.reply([{'role': 'user', 'content': 'hi'}], 100,
                               on_delta=lambda td, thd: (got_text.append(td), got_think.append(thd)))
                self.assertEqual(r.text, '你好，世界')
                self.assertEqual(r.thinking, '先分析')
                self.assertEqual((r.tokens_in, r.tokens_out, r.estimated), (12, 7, False))
                self.assertEqual(''.join(got_text), '你好，世界')
                self.assertEqual(''.join(got_think), '先分析')

                # 2) Fallback to non-streaming when stream=true returns 400
                mode['kind'] = 'fallback'
                fb_chunks = []
                r2 = seat.reply([{'role': 'user', 'content': 'hi'}], 100,
                                on_delta=lambda td, _thd: fb_chunks.append(td))
                self.assertEqual(r2.text, '回退非流式成功')
                self.assertEqual((r2.tokens_in, r2.tokens_out, r2.estimated), (9, 4, False))
                self.assertEqual(''.join(fb_chunks), '回退非流式成功')

                # 3) Abort during streaming exits within 1 second
                mode['kind'] = 'hang'
                def abort_soon():
                    time.sleep(0.15)
                    active.abort_all()
                threading.Thread(target=abort_soon, daemon=True).start()
                t0 = time.monotonic()
                with self.assertRaises(ShutdownAborted):
                    seat.reply([{'role': 'user', 'content': 'hi'}], 100, on_delta=lambda *_: None)
                self.assertLess(time.monotonic() - t0, 1.0)
                gate.set()
        finally:
            srv.shutdown()
            srv.server_close()

    def test_thinking_never_enters_other_members_context(self):
        seen_by_s2 = []

        class RecordingSeat(Seat):
            kind = 'mock'

            def reply(self, messages, max_tokens):
                if self.id == 's1':
                    return Reply('公开结论：采用方案 A。', 20, 10, False, self.model, thinking='绝密内部思考XYZ123')
                seen_by_s2.extend(messages)
                return Reply('赞同方案 A。', 20, 10, False, self.model)

        s1 = RecordingSeat(id='s1', owner='owner', label='成员一', model='m1')
        s2 = RecordingSeat(id='s2', owner='owner', label='成员二', model='m2')
        room = ChatRoom(RoomConfig(room_id='r1', topic='t', mode='chat', owner='owner', budget=BudgetConfig()), [s1, s2])
        room.post('owner', '请讨论')
        t1 = room.next_turn()
        r1 = t1.seat.reply(t1.context.messages, 200)
        room.finish_turn(t1, r1)
        t2 = room.next_turn()
        t2.seat.reply(t2.context.messages, 200)
        joined_s2 = json.dumps(seen_by_s2, ensure_ascii=False)
        self.assertIn('公开结论：采用方案 A。', joined_s2)
        self.assertNotIn('绝密内部思考XYZ123', joined_s2)
        # Stored on s1's own message for display
        s1_msg = next(m for m in room.messages if m.seat_id == 's1')
        self.assertEqual(s1_msg.thinking, '绝密内部思考XYZ123')


if __name__ == '__main__':
    unittest.main()
