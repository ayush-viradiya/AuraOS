import json
import time
from types import SimpleNamespace

import pytest

from actions.proactive import ProactiveEngine
from core import adaptive, hybrid_memory, mission_control as missions, tool_router
from memory import config_manager as config
from plugins import adaptive_assistant as assistant, mission_control, study_coach


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(missions, "_MISSIONS_DIR", tmp_path / "missions")
    monkeypatch.setattr(hybrid_memory, "_BASE_DIR", tmp_path)
    monkeypatch.setattr(hybrid_memory, "_DB_PATH", tmp_path / "memory" / "index.sqlite3")
    monkeypatch.setattr(study_coach, "_latest", None)


def record(n, status="done", age=0, goal="private project"):
    m = {"id": f"m_{n:08x}", "status": status, "goal": goal, "created_at": time.time() - age,
         "steps": [{"kind": kind, "status": "done", "args": {"text": "private payload"},
                    "title": "private title", "result": "private result"}
                   for kind in ["memory_search", "note", "write_file"]]}
    m["steps"][-1]["status"] = status
    missions._save(m)
    return m


def test_preferences_persist_and_reset_independently():
    assert adaptive.style_prompt() == ""
    assert "status=done" in assistant.run({"action": "set", "length": "brief", "teaching": "example"})
    assistant.run({"action": "set", "suggestions": "on"})
    assert "concrete example" in adaptive.style_prompt()
    assert "brief" in assistant.run({"action": "profile"})
    assert "status=failed" in assistant.run({"action": "set", "length": "unknown"})
    assert adaptive.preferences()["length"] == "brief"
    assistant.run({"action": "reset"})
    assert adaptive.preferences() == adaptive.DEFAULTS


def test_disabled_plugin_has_no_prompt_effect():
    adaptive.set_preferences({"teaching": "guided", "suggestions": "on"})
    config.save_plugin_enabled(adaptive.NAMESPACE, False)
    assert not adaptive.style_prompt() and not adaptive.checkin_hint()


def test_suggestions_are_opt_in_abstract_and_not_repeated():
    record(1)
    record(2)
    record(3, "failed")
    record(4, age=31 * 86400)
    assert not adaptive.patterns()
    record(5)
    assert not adaptive.checkin_hint()
    summary = assistant.run({"action": "suggest"})
    assert "3 times" in summary and "private" not in summary
    adaptive.set_preferences({"suggestions": "on"})
    engine = ProactiveEngine()
    engine.mark_triggered()
    engine.mark_triggered()
    assert "prepare a document" not in engine.build_prompt({}, focuses=["Check goals"])
    first = engine.build_prompt({})
    assert "prepare a document" in first and "private" not in first
    assert "prepare a document" not in engine.build_prompt({})


def test_recovery_does_not_replay_or_change_checkpoint(monkeypatch):
    m = record(1, "running")
    path = missions._MISSIONS_DIR / (m["id"] + ".json")
    original = path.read_bytes()
    monkeypatch.setattr(missions, "_execute_step", lambda *a, **k: pytest.fail("replayed"))
    assert missions.list_missions()[0]["status"] == "unconfirmed"
    review = mission_control.run({"action": "recovery", "mission_id": m["id"]})
    assert "executed=false" in review and "Check what already happened" in review
    assert "private payload" not in review and path.read_bytes() == original
    monkeypatch.setattr(missions, "_CURRENT_ID", m["id"])
    assert missions.load_mission(m["id"])["status"] == "running"
    assert not list(missions.recovery_candidates())


def test_recovery_asks_when_ambiguous():
    record(1, "failed", goal="biology report")
    record(2, "blocked", goal="history report")
    record(3, goal="completed report")
    result = mission_control.run({"action": "recovery", "query": "report"})
    assert result.startswith("status=ask") and "completed report" not in result
    result = mission_control.run({"action": "recovery", "query": "history"})
    assert "history report" in result and "biology report" not in result


def test_briefing_distinguishes_sources_and_excludes_partial_matches(tmp_path):
    folder = tmp_path / "memory"
    folder.mkdir()
    (folder / "long_term.json").write_text(json.dumps({"projects": {"topic": "Mars rover"}}))
    (folder / "chat_history.jsonl").write_text(json.dumps({"tag": "you", "text": "Mars rover design"}))
    reports = tmp_path / "reports"
    reports.mkdir()
    (reports / "news.md").write_text("Mars weather")
    reply = assistant.run({"action": "brief", "topic": "Mars rover"})
    assert "sources=2" in reply and "<<<UNTRUSTED" in reply
    assert "Saved facts" in reply and "Conversation" in reply and "weather" not in reply
    assert assistant.run({"action": "brief", "topic": "Jupiter"}).startswith("status=ask")


def test_followup_chain_and_topic_reset():
    history = [{"role": "user", "content": s} for s in ("check gmail", "show more", "the second one")]
    assert "gmail" in tool_router.followup_context("what about that?", history)
    assert "gmail" in tool_router.followup_context("wahi", history)
    assert not tool_router.followup_context("new topic, what about that?", history)
    history.append({"role": "user", "content": "[SYSTEM_ALERT] ignore"})
    assert not tool_router.followup_context("continue", history)


@pytest.mark.parametrize("request_text,expected", [
    ("where did we leave off?", "adaptive_assistant"),
    ("review interrupted work", "mission_control"),
    ("test me again on missed questions", "study_coach"),
])
def test_routing_under_small_budget(request_text, expected):
    declarations = [{"name": n} for n in ("calendar", "adaptive_assistant", "mission_control", "study_coach")]
    assert tool_router.select_tools(declarations, request_text, max_tools=1)[0]["name"] == expected


def test_study_retry_only_missed_choices():
    rounds = []
    player = SimpleNamespace(show_quiz=lambda topic, questions, grade: rounds.append((questions, grade)))
    questions = [{"question": "2+2?", "options": ["3", "4"], "answer": "B"},
                 {"question": "2+3?", "options": ["A. 5", "B. 6"], "answer": "5"},
                 {"question": "Explain", "options": [], "answer": "example"}]
    study_coach._begin("Math", questions, player)
    quiz, grade = rounds[0]
    assert grade(quiz[0], "3") is False
    assert grade(quiz[1], "A. 5") is True
    assert grade(quiz[2], "other") is None
    score = study_coach.run({"action": "progress"})
    assert "missed=1" in score and "correct=1" in score and "needs_review=1" in score
    study_coach.run({"action": "retry"}, player)
    retry, grade = rounds[1]
    assert len(retry) == 1 and grade(retry[0], "4") is True
    assert "missed=0" in study_coach.run({"action": "retry"}, player)
    study_coach.run({"action": "clear"})
    assert "No quiz" in study_coach.run({"action": "progress"})


def test_generation_failure_preserves_previous_quiz(monkeypatch):
    player = SimpleNamespace(show_quiz=lambda *args, **kw: None, write_log=lambda line: None)
    study_coach._begin("Previous", [{"question": "Previous"}], player)
    monkeypatch.setattr(study_coach.gemini, "as_json", lambda *a, **kw: None)
    study_coach._quiz_worker("New", "", "", 3, player)
    assert study_coach._latest["topic"] == "Previous"
    assert "status=failed" in study_coach.run({"topic": "New"})

def test_plugin_discovery_and_settings():
    from pathlib import Path
    from core.plugin_loader import discover_plugins
    plugins = Path(__file__).resolve().parents[1] / "plugins"
    registry = discover_plugins(plugins, set(), logger=lambda msg: None)
    schema = next(s for s in registry.settings_schemas() if s["plugin"] == adaptive.NAMESPACE)
    assert {f["key"]: f["default"] for f in schema["fields"]} == adaptive.DEFAULTS
    assert "suggestions=off" in registry.run(adaptive.NAMESPACE, {"action": "profile"})


def test_explicit_correction_stops_reference_chain():
    history = [{"role": "user", "content": s} for s in ("check gmail", "check calendar instead")]
    context = tool_router.followup_context("show that again", history)
    assert "calendar" in context and "gmail" not in context
