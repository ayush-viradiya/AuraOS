"""Tests for Wave 3 (Master Smart Plan V2): 6-tier matcher, Vision guard, RRF/Breadcrumbs, Temporal KG."""
from __future__ import annotations

from core import control_matcher, knowledge_graph as kg, rag_utils, vision_guard


def test_control_matcher_6_tiers_and_ambiguity():
    elems = [
        {"name": "3 unread notifications", "auto_id": "notif_btn", "type": "Button"},
        {"name": "Save", "auto_id": "save_v2", "type": "Button"},
        {"name": "Open", "auto_id": "open_a", "type": "Button", "near": "Report A"},
        {"name": "Open", "auto_id": "open_b", "type": "Button", "near": "Report B"},
        {"name": "", "auto_id": "", "type": "Edit"},
    ]
    # Tier 3: count-invariant match
    el, tier, reason = control_matcher.find_control(elems, label="7 unread notifications", auto_id="notif_btn")
    assert el is not None and tier == 3 and reason == "unique"

    # Tier 4: label-only survives auto_id rename
    el2, tier2, _ = control_matcher.find_control(elems, label="Save", auto_id="save_v1_old")
    assert el2 is not None and tier2 == 4 and el2["auto_id"] == "save_v2"

    # Ambiguity refused cleanly!
    el3, tier3, reason3 = control_matcher.find_control(elems, label="Open")
    assert el3 is None and reason3 == "ambiguous"

    # Disambiguated with `near`!
    el4, _, reason4 = control_matcher.find_control(elems, label="Open", near="Report B")
    assert el4 is not None and el4["auto_id"] == "open_b" and reason4 == "unique"

    # Tier 6: unlabeled edit box for typing
    el5, tier5, _ = control_matcher.find_control(elems, intent="type")
    assert el5 is not None and tier5 == 6


def test_vision_guard_deixis_and_circuit_breaker():
    assert not vision_guard.needs_vision("open GitHub")
    assert not vision_guard.needs_vision("set volume 50")
    assert vision_guard.needs_vision("what is on my screen right now?")
    assert vision_guard.needs_vision("yeh kya hai dekh")

    cb = vision_guard.VisionCircuitBreaker(cooldown_s=120.0)
    cb.mark_down("m1", now=10.0)
    assert not cb.is_available("m1", now=50.0)
    assert cb.is_available("m1", now=131.0)
    assert cb.pick_available(["m1", "m2"], now=50.0) == ["m2"]


def test_rag_utils_rrf_window_and_breadcrumbs():
    fused = rag_utils.rrf_fuse([(["d1", "d2", "d3"], 1.0), (["d2", "d4", "d1"], 1.0)])
    top_ids = [d for d, _ in fused]
    assert top_ids[0] == "d2" and set(top_ids[:2]) == {"d1", "d2"}

    win = rag_utils.centered_window(list(range(50)), anchor_index=25, cap=10)
    assert len(win) == 10 and 25 in win

    md = "# Guide\n## Setup\nInstall python.\n```bash\n# not a heading!\n```\n## Run\nStart app.\n"
    chunks = rag_utils.chunk_markdown(md, doc_title="Aura")
    assert len(chunks) == 2
    assert chunks[0]["breadcrumb"] == "Aura > Guide > Setup"
    assert "# not a heading!" in chunks[0]["content"]
    assert chunks[1]["breadcrumb"] == "Aura > Guide > Run"


def test_temporal_knowledge_graph_supersede(tmp_path):
    db = tmp_path / "tkg.sqlite3"
    kg.add_relation("Atlas", "deadline", "Jan 5", db_path=db)
    kg.supersede_relation("Atlas", "deadline", "Jan 5", "Jan 20", db_path=db)
    active = kg.active_relations("Atlas", "deadline", db_path=db)
    assert len(active) == 1 and active[0]["dst"] == "Jan 20"
