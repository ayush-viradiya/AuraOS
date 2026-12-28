"""Tests for zero-AI teach-and-repeat lessons + unified apex health_full."""
from __future__ import annotations

from core import fast_commands, teach_replay
from plugins import apex_lab


def test_teach_replay_coalesces_typing_blocks_secrets_and_persists(tmp_path):
    store = tmp_path / "lessons.json"
    lesson = teach_replay.Lesson(name="Daily Notes")

    ok1, m1 = lesson.add_step(teach_replay.LessonStep(cmd="open", app="Notepad"))
    assert ok1 and m1 == "added"

    # Secret field refused!
    ok_sec, _ = lesson.add_step(teach_replay.LessonStep(cmd="type", app="Browser", label="Password", text="hunter2"))
    assert not ok_sec

    # Typing coalesced!
    ok2, _ = lesson.add_step(teach_replay.LessonStep(cmd="type", app="Notepad", label="Editor", text="He"))
    ok3, m3 = lesson.add_step(teach_replay.LessonStep(cmd="type", app="Notepad", label="Editor", text="Hello AuraOS"))
    assert ok2 and ok3 and m3 == "coalesced"
    assert len(lesson.steps) == 2
    assert lesson.steps[1].text == "Hello AuraOS"

    teach_replay.upsert_lesson(lesson, store_path=store)
    loaded = teach_replay.load_lessons(store_path=store)
    assert "daily notes" in loaded
    assert len(loaded["daily notes"].steps) == 2

    # 6-tier resolution survives auto_id rename!
    el, tier, reason = teach_replay.resolve_step(
        teach_replay.LessonStep(cmd="click", label="Save", auto_id="old_id"),
        [{"name": "Save", "auto_id": "new_id_v2", "type": "Button"}],
    )
    assert el is not None and tier == 4 and reason == "unique"

    assert teach_replay.delete_lesson("Daily Notes", store_path=store) is True
    assert teach_replay.load_lessons(store_path=store) == {}


def test_apex_lab_health_full_and_fast_command():
    assert fast_commands.match_fast_command("full health") == ("apex_lab", {"action": "health_full"})
    res = apex_lab.run({"action": "health_full"})
    assert res.startswith("status=done action=apex_lab")
    assert "scorecard=\"6/6 PASS\"" in res
    assert "iq_score=30/30" in res
    assert "skill_packs=22/22" in res
