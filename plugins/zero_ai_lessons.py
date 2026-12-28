"""
plugins/zero_ai_lessons.py — Manage zero-AI, secret-free teach-and-repeat lessons.
"""
from __future__ import annotations

import json

from core import outcome, teach_replay

PLUGIN = {
    "name": "zero_ai_lessons",
    "description": (
        "Save, list, preview, and delete zero-AI secret-free teach-and-repeat "
        "lessons (`memory/taught_lessons.json`). Typing coalesces automatically, "
        "passwords/OTPs are refused, and controls match via the 6-tier matcher. "
        "Actions: list (default), save, preview, delete."
    ),
    "tier": "extra",
    "brief": "Manage zero-AI secret-free teach-and-repeat automation lessons.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "One of: list, save, preview, delete"},
            "name": {"type": "STRING", "description": "Lesson name"},
            "steps_json": {"type": "STRING", "description": "JSON list of step objects (for save)"},
        },
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "list").strip().lower()

        if action == "list":
            lessons = teach_replay.load_lessons()
            return outcome.done(
                "zero_ai_lessons",
                count=len(lessons),
                lessons=[v.name for v in lessons.values()],
            )

        name = str(p.get("name") or "").strip()
        if not name:
            return outcome.ask("zero_ai_lessons", "the lesson name")

        if action == "preview":
            lessons = teach_replay.load_lessons()
            key = " ".join(name.lower().split())
            ls = lessons.get(key)
            if not ls:
                return outcome.failed("zero_ai_lessons", f"Lesson '{name}' not found.")
            return outcome.done(
                "zero_ai_lessons",
                name=ls.name,
                step_count=len(ls.steps),
                steps=[{"cmd": s.cmd, "app": s.app, "label": s.label} for s in ls.steps],
            )

        if action == "save":
            raw_steps = json.loads(str(p.get("steps_json") or "[]"))
            if not isinstance(raw_steps, list) or not raw_steps:
                return outcome.failed("zero_ai_lessons", "steps_json must be a non-empty JSON list.")
            lesson = teach_replay.Lesson(name=name)
            rejected = []
            for item in raw_steps:
                if not isinstance(item, dict):
                    continue
                ok, msg = lesson.add_step(teach_replay.LessonStep(
                    cmd=str(item.get("cmd") or ""),
                    app=str(item.get("app") or ""),
                    label=str(item.get("label") or ""),
                    auto_id=str(item.get("auto_id") or ""),
                    near=str(item.get("near") or ""),
                    text=str(item.get("text") or ""),
                    expected_on=item.get("expected_on"),
                ))
                if not ok:
                    rejected.append(msg)
            if not lesson.steps:
                return outcome.failed("zero_ai_lessons", f"No valid steps saved ({rejected}).")
            teach_replay.upsert_lesson(lesson)
            return outcome.done("zero_ai_lessons", name=name, step_count=len(lesson.steps), rejected=len(rejected))

        if action == "delete":
            ok = teach_replay.delete_lesson(name)
            return outcome.done("zero_ai_lessons", deleted=ok, name=name)

        return outcome.failed("zero_ai_lessons", f"Unknown action '{action}'.")
    except Exception as e:
        return outcome.failed("zero_ai_lessons", str(e))
