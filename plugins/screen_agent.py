"""
plugins/screen_agent.py — Autonomous vision-guided screen agent for JARVIS.

Takes a high-level UI goal (e.g. 'click the Export button', 'scroll down and find Settings'),
captures the screen, asks core.gemini vision for the next safe UI step, and executes
guarded clicks/typing via core.screenact (never touching JARVIS's own window).
"""
from __future__ import annotations

import threading

from core import gemini, outcome, screenact

PLUGIN = {
    "name": "screen_agent",
    "description": (
        "Visual-only UI fallback when no direct tool exists: inspects the current screen "
        "to click an unnamed visual icon or navigate an unfamiliar dialog. "
        "NEVER use this to open apps (use open_app), type text (use computer_settings), "
        "or snap/resize/minimize/close windows (use window_control)."
    ),
    "tier": "extra",
    "brief": "Visual fallback to click an unnamed element on screen.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "goal": {
                "type": "STRING",
                "description": "What to accomplish on the current screen",
            },
            "max_steps": {
                "type": "INTEGER",
                "description": "Max UI steps to take (default 3, max 6)",
            },
        },
        "required": ["goal"],
    },
}


def _run_goal(goal: str, max_steps: int, player=None) -> None:
    try:
        from actions.screen_processor import _capture_screen

        for step in range(1, max_steps + 1):
            img = _capture_screen()
            if img is None:
                if player:
                    player.write_log("Screen Agent: Screen capture failed.")
                return
            if isinstance(img, (bytes, bytearray)):
                import io
                from PIL import Image
                img = Image.open(io.BytesIO(img))
            prompt = (
                f"You are a desktop UI agent. Goal: {goal}\n"
                f"Step {step}/{max_steps}. Return JSON ONLY with one of:\n"
                '{"action": "click", "target": "exact visible button/link text", "reason": "..."}\n'
                '{"action": "type", "text": "...", "reason": "..."}\n'
                '{"action": "done", "summary": "..."}'
            )
            plan = gemini.as_json([img, prompt], tier=gemini.SMART)
            if not isinstance(plan, dict):
                if player:
                    player.write_log("Screen Agent: Could not plan next step.")
                return
            act = str(plan.get("action") or "").lower()
            if act == "done":
                if player:
                    player.write_log(f"Screen Agent: {plan.get('summary') or 'Goal completed.'}")
                return
            if act == "click":
                target = str(plan.get("target") or "").strip()
                if target and hasattr(screenact, "click_label"):
                    res = screenact.click_label(target)
                    if player:
                        player.write_log(f"Screen Agent [{step}]: click '{target}' -> {getattr(res, 'detail', res)}")
            elif act == "type":
                text = str(plan.get("text") or "")
                if text and hasattr(screenact, "type_text"):
                    screenact.type_text(text)
                    if player:
                        player.write_log(f"Screen Agent [{step}]: typed text.")
    except Exception as e:
        if player:
            try:
                player.write_log(f"Screen Agent error: {e}")
            except Exception:
                pass


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        goal = str((parameters or {}).get("goal") or "").strip()
        if not goal:
            return outcome.ask("screen_agent", "what you want me to do on the screen")
        max_steps = max(1, min(6, int((parameters or {}).get("max_steps") or 3)))
        threading.Thread(target=_run_goal, args=(goal, max_steps, player), daemon=True, name="screen-agent").start()
        return outcome.started("screen_agent", goal=goal, max_steps=max_steps)
    except Exception as e:
        return outcome.failed("screen_agent", f"Screen Agent error: {e}")
