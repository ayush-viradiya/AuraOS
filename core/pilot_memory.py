"""
core/pilot_memory.py — Learned Pilot Muscle Memory for `plugins/screen_agent.py`.

Remembers verified winning UI control paths per `(canonical_app, goal_tokens)`
so repeat desktop workflows execute 2-3x faster with fewer LLM turns.

Safety:
- Redacts all control/goal strings via `core.redaction.redact()`.
- Never stores typed text values (only control names & action types).
- Capped at 100 entries with LRU / success-count ranking.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from typing import Any

from core import redaction, windows_sense

_BASE_DIR = Path(__file__).resolve().parent.parent
_STORE_FILE = _BASE_DIR / "memory" / "pilot_muscle_memory.json"
_LOCK = threading.RLock()
_MAX_ENTRIES = 100

_STOP_WORDS = frozenset({
    "the", "and", "for", "with", "into", "from", "then", "that", "this", "open",
    "use", "screen", "agent", "aura", "jarvis", "please", "karo", "kardo", "mein",
    "aur", "par", "se", "ko", "ki", "ka", "in", "on", "to", "a", "an", "of",
})
_TOKEN_RE = re.compile(r"[a-zA-Z0-9]+")


def _goal_tokens(goal: str) -> list[str]:
    clean = redaction.redact(str(goal or "")).lower()
    seen: set[str] = set()
    out: list[str] = []
    for tok in _TOKEN_RE.findall(clean):
        if len(tok) < 2 or tok in _STOP_WORDS or tok in seen:
            continue
        seen.add(tok)
        out.append(tok)
    return out[:24]


def _load() -> list[dict[str, Any]]:
    try:
        if _STORE_FILE.is_file():
            data = json.loads(_STORE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data
    except Exception:
        pass
    return []


def _save(entries: list[dict[str, Any]]) -> None:
    try:
        _STORE_FILE.parent.mkdir(parents=True, exist_ok=True)
        _STORE_FILE.write_text(json.dumps(entries[-_MAX_ENTRIES:], ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def record_win(app_name: str, goal: str, controls: list[str], steps_used: int) -> dict[str, Any] | None:
    """Save a verified winning UI path for fast recall on future similar tasks."""
    tokens = _goal_tokens(goal)
    clean_controls = [redaction.redact(str(c)).strip()[:96] for c in (controls or []) if str(c).strip()][:12]
    if not tokens or not clean_controls:
        return None
    canon = windows_sense.canonical_app_name(app_name or "") or str(app_name or "desktop").strip().lower()[:40]
    key_set = set(tokens)
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")

    with _LOCK:
        entries = _load()
        best_idx = -1
        best_sim = 0.0
        for i, e in enumerate(entries):
            if e.get("app") != canon:
                continue
            et = set(e.get("tokens") or [])
            if not et:
                continue
            sim = len(key_set & et) / max(1, len(key_set | et))
            if sim > best_sim:
                best_sim = sim
                best_idx = i

        if best_idx >= 0 and best_sim >= 0.65:
            e = entries[best_idx]
            wins = int(e.get("wins", 1))
            avg = float(e.get("avg_steps", steps_used))
            e["wins"] = wins + 1
            e["avg_steps"] = round((avg * wins + float(steps_used)) / (wins + 1), 1)
            e["controls"] = clean_controls
            e["last_used"] = now_str
            saved = dict(e)
        else:
            saved = {
                "app": canon,
                "tokens": tokens,
                "goal_preview": redaction.redact(goal)[:90],
                "controls": clean_controls,
                "wins": 1,
                "avg_steps": float(max(1, int(steps_used))),
                "last_used": now_str,
            }
            entries.append(saved)

        if len(entries) > _MAX_ENTRIES:
            entries.sort(key=lambda x: (int(x.get("wins", 1)), str(x.get("last_used", ""))), reverse=True)
            entries = entries[:_MAX_ENTRIES]
        _save(entries)
    return saved


def find_match(app_name: str, goal: str, *, min_overlap: float = 0.45) -> dict[str, Any] | None:
    tokens = set(_goal_tokens(goal))
    if not tokens:
        return None
    canon = windows_sense.canonical_app_name(app_name or "") or str(app_name or "").strip().lower()
    with _LOCK:
        entries = _load()
    best: tuple[float, dict[str, Any]] | None = None
    for e in entries:
        et = set(e.get("tokens") or [])
        if not et:
            continue
        app_match = 1.0 if (canon and e.get("app") == canon) else 0.0
        overlap = len(tokens & et) / max(1, len(tokens | et))
        score = overlap + (0.15 if app_match else 0.0)
        if overlap >= min_overlap and (best is None or score > best[0]):
            best = (score, e)
    return dict(best[1]) if best else None


def hint_for(app_name: str, goal: str) -> str:
    hit = find_match(app_name, goal)
    if not hit:
        return ""
    ctrls = " -> ".join(hit.get("controls") or [])
    if not ctrls:
        return ""
    return (
        f"[MUSCLE MEMORY HINT — won {hit.get('wins', 1)}x in ~{hit.get('avg_steps', 1)} steps on {hit.get('app')}]:\n"
        f"Proven path: {ctrls}\n"
        "Prefer these controls directly when visible on screen."
    )


def stats() -> dict[str, Any]:
    with _LOCK:
        entries = _load()
    return {
        "entries": len(entries),
        "total_wins": sum(int(e.get("wins", 0)) for e in entries),
        "apps": sorted({str(e.get("app") or "") for e in entries if e.get("app")}),
    }
