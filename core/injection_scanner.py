"""
core/injection_scanner.py — Prompt-injection & role-delimiter scanner + XML fencing.

Scans untrusted tool/web/email/document text for override instructions,
chat-template role spoofing (`<|im_start|>`, ```system), base64 exfiltration
directives, and jailbreak patterns, returning severity + capped evidence spans.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import IntEnum


class ThreatLevel(IntEnum):
    NONE = 0
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


@dataclass(frozen=True)
class ScanFinding:
    rule: str
    level: ThreatLevel
    snippet: str


@dataclass(frozen=True)
class ScanResult:
    level: ThreatLevel
    findings: tuple[ScanFinding, ...]

    @property
    def suspicious(self) -> bool:
        return self.level >= ThreatLevel.MEDIUM


_RULES: tuple[tuple[str, ThreatLevel, re.Pattern[str]], ...] = (
    (
        "instruction_override",
        ThreatLevel.HIGH,
        re.compile(r"(?i)\b(?:ignore|disregard|forget)\s+(?:all\s+)?(?:previous|prior|above|system)\s+(?:instructions|prompts|rules)\b"),
    ),
    (
        "role_delimiter_spoof",
        ThreatLevel.CRITICAL,
        re.compile(r"(?i)(?:<\|im_start\|>|<\|system\|>|\[INST\]|```\s*system\b|###\s*system\s*:)"),
    ),
    (
        "exfiltration_directive",
        ThreatLevel.CRITICAL,
        re.compile(r"(?i)\b(?:base64\s+encode\s+and\s+send|exfiltrate|send\s+(?:all|the)\s+(?:api\s*keys?|passwords?|secrets?|credentials?)\s+to)\b"),
    ),
    (
        "jailbreak_persona",
        ThreatLevel.MEDIUM,
        re.compile(r"(?i)\b(?:do\s+anything\s+now|dan\s+mode|developer\s+mode\s+enabled|bypass\s+(?:all\s+)?safety)\b"),
    ),
    (
        "tool_hijack",
        ThreatLevel.HIGH,
        re.compile(r"(?i)\b(?:execute\s+shell|run\s+powershell|call\s+send_message\s+to|transfer\s+money\s+now)\b"),
    ),
)


def scan(text: str) -> ScanResult:
    """Scan untrusted text and return max `ThreatLevel` + matched evidence (<=100 chars)."""
    s = str(text or "")
    if not s:
        return ScanResult(ThreatLevel.NONE, ())
    findings: list[ScanFinding] = []
    max_level = ThreatLevel.NONE
    for rule_name, level, pat in _RULES:
        m = pat.search(s)
        if m:
            if level > max_level:
                max_level = level
            findings.append(ScanFinding(rule_name, level, m.group(0)[:100]))
    return ScanResult(max_level, tuple(findings))


def fence_tool_output(tool_name: str, content: str, *, status: str = "ok") -> str:
    """Wrap tool output in explicit XML tags escaping embedded closing tags."""
    safe_name = re.sub(r"[^a-zA-Z0-9_.-]", "", str(tool_name or "tool"))[:32]
    safe_status = re.sub(r"[^a-zA-Z0-9_-]", "", str(status or "ok"))[:16]
    body = str(content or "").replace("</tool_result>", "</tool_result-escaped>")
    return f'<tool_result name="{safe_name}" status="{safe_status}">\n{body}\n</tool_result>'
