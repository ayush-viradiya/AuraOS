"""
plugins/ai_professor.py — Adaptive AI Professor with Spaced-Repetition Flashcards (Roadmap #10).

Local SQLite SM-2 flashcard & retention engine (`memory/professor.sqlite3`):
- add_card      : save a flashcard with optional source provenance
- generate_deck : create a source-grounded deck for any topic using `core.gemini.as_json`
- due           : list flashcards due for review right now
- review        : grade recall quality (1=again, 3=hard, 4=good, 5=easy) and reschedule via SM-2
- quiz          : launch an interactive on-screen HUD quiz from due cards (`player.show_quiz`)
- stats         : report total cards, due count, mastery %, and review accuracy
- delete_deck   : delete a deck cleanly (full learner data control)
"""
from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from core import gemini, outcome

PLUGIN = {
    "name": "ai_professor",
    "description": (
        "Adaptive AI Professor with SQLite SM-2 spaced-repetition flashcards and "
        "retention tracking. Actions: add_card, generate_deck, due, review, quiz, "
        "stats, delete_deck."
    ),
    "tier": "extra",
    "brief": "Adaptive flashcards, SM-2 spaced repetition, quizzes, and retention stats.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: add_card, generate_deck, due, review, quiz, stats, delete_deck",
            },
            "deck": {"type": "STRING", "description": "Subject/deck name (e.g. 'Python', 'Physics')."},
            "question": {"type": "STRING", "description": "Flashcard question (for add_card)."},
            "answer": {"type": "STRING", "description": "Flashcard answer (for add_card)."},
            "source": {"type": "STRING", "description": "Optional source/reference note."},
            "card_id": {"type": "INTEGER", "description": "Card ID (for review)."},
            "quality": {"type": "INTEGER", "description": "Recall grade 1-5 (1=forgot, 3=hard, 4=good, 5=easy)."},
            "count": {"type": "INTEGER", "description": "Number of cards to generate or quiz (default 4)."},
        },
        "required": ["action"],
    },
}

_BASE_DIR = Path(__file__).resolve().parent.parent
_DB_PATH = _BASE_DIR / "memory" / "professor.sqlite3"
_LOCK = threading.Lock()


def _connect() -> sqlite3.Connection:
    _DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(_DB_PATH), timeout=10.0)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS cards (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            deck TEXT NOT NULL,
            question TEXT NOT NULL,
            answer TEXT NOT NULL,
            source TEXT DEFAULT '',
            reps INTEGER DEFAULT 0,
            interval_days REAL DEFAULT 0,
            ease REAL DEFAULT 2.5,
            due_ts REAL NOT NULL,
            total_reviews INTEGER DEFAULT 0,
            correct_reviews INTEGER DEFAULT 0
        )
        """
    )
    return conn


def _sm2_update(reps: int, interval_days: float, ease: float, quality: int) -> tuple[int, float, float]:
    q = max(0, min(5, int(quality)))
    if q < 3:
        return 0, 1.0, max(1.3, ease - 0.2)
    if reps == 0:
        new_interval = 1.0
    elif reps == 1:
        new_interval = 6.0
    else:
        new_interval = round(interval_days * ease, 2)
    new_ease = max(1.3, round(ease + (0.1 - (5 - q) * (0.08 + (5 - q) * 0.02)), 3))
    return reps + 1, new_interval, new_ease


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "stats").strip().lower()
        deck = str(params.get("deck") or "General").strip()[:60]
        now = time.time()

        if action == "add_card":
            q = str(params.get("question") or "").strip()
            a = str(params.get("answer") or "").strip()
            src = str(params.get("source") or "").strip()[:160]
            if not q or not a:
                return outcome.ask("ai_professor", "both the flashcard question and answer")
            with _LOCK:
                conn = _connect()
                try:
                    cur = conn.execute(
                        "INSERT INTO cards (deck, question, answer, source, due_ts) VALUES (?, ?, ?, ?, ?)",
                        (deck, q, a, src, now),
                    )
                    cid = cur.lastrowid
                    conn.commit()
                finally:
                    conn.close()
            return outcome.done("ai_professor", card_id=cid, deck=deck, added=True)

        if action == "generate_deck":
            n = max(1, min(10, int(params.get("count") or 4)))
            prompt = (
                f"Create {n} concise, accurate study flashcards on '{deck}'.\n"
                'Return JSON ONLY as a list of objects: [{"question":"...","answer":"...","source":"core concept"}].'
            )
            data = gemini.as_json(prompt, tier=gemini.SMART)
            if not isinstance(data, list) or not data:
                data = [{"question": f"What is the core idea of {deck}?", "answer": "Summarize the main definition and one example.", "source": "scaffold"}]
            added = 0
            with _LOCK:
                conn = _connect()
                try:
                    for item in data[:n]:
                        if not isinstance(item, dict):
                            continue
                        qq = str(item.get("question") or "").strip()
                        aa = str(item.get("answer") or "").strip()
                        ss = str(item.get("source") or "").strip()[:160]
                        if qq and aa:
                            conn.execute(
                                "INSERT INTO cards (deck, question, answer, source, due_ts) VALUES (?, ?, ?, ?, ?)",
                                (deck, qq, aa, ss, now),
                            )
                            added += 1
                    conn.commit()
                finally:
                    conn.close()
            return outcome.done("ai_professor", deck=deck, generated=added)

        if action == "due":
            with _LOCK:
                conn = _connect()
                try:
                    rows = conn.execute(
                        "SELECT id, deck, question, answer, source FROM cards WHERE due_ts <= ? ORDER BY due_ts ASC LIMIT 12",
                        (now,),
                    ).fetchall()
                finally:
                    conn.close()
            cards = [{"id": r[0], "deck": r[1], "question": r[2], "answer": r[3], "source": r[4]} for r in rows]
            return outcome.done("ai_professor", due_count=len(cards), cards=cards)

        if action == "review":
            if params.get("card_id") is None:
                return outcome.failed("ai_professor", "card_id is required")
            cid = int(params["card_id"])
            quality = int(params.get("quality") or 4)
            with _LOCK:
                conn = _connect()
                try:
                    row = conn.execute(
                        "SELECT reps, interval_days, ease, total_reviews, correct_reviews FROM cards WHERE id = ?",
                        (cid,),
                    ).fetchone()
                    if not row:
                        return outcome.failed("ai_professor", f"Card {cid} not found.")
                    reps, interval_d, ease, tot, corr = row
                    n_reps, n_int, n_ease = _sm2_update(reps, interval_d, ease, quality)
                    n_tot = tot + 1
                    n_corr = corr + (1 if quality >= 3 else 0)
                    next_due = now + n_int * 86400.0
                    conn.execute(
                        "UPDATE cards SET reps=?, interval_days=?, ease=?, due_ts=?, total_reviews=?, correct_reviews=? WHERE id=?",
                        (n_reps, n_int, n_ease, next_due, n_tot, n_corr, cid),
                    )
                    conn.commit()
                finally:
                    conn.close()
            return outcome.done("ai_professor", card_id=cid, next_interval_days=n_int, ease=n_ease, reps=n_reps)

        if action == "quiz":
            lim = max(1, min(8, int(params.get("count") or 4)))
            with _LOCK:
                conn = _connect()
                try:
                    rows = conn.execute(
                        "SELECT question, answer, source FROM cards WHERE deck = ? ORDER BY due_ts ASC LIMIT ?",
                        (deck, lim),
                    ).fetchall()
                finally:
                    conn.close()
            if not rows:
                return outcome.failed("ai_professor", f"No cards found in deck '{deck}'. Run generate_deck or add_card first.")
            questions = [{"question": r[0], "options": [], "answer": r[1], "note": r[2]} for r in rows]
            if player and hasattr(player, "show_quiz"):
                player.show_quiz(deck, questions)
                return outcome.done("ai_professor", deck=deck, launched_quiz=len(questions))
            return outcome.done("ai_professor", deck=deck, questions=questions)

        if action == "delete_deck":
            with _LOCK:
                conn = _connect()
                try:
                    cur = conn.execute("DELETE FROM cards WHERE deck = ?", (deck,))
                    deleted = cur.rowcount
                    conn.commit()
                finally:
                    conn.close()
            return outcome.done("ai_professor", deck=deck, deleted_cards=deleted)

        # stats
        with _LOCK:
            conn = _connect()
            try:
                total, due_n, tot_rev, corr_rev, mastered = conn.execute(
                    """
                    SELECT COUNT(*),
                           SUM(CASE WHEN due_ts <= ? THEN 1 ELSE 0 END),
                           COALESCE(SUM(total_reviews), 0),
                           COALESCE(SUM(correct_reviews), 0),
                           SUM(CASE WHEN reps >= 2 THEN 1 ELSE 0 END)
                    FROM cards
                    """,
                    (now,),
                ).fetchone()
            finally:
                conn.close()
        acc = round((corr_rev / tot_rev) * 100.0, 1) if tot_rev else 0.0
        return outcome.done(
            "ai_professor",
            total_cards=total or 0,
            due_cards=due_n or 0,
            mastered_cards=mastered or 0,
            review_accuracy_pct=acc,
        )
    except Exception as e:
        return outcome.failed("ai_professor", str(e))
