"""Check the local Magpie catalog and optionally make one GPT completion."""

import argparse
import http.client
import json
import re


HOST = "127.0.0.1"
TIMEOUT = 5
MAX_BODY = 256 * 1024
TOKEN_LIMIT = 16
PARAMS = ("max_tokens", "max_completion_tokens")
GPT_ID = re.compile(r"(?:[A-Za-z0-9][A-Za-z0-9_.-]*/)*gpt-[A-Za-z0-9][A-Za-z0-9_.-]*")
KNOWN_CODES = frozenset({
    "authentication_error", "billing_hard_limit_reached", "context_length_exceeded",
    "insufficient_quota", "invalid_api_key", "invalid_request_error",
    "model_not_found", "permission_denied", "quota_exceeded", "rate_limit_exceeded",
    "server_error", "unsupported_parameter",
})


class ArgumentError(Exception):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ArgumentError


class BodyError(Exception):
    pass


def parse_args():
    parser = Parser(prog="check_magpie.py", allow_abbrev=False, description=__doc__)
    parser.add_argument("--port", type=int, default=3425)
    parser.add_argument("--model", help="Exact GPT ID from the local catalog")
    parser.add_argument("--param", choices=PARAMS)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535 or (args.model is None) != (args.param is None):
        raise ArgumentError
    return args


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError("nonstandard JSON constant")


def read_object(response):
    length = response.length
    if length is not None and length > MAX_BODY:
        raise BodyError("body_too_large")
    raw = response.read(MAX_BODY + 1)
    if len(raw) > MAX_BODY:
        raise BodyError("body_too_large")
    if length is not None and len(raw) != length:
        raise BodyError("invalid_json")
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_keys,
                           parse_constant=reject_constant)
    except (ValueError, RecursionError):
        raise BodyError("invalid_json") from None
    if not isinstance(value, dict):
        raise BodyError("invalid_json")
    return value


def error_code(payload):
    error = payload.get("error")
    code = error.get("code") if isinstance(error, dict) else None
    if isinstance(code, str) and code in KNOWN_CODES:
        return code
    return "unknown"


def exchange(port, method, path, body=None):
    evidence = {"status": None}
    headers = {"Authorization": "Bearer magpie", "Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    connection = http.client.HTTPConnection(HOST, port, timeout=TIMEOUT)
    try:
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        status = response.status
        evidence["status"] = status
        retry_after = (response.getheader("Retry-After") or "").strip()
        if re.fullmatch(r"[0-9]{1,18}", retry_after):
            evidence["retry_after"] = int(retry_after)
        if 300 <= status < 400:
            evidence.update(result="redirect", error_code="unknown")
            return evidence, None

        payload = None
        read_failure = None
        try:
            payload = read_object(response)
        except BodyError as exc:
            read_failure = exc.args[0]
        except (OSError, http.client.HTTPException):
            read_failure = "transport_error"

        if status != 200:
            evidence["result"] = {
                401: "auth_failure", 403: "auth_failure", 429: "rate_limited",
            }.get(status, "http_error")
            evidence["error_code"] = error_code(payload or {})
            return evidence, None
        if read_failure:
            evidence["result"] = read_failure
            return evidence, None
        return evidence, payload
    except (OSError, http.client.HTTPException):
        evidence["result"] = "transport_error"
        return evidence, None
    finally:
        connection.close()


def catalog_ids(payload):
    rows = payload.get("data")
    if "error" in payload or not isinstance(rows, list):
        return None
    if any(not isinstance(row, dict) or not isinstance(row.get("id"), str)
           or not row["id"] for row in rows):
        return None
    return list(dict.fromkeys(
        row["id"] for row in rows
        if len(row["id"]) <= 200 and GPT_ID.fullmatch(row["id"])
    ))


def completion_evidence(evidence, payload, model_ids):
    response_model = payload.get("model")
    if isinstance(response_model, str) and response_model in model_ids:
        evidence["response_model"] = response_model
    usage = payload.get("usage")
    if isinstance(usage, dict):
        for name in ("prompt_tokens", "completion_tokens"):
            value = usage.get(name)
            if type(value) is int and value >= 0:
                evidence[name] = value

    choices = payload.get("choices")
    choice = choices[0] if isinstance(choices, list) and choices else None
    message = choice.get("message") if isinstance(choice, dict) else None
    text = message.get("content") if isinstance(message, dict) else None
    evidence["has_text"] = isinstance(text, str) and bool(text.strip())
    if "error" in payload:
        evidence.update(result="invalid_reply", error_code=error_code(payload))
    elif (not evidence["has_text"] or message.get("role", "assistant") != "assistant"
          or message.get("refusal") or message.get("tool_calls")
          or message.get("function_call")):
        evidence["result"] = "invalid_reply"
    else:
        evidence["result"] = "completion"


def check(args):
    evidence, payload = exchange(args.port, "GET", "/v1/models")
    if payload is None:
        return evidence
    model_ids = catalog_ids(payload)
    if model_ids is None:
        evidence["result"] = "invalid_catalog"
        if "error" in payload:
            evidence["error_code"] = error_code(payload)
        return evidence
    if args.model is None:
        evidence.update(result="catalog", model_ids=model_ids)
        return evidence
    if args.model not in model_ids:
        evidence.update(result="model_not_in_catalog", param=args.param)
        return evidence

    body = json.dumps({
        "model": args.model,
        "messages": [{"role": "user", "content": "Reply with OK."}],
        "temperature": 0.7,
        args.param: TOKEN_LIMIT,
    }).encode("ascii")
    evidence, payload = exchange(args.port, "POST", "/v1/chat/completions", body)
    evidence.update(model=args.model, param=args.param)
    if payload is not None:
        completion_evidence(evidence, payload, model_ids)
    return evidence


def main():
    try:
        evidence = check(parse_args())
    except ArgumentError:
        evidence = {"status": None, "result": "invalid_arguments"}
    print(json.dumps(evidence, ensure_ascii=True, sort_keys=True))
    return 0 if evidence["result"] in {"catalog", "completion"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
