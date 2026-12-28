import asyncio
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from types import SimpleNamespace

import pytest

from core import hybrid_memory, mission_control, project_memory, tool_router
from memory import memory_manager
from plugins import adaptive_assistant, recall_all


@pytest.fixture(autouse=True)
def archive(tmp_path, monkeypatch):
    folder = tmp_path / "memory"
    folder.mkdir()
    (tmp_path / "reports").mkdir()
    monkeypatch.setattr(hybrid_memory, "_BASE_DIR", tmp_path)
    monkeypatch.setattr(hybrid_memory, "_DB_PATH", folder / "index.sqlite3")
    monkeypatch.setattr(mission_control, "_MISSIONS_DIR", folder / "missions")
    monkeypatch.setattr(memory_manager, "MEMORY_PATH", folder / "long_term.json")
    return folder


def message(folder, text, at="2026-07-03T11:00:00", speaker="you"):
    with (folder / "chat_history.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"tag": speaker, "text": text, "at": at}) + "\n")


def facts(**entries):
    memory_manager.MEMORY_PATH.write_text(json.dumps({"projects": entries}), encoding="utf-8")


def test_synonyms_and_source_filter(archive):
    facts(phone="mobile sync repaired")
    message(archive, "phone synchronization fixed")
    hits = project_memory.analyze("phone sync fix")
    assert len(hits) == 2 and all(r["match"] == "alias" for r in hits)
    assert project_memory.analyze("phone", source="chat")[0]["match"] == "direct"
    assert "Saved facts" in adaptive_assistant.run({"action": "brief", "topic": "handset synchronization"})
    assert not project_memory.analyze("phone navigation")


def test_learned_abbreviation_and_ambiguity(archive):
    facts(notes="Lunar Navigation System (LNS)")
    message(archive, "LNS calibration passed")
    assert project_memory.analyze("lunar navigation system calibration")[0]["match"] == "alias"
    message(archive, "Local Network Service (LNS)")
    assert not project_memory.analyze("lunar navigation system calibration")


def test_graph_evidence_and_inference_are_distinct(archive):
    facts(atlas="Atlas solar controller")
    message(archive, "Atlas solar controller design")
    message(archive, "Adjust solar controller wiring", "2026-07-05")
    message(archive, "Solar eclipse forecast", "2026-07-06")
    edges = project_memory.analyze("atlas", "connections")
    assert {edge["term"] for edge in edges} == {"solar", "controller"}
    assert all(edge["records"] == 2 and len(edge["evidence"]) == 2 for edge in edges)
    hits = project_memory.analyze("atlas")
    assert len(hits) == 3 and hits[-1]["match"] == "inferred"
    assert hits[-1]["confidence"] == "low" and hits[-1]["via"] == ["controller", "solar"]
    assert "wiring" not in adaptive_assistant.run({"action": "brief", "topic": "atlas"})
    assert not project_memory.analyze("atlas", "connections", source="chat")


def test_timeline_sorted_and_mission_details_private(archive):
    facts(atlas={"value": "Atlas initial plan", "updated": "2026-07-01"}, older="Atlas undated")
    message(archive, "Atlas question")
    report = archive.parent / "reports" / "atlas.md"
    report.write_text("Draft ready", encoding="utf-8")
    timestamp = datetime(2026, 7, 2, 10).timestamp()
    os.utime(report, (timestamp, timestamp))
    mission_control._save({"id": "m_12345678", "goal": "Atlas export", "status": "failed",
                           "created_at": datetime(2026, 7, 4, 12).timestamp(),
                           "steps": [{"args": {"text": "PRIVATE BODY"}, "result": "PRIVATE RESULT"}]})
    hits = project_memory.analyze("Atlas", "timeline")
    assert [h["source"] for h in hits] == ["long_term", "report", "chat", "mission"]
    assert "failed" in hits[-1]["snippet"] and "PRIVATE" not in str(hits)
    assert project_memory.analyze("Atlas", "timeline", limit=2) == hits[-2:]
    assert hybrid_memory.search("initial")[0]["meta"] == "projects"


def test_conflicts_are_read_only_and_ignore_assistant_guesses(archive):
    facts(atlas_deadline={"value": "July 5", "updated": "2026-06-01"})
    before = memory_manager.MEMORY_PATH.read_bytes()
    message(archive, "Atlas deadline: July 6", speaker="ai")
    message(archive, "Atlas deadline: July 9?")
    assert not project_memory.analyze("Atlas", "conflicts")
    message(archive, "Atlas due date is July 7")
    records = project_memory.analyze("Atlas", "conflicts")
    assert len(records) == 1 and records[0]["field"] == "deadline"
    assert {v["value"] for v in records[0]["values"]} == {"july 5", "july 7"}
    assert memory_manager.MEMORY_PATH.read_bytes() == before


def test_update_requires_current_value_even_for_simultaneous_changes():
    save = memory_manager.save_conversation_fact
    assert save("projects", "atlas_status", "draft").startswith("status=done")
    assert save("projects", "atlas_status", "ready").startswith("status=ask")
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda value: save("projects", "atlas_status", value, "draft"),
                                ["review", "complete"]))
    assert sum(r.startswith("status=done") for r in results) == 1
    assert sum(r.startswith("status=ask") for r in results) == 1
    assert save("identity", "language", "Hindi").startswith("status=done")
    assert save("identity", "language", "English").startswith("status=done")


def test_damaged_memory_is_not_replaced():
    memory_manager.MEMORY_PATH.write_text("{broken", encoding="utf-8")
    with pytest.raises(ValueError):
        memory_manager.save_conversation_fact("projects", "atlas", "test")
    assert memory_manager.MEMORY_PATH.read_text() == "{broken"


def test_plugin_hud_and_source_boundary(archive):
    message(archive, "Atlas code review")
    shown = []
    player = SimpleNamespace(show_content=lambda title, text: shown.append((title, text)))
    result = recall_all.run({"action": "timeline", "query": "Atlas"}, player)
    assert "<<<UNTRUSTED" in result and "Atlas code review" in shown[0][1]
    assert "status=failed" in recall_all.run({"action": "related", "query": "Atlas", "source": "rewind"})
    tools = [{"name": "gmail"}, {"name": "recall_all"}]
    assert tool_router.select_tools(tools, "show my project timeline", max_tools=1) == [tools[1]]

def test_conversation_dispatch_asks_before_replacement(archive, capsys):
    from main import JarvisLive

    async def check():
        live = JarvisLive.__new__(JarvisLive)
        live.ui = SimpleNamespace(muted=False, set_state=lambda value: None)

        async def save(value, **extra):
            args = {"category": "projects", "key": "atlas_owner", "value": value, **extra}
            call = SimpleNamespace(name="save_memory", id="fact", args=args)
            return (await live._execute_tool(call)).response

        assert (await save("OldOwner"))["silent"]
        conflict = await save("NewOwner")
        assert not conflict["silent"] and "status=ask" in conflict["result"]
        assert "OldOwner" in memory_manager.search_memory("atlas")
        assert (await save("NewOwner", replaces="OldOwner"))["silent"]
        assert "NewOwner" in memory_manager.search_memory("atlas")
        assert "NewOwner" not in capsys.readouterr().out

    asyncio.run(check())


def test_report_chunks_are_one_event_and_one_vote(archive):
    report = archive.parent / "reports" / "AuraOS.md"
    report.write_text("AuraOS audio playback. " * 160, encoding="utf-8")
    assert len(project_memory.analyze("Aura OS", "timeline")) == 1
    assert not project_memory.analyze("Aura OS", "connections")
    assert len(project_memory.analyze("Aura OS")) == 1


def test_multiple_projects_in_report_do_not_mix_conflicts(archive):
    facts(atlas="Status: ready")
    report = archive.parent / "reports" / "updates.md"
    report.write_text("Atlas status: pending\nZephyr status: ready\nZephyr status: delayed", encoding="utf-8")
    changes = project_memory.analyze("Atlas", "conflicts")
    assert [item["subject"] for item in changes] == ["atlas"]
