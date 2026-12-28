"""
core/teach_replay.py — Zero-AI secret-free teach-and-repeat lesson store.

Inspired by OpenUltron Android's `Lessons.kt`:
- Pure data model (`LessonStep`, `Lesson`) with typing coalescing (consecutive
  `type` events targeting the same `(app, label, auto_id)` collapse into one).
- Refuses to store passwords, OTPs, PINs, or secrets (`pilot_rules.is_secret_field`
  + `redaction.contains_secret`).
- Atomic temp-file + `os.replace()` persistence to `memory/taught_lessons.json`.
- Matches steps through `core.control_matcher` (6-tier update-proof matching)
  so saved lessons survive app updates with **0 LLM tokens**.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from core import control_matcher, pilot_rules, redaction

_DEFAULT_STORE = Path(__file__).resolve().parent.parent / "memory" / "taught_lessons.json"
VALID_CMDS = frozenset({"open", "switch", "click", "type", "press"})


@dataclass
class LessonStep:
    cmd: str
    app: str = ""
    label: str = ""
    auto_id: str = ""
    near: str = ""
    text: str = ""
    expected_on: bool | None = None


@dataclass
class Lesson:
    name: str
    steps: list[LessonStep] = field(default_factory=list)
    updated_at: float = field(default_factory=time.time)

    def add_step(self, step: LessonStep) -> tuple[bool, str]:
        """Append a step with secret rejection and typing coalescing."""
        cmd = str(step.cmd or "").strip().lower()
        if cmd not in VALID_CMDS:
            return False, f"unsupported cmd '{cmd}'"
        if cmd == "type":
            if pilot_rules.is_secret_field(step.label) or redaction.contains_secret(step.text, include_literals=False):
                return False, "refused to record secret/password/OTP field"
            # Coalesce consecutive type steps on the exact same field.
            if self.steps and self.steps[-1].cmd == "type":
                prev = self.steps[-1]
                if (prev.app.lower(), prev.label.lower(), prev.auto_id.lower()) == (
                    step.app.lower(), step.label.lower(), step.auto_id.lower()
                ):
                    prev.text = step.text
                    self.updated_at = time.time()
                    return True, "coalesced"
        self.steps.append(LessonStep(
            cmd=cmd,
            app=str(step.app or "").strip(),
            label=str(step.label or "").strip(),
            auto_id=str(step.auto_id or "").strip(),
            near=str(step.near or "").strip(),
            text=str(step.text or ""),
            expected_on=step.expected_on,
        ))
        self.updated_at = time.time()
        return True, "added"


def _norm_key(name: str) -> str:
    return " ".join(str(name or "").strip().lower().split())


def load_lessons(store_path: Path | None = None) -> dict[str, Lesson]:
    path = Path(store_path or _DEFAULT_STORE)
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        out: dict[str, Lesson] = {}
        for k, v in (raw.items() if isinstance(raw, dict) else []):
            steps = [LessonStep(**s) for s in (v.get("steps") or []) if isinstance(s, dict)]
            out[_norm_key(k)] = Lesson(name=str(v.get("name") or k), steps=steps, updated_at=float(v.get("updated_at") or 0))
        return out
    except Exception:
        return {}


def save_lessons(lessons: dict[str, Lesson], store_path: Path | None = None) -> None:
    path = Path(store_path or _DEFAULT_STORE)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {k: {"name": v.name, "updated_at": v.updated_at, "steps": [asdict(s) for s in v.steps]} for k, v in lessons.items()}
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def upsert_lesson(lesson: Lesson, store_path: Path | None = None) -> None:
    data = load_lessons(store_path)
    data[_norm_key(lesson.name)] = lesson
    save_lessons(data, store_path)


def delete_lesson(name: str, store_path: Path | None = None) -> bool:
    data = load_lessons(store_path)
    key = _norm_key(name)
    if key not in data:
        return False
    del data[key]
    save_lessons(data, store_path)
    return True


def resolve_step(step: LessonStep, live_elements: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, int, str]:
    """Match a recorded lesson step against live UI elements using 6-tier matching."""
    return control_matcher.find_control(
        live_elements,
        label=step.label,
        auto_id=step.auto_id,
        near=step.near,
        intent="type" if step.cmd == "type" else "click",
    )
