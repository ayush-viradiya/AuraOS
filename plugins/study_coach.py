"""
plugins/study_coach.py — Interactive HUD Quiz & Study Coach.

Generates interactive on-screen quizzes (via player.show_quiz) from any topic,
local document/PDF/notes, or what is currently visible on your screen.
"""
from __future__ import annotations

import re
import threading
from pathlib import Path

from core import adaptive, gemini, outcome, screenview

PLUGIN = {
    "name": "study_coach",
    "description": (
        "Interactive Study Coach: generates an interactive on-screen HUD quiz "
        "from any topic, local file/PDF, or what is currently on your screen. "
        "Use progress to check scores and retry to practice missed choices from the latest quiz."
    ),
    "tier": "extra",
    "brief": "Generate an interactive HUD quiz from a topic, file, or screen.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "quiz (default), progress, retry (missed choices), clear (forget quiz).",
            },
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
                "description": "Set to 'screen' to quiz from your screen, or 'academy' to quiz from Autonomous Academy learnings.",
            },
            "count": {
                "type": "INTEGER",
                "description": "Number of questions (default 5, 1-10).",
            },
        },
        "required": [],
    },
}


_LOCK = threading.Lock()
_latest = None


def _key(text):
    return " ".join(str(text).casefold().split())


def _grade(question, given):
    """Only mark unambiguous choices. Leave free responses for review."""
    opts = [_key(o) for o in question.get("options", [])]
    answer = _key(question["answer"])
    if not opts or len(set(opts)) != len(opts) or _key(given) not in opts:
        return None
    if answer not in opts:
        if re.fullmatch(r"[a-e][.)]?", answer):
            index = ord(answer[0]) - ord("a")
            if index >= len(opts):
                return None
            answer = opts[index]
        else:
            choices = [o for o in opts if re.sub(r"^[a-e][.)]\s*", "", o) == answer]
            if len(choices) != 1:
                return None
            answer = choices[0]
    return _key(given) == answer


def _show_round(player, state, indices):
    questions = [dict(state["questions"][i], _index=i) for i in indices]

    def mark(question, given):
        verdict = _grade(question, given)
        with _LOCK:
            if _latest is state:
                state["scores"][question["_index"]] = verdict
        return verdict

    player.show_quiz(state["topic"], questions, grade=mark)


def _begin(topic, questions, player):
    global _latest
    state = {"topic": topic, "questions": questions, "scores": {}}
    with _LOCK:
        previous, _latest = _latest, state
    try:
        _show_round(player, state, range(len(questions)))
    except Exception:
        with _LOCK:
            if _latest is state:
                _latest = previous
        raise


def _review(action, player):
    global _latest
    with _LOCK:
        state = _latest
        if action == "clear":
            _latest = None
            return outcome.done("study_coach", practice_history_cleared=True)
        if not state:
            return outcome.failed("study_coach", "No quiz in this session.")
        scores = dict(state["scores"])
    missed = [i for i, verdict in scores.items() if verdict is False]
    if action == "progress":
        return outcome.done("study_coach", total=len(state["questions"]), answered=len(scores),
                            correct=sum(v is True for v in scores.values()), missed=len(missed),
                            needs_review=sum(v is None for v in scores.values()))
    if not missed:
        return outcome.done("study_coach", missed=0, message="No marked mistakes to retry.")
    if player is None:
        return outcome.failed("study_coach", "Open the desktop HUD to practice.")
    _show_round(player, state, missed)
    return outcome.started("study_coach", practice_questions=len(missed))


def _normalize_questions(raw_qs: list) -> list[dict]:
    out: list[dict] = []
    for item in (raw_qs or [])[:10]:
        if not isinstance(item, dict):
            continue
        q = str(item.get("question") or "").strip()
        ans = str(item.get("answer") or "").strip()
        if not q or not ans:
            continue
        options = item.get("options") or []
        if not isinstance(options, list):
            continue
        opts = [str(o).strip() for o in options if str(o).strip()][:5]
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

        if source == "academy" and not context_text:
            try:
                from core import autonomous_academy as acad
                context_text = acad.export_lessons_text(limit=4)
            except Exception:
                context_text = ""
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
        style = adaptive.style_prompt()
        if style:
            prompt += "\nFor the explanations in the note fields only: " + style
        contents.append(prompt)
        data = gemini.as_json(contents if len(contents) > 1 else prompt, tier=gemini.SMART, timeout_ms=24_000)
        questions = _normalize_questions(data.get("questions") if isinstance(data, dict) else [])

        if not questions:
            player.write_log("Study Coach could not generate questions. Your previous practice set is unchanged.")
            return

        questions = questions[:count]
        _begin(topic, questions, player)
        player.write_log(f"STUDY COACH: Quiz ready on '{topic}' ({len(questions)} questions).")
    except Exception as e:
        if player:
            player.write_log(f"STUDY COACH error: {e}")


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "quiz").strip().lower()
        if action in ("progress", "retry", "clear"):
            return _review(action, player)
        if action != "quiz":
            return outcome.failed("study_coach", "Unknown study action.")
        if player is None or not hasattr(player, "show_quiz"):
            return outcome.failed("study_coach", "Open the desktop HUD to take a quiz.")
        topic = str(params.get("topic") or "").strip()
        file_path = str(params.get("file_path") or "").strip()
        source = str(params.get("source") or "").strip().lower()
        if not file_path and not topic and source not in ("screen", "academy") and player is not None:
            cur = getattr(player, "current_file", None)
            if cur and Path(cur).is_file():
                file_path = str(cur)
        try:
            count = max(1, min(10, int(params.get("count") or 5)))
        except (TypeError, ValueError):
            count = 5

        if not topic and not file_path and source not in ("screen", "academy"):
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
