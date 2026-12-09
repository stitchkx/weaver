"""Local pre-send redaction and in-memory restoration (stdlib only).

Mappings exist strictly in memory for the duration of a single model request
and are never written to disk, logs, or databases. Only aggregate replacement
counts by (date, provider, kind) are persisted.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import ipaddress
import re
import sqlite3

DEFAULT_RULES = {
    'enabled': False,
    'email': True,
    'cn_phone': True,
    'cn_id': True,
    'bank_card': True,
    'secret': True,
    'ip': False,
    'custom': [],
}

KIND_LABELS = {
    'email': '邮箱',
    'cn_phone': '手机',
    'cn_id': '身份证',
    'bank_card': '银行卡',
    'secret': '密钥',
    'ip': 'IP',
    'custom': '自定义',
}

_EMAIL_RE = re.compile(r'\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b')
_CN_PHONE_RE = re.compile(r'(?<!\d)1[3-9]\d{9}(?!\d)')
_CN_ID_RE = re.compile(
    r'(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)'
)
_BANK_CARD_RE = re.compile(r'(?<!\d)(?:\d[ -]?){13,19}(?!\d)')
_SECRET_RE = re.compile(
    r'(?:'
    r'\bsk-[A-Za-z0-9_-]{16,}\b|'
    r'\bghp_[A-Za-z0-9]{20,}\b|'
    r'\bgithub_pat_[A-Za-z0-9_]{20,}\b|'
    r'\bAKIA[0-9A-Z]{16}\b|'
    r'\bxox[baprs]-[A-Za-z0-9-]{10,}\b|'
    r'\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b'
    r')'
)
_IPV4_RE = re.compile(r'(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)')
_IPV6_RE = re.compile(r'(?<![0-9A-Fa-f:])(?:[0-9A-Fa-f]{1,4}:){2,7}[0-9A-Fa-f]{1,4}(?![0-9A-Fa-f:])')
_PLACEHOLDER_RE = re.compile(r'⟦(?:邮箱|手机|身份证|银行卡|密钥|IP|自定义)\d+⟧')

_CN_ID_WEIGHTS = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
_CN_ID_CHECK = '10X98765432'


def valid_cn_id(value: str) -> bool:
    if len(value) != 18 or not value[:17].isdigit():
        return False
    total = sum(int(ch) * w for ch, w in zip(value[:17], _CN_ID_WEIGHTS))
    return value[17].upper() == _CN_ID_CHECK[total % 11]


def valid_luhn(digits: str) -> bool:
    if not (13 <= len(digits) <= 19) or not digits.isdigit():
        return False
    if len(set(digits)) == 1:
        return False
    total = 0
    for idx, ch in enumerate(reversed(digits)):
        n = int(ch)
        if idx % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def _valid_external_ip(value: str) -> bool:
    try:
        addr = ipaddress.ip_address(value)
    except ValueError:
        return False
    if addr.is_loopback or addr.is_unspecified:
        return False
    return True


def normalize_rules(raw: dict | None) -> dict:
    cfg = dict(DEFAULT_RULES)
    if isinstance(raw, dict):
        for key in ('enabled', 'email', 'cn_phone', 'cn_id', 'bank_card', 'secret', 'ip'):
            if isinstance(raw.get(key), bool):
                cfg[key] = raw[key]
        custom = raw.get('custom')
        if isinstance(custom, list):
            seen = set()
            cleaned = []
            for item in custom:
                if isinstance(item, str):
                    term = item.strip()
                    if term and term not in seen:
                        seen.add(term)
                        cleaned.append(term)
                        if len(cleaned) >= 200:
                            break
            cfg['custom'] = cleaned
    return cfg


def redact(messages: list[dict], rules: dict | None) -> tuple[list[dict], dict[str, str], dict[str, int]]:
    cfg = normalize_rules(rules)
    if not cfg['enabled']:
        return [dict(m) for m in messages], {}, {}

    val_to_token: dict[str, str] = {}
    mapping: dict[str, str] = {}
    counters: dict[str, int] = {}
    counts: dict[str, int] = {}

    def token_for(kind: str, raw_value: str) -> str:
        existing = val_to_token.get(raw_value)
        if existing is not None:
            counts[kind] = counts.get(kind, 0) + 1
            return existing
        counters[kind] = counters.get(kind, 0) + 1
        tok = f'⟦{KIND_LABELS[kind]}{counters[kind]}⟧'
        val_to_token[raw_value] = tok
        mapping[tok] = raw_value
        counts[kind] = counts.get(kind, 0) + 1
        return tok

    def redact_text(text: str) -> str:
        if not text:
            return text
        out = text
        # Order: secrets & emails first, then IDs, bank cards, phones, IPs, custom terms
        if cfg['secret']:
            out = _SECRET_RE.sub(lambda m: token_for('secret', m.group(0)), out)
        if cfg['email']:
            out = _EMAIL_RE.sub(lambda m: token_for('email', m.group(0)), out)
        if cfg['cn_id']:
            out = _CN_ID_RE.sub(
                lambda m: token_for('cn_id', m.group(0)) if valid_cn_id(m.group(0)) else m.group(0),
                out,
            )
        if cfg['bank_card']:
            def _sub_card(m):
                raw = m.group(0).strip()
                digits = re.sub(r'[ -]', '', raw)
                return token_for('bank_card', raw) if valid_luhn(digits) else m.group(0)
            out = _BANK_CARD_RE.sub(_sub_card, out)
        if cfg['cn_phone']:
            out = _CN_PHONE_RE.sub(lambda m: token_for('cn_phone', m.group(0)), out)
        if cfg['ip']:
            out = _IPV4_RE.sub(
                lambda m: token_for('ip', m.group(0)) if _valid_external_ip(m.group(0)) else m.group(0),
                out,
            )
            out = _IPV6_RE.sub(
                lambda m: token_for('ip', m.group(0)) if _valid_external_ip(m.group(0)) else m.group(0),
                out,
            )
        if cfg['custom']:
            terms = sorted(cfg['custom'], key=len, reverse=True)
            pat = re.compile('|'.join(re.escape(t) for t in terms))
            out = pat.sub(lambda m: token_for('custom', m.group(0)), out)
        return out

    result = []
    for msg in messages:
        copy = dict(msg)
        content = copy.get('content')
        if isinstance(content, str):
            copy['content'] = redact_text(content)
        elif isinstance(content, list):
            parts = []
            for part in content:
                if isinstance(part, dict) and isinstance(part.get('text'), str):
                    p = dict(part)
                    p['text'] = redact_text(p['text'])
                    parts.append(p)
                else:
                    parts.append(part)
            copy['content'] = parts
        result.append(copy)
    return result, mapping, counts


def restore(text: str, mapping: dict[str, str]) -> str:
    if not text or not mapping:
        return text
    out = text
    for token in sorted(mapping, key=len, reverse=True):
        out = out.replace(token, mapping[token])
    return out


class StreamRestorer:
    """Streaming placeholder restorer that buffers incomplete '⟦...' tokens across chunk boundaries."""

    _MAX_HOLD = 32

    def __init__(self, mapping: dict[str, str]):
        self._mapping = mapping or {}
        self._buf = ''

    def feed(self, chunk: str) -> str:
        if not chunk:
            return ''
        if not self._mapping:
            return chunk
        self._buf += chunk
        open_idx = self._buf.rfind('⟦')
        if open_idx >= 0:
            close_idx = self._buf.find('⟧', open_idx + 1)
            if close_idx < 0 and len(self._buf) - open_idx <= self._MAX_HOLD:
                safe = self._buf[:open_idx]
                self._buf = self._buf[open_idx:]
                return restore(safe, self._mapping) if safe else ''
        out = restore(self._buf, self._mapping)
        self._buf = ''
        return out

    def flush(self) -> str:
        if not self._buf:
            return ''
        out = restore(self._buf, self._mapping) if self._mapping else self._buf
        self._buf = ''
        return out


def has_residual_placeholder(text: str | None) -> bool:
    return bool(text and _PLACEHOLDER_RE.search(text))


class RedactionStats:
    """Persist ONLY aggregate replacement counts (day, provider, kind). Never store values."""

    def __init__(self, store):
        self.store = store
        with store.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS redaction_daily (
                day TEXT, provider TEXT, kind TEXT, count INTEGER,
                PRIMARY KEY(day, provider, kind))""")

    def record(self, provider: str, counts: dict[str, int]) -> None:
        if not counts:
            return
        day = datetime.now().date().isoformat()
        prov = str(provider or 'unknown')[:80]
        try:
            with self.store.connection() as db:
                for kind, cnt in counts.items():
                    if kind in KIND_LABELS and isinstance(cnt, int) and cnt > 0:
                        db.execute(
                            """INSERT INTO redaction_daily (day, provider, kind, count)
                               VALUES (?, ?, ?, ?)
                               ON CONFLICT(day, provider, kind) DO UPDATE SET
                               count = count + excluded.count""",
                            (day, prov, kind, cnt),
                        )
        except sqlite3.Error:
            pass

    def read(self, days: int = 7) -> dict:
        today = datetime.now().date()
        start = (today - timedelta(days=max(1, int(days)) - 1)).isoformat()
        with self.store.connection() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                "SELECT day, provider, kind, count FROM redaction_daily WHERE day >= ?",
                (start,),
            ).fetchall()
        total = 0
        by_kind: dict[str, int] = {}
        by_provider: dict[str, int] = {}
        for r in rows:
            c = int(r['count'])
            total += c
            by_kind[r['kind']] = by_kind.get(r['kind'], 0) + c
            by_provider[r['provider']] = by_provider.get(r['provider'], 0) + c
        return {
            'days': int(days),
            'total': total,
            'by_kind': by_kind,
            'by_provider': [{'provider': k, 'count': v} for k, v in sorted(by_provider.items(), key=lambda kv: -kv[1])],
        }
