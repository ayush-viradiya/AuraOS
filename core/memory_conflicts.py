"""
core/memory_conflicts.py — Conflict, Duplicate & Stale-Fact Auditor for Aura OS (Roadmap #1).

Inspects `memory/long_term.json` read-only to flag:
- Cross-category duplicate keys with differing values (conflicts)
- Stale facts older than `stale_days` (default 90 days)
And provides safe explicit `delete_fact(category, key)` so users stay in control.
"""
from __future__ import annotations

import json
import threading
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from memory import memory_manager

_FILE_LOCK = threading.Lock()


def _age_days(entry: Any) -> float | None:
    if not isinstance(entry, dict):
        return None
    ts = entry.get("updated_at") or entry.get("created_at") or entry.get("date")
    if not ts:
        return None
    try:
        if isinstance(ts, (int, float)):
            return max(0.0, (time.time() - float(ts)) / 86400.0)
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = dt.astimezone().replace(tzinfo=None)
        return max(0.0, (datetime.now() - dt).total_seconds() / 86400.0)
    except Exception:
        return None


def audit_memory(data: dict | None = None, stale_days: int = 90) -> dict[str, Any]:
    """Return duplicate/conflicting keys and stale entries across categories."""
    mem = memory_manager.load_memory() if data is None else data
    by_key: dict[str, list[dict[str, Any]]] = defaultdict(list)
    stale: list[dict[str, Any]] = []
    total = 0

    for cat, items in (mem or {}).items():
        if not isinstance(items, dict):
            continue
        for key, entry in items.items():
            total += 1
            val = entry.get("value") if isinstance(entry, dict) else entry
            by_key[str(key).strip().casefold()].append(
                {"category": cat, "key": key, "value": str(val)}
            )
            age = _age_days(entry)
            if age is not None and age >= float(stale_days):
                stale.append({"category": cat, "key": key, "age_days": round(age, 1), "value": str(val)[:80]})

    conflicts = []
    for _norm_k, entries in by_key.items():
        if len(entries) > 1:
            distinct_vals = {e["value"].strip().casefold() for e in entries}
            if len(distinct_vals) > 1:
                conflicts.append({"key": entries[0]["key"], "entries": entries})

    return {
        "total_facts": total,
        "conflicts": conflicts,
        "stale": stale,
        "stale_days_threshold": stale_days,
    }


def delete_fact(category: str, key: str) -> bool:
    """Safely remove a single fact from `memory/long_term.json`."""
    cat = str(category or "").strip()
    k = str(key or "").strip()
    if not cat or not k:
        return False
    with _FILE_LOCK:
        mem = memory_manager.load_memory()
        bucket = mem.get(cat)
        if not isinstance(bucket, dict) or k not in bucket:
            return False
        del bucket[k]
        path = Path(memory_manager.MEMORY_PATH)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(mem, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
        return True
