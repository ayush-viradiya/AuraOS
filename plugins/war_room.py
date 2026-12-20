"""
plugins/war_room.py — Multi-Agent "War Room" Debate Council.

Spawns 3 distinct AI perspectives in parallel (Architect, Red-Team Skeptic,
and Pragmatist) to debate a hard decision, then synthesizes a clear Verdict,
Risk Matrix, and Next Steps on the HUD.
"""
from __future__ import annotations

import re
import threading
from datetime import datetime
from pathlib import Path

from core import gemini, outcome

_BASE_DIR = Path(__file__).resolve().parent.parent
_REPORTS_DIR = _BASE_DIR / "reports"

PLUGIN = {
    "name": "war_room",
    "description": (
        "Multi-Agent War Room Debate: spawns 3 parallel experts (Architect, "
        "Red-Team Skeptic, Pragmatist) to debate any hard decision, then "
        "delivers a synthesized verdict and risk matrix on the HUD."
    ),
    "tier": "extra",
    "brief": "Run a 3-agent War Room debate on any hard decision.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "topic": {
                "type": "STRING",
                "description": "The decision, trade-off, architecture, or dilemma to debate.",
            },
            "context": {
                "type": "STRING",
                "description": "Optional constraints, budget, timeline, or background.",
            },
        },
        "required": ["topic"],
    },
}

_PERSONAS: tuple[tuple[str, str], ...] = (
    (
        "Architect",
        "You are the Systems Architect in a War Room. Focus on long-term scalability, "
        "clean design, leverage, and structural upside. Be concrete and concise (4-6 bullets).",
    ),
    (
        "Red-Team Skeptic",
        "You are the Red-Team Skeptic in a War Room. Ruthlessly attack assumptions, "
        "hidden costs, failure modes, and worst-case risks. Be concrete and concise (4-6 bullets).",
    ),
    (
        "Pragmatist",
        "You are the Execution Pragmatist in a War Room. Focus on speed to ship, "
        "effort-to-impact ratio, and what works this week with minimal risk. Be concrete (4-6 bullets).",
    ),
)


def _slug(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "-", str(text or "").lower()).strip("-")
    return s[:40] or "debate"


def _run_debate(topic: str, context: str, player) -> None:
    try:
        results: dict[str, str] = {}
        threads: list[threading.Thread] = []
        ctx_block = f"\nCONTEXT: {context}" if context else ""

        def _ask(role: str, sys_prompt: str) -> None:
            prompt = f"{sys_prompt}\n\nDECISION TOPIC: {topic}{ctx_block}"
            ans = gemini.text(prompt, tier=gemini.SMART, timeout_ms=22_000)
            results[role] = ans or f"({role} did not respond in time.)"

        for role, sp in _PERSONAS:
            t = threading.Thread(target=_ask, args=(role, sp), daemon=True)
            t.start()
            threads.append(t)
        for t in threads:
            t.join(timeout=24.0)

        synth_prompt = (
            "You are the War Room Moderator. Synthesize these three expert briefs into a "
            "decisive Markdown report with: Executive Verdict (first 2 sentences), "
            "Comparison/Risk Matrix, and 3 Concrete Next Steps.\n\n"
            f"TOPIC: {topic}{ctx_block}\n\n"
            + "\n\n".join(f"### {role}\n{results.get(role, '')}" for role, _ in _PERSONAS)
        )
        verdict = gemini.text(synth_prompt, tier=gemini.SMART, timeout_ms=24_000)
        if not verdict:
            verdict = "\n\n".join(f"## {role}\n{results.get(role, '')}" for role, _ in _PERSONAS)

        _REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        out = _REPORTS_DIR / f"war-room-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{_slug(topic)}.md"
        out.write_text(f"# War Room: {topic}\n\n{verdict}\n", encoding="utf-8")

        if player:
            player.show_content(f"War Room: {topic[:45]}", verdict)
            player.write_log(f"WAR ROOM: Verdict ready for '{topic}' ({out.name}).")
    except Exception as e:
        if player:
            player.write_log(f"WAR ROOM error: {e}")


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        topic = str(params.get("topic") or "").strip()
        if not topic:
            return outcome.failed("war_room", "provide a topic or decision to debate")
        context = str(params.get("context") or "").strip()
        threading.Thread(
            target=_run_debate,
            args=(topic, context, player),
            daemon=True,
            name="war-room",
        ).start()
        return outcome.started(
            f"War Room convened for '{topic}'. Architect, Red-Team Skeptic, and Pragmatist are debating now."
        )
    except Exception as e:
        return outcome.failed("war_room", f"{type(e).__name__}: {e}")
