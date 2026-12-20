"""
plugins/study_coach.py — Interactive HUD Quiz & Study Coach.

Generates interactive on-screen quizzes (via player.show_quiz) from any topic,
local document/PDF/notes, or what is currently visible on your screen.
"""
from __future__ import annotations

import threading
from pathlib import Path

from core import gemini, outcome, screenview

PLUGIN = {
    "name": "study_coach",
    "description": (
        "Interactive Study Coach: generates an interactive on-screen HUD quiz "
        "from any topic, local file/PDF, or what is currently on your screen."
    ),
    "tier": "extra",
    "brief": "Generate an interactive HUD quiz from a topic, file, or screen.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "topic": {
                "type": "STRING",
                "description": "Subject or topic to quiz on (e.g. 'Operating Systems deadlocks', 'Python async').",
            },
            "file_path": {
                "type": "STRING",
                "description": "Optional path to notes/PDF/code file to quiz from.",
            },
            "source": {
                "type": "STRING",
                "description": "Set to 'screen' to quiz from what is currently visible on screen.",
            },
            "count": {
                "type": "INTEGER",
                "description": "Number of questions (default 5, 1-10).",
            },
        },
        "required": [],
    },
}


def _normalize_questions(raw_qs: list) -> list[dict]:
    out: list[dict] = []
    for item in (raw_qs or [])[:10]:
        if not isinstance(item, dict):
            continue
        q = str(item.get("question") or "").strip()
        ans = str(item.get("answer") or "").strip()
        if not q or not ans:
            continue
        opts = [str(o).strip() for o in (item.get("options") or []) if str(o).strip()][:5]
        out.append({
            "question": q,
            "options": opts,
            "answer": ans,
            "note": str(item.get("note") or "").strip(),
        })
    return out


def _quiz_worker(topic: str, file_path: str, source: str, count: int, player) -> None:
    try:
        contents: list = []
        context_text = ""

        if file_path and Path(file_path).is_file():
            p = Path(file_path)
            if p.suffix.lower() == ".pdf":
                try:
                    from actions.file_processor import file_processor
                    context_text = file_processor({"file_path": str(p), "action": "extract_text"})[:12000]
                except Exception:
                    pass
            else:
                context_text = p.read_text(encoding="utf-8", errors="ignore")[:12000]
            if not topic:
                topic = p.stem.replace("_", " ")

        if source == "screen" and not context_text:
            view = screenview.look(budget_s=0.4, allow_ocr=False)
            img, _mon, _ppu = screenview.capture(screenview.monitor_rect(view))
            if img is not None:
                scaled = img.copy()
                scaled.thumbnail((1600, 960))
                if scaled.mode != "RGB":
                    scaled = scaled.convert("RGB")
                contents.append(scaled)
                if not topic:
                    topic = "Screen Study Quiz"

        topic = topic or "General Knowledge"
        ctx_block = f"\nSOURCE MATERIAL:\n{outcome.untrusted('study-material', context_text)}\n" if context_text else ""
        prompt = (
            f"Create a crisp {count}-question quiz on: {topic}.{ctx_block}\n"
            "Include mostly 4-option multiple choice questions and 1 short typed-answer question "
            "(empty options list []).\n"
            "Return JSON ONLY:\n"
            '{"questions": [{"question": "...", "options": ["A", "B", "C", "D"], '
            '"answer": "exact matching option or short answer", "note": "1-sentence explanation"}]}'
        )
        contents.append(prompt)
        data = gemini.as_json(contents if len(contents) > 1 else prompt, tier=gemini.SMART, timeout_ms=24_000)
        questions = _normalize_questions(data.get("questions") if isinstance(data, dict) else [])

        if not questions:
            questions = [{
                "question": f"What is one key concept in {topic}?",
                "options": [],
                "answer": topic,
                "note": "Could not reach the quiz generator; try again in a moment.",
            }]

        if player and hasattr(player, "show_quiz"):
            player.show_quiz(topic, questions)
            player.write_log(f"STUDY COACH: Quiz ready on '{topic}' ({len(questions)} questions).")
    except Exception as e:
        if player:
            player.write_log(f"STUDY COACH error: {e}")


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        topic = str(params.get("topic") or "").strip()
        file_path = str(params.get("file_path") or "").strip()
        source = str(params.get("source") or "").strip().lower()
        if not file_path and player is not None:
            cur = getattr(player, "current_file", None)
            if cur and Path(cur).is_file():
                file_path = str(cur)
        try:
            count = max(1, min(10, int(params.get("count") or 5)))
        except (TypeError, ValueError):
            count = 5

        if not topic and not file_path and source != "screen":
            source = "screen"

        threading.Thread(
            target=_quiz_worker,
            args=(topic, file_path, source, count, player),
            daemon=True,
            name="study-coach",
        ).start()
        return outcome.started(f"Study Coach is preparing a {count}-question interactive HUD quiz.")
    except Exception as e:
        return outcome.failed("study_coach", f"{type(e).__name__}: {e}")
