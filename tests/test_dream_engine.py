"""Tests for AuraOS's signature Dream Engine (Project Lucid Twin)."""
from __future__ import annotations

from core import dream_engine as de, fast_commands, knowledge_graph as kg
from plugins import dream_engine as de_plugin


def test_dream_engine_anticipation_twin_and_consolidation(tmp_path):
    db = tmp_path / "dream.sqlite3"
    kg_db = tmp_path / "kg.sqlite3"

    # Learn transitions: Terminal -> VS Code (3x), Terminal -> Chrome (1x)
    for _ in range(3):
        de.record_transition("Terminal", "Visual Studio Code", hour=10, db_path=db)
    de.record_transition("Terminal", "Google Chrome", hour=10, db_path=db)

    preds = de.predict_next("terminal", hour=10, db_path=db)
    assert len(preds) == 2
    assert preds[0]["next"] == "visual studio code"
    assert preds[0]["confidence"] == 0.75

    # Cognitive Twin redacts secrets automatically!
    de.set_twin_trait("tone", "sharp and concise Hinglish", db_path=db)
    de.set_twin_trait("bad_secret", "token=ghp_1234567890abcdefghijklmnopqrstuvwxyz", db_path=db)
    prof = de.get_twin_profile(db_path=db)
    assert prof["tone"] == "sharp and concise Hinglish"
    assert "ghp_1234567890" not in prof["bad_secret"]

    # Consolidation links KG + top habit + twin traits
    kg.add_relation("AuraOS", "has", "Dream Engine", db_path=kg_db)
    cyc = de.consolidate_cycle(db_path=db, kg_db_path=kg_db)
    assert cyc["insights_added"] >= 3

    rep = de.dream_report(current_context="Terminal", db_path=db)
    assert rep["recent_insights"]
    assert rep["twin_profile"]["tone"] == "sharp and concise Hinglish"

    de.clear_all(db_path=db)
    assert de.get_twin_profile(db_path=db) == {}


def test_dream_engine_plugin_and_fast_commands():
    assert fast_commands.match_fast_command("dream report") == ("dream_engine", {"action": "report"})
    assert fast_commands.match_fast_command("cognitive twin") == ("dream_engine", {"action": "twin_profile"})
    assert fast_commands.match_fast_command("consolidate memory") == ("dream_engine", {"action": "dream"})
    res = de_plugin.run({"action": "report"})
    assert res.startswith("status=done action=dream_engine")
