"""
core/smart_memory.py — Two-Tier Smart Memory (Permanent + 7-Day Auto-Prune)
& Immediate Previous-Turn Continuity Anchor for AuraOS.

Features:
1. **Permanent Tier (`tier="permanent"`, never expires):**
   Important facts, owner identity, preferences, relationships, projects, goals,
   constraints, saved locations/rules, and explicit "remember / yaad rakhna" items.
   Survives chat-log clears and restarts permanently.
2. **7-Day Ephemeral Tier (`tier="ephemeral"`, `expires_at = now + 7 days`):**
   Casual/non-essential info, transient checks, and one-off context. Auto-deleted
   after 7 days (`SEVEN_DAYS_S = 604800`).
3. **Reinforcement Promotion:**
   If an ephemeral fact is repeated (`hits >= 2`), it auto-promotes to `permanent`.
4. **Secret Scrubbing:**
   Every stored string passes through `core.redaction.redact()` — secrets/OTPs/tokens
   are never persisted.
5. **Immediate Continuity Anchor (`record_turn` / `continuity_prompt_block`):**
   Tracks the latest 2-3 user commands, tools used, and verified outcomes so
   follow-ups ("woh", "usko", "ye", "it", "that", "phir se", "ho gaya?") always
   resolve accurately against the latest context — even right after a chat UI clear.
6. **Auto-Distill on Clear (`distill_messages`):**
   Extracts permanent memories from chat messages before UI clearing or 7-day pruning.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from core import redaction

_BASE_DIR = Path(__file__).resolve().parent.parent
_DB_PATH = _BASE_DIR / "memory" / "smart_memory.sqlite3"
_CTX_PATH = _BASE_DIR / "memory" / "working_context.json"
_LOCK = threading.RLock()

SEVEN_DAYS_S = 7 * 24 * 3600.0
_MAX_WORKING_TURNS = 6

# Noise phrases that should never bloat permanent or ephemeral memory
_NOISE_RE = re.compile(
    r"^(?:ok|okay|haan|ha|han|hm+|hmm+|yes|no|nahi|nhi|thanks|thank you|shukriya|"
    r"bye|good night|good morning|kro na+|karo na+|hello|hi|hey|yo|accha|acha|theek|thik|"
    r"ho gaya|hua|chal|suno|ruko)[.!?। ]*$",
    re.I,
)

# Permanent importance markers (EN + HI/Hinglish)
_PERMANENT_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "explicit_remember",
        re.compile(
            r"(?i)\b(remember|yaad rakh(?:na|o)?|note kar(?:o|lo)?|save (?:this|that)|"
            r"don'?t forget|bhoolna mat|permanent(?:ly)?)\b"
        ),
    ),
    (
        "identity",
        re.compile(
            r"(?i)\b(my name is|i am|i'm|mera naam|main\s+[a-z]+\s+(?:hu|hoon)|"
            r"birthday|bday|born on|i live in|rehta hu|rehti hu|college|university|"
            r"school|company|job|i work at|i study|b\.?tech|branch|semester|owner)\b"
        ),
    ),
    (
        "preference",
        re.compile(
            r"(?i)\b(i prefer|i like|i love|i hate|favorite|favourite|pasand hai|"
            r"pasand nahi|mujhe.*pasand|always use|never use|hamesha|kabhi mat|"
            r"allergic|medicine|diet|vegetarian|vegan)\b"
        ),
    ),
    (
        "relationship_or_project",
        re.compile(
            r"(?i)\b(my friend|mera dost|my brother|mera bhai|my sister|meri behan|"
            r"my mom|my dad|family|girlfriend|partner|project|deadline|exam|"
            r"goal|target|home address|office address|hostel|room number|routine)\b"
        ),
    ),
)

_TOKEN_RE = re.compile(r"[a-zA-Z0-9\u0900-\u097F]+")


def _connect() -> sqlite3.Connection:
    _DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(_DB_PATH), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS memories (
            id TEXT PRIMARY KEY,
            text TEXT NOT NULL,
            tier TEXT NOT NULL,          -- 'permanent' | 'ephemeral'
            category TEXT NOT NULL,      -- 'identity' | 'preference' | ...
            hits INTEGER NOT NULL DEFAULT 1,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL,
            expires_at REAL              -- NULL for permanent
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_mem_tier_exp ON memories(tier, expires_at)")
    return conn


def _norm_key(text: str) -> str:
    clean = " ".join(str(text or "").casefold().split()).rstrip(".!?। ")
    return hashlib.sha256(clean.encode("utf-8")).hexdigest()[:24]


def classify_importance(text: str) -> tuple[str, str]:
    """Return `(tier, category)` where tier is `'skip'|'ephemeral'|'permanent'`."""
    s = " ".join(str(text or "").split())
    if len(s) < 6 or _NOISE_RE.match(s):
        return ("skip", "noise")
    for category, pat in _PERMANENT_RULES:
        if pat.search(s):
            return ("permanent", category)
    return ("ephemeral", "general")


def remember(
    text: str,
    *,
    force_tier: str | None = None,
    category: str | None = None,
    ttl_seconds: float = SEVEN_DAYS_S,
    now: float | None = None,
) -> dict[str, Any] | None:
    """Save a secret-redacted memory with automatic Permanent vs 7-Day TTL tiering."""
    raw = str(text or "").strip()
    if not raw or redaction.contains_secret(raw):
        # Never persist secrets/OTPs/API keys/passwords; redact before storing only safe parts
        raw = redaction.redact(raw)
        if "[REDACTED]" in raw and len(raw.replace("[REDACTED]", "").strip()) < 10:
            return None
    clean = " ".join(raw.split())[:500]
    tier, auto_cat = classify_importance(clean)
    if force_tier in ("permanent", "ephemeral"):
        tier = force_tier
    if tier == "skip":
        return None
    cat = str(category or auto_cat or "general")[:32]
    ts = float(time.time() if now is None else now)
    mid = _norm_key(clean)
    exp = None if tier == "permanent" else (ts + max(60.0, float(ttl_seconds)))

    with _LOCK:
        with _connect() as conn:
            row = conn.execute("SELECT tier, hits, category FROM memories WHERE id = ?", (mid,)).fetchone()
            if row:
                hits = int(row["hits"]) + 1
                new_tier = "permanent" if (row["tier"] == "permanent" or tier == "permanent" or hits >= 2) else "ephemeral"
                new_exp = None if new_tier == "permanent" else (ts + max(60.0, float(ttl_seconds)))
                new_cat = cat if row["tier"] != "permanent" else str(row["category"])
                conn.execute(
                    "UPDATE memories SET tier=?, category=?, hits=?, updated_at=?, expires_at=? WHERE id=?",
                    (new_tier, new_cat, hits, ts, new_exp, mid),
                )
                return {"id": mid, "text": clean, "tier": new_tier, "category": new_cat, "hits": hits, "expires_at": new_exp}
            conn.execute(
                "INSERT INTO memories (id, text, tier, category, hits, created_at, updated_at, expires_at) "
                "VALUES (?, ?, ?, ?, 1, ?, ?, ?)",
                (mid, clean, tier, cat, ts, ts, exp),
            )
            return {"id": mid, "text": clean, "tier": tier, "category": cat, "hits": 1, "expires_at": exp}


def prune_expired(now: float | None = None) -> int:
    """Auto-delete all ephemeral memories older than their TTL (default 7 days)."""
    ts = float(time.time() if now is None else now)
    with _LOCK:
        with _connect() as conn:
            cur = conn.execute(
                "DELETE FROM memories WHERE tier = 'ephemeral' AND expires_at IS NOT NULL AND expires_at <= ?",
                (ts,),
            )
            deleted = int(cur.rowcount or 0)
    return deleted


def distill_messages(messages: list[dict[str, Any]], now: float | None = None) -> int:
    """Extract permanent facts from chat transcript messages before UI clear or 7-day prune."""
    saved = 0
    for m in messages or []:
        if not isinstance(m, dict):
            continue
        if m.get("tag") not in ("you", "user", None):
            continue
        txt = str(m.get("text") or "").strip()
        if not txt:
            continue
        tier, cat = classify_importance(txt)
        if tier == "permanent":
            rec = remember(txt, force_tier="permanent", category=cat, now=now)
            if rec:
                saved += 1
    return saved


def search(query: str, *, limit: int = 8, include_ephemeral: bool = True, now: float | None = None) -> list[dict[str, Any]]:
    """Search smart memories (auto-prunes expired items first; permanent items rank higher)."""
    prune_expired(now=now)
    q_tokens = {t.lower() for t in _TOKEN_RE.findall(str(query or "")) if len(t) >= 2}
    with _LOCK:
        with _connect() as conn:
            if include_ephemeral:
                rows = conn.execute("SELECT * FROM memories ORDER BY tier='permanent' DESC, updated_at DESC").fetchall()
            else:
                rows = conn.execute("SELECT * FROM memories WHERE tier='permanent' ORDER BY updated_at DESC").fetchall()
    scored: list[tuple[float, dict[str, Any]]] = []
    for r in rows:
        txt = str(r["text"])
        if not q_tokens:
            score = 1.0 if r["tier"] == "permanent" else 0.5
        else:
            t_tokens = {t.lower() for t in _TOKEN_RE.findall(txt)}
            hits = len(q_tokens & t_tokens)
            if hits == 0 and str(query or "").lower() not in txt.lower():
                continue
            score = (hits / max(1, len(q_tokens))) + (0.35 if r["tier"] == "permanent" else 0.0)
        scored.append((score, {
            "id": r["id"],
            "text": txt,
            "tier": r["tier"],
            "category": r["category"],
            "hits": int(r["hits"]),
            "updated_at": float(r["updated_at"]),
        }))
    scored.sort(key=lambda item: (item[0], item[1]["updated_at"]), reverse=True)
    return [item[1] for item in scored[:max(1, limit)]]


def stats(now: float | None = None) -> dict[str, Any]:
    pruned = prune_expired(now=now)
    with _LOCK:
        with _connect() as conn:
            perm = conn.execute("SELECT COUNT(*) FROM memories WHERE tier='permanent'").fetchone()[0]
            ephem = conn.execute("SELECT COUNT(*) FROM memories WHERE tier='ephemeral'").fetchone()[0]
    return {"permanent": int(perm), "ephemeral": int(ephem), "pruned_now": pruned}


# ── Immediate Continuity Anchor (Last 2-3 Commands) ──────────────────────────

def _load_ctx() -> list[dict[str, Any]]:
    try:
        if _CTX_PATH.is_file():
            arr = json.loads(_CTX_PATH.read_text(encoding="utf-8"))
            if isinstance(arr, list):
                cutoff = time.time() - SEVEN_DAYS_S
                return [x for x in arr if isinstance(x, dict) and float(x.get("ts") or 0) >= cutoff]
    except Exception:
        pass
    return []


def _save_ctx(turns: list[dict[str, Any]]) -> None:
    try:
        _CTX_PATH.parent.mkdir(parents=True, exist_ok=True)
        _CTX_PATH.write_text(json.dumps(turns[-_MAX_WORKING_TURNS:], ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def record_turn(
    user_text: str,
    assistant_text: str = "",
    *,
    tool: str = "",
    outcome_text: str = "",
    now: float | None = None,
) -> dict[str, Any]:
    """Record a command/turn into the immediate continuity anchor AND smart memory."""
    ts = float(time.time() if now is None else now)
    u_clean = redaction.redact(str(user_text or "").strip())[:240]
    a_clean = redaction.redact(str(assistant_text or "").strip())[:240]
    o_clean = redaction.redact(str(outcome_text or "").strip())[:200]
    entry = {
        "ts": ts,
        "at": time.strftime("%H:%M:%S", time.localtime(ts)),
        "user": u_clean,
        "assistant": a_clean,
        "tool": str(tool or "")[:60],
        "outcome": o_clean,
    }
    if u_clean:
        with _LOCK:
            turns = _load_ctx()
            turns.append(entry)
            _save_ctx(turns)
        # Also route user statement through two-tier smart memory (permanent vs 7-day TTL)
        remember(u_clean, now=ts)
    return entry


def recent_turns(limit: int = 2) -> list[dict[str, Any]]:
    with _LOCK:
        turns = _load_ctx()
    return turns[-max(1, limit):]


def continuity_prompt_block(max_turns: int = 2) -> str:
    """Compact live block teaching JARVIS what 'woh/usko/it/that/phir se' refer to."""
    turns = recent_turns(limit=max_turns)
    perm_highlights = search("", limit=4, include_ephemeral=False)
    lines: list[str] = []

    if perm_highlights:
        facts = " | ".join(m["text"][:90] for m in perm_highlights[:4])
        lines.append(f"[PERMANENT MEMORY — ALWAYS RETAINED]: {facts}")

    if turns:
        lines.append("[IMMEDIATE PREVIOUS CONTEXT — LAST 2 COMMANDS]:")
        for idx, t in enumerate(turns, 1):
            label = f"Turn -{len(turns) - idx + 1}"
            parts = [f"{label} ({t.get('at', '')})"]
            if t.get("user"):
                parts.append(f"User: {t['user'][:140]}")
            if t.get("tool"):
                parts.append(f"Tool: {t['tool']}")
            if t.get("outcome"):
                parts.append(f"Result: {t['outcome'][:120]}")
            elif t.get("assistant"):
                parts.append(f"Jarvis: {t['assistant'][:140]}")
            lines.append("  - " + " | ".join(parts))
        lines.append(
            "Continuity rule: interpret follow-ups and pronouns ('woh', 'usko', 'usme', "
            "'ye', 'it', 'that', 'phir se', 'again', 'ho gaya?') using the latest command(s) above!"
        )
    return "\n".join(lines)
