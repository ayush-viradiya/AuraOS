"""
core/session_compress.py — Zero-LLM tiered conversation & context compression.

Inspired by OpenUltron's `CompressionRegistry` (L0 full recent turns ->
L1 compact summary -> L2 one-line archive). Keeps long voice, chat, and
mission sessions fast and within provider context budgets.
"""
from __future__ import annotations

import re
from typing import Any

_WS_RE = re.compile(r"[ \t]+")
_BLANK_RE = re.compile(r"\n{3,}")


def _clean_text(text: str, max_len: int = 0) -> str:
    s = str(text or "").strip()
    s = _WS_RE.sub(" ", s)
    s = _BLANK_RE.sub("\n\n", s)
    if max_len > 0 and len(s) > max_len:
        s = s[: max_len - 1].rstrip() + "…"
    return s


def rule_based_precompress(turns: list[dict[str, Any]], max_turn_chars: int = 600) -> list[dict[str, str]]:
    """Strip excess whitespace, collapse consecutive duplicates, and cap huge outputs."""
    out: list[dict[str, str]] = []
    last_sig = ""
    for t in turns or []:
        role = str(t.get("role") or "user").strip().lower()
        text = _clean_text(str(t.get("text") or t.get("content") or ""), max_len=max_turn_chars)
        if not text:
            continue
        sig = f"{role}:{text}"
        if sig == last_sig:
            continue
        last_sig = sig
        out.append({"role": role, "text": text})
    return out


def consolidate(
    turns: list[dict[str, Any]],
    *,
    keep_recent: int = 8,
    max_summary_chars: int = 1200,
) -> dict[str, Any]:
    """Keep the last `keep_recent` turns verbatim (L0) and compress older ones (L1/L2)."""
    cleaned = rule_based_precompress(turns)
    keep = max(1, int(keep_recent))
    if len(cleaned) <= keep:
        return {"summary": "", "recent": cleaned, "compressed_count": 0}

    older = cleaned[:-keep]
    recent = cleaned[-keep:]
    bullets: list[str] = []
    for t in older:
        snippet = _clean_text(t["text"], max_len=110)
        bullets.append(f"- {t['role']}: {snippet}")

    summary = "\n".join(bullets)
    if len(summary) > max_summary_chars:
        # L2 fallback: keep oldest + newest compact lines within budget.
        summary = summary[: max_summary_chars - 16].rstrip() + "\n…(truncated)"
    return {
        "summary": summary,
        "recent": recent,
        "compressed_count": len(older),
    }


def tiered_summary(turns: list[dict[str, Any]], max_chars: int = 2400) -> str:
    """Render a compact context string fitting within `max_chars`."""
    res = consolidate(turns, keep_recent=6, max_summary_chars=max(200, max_chars // 2))
    parts: list[str] = []
    if res["summary"]:
        parts.append("[EARLIER SESSION]\n" + res["summary"])
    if res["recent"]:
        lines = [f"{t['role']}: {t['text']}" for t in res["recent"]]
        parts.append("[RECENT]\n" + "\n".join(lines))
    text = "\n\n".join(parts)
    if len(text) > max_chars:
        text = text[-max_chars:]
    return text
