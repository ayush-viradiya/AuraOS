"""
plugins/living_hud.py — Mood-Reactive Living HUD Engine.

Dynamically recolors the entire HUD, 3D Reactor Core, and Avatar in real time
based on system load, security alerts, or explicit mood commands (calm, focus,
success, alert, stealth, reset) without overwriting your saved config color.
"""
from __future__ import annotations

import threading

import psutil

from core import outcome

MOOD_COLORS: dict[str, str] = {
    "calm": "#00d4ff",
    "focus": "#ffb020",
    "success": "#00e676",
    "alert": "#ff3355",
    "stealth": "#7c5cff",
}

PLUGIN = {
    "name": "living_hud",
    "description": (
        "Mood-Reactive Living HUD: shifts the HUD, 3D Reactor Core, and Avatar "
        "colors by mood (calm, focus, success, alert, stealth, reset) or runs "
        "automatic reactive mode (auto_on, auto_off, status)."
    ),
    "tier": "extra",
    "brief": "Change or automate HUD mood colors (set_mood, auto_on, auto_off, status).",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: set_mood, auto_on, auto_off, status",
            },
            "mood": {
                "type": "STRING",
                "description": "For set_mood: calm, focus, success, alert, stealth, or reset.",
            },
        },
        "required": ["action"],
    },
}

_LOCK = threading.Lock()
_STATE: dict = {
    "auto": False,
    "stop_event": None,
    "thread": None,
    "current_mood": "default",
}


def _saved_default_color() -> str:
    try:
        from memory.config_manager import get_ui_color
        return str(get_ui_color() or "#00d4ff")
    except Exception:
        return "#00d4ff"


def _apply_mood(mood: str, player) -> str:
    m = str(mood or "reset").strip().lower()
    if m == "reset":
        hx = _saved_default_color()
        label = "default"
    elif m in MOOD_COLORS:
        hx = MOOD_COLORS[m]
        label = m
    else:
        return outcome.failed("living_hud", f"unknown mood '{mood}' (use calm, focus, success, alert, stealth, or reset)")

    with _LOCK:
        _STATE["current_mood"] = label
    if player and hasattr(player, "set_hud_mood_color"):
        player.set_hud_mood_color(hx)
    return outcome.done(f"HUD mood set to {label} ({hx}).")


def _auto_loop(player, stop_event: threading.Event) -> None:
    last_mood = ""
    try:
        while not stop_event.is_set():
            mood = "reset"
            try:
                from plugins import sentry_mode
                if getattr(sentry_mode, "_STATE", {}).get("sentry_locked"):
                    mood = "alert"
            except Exception:
                pass

            if mood == "reset":
                try:
                    cpu = psutil.cpu_percent(interval=0.2)
                    ram = psutil.virtual_memory().percent
                    if cpu >= 85.0 or ram >= 90.0:
                        mood = "alert"
                    elif cpu >= 60.0 or ram >= 78.0:
                        mood = "focus"
                except Exception:
                    pass

            if mood != last_mood:
                last_mood = mood
                _apply_mood(mood, player)

            if stop_event.wait(4.0):
                break
    finally:
        with _LOCK:
            if _STATE.get("stop_event") is stop_event:
                _STATE["auto"] = False
                _STATE["stop_event"] = None
                _STATE["thread"] = None


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "status").strip().lower()

        if action == "status":
            with _LOCK:
                return f"Living HUD: mood={_STATE['current_mood']}, auto={'on' if _STATE['auto'] else 'off'}."

        if action == "set_mood":
            return _apply_mood(str(params.get("mood") or "calm"), player)

        if action == "auto_on":
            with _LOCK:
                old = _STATE.get("stop_event")
                if old is not None:
                    old.set()
                ev = threading.Event()
                t = threading.Thread(target=_auto_loop, args=(player, ev), daemon=True, name="living-hud")
                _STATE.update({"auto": True, "stop_event": ev, "thread": t})
            t.start()
            return outcome.started("Living HUD reactive mode enabled—colors will shift with system load and alerts.")

        if action == "auto_off":
            with _LOCK:
                ev = _STATE.get("stop_event")
                _STATE["auto"] = False
                _STATE["stop_event"] = None
            if ev is not None:
                ev.set()
            _apply_mood("reset", player)
            return outcome.done("Living HUD reactive mode disabled; restored default color.")

        return outcome.failed("living_hud", f"unknown action '{action}'")
    except Exception as e:
        return outcome.failed("living_hud", f"{type(e).__name__}: {e}")
