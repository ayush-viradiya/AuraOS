"""
core/redaction.py — Fast, linear-time egress secret & PII scrubber for Aura OS.

WHY THIS EXISTS
    Tools read web pages, files, terminal output, clipboard snippets, emails,
    and MCP responses. Any of those can accidentally contain API keys, session
    cookies, OTPs, passwords, or card numbers that should NEVER leave the
    machine in a cloud model prompt or persist in SQLite history/logs.

    All patterns run in linear time (no nested quantifiers / ReDoS risk).
    Credit card numbers are verified with the Luhn checksum so ordinary IDs,
    timestamps, and phone numbers are left alone.

USAGE
    from core import redaction
    safe = redaction.redact(raw_text)
    safe_obj = redaction.redact_obj(payload)
"""
from __future__ import annotations

import os
import re
import threading
import time
from typing import Any

REDACTED = "[REDACTED]"
_SECRET_ENV_NAME_RE = re.compile(r"(?:KEY|TOKEN|PASSWORD|PASSWD|SECRET|_ICS|CREDENTIAL)", re.I)

# Multi-line PEM private keys (bounded match).
_PEM_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]{0,32}PRIVATE KEY-----[\s\S]{0,8192}?-----END [A-Z0-9 ]{0,32}PRIVATE KEY-----"
)

# Well-known token/key prefixes.
_PREFIX_TOKEN_RE = re.compile(
    r"\b(?:"
    r"AIza[0-9A-Za-z\-_]{20,}|"
    r"sk-(?:proj-|ant-|or-v1-|live-|test-)?[A-Za-z0-9\-_]{16,}|"
    r"(?:rk|pk)_(?:live|test)_[A-Za-z0-9]{16,}|"
    r"whsec_[A-Za-z0-9]{16,}|"
    r"hf_[A-Za-z0-9]{20,}|"
    r"nvapi-[A-Za-z0-9\-_]{20,}|"
    r"gsk_[A-Za-z0-9]{20,}|"
    r"rm-[A-Za-z0-9\-_]{20,}|"
    r"gh[pousr]_[A-Za-z0-9]{20,}|"
    r"github_pat_[A-Za-z0-9_]{20,}|"
    r"AKIA[0-9A-Z]{16}|"
    r"xox[baprs]-[A-Za-z0-9\-]{10,}|"
    r"\d{8,12}:[A-Za-z0-9_-]{30,}"
    r")\b"
)

# URL-embedded basic-auth credentials (https://user:pass@host) and webhook URLs.
_URL_CREDS_RE = re.compile(r"(?i)(https?://[^/\s:@]{1,64}:)([^/\s@]{1,128})(@)")
_WEBHOOK_URL_RE = re.compile(
    r"(?i)https://(?:hooks\.slack\.com/services/|discord(?:app)?\.com/api/webhooks/)[A-Za-z0-9/_-]{16,}"
)
# Standalone credential-shaped cookie pairs.
_COOKIE_PAIR_RE = re.compile(
    r"(?i)\b((?:sessionid|session_id|csrftoken|csrf_token|auth_token|connect\.sid|__Secure-[A-Za-z0-9_-]+)=)([A-Za-z0-9%._\-]{10,})"
)

# JWTs (three base64url segments starting with eyJ).
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")

# Authorization / Bearer / Cookie headers.
_AUTH_HEADER_RE = re.compile(
    r"(?im)^(\s*(?:authorization|proxy-authorization)\s*:\s*)(.+)$"
)
_BEARER_RE = re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9\-._~+/=]{12,}")
_COOKIE_HEADER_RE = re.compile(r"(?im)^(\s*(?:cookie|set-cookie)\s*:\s*)(.+)$")

# Secret URL query parameters.
_QUERY_SECRET_RE = re.compile(
    r"(?i)([?&](?:api[_-]?key|access[_-]?token|refresh[_-]?token|auth|token|secret|password|passwd|key|sig|signature)=)([^&#\s]+)"
)

# JSON string fields carrying secrets.
_JSON_SECRET_RE = re.compile(
    r'(?i)("(?:api[_-]?key|access[_-]?token|refresh[_-]?token|token|secret|client[_-]?secret|password|passwd|pin|cvv|passphrase|authorization|bot[_-]?token)"\s*:\s*")([^"\\\r\n]{1,512})(")'
)

# Linear-time per-line KEY=value or key: value assignment.
_ASSIGN_SECRET_RE = re.compile(
    r"(?im)^(\s*(?:export\s+)?[A-Za-z0-9_.-]*(?:api[_-]?key|access[_-]?token|refresh[_-]?token|auth[_-]?token|bot[_-]?token|secret|password|passwd|passphrase|private[_-]?key|client[_-]?secret)\s*[:=]\s*)([\"']?)([^\r\n\"'#\s]{4,}|[^\r\n\"']+?)(\2)\s*$"
)

# Labelled OTP / verification codes (4-8 digits) and CVV/PIN in prose.
_OTP_RE = re.compile(
    r"(?i)\b((?:otp|one[- ]time(?: password| code)?|verification code|security code|2fa code|mfa code|cvv|cvc|pin)(?:\s+is|\s*[:=-])\s*)(\d{3,8})\b"
)

# Candidate credit card numbers (13-19 digits, optionally separated by spaces or dashes).
_CARD_CANDIDATE_RE = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")

_CACHE_LOCK = threading.Lock()
_CACHE_TS = 0.0
_CACHE_TTL_S = 30.0
_CACHED_LITERALS: tuple[str, ...] = ()
_STATS_LOCK = threading.Lock()
_STATS = {"scans": 0, "redactions": 0}


def stats() -> dict[str, int]:
    """Return live privacy-firewall telemetry counts."""
    with _STATS_LOCK:
        return dict(_STATS)


def _luhn_valid(digits: str) -> bool:
    if not (13 <= len(digits) <= 19) or not digits.isdigit():
        return False
    # Reject obviously synthetic uniform strings like 0000000000000000.
    if len(set(digits)) == 1:
        return False
    total = 0
    alt = False
    for ch in reversed(digits):
        n = ord(ch) - 48
        if alt:
            n *= 2
            if n > 9:
                n -= 9
        total += n
        alt = not alt
    return (total % 10) == 0


def _collect_literal_secrets() -> tuple[str, ...]:
    secrets: set[str] = set()
    for name, val in os.environ.items():
        if val and len(val) >= 8 and _SECRET_ENV_NAME_RE.search(name):
            secrets.add(val.strip())
    # Pull configured API keys/tokens lazily without writing anything.
    try:
        from memory import config_manager
        cfg = config_manager.load_config() if hasattr(config_manager, "load_config") else {}
        if isinstance(cfg, dict):
            _walk_config_secrets(cfg, secrets)
    except Exception:
        pass
    # Longest first so partial prefixes never leak the tail.
    return tuple(sorted((s for s in secrets if len(s) >= 8), key=len, reverse=True))


def _walk_config_secrets(obj: Any, out: set[str], key: str = "") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            _walk_config_secrets(v, out, str(k))
    elif isinstance(obj, list):
        for item in obj:
            _walk_config_secrets(item, out, key)
    elif isinstance(obj, str):
        val = obj.strip()
        if len(val) >= 8 and _SECRET_ENV_NAME_RE.search(key):
            out.add(val)


def _known_literals() -> tuple[str, ...]:
    global _CACHE_TS, _CACHED_LITERALS
    now = time.monotonic()
    with _CACHE_LOCK:
        if now - _CACHE_TS > _CACHE_TTL_S:
            _CACHED_LITERALS = _collect_literal_secrets()
            _CACHE_TS = now
        return _CACHED_LITERALS


def reset_cache() -> None:
    """Clear cached environment/config secret literals (used by tests)."""
    global _CACHE_TS, _CACHED_LITERALS
    with _CACHE_LOCK:
        _CACHE_TS = 0.0
        _CACHED_LITERALS = ()


def _mask_card(match: re.Match[str]) -> str:
    raw = match.group(0)
    digits = "".join(ch for ch in raw if ch.isdigit())
    if _luhn_valid(digits):
        return f"{REDACTED}-CARD"
    return raw


def redact(text: str, *, include_literals: bool = True) -> str:
    """Scrub secrets, tokens, cookies, OTPs, and Luhn-valid cards from text.

    Preserves Aura OS `<<<UNTRUSTED source=...>>>` markers intact.
    """
    if not text:
        return "" if text == "" else str(text)
    s = str(text)

    if include_literals:
        for literal in _known_literals():
            if literal in s:
                s = s.replace(literal, REDACTED)

    s = _PEM_RE.sub(f"{REDACTED}-PRIVATE-KEY", s)
    s = _WEBHOOK_URL_RE.sub(f"{REDACTED}-WEBHOOK", s)
    s = _URL_CREDS_RE.sub(rf"\1{REDACTED}\3", s)
    s = _JWT_RE.sub(f"{REDACTED}-JWT", s)
    s = _PREFIX_TOKEN_RE.sub(f"{REDACTED}-TOKEN", s)
    s = _AUTH_HEADER_RE.sub(rf"\1{REDACTED}", s)
    s = _COOKIE_HEADER_RE.sub(rf"\1{REDACTED}", s)
    s = _COOKIE_PAIR_RE.sub(rf"\1{REDACTED}", s)
    s = _BEARER_RE.sub(rf"\1{REDACTED}", s)
    s = _QUERY_SECRET_RE.sub(rf"\1{REDACTED}", s)
    s = _JSON_SECRET_RE.sub(rf"\1{REDACTED}\3", s)
    s = _ASSIGN_SECRET_RE.sub(rf"\1\2{REDACTED}\4", s)
    s = _OTP_RE.sub(rf"\1{REDACTED}", s)
    s = _CARD_CANDIDATE_RE.sub(_mask_card, s)
    with _STATS_LOCK:
        _STATS["scans"] += 1
        if s != str(text):
            _STATS["redactions"] += 1
    return s


def contains_secret(text: str, *, include_literals: bool = True) -> bool:
    """Return True if `redact()` would change `text`."""
    if not text:
        return False
    s = str(text)
    return redact(s, include_literals=include_literals) != s


def redact_obj(value: Any, *, include_literals: bool = True) -> Any:
    """Recursively redact strings inside dicts, lists, and tuples."""
    if isinstance(value, str):
        return redact(value, include_literals=include_literals)
    if isinstance(value, dict):
        return {k: redact_obj(v, include_literals=include_literals) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_obj(v, include_literals=include_literals) for v in value]
    if isinstance(value, tuple):
        return tuple(redact_obj(v, include_literals=include_literals) for v in value)
    return value
