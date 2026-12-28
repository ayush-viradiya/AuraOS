"""
core/tool_router.py — Dynamic Intent-Based Tool Router & Latency Tracker for Aura OS.

With 58+ actions and plugins, sending every full schema to smaller/local models
hurts latency and routing accuracy. This router:
- Keeps `core` tools always included.
- Ranks `extra` tools against the user's current utterance + recent conversational context.
- Tracks lightweight in-memory call counts and average latency per tool.
"""
from __future__ import annotations

import re
import threading
from typing import Any

_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "your", "have", "into",
    "what", "when", "where", "which", "please", "could", "would", "should", "just",
    "about", "make", "open", "show", "give", "tell", "need", "want", "using",
}

_LOCK = threading.Lock()
_METRICS: dict[str, dict[str, float]] = {}  # name -> {calls, total_ms, errors}


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[^\W_]+", (text or "").casefold())
    return {w for w in words if len(w) >= 3 and w not in _STOPWORDS}


_REFERENCE = re.compile(
    r"\b(it|that|those|them|same|again|another|there|instead|also|what about|how about|"
    r"next one|previous|more|the other|the first|the second|continue|do that|go on|"
    r"usko|isko|usme|isme|wahi|wohi|phir se|aur batao|dusra wala|pehla wala|uska|iska|"
    r"dobara|वही|उसको|फिर से|इसमें|और बताओ)(?=\W|$)", re.I,
)
_RESET = re.compile(r"\b(new topic|start over|forget that|something else|change the subject|"
                    r"naya topic|chhodo|chodo|kuch aur|छोड़ो|नया विषय)(?=\W|$)", re.I)


def followup_context(query: str, history: list[dict]) -> str:
    """Follow up to three linked user turns, stopping at the last specific request."""
    if not _REFERENCE.search(query) or _RESET.search(query) or query.lstrip().startswith("["):
        return ""
    names, parts = [], []
    for message in reversed(history[-12:]):
        if message.get("role") == "tool":
            names.append(str(message.get("name") or ""))
        elif message.get("role") == "user":
            text = message.get("content")
            if not isinstance(text, str) or text.lstrip().startswith("[") or _RESET.search(text):
                break
            parts.append(" ".join([text[-240:], *names]))
            if re.search(r"\b(instead|actually|i meant)\b", text, re.I):
                break
            if names or len(parts) >= 3 or not _REFERENCE.search(text):
                break
    return " ".join(parts)


def record_call(name: str, duration_ms: float, ok: bool = True) -> None:
    """Record execution latency and success/error count for observability."""
    if not name:
        return
    with _LOCK:
        st = _METRICS.setdefault(name, {"calls": 0.0, "total_ms": 0.0, "errors": 0.0})
        st["calls"] += 1.0
        st["total_ms"] += max(0.0, float(duration_ms))
        if not ok:
            st["errors"] += 1.0


def metrics_summary(top_n: int = 15) -> list[dict[str, Any]]:
    """Return top-used tools sorted by call count with average latency in ms."""
    with _LOCK:
        items = list(_METRICS.items())
    rows = []
    for name, st in items:
        calls = int(st["calls"])
        avg_ms = round(st["total_ms"] / calls, 1) if calls else 0.0
        rows.append(
            {
                "name": name,
                "calls": calls,
                "avg_ms": avg_ms,
                "errors": int(st["errors"]),
            }
        )
    rows.sort(key=lambda r: (r["calls"], -r["avg_ms"]), reverse=True)
    return rows[: max(1, int(top_n))]


def preferred_tool(query):
    """Reserve space for one clear intent on providers with a small tool budget."""
    from core.live_commands import draft_edit, draft_source, named_task
    from core.session_progress import is_progress_query

    if not query or query.lstrip().startswith("["):
        return ""
    if is_progress_query(query):
        return "session_status"
    from core.fast_commands import match_fast_command
    match = match_fast_command(query)
    if match:
        return match[0]
    if (draft_edit(query) or draft_source(query) or named_task(query)
            or re.search(r"\b(?:task draft|live draft|save the draft|draft changes)\b", query, re.I)):
        return "live_draft"
    if re.search(r"\b(?:unfinished (work|tasks?|missions?)|interrupted (work|tasks?|missions?)|"
                 r"(?:recover|verify|preview|resume|pause|stop|continue) (?:a |the |my )?mission|"
                 r"mission (?:status|roko|chalu|pause|resume)|adhura kaam)\b", query, re.I):
        return "mission_control"
    if re.search(r"\b(?:quiz|test me|questions i missed|retry mistakes|mera test lo|galat sawal|"
                 r"गलत सवाल|क्विज़)(?=\W|$)", query, re.I):
        return "study_coach"
    if re.search(r"\b(?:project timeline|timeline of|conflicting (facts|notes|memories)|"
                 r"related (memories|topics)|memory graph|project connections|kya yaad hai)\b", query, re.I):
        return "recall_all"
    if re.search(r"\b(?:recap|catch me up|where did we leave off|usual workflows?|"
                 r"teaching style|response preferences|workflow suggestions|usual replies|always explain|"
                 r"always (?:answer|reply|respond)|hamesha .{0,35}(?:samjha|reply|bol|jawab)\w*|"
                 r"kahan (?:tak|chhoda)|पिछली बार)(?=\W|$)", query, re.I):
        return "adaptive_assistant"
    return ""


def select_tools(
    declarations: list[dict[str, Any]],
    query: str,
    context_text: str = "",
    max_tools: int | None = 20,
    always_include: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Return the most relevant subset of tool declarations within `max_tools`.

    Priority:
    1. Explicitly requested `always_include` names and `tier == 'core'` tools.
    2. `extra` tools scored by token overlap with `query` + `context_text`
       plus a small boost for frequently used tools.
    """
    # None ranks the full set for providers that also enforce a character limit.
    if max_tools is not None and (max_tools <= 0 or len(declarations) <= max_tools):
        return list(declarations)

    pinned_names = set(always_include or ())
    q_toks = _tokens(query)
    c_toks = _tokens(context_text)
    # Natural requests often share no words with the plugin name.
    intent = preferred_tool(query)

    pinned: list[dict[str, Any]] = []
    scored_extras: list[tuple[float, dict[str, Any]]] = []

    with _LOCK:
        metric_snap = dict(_METRICS)

    for decl in declarations:
        name = str(decl.get("name") or "")
        tier = str(decl.get("tier") or "").lower()
        if name in pinned_names or tier == "core":
            pinned.append(decl)
            continue

        haystack = f"{name.replace('_', ' ')} {decl.get('brief') or ''} {decl.get('description') or ''}"
        t_toks = _tokens(haystack)
        score = 3.0 * len(q_toks & t_toks) + 5.0 * len(q_toks & _tokens(name))
        # A new explicit topic must outweigh even a very long previous turn.
        score += min(4, len(c_toks & t_toks) + 2 * len(c_toks & _tokens(name)))
        if name and name.lower().replace("_", " ") in (query or "").lower():
            score += 8.0
        if intent and name == intent:
            score += 12.0
        # Mild boost for historically useful tools.
        calls = (metric_snap.get(name) or {}).get("calls", 0.0)
        if score:
            score += min(2.0, calls * 0.05)
        scored_extras.append((score, decl))

    if max_tools is None:
        max_tools = len(declarations)
    if len(pinned) >= max_tools:
        return pinned[:max_tools]

    scored_extras.sort(key=lambda item: item[0], reverse=True)
    budget = max_tools - len(pinned)
    return pinned + [d for _s, d in scored_extras[:budget]]
