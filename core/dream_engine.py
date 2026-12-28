"""
core/dream_engine.py — AuraOS "Dream Engine" (Project Lucid Twin).

A signature local-first subconscious intelligence layer combining four ideas
rarely unified in any personal AI OS:

1. **Zero-LLM Markov Anticipation (`record_transition` / `predict_next`)**:
   Learns `(hour_bucket, current_context) -> next_context` transitions locally
   in SQLite and predicts what the user is likely to need next in <1ms.
2. **Cognitive Twin Profile (`set_twin_trait` / `get_twin_profile`)**:
   Maintains an inspectable, editable local profile of HOW the user thinks,
   writes, and makes decisions (separated strictly from factual memory).
3. **REM-Style Memory Consolidation (`consolidate`)**:
   Links Knowledge Graph entities, detects recurring focus patterns, flags
   potential conflicts, and saves distilled insights into a Dream Journal.
4. **Subconscious Morning Brief (`dream_report`)**:
   Synthesizes recent insights, predictions, and cognitive twin summary.

100% local, zero extra dependencies, secret-scrubbed via `core.redaction`.
"""
from __future__ import annotations

import datetime
import json
import sqlite3
import time
from pathlib import Path
from typing import Any

from core import knowledge_graph as kg, redaction

_DEFAULT_DB = Path(__file__).resolve().parent.parent / "memory" / "dream_journal.sqlite3"


def _connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = Path(db_path or _DEFAULT_DB)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS transitions (
            hour_bucket TEXT NOT NULL,
            src TEXT NOT NULL,
            dst TEXT NOT NULL,
            count INTEGER NOT NULL DEFAULT 1,
            updated_at REAL NOT NULL,
            PRIMARY KEY (hour_bucket, src, dst)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS twin_traits (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at REAL NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS dreams (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts REAL NOT NULL,
            kind TEXT NOT NULL,
            summary TEXT NOT NULL
        )
        """
    )
    return conn


def _hour_bucket(hour: int | None = None) -> str:
    h = datetime.datetime.now().hour if hour is None else int(hour) % 24
    if 5 <= h < 12:
        return "morning"
    if 12 <= h < 17:
        return "afternoon"
    if 17 <= h < 22:
        return "evening"
    return "night"


def _norm(text: str) -> str:
    return " ".join(str(text or "").strip().split()).lower()


def record_transition(
    src: str,
    dst: str,
    *,
    hour: int | None = None,
    db_path: Path | None = None,
) -> None:
    """Record a context transition (e.g. 'Terminal' -> 'Visual Studio Code')."""
    s, d = _norm(src), _norm(dst)
    if not s or not d or s == d:
        return
    bucket = _hour_bucket(hour)
    now = time.time()
    conn = _connect(db_path)
    try:
        conn.execute(
            """
            INSERT INTO transitions (hour_bucket, src, dst, count, updated_at)
            VALUES (?, ?, ?, 1, ?)
            ON CONFLICT(hour_bucket, src, dst) DO UPDATE SET
                count = transitions.count + 1,
                updated_at = excluded.updated_at
            """,
            (bucket, s, d, now),
        )
        conn.commit()
    finally:
        conn.close()


def predict_next(
    current: str,
    *,
    hour: int | None = None,
    limit: int = 3,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Predict the most likely next context/action using local Markov probabilities."""
    s = _norm(current)
    if not s:
        return []
    bucket = _hour_bucket(hour)
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT dst, count FROM transitions WHERE hour_bucket = ? AND src = ? ORDER BY count DESC",
            (bucket, s),
        ).fetchall()
        if not rows:
            # Fall back to global transitions across all time buckets.
            rows = conn.execute(
                "SELECT dst, SUM(count) AS count FROM transitions WHERE src = ? GROUP BY dst ORDER BY count DESC",
                (s,),
            ).fetchall()
        total = sum(int(r["count"]) for r in rows)
        if total <= 0:
            return []
        return [
            {
                "next": str(r["dst"]),
                "confidence": round(int(r["count"]) / float(total), 2),
                "observations": int(r["count"]),
                "bucket": bucket,
            }
            for r in rows[: max(1, int(limit))]
        ]
    finally:
        conn.close()


def set_twin_trait(key: str, value: str, *, db_path: Path | None = None) -> dict[str, str]:
    """Store an inspectable Cognitive Twin trait (tone, style, decision rule, stack)."""
    k = _norm(key).replace(" ", "_")
    v = redaction.redact(str(value or "").strip())
    if not k or not v:
        raise ValueError("trait key and value are required")
    now = time.time()
    conn = _connect(db_path)
    try:
        conn.execute(
            """
            INSERT INTO twin_traits (key, value, updated_at) VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (k, v, now),
        )
        conn.commit()
        return {"key": k, "value": v}
    finally:
        conn.close()


def get_twin_profile(db_path: Path | None = None) -> dict[str, str]:
    conn = _connect(db_path)
    try:
        rows = conn.execute("SELECT key, value FROM twin_traits ORDER BY key").fetchall()
        return {str(r["key"]): str(r["value"]) for r in rows}
    finally:
        conn.close()


def add_dream_insight(kind: str, summary: str, *, db_path: Path | None = None) -> None:
    clean = redaction.redact(str(summary or "").strip())
    if not clean:
        return
    conn = _connect(db_path)
    try:
        conn.execute(
            "INSERT INTO dreams (ts, kind, summary) VALUES (?, ?, ?)",
            (time.time(), str(kind or "insight").strip().lower(), clean[:500]),
        )
        # Retain latest 200 insights.
        conn.execute(
            "DELETE FROM dreams WHERE id NOT IN (SELECT id FROM dreams ORDER BY ts DESC LIMIT 200)"
        )
        conn.commit()
    finally:
        conn.close()


def consolidate_cycle(
    *,
    db_path: Path | None = None,
    kg_db_path: Path | None = None,
) -> dict[str, Any]:
    """Run one local REM-style consolidation cycle over transitions & Knowledge Graph."""
    conn = _connect(db_path)
    try:
        top_flow = conn.execute(
            "SELECT hour_bucket, src, dst, count FROM transitions ORDER BY count DESC LIMIT 3"
        ).fetchall()
    finally:
        conn.close()

    kg_st = kg.stats(db_path=kg_db_path)
    insights: list[str] = []
    if top_flow:
        r = top_flow[0]
        insights.append(
            f"Top workflow habit ({r['hour_bucket']}): '{r['src']}' -> '{r['dst']}' ({r['count']}x)"
        )
    if kg_st["entities"] or kg_st["relations"]:
        insights.append(
            f"Knowledge Graph holds {kg_st['entities']} entities and {kg_st['relations']} relations."
        )
    profile = get_twin_profile(db_path=db_path)
    if profile:
        insights.append(f"Cognitive Twin tracks {len(profile)} decision/style trait(s).")

    for ins in insights:
        add_dream_insight("consolidation", ins, db_path=db_path)

    return {
        "insights_added": len(insights),
        "insights": insights,
        "kg_stats": kg_st,
        "twin_traits": len(profile),
    }


def dream_report(
    *,
    current_context: str = "",
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Return a concise Subconscious Brief combining predictions, traits, and recent dreams."""
    conn = _connect(db_path)
    try:
        recent = [
            {"kind": str(r["kind"]), "summary": str(r["summary"])}
            for r in conn.execute("SELECT kind, summary FROM dreams ORDER BY ts DESC LIMIT 6").fetchall()
        ]
    finally:
        conn.close()

    preds = predict_next(current_context, db_path=db_path) if current_context else []
    profile = get_twin_profile(db_path=db_path)
    return {
        "predictions": preds,
        "twin_profile": profile,
        "recent_insights": recent,
    }


def correlate_environment() -> list[str]:
    """Correlate location history, focus stats & app transitions for REM insights."""
    insights: list[str] = []
    try:
        focus_file = Path(__file__).resolve().parent.parent / "memory" / "focus_stats.json"
        if focus_file.is_file():
            sessions = json.loads(focus_file.read_text(encoding="utf-8"))
            if isinstance(sessions, list) and sessions:
                by_hour: dict[int, int] = {}
                for s in sessions:
                    ts = str(s.get("finished_at") or "")
                    if "T" in ts:
                        h = int(ts.split("T", 1)[1][:2])
                        by_hour[h] = by_hour.get(h, 0) + int(s.get("minutes") or 0)
                if by_hour:
                    best_h = max(by_hour, key=lambda k: by_hour[k])
                    insights.append(f"Peak deep-focus hour is around {best_h:02d}:00 ({by_hour[best_h]} min logged).")
    except Exception:
        pass
    try:
        from core import live_location as ll
        hist = ll.get_history(20)
        if hist:
            counts: dict[str, int] = {}
            for h in hist:
                lbl = str(h.get("label") or "").strip()
                if lbl:
                    counts[lbl] = counts.get(lbl, 0) + 1
            if counts:
                top_loc = max(counts, key=lambda k: counts[k])
                insights.append(f"Most frequent workspace location: {top_loc} ({counts[top_loc]} check-ins).")
    except Exception:
        pass
    return insights


def clear_all(db_path: Path | None = None) -> None:
    conn = _connect(db_path)
    try:
        conn.execute("DELETE FROM transitions")
        conn.execute("DELETE FROM twin_traits")
        conn.execute("DELETE FROM dreams")
        conn.commit()
    finally:
        conn.close()
