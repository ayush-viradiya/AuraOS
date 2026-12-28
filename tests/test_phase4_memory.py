"""Tests for Phase 4 Knowledge Graph, tiered session compression, and app usage tracker."""
from __future__ import annotations

from core import knowledge_graph as kg, session_compress
from plugins import app_usage, knowledge_graph as kg_plugin


def test_knowledge_graph_crud_and_neighbors(tmp_path):
    db = tmp_path / "kg.sqlite3"
    kg.add_relation("Atlas", "uses", "PyQt6", src_kind="project", dst_kind="tool", db_path=db)
    kg.add_relation("Atlas", "owned_by", "Ayush", src_kind="project", dst_kind="person", db_path=db)
    kg.add_relation("Ayush", "built", "AuraOS", src_kind="person", dst_kind="project", db_path=db)

    st = kg.stats(db_path=db)
    assert st == {"entities": 4, "relations": 3}

    n_atlas = kg.neighbors("atlas", db_path=db)
    assert len(n_atlas) == 2
    assert {e["dst"] for e in n_atlas} == {"PyQt6", "Ayush"}

    matches = kg.query_pattern(entity="Ayush", relation="built", db_path=db)
    assert len(matches) == 1 and matches[0]["dst"] == "AuraOS"

    kg.clear(db_path=db)
    assert kg.stats(db_path=db) == {"entities": 0, "relations": 0}


def test_knowledge_graph_plugin_stats():
    res = kg_plugin.run({"action": "stats"})
    assert res.startswith("status=done action=knowledge_graph")


def test_session_compress_precompress_and_consolidate():
    turns = [
        {"role": "user", "text": "Hello   there"},
        {"role": "user", "text": "Hello there"},  # duplicate collapsed
    ] + [
        {"role": "assistant" if i % 2 else "user", "text": f"Turn number {i} details"}
        for i in range(12)
    ]
    pre = session_compress.rule_based_precompress(turns)
    assert len(pre) == 13

    res = session_compress.consolidate(turns, keep_recent=4)
    assert len(res["recent"]) == 4
    assert res["compressed_count"] == 9
    assert "Turn number 0" in res["summary"]

    rendered = session_compress.tiered_summary(turns, max_chars=900)
    assert len(rendered) <= 900
    assert "[RECENT]" in rendered


def test_app_usage_privacy_and_aggregation(tmp_path):
    db = tmp_path / "usage.sqlite3"
    app_usage.record_seconds("Code", 180.0, day="2026-12-26", db_path=db)
    app_usage.record_seconds("Code", 120.0, day="2026-12-26", db_path=db)
    app_usage.record_seconds("chrome", 60.0, day="2026-12-26", db_path=db)
    rows = app_usage.get_day_summary(day="2026-12-26", db_path=db)
    assert rows[0] == {"app": "Code", "minutes": 5.0}
    assert rows[1] == {"app": "chrome", "minutes": 1.0}
    st = app_usage.run({"action": "status"})
    assert "privacy=app_names_only" in st
