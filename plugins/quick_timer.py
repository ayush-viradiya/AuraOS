"""Countdown timer plugin for Aura OS (upgraded from Skill Lab proposal)."""
from __future__ import annotations

import threading
import time

from core import outcome

PLUGIN = {
    "name": "quick_timer",
    "description": (
        "Start, check, list, or cancel named countdown timers with live completion "
        "alerts on the HUD and voice. Actions: start, status, list, cancel."
    ),
    "tier": "extra",
    "brief": "Named countdown timers with live alerts (start, status, list, cancel).",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: start, status, list, cancel",
            },
            "name": {
                "type": "STRING",
                "description": "Timer name (e.g. 'tea', 'break').",
            },
            "duration": {
                "type": "INTEGER",
                "description": "Duration in seconds (for start).",
            },
        },
        "required": ["action"],
    },
}

_LOCK = threading.Lock()
_TIMERS: dict[str, tuple[float, threading.Timer]] = {}


def _on_expire(name: str, player=None) -> None:
    with _LOCK:
        _TIMERS.pop(name, None)
    if player:
        try:
            player.write_log(f"[QuickTimer] '{name}' completed!")
        except Exception:
            pass
        if hasattr(player, "request_say"):
            try:
                player.request_say(f"Tell the user briefly that the '{name}' timer is done.")
            except Exception:
                pass


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "list").strip().lower()
        name = str(params.get("name") or "default").strip()[:48]
        now = time.time()

        if action == "list":
            with _LOCK:
                items = [
                    {"name": k, "remaining_seconds": max(0, int(end - now))}
                    for k, (end, _tmr) in _TIMERS.items()
                ]
            return outcome.done("quick_timer", count=len(items), timers=items)

        if action == "start":
            dur = int(params.get("duration") or 0)
            if dur <= 0:
                return outcome.failed("quick_timer", "Provide a positive duration in seconds.")
            with _LOCK:
                old = _TIMERS.pop(name, None)
                if old:
                    old[1].cancel()
                tmr = threading.Timer(dur, _on_expire, args=(name, player))
                tmr.daemon = True
                _TIMERS[name] = (now + dur, tmr)
                tmr.start()
            return outcome.done("quick_timer", name=name, duration_seconds=dur, active=True)

        if action == "status":
            with _LOCK:
                entry = _TIMERS.get(name)
            if not entry:
                return outcome.failed("quick_timer", f"No active timer named '{name}'.")
            rem = max(0, int(entry[0] - now))
            return outcome.done("quick_timer", name=name, remaining_seconds=rem, active=rem > 0)

        if action == "cancel":
            with _LOCK:
                entry = _TIMERS.pop(name, None)
            if not entry:
                return outcome.failed("quick_timer", f"No active timer named '{name}'.")
            entry[1].cancel()
            return outcome.done("quick_timer", name=name, canceled=True)

        return outcome.failed("quick_timer", f"Unknown action: {action}")
    except Exception as e:
        return outcome.failed("quick_timer", str(e))
