"""
core/hybrid_memory.py — Unified SQLite FTS5 semantic/episodic memory index for Aura OS.

Zero new dependencies (uses stdlib sqlite3 FTS5). Indexes:
- memory/long_term.json        (saved facts, preferences, contacts, rules)
- memory/chat_history.jsonl    (past conversations)
- reports/*.md                 (research & night-shift reports)
- memory/rewind_timeline.sqlite3 (window/file/clipboard timeline if present)

Refreshes changed sources on demand and ranks matching passages locally.
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any

_BASE_DIR = Path(__file__).resolve().parent.parent
_DB_PATH = _BASE_DIR / "memory" / "hybrid_index.sqlite3"
_LOCK = threading.RLock()


def _connect() -> sqlite3.Connection:
    _DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(_DB_PATH), timeout=10.0)
    conn.execute(
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
            source,
            title,
            body,
            meta,
            tokenize='porter unicode61'
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS index_meta (
            key TEXT PRIMARY KEY,
            value TEXT
        )
        """
    )
    return conn


def _stamp(path: Path):
    try:
        stat = path.stat()
        return stat.st_mtime_ns, stat.st_size
    except FileNotFoundError:
        return None


def _sources():
    memory = _BASE_DIR / "memory"
    reports = sorted(_BASE_DIR.joinpath("reports").glob("*.md"),
                     key=lambda p: _stamp(p) or (0, 0), reverse=True)[:60]
    return {
        "long_term": [memory / "long_term.json"],
        "chat": [memory / "chat_history.jsonl"],
        "report": reports,
        "rewind": [memory / "rewind_timeline.sqlite3"],
    }


def _chat_rows(path):
    # Read only the tail, even for years of archived conversations.
    chunks = []
    with path.open("rb") as stream:
        pos = stream.seek(0, 2)
        newlines = 0
        while pos and newlines <= 800:
            size = min(pos, 65536)
            pos -= size
            stream.seek(pos)
            chunk = stream.read(size)
            chunks.append(chunk)
            newlines += chunk.count(b"\n")
    lines = b"".join(reversed(chunks)).decode("utf-8", "replace").splitlines()[-800:]
    group = 0
    previous = None
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("type") == "clear":
            group += 1
            previous = None
            continue
        text = str(event.get("text") or event.get("content") or "").strip()
        if not text:
            continue
        tag = event.get("tag") or event.get("role") or event.get("speaker") or "chat"
        role = {"you": "user", "ai": "assistant"}.get(str(tag), str(tag))
        stamp = event.get("at") or event.get("ts") or event.get("time") or ""
        try:
            at = float(stamp)
            date = datetime.fromtimestamp(at).isoformat(timespec="seconds")
        except (ValueError, OSError, OverflowError, TypeError):
            date, at = str(stamp), None
        if previous is None or at is None or not 0 <= at - previous <= 900:
            group += 1
        previous = at
        yield f"{role} {date}".strip(), text[:800], f"{group}:{role}"


def _rows(source, paths):
    for path in paths:
        if not path.is_file():
            continue
        if source == "long_term":
            data = json.loads(path.read_text(encoding="utf-8"))
            for category, items in data.items():
                if isinstance(items, dict):
                    for key, entry in items.items():
                        value = entry.get("value") if isinstance(entry, dict) else entry
                        if value is not None:
                            updated = entry.get("updated", "") if isinstance(entry, dict) else ""
                            yield f"{category}:{key}", str(value), f"{category}|{updated}"
        elif source == "chat":
            yield from _chat_rows(path)
        elif source == "report":
            with path.open(encoding="utf-8", errors="replace") as stream:
                content = stream.read(24000)
            for n in range(0, len(content), 1200):
                chunk = content[n:n + 1200].strip()
                if chunk:
                    yield path.name, chunk, str(path)
        elif source == "rewind":
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
                for when, kind, app, title, snippet in db.execute(
                    "SELECT when_str, kind, app, title, snippet FROM timeline ORDER BY ts DESC LIMIT 400"
                ):
                    yield f"{when} {app} {title}", snippet[:600], kind


def _refresh(max_age_s):
    # Each source and its signature are committed together. Never mark a
    # failed read fresh, or let a partial import replace the previous version.
    with _LOCK, closing(_connect()) as conn:
        meta = dict(conn.execute("SELECT key, value FROM index_meta"))
        force = max_age_s <= 0 or time.time() - float(meta.get("last_rebuild", 0)) >= max_age_s
        changed = False
        for source, paths in _sources().items():
            watched = list(paths)
            if source == "rewind":
                watched.append(Path(str(paths[0]) + "-wal"))
            signature = json.dumps([(p.name, _stamp(p)) for p in watched])
            if source == "long_term":
                signature = "dated:" + signature
            if not force and signature == meta.get(source):
                continue
            try:
                rows = list(_rows(source, paths))
            except (OSError, ValueError, sqlite3.Error, AttributeError) as exc:
                print(f"[HybridMemory] {source} refresh failed: {exc}")
                continue
            conn.execute("DELETE FROM memories_fts WHERE source=?", (source,))
            conn.executemany("INSERT INTO memories_fts VALUES (?, ?, ?, ?)",
                             ((source, *row) for row in rows))
            conn.execute("INSERT OR REPLACE INTO index_meta VALUES (?, ?)", (source, signature))
            changed = True
        if changed:
            conn.execute("INSERT OR REPLACE INTO index_meta VALUES ('last_rebuild', ?)",
                         (str(time.time()),))
            conn.commit()


def rebuild_index() -> dict[str, int]:
    _refresh(0)
    with _LOCK, closing(_connect()) as conn:
        counts = dict(conn.execute("SELECT source, COUNT(*) FROM memories_fts GROUP BY source"))
    return {"long_term": counts.get("long_term", 0), "chat": counts.get("chat", 0),
            "reports": counts.get("report", 0), "rewind": counts.get("rewind", 0),
            "total": sum(counts.values())}


def _ensure_fresh(max_age_s: float = 300.0) -> None:
    _refresh(max_age_s)


_FILLER = set("a an and are can could did do does for from find had have i in is it me my of "
              "on or please recall remember said search tell that the to was we what when where "
              "which with would you about discuss discussed".split())


def _terms(query):
    # Never pass user punctuation or FTS operators into MATCH.
    words = dict.fromkeys(re.findall(r"[^\W_]+", query[:2000].casefold()))
    return [word for word in words if word not in _FILLER][:12]


def _paired_turn(conn, rowid, meta):
    group, _, role = meta.partition(":")
    if role not in ("user", "assistant"):
        return None
    offset, other = (1, "assistant") if role == "user" else (-1, "user")
    return conn.execute(
        "SELECT title, body FROM memories_fts WHERE rowid=? AND source='chat' AND meta=?",
        (rowid + offset, f"{group}:{other}"),
    ).fetchone()


def search(query: str, source: str = "", limit: int = 8, *, include_context=False) -> list[dict[str, Any]]:
    """Prefer complete matches, then fill remaining slots with partial matches."""
    terms = _terms(query or "")
    if not terms:
        return []
    source = source.strip().lower()
    if source and source not in {"long_term", "chat", "report", "rewind"}:
        raise ValueError("Unknown memory source")
    limit = max(1, min(30, int(limit)))
    _ensure_fresh()
    tokens = [f'"{word}"' + ("*" if len(word) >= 3 else "") for word in terms]
    hits, seen = [], set()
    with _LOCK, closing(_connect()) as conn:
        for join in ([" AND ", " OR "] if len(tokens) > 1 else [" AND "]):
            match = "{title body} : (" + join.join(tokens) + ")"
            rows = conn.execute("""
                SELECT rowid, source, title, body, meta,
                       snippet(memories_fts, 2, '[', ']', '...', 32),
                       bm25(memories_fts, 0, 2, 1, 0) AS score
                FROM memories_fts WHERE memories_fts MATCH ? AND (?='' OR source=?)
                ORDER BY score, rowid DESC LIMIT ?
            """, (match, source, source, limit * 5))
            for rowid, kind, title, body, meta, snippet, score in rows:
                identity = (kind, meta.partition(":")[2] if kind == "chat" else title,
                            " ".join(body.casefold().split()))
                if identity in seen:
                    continue
                seen.add(identity)
                if kind == "long_term":
                    meta = meta.partition("|")[0]
                hit = {"source": kind, "title": title, "snippet": snippet[:600],
                       "meta": meta.partition(":")[2] if kind == "chat" else meta,
                       "score": round(score, 8), "match": "all" if join == " AND " else "partial"}
                if include_context and kind == "chat":
                    pair = _paired_turn(conn, rowid, meta)
                    if pair:
                        hit["context"] = {"title": pair[0], "text": pair[1][:400]}
                hits.append(hit)
                if len(hits) == limit:
                    return hits
    return hits


def project_rows():
    """Return a bounded snapshot for local project analysis, excluding desktop rewind."""
    _ensure_fresh()
    with _LOCK, closing(_connect()) as conn:
        return conn.execute(
            "SELECT source, title, body, meta FROM memories_fts "
            "WHERE source IN ('long_term','chat','report') ORDER BY rowid DESC"
        ).fetchall()


def stats() -> dict[str, Any]:
    _ensure_fresh()
    with _LOCK:
        conn = _connect()
        try:
            total = conn.execute("SELECT COUNT(*) FROM memories_fts").fetchone()[0]
            by_src = dict(
                conn.execute("SELECT source, COUNT(*) FROM memories_fts GROUP BY source").fetchall()
            )
            row = conn.execute("SELECT value FROM index_meta WHERE key='last_rebuild'").fetchone()
        finally:
            conn.close()
    return {
        "total_entries": total,
        "by_source": by_src,
        "last_rebuild_ts": float(row[0]) if row else 0.0,
        "db_path": str(_DB_PATH),
    }
