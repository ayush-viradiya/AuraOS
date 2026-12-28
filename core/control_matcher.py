"""
core/control_matcher.py — 6-tier app-update-resilient UI control matcher.

Inspired by OpenUltron Android's `Lessons.find()`: avoids guessing raw pixel
coordinates by matching controls deterministically across 6 tiers and ALWAYS
requiring a UNIQUE match (`len(hits) == 1`) before acting.

Tiers:
    1. Exact normalized label + exact auto_id
    2. Blank label + exact auto_id
    3. Exact auto_id + count-invariant label (strips counts only before
       unread/new/missed/notifications — never meaningful IDs like "Alarm 2")
    4. Exact normalized label only (survives auto_id renames on app update)
    5. Row title + exact auto_id (survives dynamic values like battery %)
    6. Unlabeled editable box (only when intent="type")
"""
from __future__ import annotations

import re
from typing import Any

_COUNT_RE = re.compile(r"\b\d+(?=\s+(?:unread|new|missed|notifications?)\b)", re.I)
_WS_RE = re.compile(r"\s+")


def norm(text: str) -> str:
    return _WS_RE.sub(" ", str(text or "").strip().lower())


def no_counts(text: str) -> str:
    return _COUNT_RE.sub("#", norm(text))


def _near_ok(target_near: str, elem: dict[str, Any]) -> bool:
    tn = norm(target_near)
    if not tn:
        return True
    en = norm(elem.get("near") or elem.get("title") or "")
    return bool(en) and (tn in en or en in tn)


def find_control(
    elements: list[dict[str, Any]],
    *,
    label: str = "",
    auto_id: str = "",
    title: str = "",
    near: str = "",
    intent: str = "click",
) -> tuple[dict[str, Any] | None, int, str]:
    """Return `(matched_element_or_None, tier_1_to_6_or_0, reason)`.

    Never guesses on ambiguity: if multiple controls tie at a tier, returns None
    with reason="ambiguous".
    """
    n_label = norm(label)
    c_label = no_counts(label)
    n_code = norm(auto_id)
    n_title = norm(title)

    pool = [e for e in (elements or []) if _near_ok(near, e)]

    def _pick(tier: int, matches: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, int, str] | None:
        if len(matches) == 1:
            return matches[0], tier, "unique"
        if len(matches) > 1:
            return None, tier, "ambiguous"
        return None

    # Tier 1: exact label + exact auto_id
    if n_label and n_code:
        res = _pick(1, [e for e in pool if norm(e.get("name")) == n_label and norm(e.get("auto_id")) == n_code])
        if res is not None:
            return res

    # Tier 2: blank label + exact auto_id
    if not n_label and n_code:
        res = _pick(2, [e for e in pool if not norm(e.get("name")) and norm(e.get("auto_id")) == n_code])
        if res is not None:
            return res

    # Tier 3: exact auto_id + count-invariant label
    if c_label and n_code:
        res = _pick(3, [e for e in pool if norm(e.get("auto_id")) == n_code and no_counts(e.get("name")) == c_label])
        if res is not None:
            return res

    # Tier 4: exact label only (survives auto_id rename)
    if n_label:
        res = _pick(4, [e for e in pool if norm(e.get("name")) == n_label])
        if res is not None:
            return res

    # Tier 5: row title + exact auto_id
    if n_title and n_code:
        res = _pick(5, [e for e in pool if norm(e.get("title")) == n_title and norm(e.get("auto_id")) == n_code])
        if res is not None:
            return res

    # Tier 6: unlabeled editable control for typing
    if intent == "type" and not n_label and not n_code:
        edits = [e for e in pool if str(e.get("type") or "") in ("Edit", "Document") and not norm(e.get("name"))]
        res = _pick(6, edits)
        if res is not None:
            return res

    return None, 0, "not_found"
