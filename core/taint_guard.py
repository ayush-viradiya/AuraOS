"""
core/taint_guard.py — Information-flow taint tracking firewall for Aura OS.

Prevents indirect prompt injection from exfiltrating sensitive data by tagging
every data value with immutable taint labels (`SECRET`, `PII`, `USER_PRIVATE`,
`EXTERNAL`), propagating labels through tool chains, and enforcing `SINK_POLICY`
before data enters outbound sinks.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Iterable

from core import redaction

SECRET = "SECRET"
PII = "PII"
USER_PRIVATE = "USER_PRIVATE"
EXTERNAL = "EXTERNAL"

# Outbound sinks forbidden from receiving certain taint labels without explicit declassification.
SINK_POLICY: dict[str, frozenset[str]] = {
    "web_search": frozenset({SECRET, PII}),
    "http_request": frozenset({SECRET, PII, USER_PRIVATE}),
    "send_message": frozenset({SECRET}),
    "gmail": frozenset({SECRET}),
    "whatsapp": frozenset({SECRET}),
    "telegram_beam": frozenset({SECRET}),
    "shell_exec": frozenset({EXTERNAL}),
}

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s-]?)?(?:\(?\d{3}\)?[\s-]?)?\d{3}[\s-]?\d{4}(?!\d)")


@dataclass(frozen=True)
class TaintSet:
    labels: frozenset[str] = frozenset()

    def union(self, other: "TaintSet | Iterable[str]") -> "TaintSet":
        extra = other.labels if isinstance(other, TaintSet) else frozenset(other)
        return TaintSet(self.labels | extra)

    def has(self, label: str) -> bool:
        return label in self.labels

    def __bool__(self) -> bool:
        return bool(self.labels)


def auto_detect_taint(text: str, *, source_external: bool = False) -> TaintSet:
    """Inspect text and return detected taint labels (never modifies input)."""
    s = str(text or "")
    labels: set[str] = set()
    if source_external:
        labels.add(EXTERNAL)
    if redaction.contains_secret(s, include_literals=False):
        labels.add(SECRET)
    if _EMAIL_RE.search(s) or _PHONE_RE.search(s):
        labels.add(PII)
    return TaintSet(frozenset(labels))


def propagate_taint(input_taint: TaintSet, output_text: str) -> TaintSet:
    """Combine upstream taint with any newly detected taint in output_text."""
    return input_taint.union(auto_detect_taint(output_text))


def check_sink(sink_name: str, taint: TaintSet) -> tuple[bool, str]:
    """Return `(allowed, reason)` for sending tainted data into `sink_name`."""
    blocked = SINK_POLICY.get(str(sink_name or "").strip().lower(), frozenset())
    overlap = sorted(taint.labels & blocked)
    if overlap:
        return False, f"Blocked by taint policy: sink '{sink_name}' cannot receive {overlap}"
    return True, "ok"


def declassify(taint: TaintSet, label: str, reason: str) -> tuple[TaintSet, dict]:
    """Explicitly remove one taint label, returning an audit record."""
    if not str(reason or "").strip():
        raise ValueError("declassify requires a non-empty audit reason")
    new_taint = TaintSet(taint.labels - {label})
    audit = {
        "action": "declassify",
        "removed": label,
        "reason": str(reason).strip(),
        "ts": time.time(),
    }
    return new_taint, audit
