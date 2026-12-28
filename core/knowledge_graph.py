"""
core/knowledge_graph.py — Lightweight local SQLite Entity/Relation Knowledge Graph.

Complements AuraOS's SQLite FTS5 `hybrid_memory` with structured multi-hop
recall (people, projects, files, deadlines, tools, topics, and their relations).
Zero extra dependencies — uses Python stdlib `sqlite3`.
"""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from typing import Any

_DEFAULT_DB = Path(__file__).resolve().parent.parent / "memory" / "knowledge_graph.sqlite3"


def _connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = Path(db_path or _DEFAULT_DB)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS entities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            name_key TEXT NOT NULL UNIQUE,
            kind TEXT NOT NULL DEFAULT 'topic',
            note TEXT NOT NULL DEFAULT '',
            updated_at REAL NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS relations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            src_id INTEGER NOT NULL,
            rel TEXT NOT NULL,
            dst_id INTEGER NOT NULL,
            weight REAL NOT NULL DEFAULT 1.0,
            updated_at REAL NOT NULL,
            UNIQUE(src_id, rel, dst_id),
            FOREIGN KEY(src_id) REFERENCES entities(id) ON DELETE CASCADE,
            FOREIGN KEY(dst_id) REFERENCES entities(id) ON DELETE CASCADE
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_rel_src ON relations(src_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_rel_dst ON relations(dst_id)")
    # Temporal schema migration (safe on existing databases).
    cols = {r[1] for r in conn.execute("PRAGMA table_info(relations)").fetchall()}
    if "valid_from" not in cols:
        conn.execute("ALTER TABLE relations ADD COLUMN valid_from REAL")
    if "valid_to" not in cols:
        conn.execute("ALTER TABLE relations ADD COLUMN valid_to REAL")
    return conn


def _norm(name: str) -> str:
    return " ".join(str(name or "").strip().split()).lower()


def add_entity(name: str, kind: str = "topic", note: str = "", db_path: Path | None = None) -> dict[str, Any]:
    clean = " ".join(str(name or "").strip().split())
    if not clean:
        raise ValueError("entity name is required")
    key = _norm(clean)
    now = time.time()
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO entities (name, name_key, kind, note, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(name_key) DO UPDATE SET
                kind = CASE WHEN excluded.kind != '' THEN excluded.kind ELSE entities.kind END,
                note = CASE WHEN excluded.note != '' THEN excluded.note ELSE entities.note END,
                updated_at = excluded.updated_at
            """,
            (clean, key, str(kind or "topic").strip().lower(), str(note or "").strip(), now),
        )
        row = conn.execute("SELECT id, name, kind, note, updated_at FROM entities WHERE name_key = ?", (key,)).fetchone()
        return dict(row)


def add_relation(
    src: str,
    rel: str,
    dst: str,
    *,
    src_kind: str = "topic",
    dst_kind: str = "topic",
    weight: float = 1.0,
    db_path: Path | None = None,
) -> dict[str, Any]:
    rel_clean = " ".join(str(rel or "").strip().lower().split())
    if not rel_clean:
        raise ValueError("relation label is required")
    e_src = add_entity(src, kind=src_kind, db_path=db_path)
    e_dst = add_entity(dst, kind=dst_kind, db_path=db_path)
    now = time.time()
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO relations (src_id, rel, dst_id, weight, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(src_id, rel, dst_id) DO UPDATE SET
                weight = relations.weight + excluded.weight,
                updated_at = excluded.updated_at
            """,
            (e_src["id"], rel_clean, e_dst["id"], float(weight or 1.0), now),
        )
    return {"src": e_src["name"], "rel": rel_clean, "dst": e_dst["name"]}


def neighbors(name: str, db_path: Path | None = None) -> list[dict[str, Any]]:
    key = _norm(name)
    if not key:
        return []
    with _connect(db_path) as conn:
        row = conn.execute("SELECT id, name FROM entities WHERE name_key = ?", (key,)).fetchone()
        if not row:
            return []
        eid = row["id"]
        out_rows = conn.execute(
            """
            SELECT e1.name AS src, r.rel, e2.name AS dst, e2.kind AS dst_kind, r.weight, 'out' AS dir
            FROM relations r
            JOIN entities e1 ON e1.id = r.src_id
            JOIN entities e2 ON e2.id = r.dst_id
            WHERE r.src_id = ?
            UNION ALL
            SELECT e1.name AS src, r.rel, e2.name AS dst, e1.kind AS dst_kind, r.weight, 'in' AS dir
            FROM relations r
            JOIN entities e1 ON e1.id = r.src_id
            JOIN entities e2 ON e2.id = r.dst_id
            WHERE r.dst_id = ?
            ORDER BY weight DESC
            """,
            (eid, eid),
        ).fetchall()
        return [dict(r) for r in out_rows]


def query_pattern(entity: str = "", relation: str = "", limit: int = 20, db_path: Path | None = None) -> list[dict[str, Any]]:
    e_key = _norm(entity)
    r_key = " ".join(str(relation or "").strip().lower().split())
    sql = """
        SELECT e1.name AS src, r.rel, e2.name AS dst, r.weight
        FROM relations r
        JOIN entities e1 ON e1.id = r.src_id
        JOIN entities e2 ON e2.id = r.dst_id
        WHERE 1=1
    """
    params: list[Any] = []
    if e_key:
        sql += " AND (e1.name_key LIKE ? OR e2.name_key LIKE ?)"
        params.extend([f"%{e_key}%", f"%{e_key}%"])
    if r_key:
        sql += " AND r.rel LIKE ?"
        params.append(f"%{r_key}%")
    sql += " ORDER BY r.updated_at DESC LIMIT ?"
    params.append(max(1, min(100, int(limit))))
    with _connect(db_path) as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


def stats(db_path: Path | None = None) -> dict[str, int]:
    with _connect(db_path) as conn:
        e_cnt = conn.execute("SELECT COUNT(*) FROM entities").fetchone()[0]
        r_cnt = conn.execute("SELECT COUNT(*) FROM relations").fetchone()[0]
        return {"entities": int(e_cnt), "relations": int(r_cnt)}


def clear(db_path: Path | None = None) -> None:
    with _connect(db_path) as conn:
        conn.execute("DELETE FROM relations")
        conn.execute("DELETE FROM entities")


def supersede_relation(
    src: str,
    rel: str,
    old_dst: str,
    new_dst: str,
    *,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Close an old temporal relation (`valid_to=now`) and open the replacement (`valid_from=now`)."""
    now = time.time()
    rel_clean = " ".join(str(rel or "").strip().lower().split())
    e_src = add_entity(src, db_path=db_path)
    e_old = add_entity(old_dst, db_path=db_path)
    e_new = add_entity(new_dst, db_path=db_path)
    with _connect(db_path) as conn:
        conn.execute(
            "UPDATE relations SET valid_to = ?, updated_at = ? WHERE src_id = ? AND rel = ? AND dst_id = ?",
            (now, now, e_src["id"], rel_clean, e_old["id"]),
        )
        conn.execute(
            """
            INSERT INTO relations (src_id, rel, dst_id, weight, updated_at, valid_from, valid_to)
            VALUES (?, ?, ?, 1.0, ?, ?, NULL)
            ON CONFLICT(src_id, rel, dst_id) DO UPDATE SET
                valid_from = excluded.valid_from,
                valid_to = NULL,
                updated_at = excluded.updated_at
            """,
            (e_src["id"], rel_clean, e_new["id"], now, now),
        )
    return {"src": e_src["name"], "rel": rel_clean, "replaced": e_old["name"], "current": e_new["name"]}


def active_relations(src: str, rel: str = "", db_path: Path | None = None) -> list[dict[str, Any]]:
    """Return only currently active (`valid_to IS NULL`) outgoing relations for `src`."""
    key = _norm(src)
    r_key = " ".join(str(rel or "").strip().lower().split())
    sql = """
        SELECT e1.name AS src, r.rel, e2.name AS dst, r.valid_from
        FROM relations r
        JOIN entities e1 ON e1.id = r.src_id
        JOIN entities e2 ON e2.id = r.dst_id
        WHERE e1.name_key = ? AND r.valid_to IS NULL
    """
    params: list[Any] = [key]
    if r_key:
        sql += " AND r.rel = ?"
        params.append(r_key)
    with _connect(db_path) as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
