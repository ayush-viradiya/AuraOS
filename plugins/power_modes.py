"""
plugins/power_modes.py — One-phrase Cross-Domain Power Modes for Aura OS.

Orchestrates Laptop + Android Phone + Telegram Bot + Hybrid Memory + Autopilot
+ 60fps Phone Mirror in a single voice command via `core.mission_control`:
- morning_mode : wake phone, check notifications & bridge status, brief in HUD + voice
- study_mode   : silence phone ring, lower media to 30%, arm Autopilot
- away_mode    : arm Autopilot with Telegram alerts, watch phone notifications, send status to Telegram
- night_mode   : dim phone volume to 20%, lock phone, send night summary to Telegram
- demo_mode    : open 60fps phone mirror + live bridge status + diagnostics
"""
from __future__ import annotations

from core import mission_control, outcome

PLUGIN = {
    "name": "power_modes",
    "description": (
        "Activate one-phrase cross-domain Aura OS modes combining Laptop, Android "
        "phone, Telegram bot, Autopilot, Phone Mirror, and Hybrid Memory. "
        "Modes: morning_mode, study_mode, away_mode, night_mode, demo_mode, list."
    ),
    "tier": "core",
    "brief": "One-phrase cross-domain modes (morning, study, away, night, demo).",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "mode": {
                "type": "STRING",
                "description": "One of: morning_mode, study_mode, away_mode, night_mode, demo_mode, list",
            },
        },
        "required": ["mode"],
    },
}

_MODES: dict[str, tuple[str, list[dict]]] = {
    "morning_mode": (
        "Morning Briefing Mode",
        [
            {"kind": "phone_op", "title": "Check Android status", "args": {"action": "status"}},
            {"kind": "phone_op", "title": "Check phone notifications", "args": {"action": "notifications"}},
            {"kind": "memory_search", "title": "Recall recent focus", "args": {"query": "project", "limit": 3}},
        ],
    ),
    "study_mode": (
        "Study Focus Mode",
        [
            {"kind": "phone_op", "title": "Silence phone ring", "args": {"action": "set_volume", "level": 0, "stream": "ring"}},
            {"kind": "phone_op", "title": "Set phone media to 30%", "args": {"action": "set_volume", "level": 30, "stream": "music"}},
            {"kind": "note", "title": "Focus Mode ready", "args": {"text": "Phone silenced for deep study."}},
        ],
    ),
    "away_mode": (
        "Away Protection Mode",
        [
            {"kind": "phone_op", "title": "Check phone battery & state", "args": {"action": "status"}},
            {"kind": "phone_op", "title": "Watch phone notifications", "args": {"action": "watch_notifications"}},
            {"kind": "telegram", "title": "Notify Telegram bot", "args": {"text": "Aura OS Away Mode is active. Monitoring phone & laptop."}},
        ],
    ),
    "night_mode": (
        "Night Wind-Down Mode",
        [
            {"kind": "phone_op", "title": "Lower phone media to 20%", "args": {"action": "set_volume", "level": 20, "stream": "music"}},
            {"kind": "phone_op", "title": "Lock phone screen", "args": {"action": "key", "key": "sleep"}},
            {"kind": "telegram", "title": "Send night status", "args": {"text": "Aura OS Night Mode enabled. Phone volume set to 20% and screen locked."}},
        ],
    ),
    "demo_mode": (
        "Aura Live Demo Mode",
        [
            {"kind": "phone_op", "title": "Check Android bridge", "args": {"action": "status"}},
            {"kind": "phone_op", "title": "Launch 60 FPS phone mirror", "args": {"action": "mirror"}},
        ],
    ),
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        raw = str((parameters or {}).get("mode") or "list").strip().lower().replace(" ", "_")
        if raw in ("list", "help", ""):
            return outcome.done("power_modes", modes=list(_MODES.keys()))

        # Accept short forms like "study", "night", "away", "morning", "demo".
        key = raw if raw in _MODES else f"{raw}_mode"
        if key not in _MODES:
            return outcome.failed("power_modes", f"Unknown mode '{raw}'. Available: {', '.join(_MODES.keys())}")

        title, steps = _MODES[key]
        if key in ("study_mode", "away_mode"):
            try:
                from plugins import autopilot
                autopilot.run({"action": "start", "telegram_alerts": (key == "away_mode")}, player=player)
            except Exception:
                pass

        m = mission_control.start_mission(title, steps, player=player)
        return outcome.started("power_modes", mode=key, mission_id=m["id"], title=title)
    except Exception as e:
        return outcome.failed("power_modes", str(e))
