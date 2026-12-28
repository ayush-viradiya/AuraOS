"""Tests for Phase 3 declarative TOML Skill Packs and plugin integration."""
from __future__ import annotations

import json

from core import skill_loader
from plugins import skill_packs


def test_all_22_skill_packs_load_cleanly():
    packs = skill_loader.list_skills()
    names = {p.name for p in packs}
    assert len(packs) == 22
    assert "topic-research" in names
    assert "pdf-summarize" in names
    assert "lecture-to-flashcards" in names
    assert "project-preflight-and-brief" in names
    for p in packs:
        assert p.version == "1.0.0"
        assert p.description
        assert len(p.steps) >= 1
        assert len(p.sha256) == 64


def test_compile_substitutes_inputs_and_flags_missing():
    pack = skill_loader.get_skill("project-preflight-and-brief")
    assert pack is not None

    steps, missing = skill_loader.compile_to_mission_steps(pack, {})
    assert missing == ["project"]

    steps2, missing2 = skill_loader.compile_to_mission_steps(pack, {"project": "Atlas"})
    assert missing2 == []
    assert steps2[0]["query"] == "Atlas"
    assert steps2[1]["filename"] == "Atlas-brief.md"
    assert "{last}" in steps2[1]["content"]  # preserved for mission_control!


def test_skill_packs_plugin_list_inspect_preview():
    r_list = skill_packs.run({"action": "list"})
    assert r_list.startswith("status=done action=skill_packs")
    assert "count=22" in r_list

    r_insp = skill_packs.run({"action": "inspect", "name": "topic-research"})
    assert r_insp.startswith("status=done action=skill_packs")
    assert "name=topic-research" in r_insp

    r_ask = skill_packs.run({"action": "preview", "name": "topic-research"})
    assert r_ask.startswith("status=ask action=skill_packs")

    r_prev = skill_packs.run({
        "action": "preview",
        "name": "topic-research",
        "inputs_json": json.dumps({"topic": "AI Agents"}),
    })
    assert r_prev.startswith("status=done action=skill_packs")
    assert "AI Agents" in r_prev


def test_skill_packs_search_and_verify_all_22_ready():
    r_search = skill_packs.run({"action": "search", "name": "flashcards lecture"})
    assert r_search.startswith("status=done action=skill_packs")
    assert "lecture-to-flashcards" in r_search

    r_verify = skill_packs.run({"action": "verify"})
    assert r_verify.startswith("status=done action=skill_packs")
    assert "total=22" in r_verify
    assert "ready=22" in r_verify
