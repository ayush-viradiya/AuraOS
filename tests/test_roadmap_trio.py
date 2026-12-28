"""Unit tests for Roadmap #2 (multi_agent), #10 (ai_professor), and #1 (memory_conflicts)."""
from __future__ import annotations

from unittest.mock import patch

from core import gemini, memory_conflicts
from plugins import ai_professor, multi_agent


def test_multi_agent_blocks_unsafe_and_compares():
    blocked = multi_agent.run({"action": "run", "goal": "format drive C:"})
    assert "status=failed" in blocked
    with patch.object(gemini, "text", return_value="concise output"):
        res = multi_agent.run({"action": "compare", "goal": "plan a Python API"})
    assert "status=done" in res
    assert "mode=compare" in res
    assert "team_ms=" in res


def test_ai_professor_sm2_lifecycle():
    deck = "_unit_test_sm2"
    ai_professor.run({"action": "delete_deck", "deck": deck})
    r_add = ai_professor.run({"action": "add_card", "deck": deck, "question": "2+2?", "answer": "4", "source": "math"})
    assert "added=true" in r_add
    r_due = ai_professor.run({"action": "due"})
    assert "2+2?" in r_due
    # Extract created card id directly.
    import re
    m = re.search(r"card_id=(\d+)", r_add)
    assert m is not None
    cid = int(m.group(1))
    r_rev = ai_professor.run({"action": "review", "card_id": cid, "quality": 5})
    assert "next_interval_days=1.0" in r_rev
    # Second good review bumps interval to 6 days per SM-2.
    r_rev2 = ai_professor.run({"action": "review", "card_id": cid, "quality": 4})
    assert "next_interval_days=6.0" in r_rev2
    r_del = ai_professor.run({"action": "delete_deck", "deck": deck})
    assert "deleted_cards=1" in r_del


def test_memory_conflicts_detects_cross_category_conflict():
    fake = {
        "identity": {"city": {"value": "Ahmedabad", "updated_at": "2020-01-01"}},
        "notes": {"city": {"value": "Mumbai", "updated_at": "2026-12-20"}},
    }
    res = memory_conflicts.audit_memory(fake, stale_days=90)
    assert res["total_facts"] == 2
    assert len(res["conflicts"]) == 1
    assert res["conflicts"][0]["key"] == "city"
    assert len(res["stale"]) == 1
