"""
core/rag_utils.py — Pre-filtered RRF fusion, centered-window thread context,
and fence-aware Markdown breadcrumb chunking for AuraOS Hybrid Memory v2.
"""
from __future__ import annotations

import re
from typing import Any

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_FENCE_RE = re.compile(r"^\s*(?:```|~~~)")


def rrf_fuse(
    ranked_lists: list[tuple[list[str], float]],
    *,
    k: int = 60,
    limit: int = 10,
) -> list[tuple[str, float]]:
    """Reciprocal Rank Fusion over weighted `(doc_ids, weight)` lists."""
    scores: dict[str, float] = {}
    for ids, weight in ranked_lists:
        w = float(weight)
        for rank, doc_id in enumerate(ids, start=1):
            scores[doc_id] = scores.get(doc_id, 0.0) + w / (k + rank)
    ordered = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    return ordered[: max(1, int(limit))]


def centered_window(items: list[Any], anchor_index: int, *, cap: int = 20) -> list[Any]:
    """Return up to `cap` items centered around `anchor_index` preserving order."""
    n = len(items)
    if n == 0 or cap <= 0:
        return []
    if n <= cap:
        return list(items)
    idx = max(0, min(n - 1, int(anchor_index)))
    half = cap // 2
    start = max(0, idx - half)
    end = start + cap
    if end > n:
        end = n
        start = max(0, end - cap)
    return list(items[start:end])


def chunk_markdown(
    text: str,
    *,
    doc_title: str = "Doc",
    max_chunk_chars: int = 1000,
) -> list[dict[str, str]]:
    """Split Markdown into breadcrumb-prefixed chunks while ignoring `#` in code fences."""
    lines = str(text or "").splitlines()
    in_fence = False
    stack: list[tuple[int, str]] = []
    chunks: list[dict[str, str]] = []
    buf: list[str] = []

    def _breadcrumb() -> str:
        parts = [doc_title] + [t for _, t in stack]
        return " > ".join(p for p in parts if p)

    def _flush() -> None:
        body = "\n".join(buf).strip()
        buf.clear()
        if not body:
            return
        crumb = _breadcrumb()
        chunks.append({
            "breadcrumb": crumb,
            "content": f"[{crumb}]\n{body}",
        })

    for line in lines:
        if _FENCE_RE.match(line):
            in_fence = not in_fence
            buf.append(line)
            continue
        if not in_fence:
            m = _HEADING_RE.match(line)
            if m:
                _flush()
                lvl = len(m.group(1))
                title = m.group(2).strip()
                while stack and stack[-1][0] >= lvl:
                    stack.pop()
                stack.append((lvl, title))
                continue
        buf.append(line)
        if sum(len(x) + 1 for x in buf) >= max_chunk_chars:
            _flush()

    _flush()
    return chunks
