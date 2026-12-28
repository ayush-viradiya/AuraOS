"""
core/readonly_sql.py — Dual-layer read-only SQLite query engine for Aura OS.

Enforces read-only access at BOTH layers:
1. Query validator allowing only `SELECT`, `EXPLAIN`, `PRAGMA`, or `WITH ... SELECT`
   and rejecting write/DDL keywords anywhere inside CTEs or stacked statements.
2. SQLite URI `?mode=ro` open mode for file databases.
"""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from urllib.parse import quote

_ALLOWED_START_RE = re.compile(r"^\s*(?:SELECT|EXPLAIN|PRAGMA|WITH)\b", re.I)
_WRITE_KW_RE = re.compile(
    r"\b(?:INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|ATTACH|DETACH|VACUUM|REINDEX)\b",
    re.I,
)


def is_read_only_query(sql: str) -> tuple[bool, str]:
    s = str(sql or "").strip()
    if not s:
        return False, "empty query"
    # Reject stacked statements (trailing single semicolon allowed).
    body = s[:-1] if s.endswith(";") else s
    if ";" in body:
        return False, "multiple SQL statements are not allowed"
    if not _ALLOWED_START_RE.match(body):
        return False, "only SELECT, EXPLAIN, PRAGMA, or WITH queries are permitted"
    if _WRITE_KW_RE.search(body):
        return False, "write/DDL keywords are blocked in read-only mode"
    return True, "ok"


def query_sqlite_ro(db_path: str | Path, sql: str, *, max_rows: int = 50) -> dict:
    ok, reason = is_read_only_query(sql)
    if not ok:
        raise ValueError(f"Query rejected: {reason}")
    path = Path(db_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Database not found: {path}")
    uri = f"file:{quote(path.as_posix())}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=10)
    try:
        cur = conn.execute(sql)
        cols = [d[0] for d in (cur.description or [])]
        rows = cur.fetchmany(max(1, int(max_rows)) + 1)
        truncated = len(rows) > max_rows
        rows = rows[:max_rows]
        lines = []
        if cols:
            lines.append(" | ".join(cols))
            lines.append("-" * max(3, len(lines[0])))
        for r in rows:
            lines.append(" | ".join(str(x) for x in r))
        return {"columns": cols, "rows": [list(r) for r in rows], "table": "\n".join(lines), "truncated": truncated}
    finally:
        conn.close()
