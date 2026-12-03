import http.server
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_magpie.py"
GPT = "openai/gpt-example"
OTHER = "private-provider/private-model"
CATALOG = {"data": [{"id": GPT}, {"id": OTHER}, {"id": "gpt-example-mini"}]}
SECRET = "private-marker-\u4f60\u597d"


class CheckMagpieTests(unittest.TestCase):
    def run_cli(self, responses, *args):
        requests = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def handle_request(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length)
                requests.append((self.command, self.path, dict(self.headers), body))
                index = len(requests) - 1
                status, headers, payload = responses[index] if index < len(responses) else (
                    500, {}, {},
                )
                if not isinstance(payload, bytes):
                    payload = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.end_headers()
                try:
                    self.wfile.write(payload)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            do_GET = handle_request
            do_POST = handle_request

            def log_message(self, format, *args):
                pass

        with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever,
                                      kwargs={"poll_interval": 0.02}, daemon=True)
            thread.start()
            try:
                env = dict(os.environ, PYTHONIOENCODING="ascii",
                           HTTP_PROXY="http://127.0.0.1:1", NO_PROXY="")
                proc = subprocess.run(
                    [sys.executable, str(SCRIPT), "--port", str(server.server_port), *args],
                    env=env, capture_output=True, timeout=10, check=False,
                )
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(proc.stderr, b"")
        stdout = proc.stdout.decode("ascii")
        self.assertEqual(len(stdout.splitlines()), 1)
        for value in ("private-marker", OTHER, "Bearer magpie", "X-Private"):
            self.assertNotIn(value, stdout)
        return proc.returncode, json.loads(stdout), requests

    def complete(self, response, param="max_tokens"):
        return self.run_cli([(200, {}, CATALOG), response], "--model", GPT, "--param", param)

    def test_default_is_get_only(self):
        rc, evidence, requests = self.run_cli([(200, {"X-Private": SECRET.split("-")[0]}, CATALOG)])
        self.assertEqual(rc, 0)
        self.assertEqual(evidence, {"status": 200, "result": "catalog",
                                    "model_ids": [GPT, "gpt-example-mini"]})
        self.assertEqual([(method, path, body) for method, path, _, body in requests],
                         [("GET", "/v1/models", b"")])

    def test_opt_in_requires_both_flags_and_a_known_parameter(self):
        for args in (("--model", GPT), ("--param", "max_tokens"),
                     ("--param", SECRET, "--model", GPT), ("--port", "65536")):
            with self.subTest(args=args):
                rc, evidence, requests = self.run_cli([], *args)
                self.assertEqual((rc, evidence["result"], requests), (1, "invalid_arguments", []))

    def test_catalog_membership_is_exact_and_gpt_only(self):
        for model in ("gpt-example", GPT.upper(), OTHER, SECRET):
            with self.subTest(model=model):
                rc, evidence, requests = self.run_cli(
                    [(200, {}, CATALOG)], "--model", model, "--param", "max_tokens",
                )
                self.assertEqual((rc, evidence["result"]), (1, "model_not_in_catalog"))
                self.assertNotIn("model", evidence)
                self.assertEqual([item[0] for item in requests], ["GET"])

    def test_one_post_with_fixed_prompt_and_token_cap(self):
        payload = {
            "model": GPT,
            "choices": [{"message": {"role": "assistant", "content": SECRET}}],
            "usage": {"prompt_tokens": 9, "completion_tokens": 2, "total_tokens": 11},
        }
        for param in ("max_tokens", "max_completion_tokens"):
            with self.subTest(param=param):
                rc, evidence, requests = self.complete((200, {"X-Private": "private-marker"}, payload), param)
                self.assertEqual(rc, 0)
                self.assertEqual(evidence, {
                    "status": 200, "result": "completion", "model": GPT, "param": param,
                    "response_model": GPT, "has_text": True, "prompt_tokens": 9,
                    "completion_tokens": 2,
                })
                self.assertEqual([(r[0], r[1]) for r in requests],
                                 [("GET", "/v1/models"), ("POST", "/v1/chat/completions")])
                for _, _, headers, _ in requests:
                    self.assertEqual(headers["Authorization"], "Bearer magpie")
                self.assertEqual(json.loads(requests[1][3]), {
                    "model": GPT, "temperature": 0.7, param: 16,
                    "messages": [{"role": "user", "content": "Reply with OK."}],
                })

    def test_usage_can_be_absent_or_partially_valid(self):
        for usage, expected in (({}, {}), ({"usage": None}, {}),
                                ({"usage": {"prompt_tokens": True, "completion_tokens": 0}},
                                 {"completion_tokens": 0}),
                                ({"usage": {"prompt_tokens": "5", "completion_tokens": -1}}, {})):
            with self.subTest(usage=usage):
                payload = {"model": SECRET, "choices": [{"message": {"content": SECRET}}], **usage}
                rc, evidence, _ = self.complete((200, {}, payload))
                self.assertEqual(rc, 0)
                self.assertTrue(evidence["has_text"])
                self.assertNotIn("response_model", evidence)
                self.assertEqual({key: val for key, val in evidence.items() if key.endswith("_tokens")},
                                 expected)

    def test_invalid_completion_cannot_report_success(self):
        for payload in ({}, {"choices": []}, {"choices": [{"message": {"content": " \t"}}]},
                        {"choices": [{"message": {"content": [SECRET]}}]},
                        {"choices": [{"message": {"content": "OK"}}], "error": {"code": SECRET}}):
            with self.subTest(payload=payload):
                rc, evidence, requests = self.complete((200, {}, payload))
                self.assertEqual((rc, evidence["result"], len(requests)), (1, "invalid_reply", 2))

    def test_malformed_and_oversized_bodies(self):
        cap = 256 * 1024
        cases = [
            ({}, b"{" + b" " * cap, "body_too_large"),
            ({"Content-Length": str(cap + 1)}, b"{}", "body_too_large"),
            ({"Content-Length": "100"}, b'{"data": []}', "invalid_json"),
            ({}, b'{"data": [], "data": []}', "invalid_json"),
            ({}, {"data": [{"id": 123}]}, "invalid_catalog"),
        ]
        for headers, body, result in cases:
            with self.subTest(result=result, headers=headers):
                rc, evidence, requests = self.run_cli(
                    [(200, headers, body)], "--model", GPT, "--param", "max_tokens",
                )
                self.assertEqual((rc, evidence["result"], len(requests)), (1, result, 1))
        rc, evidence, requests = self.complete((200, {}, b" " * (cap + 1)))
        self.assertEqual((rc, evidence["result"], len(requests)), (1, "body_too_large", 2))

    def test_errors_and_retry_after_are_allowlisted(self):
        for status, code, retry, result, expected_code in (
            (401, "invalid_api_key", "", "auth_failure", "invalid_api_key"),
            (403, SECRET, "", "auth_failure", "unknown"),
            (429, "rate_limit_exceeded", "12", "rate_limited", "rate_limit_exceeded"),
            (429, "insufficient_quota", "", "rate_limited", "insufficient_quota"),
            (429, SECRET, "Wed, 21 Oct 2015 07:28:00 GMT", "rate_limited", "unknown"),
            (500, SECRET, "", "http_error", "unknown"),
        ):
            with self.subTest(status=status, code=code):
                rc, evidence, requests = self.complete((
                    status, {"Retry-After": retry, "X-Private": "private-marker"},
                    {"error": {"code": code, "message": SECRET}},
                ))
                self.assertEqual((rc, evidence["status"], evidence["result"], len(requests)),
                                 (1, status, result, 2))
                self.assertEqual(evidence["error_code"], expected_code)
                self.assertEqual(evidence.get("retry_after"), 12 if retry == "12" else None)

    def test_redirects_are_never_followed(self):
        for stage in ("catalog", "completion"):
            with self.subTest(stage=stage):
                redirect = (307, {"Location": "/private-marker"}, {})
                if stage == "catalog":
                    rc, evidence, requests = self.run_cli(
                        [redirect], "--model", GPT, "--param", "max_tokens",
                    )
                    expected = ["/v1/models"]
                else:
                    rc, evidence, requests = self.complete(redirect)
                    expected = ["/v1/models", "/v1/chat/completions"]
                self.assertEqual((rc, evidence["status"], evidence["result"]), (1, 307, "redirect"))
                self.assertEqual([request[1] for request in requests], expected)


if __name__ == "__main__":
    unittest.main()
