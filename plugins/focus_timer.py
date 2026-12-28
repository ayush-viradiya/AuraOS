"""
plugins/focus_timer.py — Pomodoro & Deep Work Focus Timer for JARVIS.

Runs a non-blocking countdown timer on a background thread and logs completed
focus sessions to memory/focus_stats.json.
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime
from pathlib import Path

from core import outcome

PLUGIN = {
    "name": "focus_timer",
    "description": (
        "Start, check, or stop a Pomodoro / deep-work focus timer and track completed sessions."
    ),
    "tier": "extra",
    "brief": "Start, check, or stop a focus/Pomodoro timer.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: start, status, stop, stats",
            },
            "minutes": {
                "type": "INTEGER",
                "description": "Duration in minutes (default 25)",
            },
            "label": {
                "type": "STRING",
                "description": "What you are focusing on (optional)",
            },
        },
        "required": ["action"],
    },
}

_STATS_FILE = Path(__file__).resolve().parent.parent / "memory" / "focus_stats.json"
_LOCK = threading.Lock()
_STOP = threading.Event()
_STATE = {"running": False, "label": "", "end_ts": 0.0, "minutes": 25}


def _record_session(minutes: int, label: str) -> None:
    _STATS_FILE.parent.mkdir(parents=True, exist_ok=True)
    data = []
    if _STATS_FILE.is_file():
        try:
            data = json.loads(_STATS_FILE.read_text(encoding="utf-8"))
        except Exception:
            data = []
    data.append({
        "finished_at": datetime.now().isoformat(timespec="seconds"),
        "minutes": minutes,
        "label": label or "Focus",
    })
    _STATS_FILE.write_text(json.dumps(data[-200:], indent=2), encoding="utf-8")


def _break_advice() -> str:
    """Weather & AQI-aware break coach powered by live_location."""
    try:
        from core import live_location as ll
        snap = ll._load_cached_snapshot()
        w = (snap.get("weather") or {}) if snap.get("ok") else {}
        if not w:
            return "Stand up, stretch, and hydrate for 5 minutes."
        aqi = w.get("aqi")
        precip = float(w.get("precip_mm") or 0.0)
        temp = w.get("temp_c")
        if aqi is not None and aqi >= 150:
            return f"AQI is high ({aqi}) — take your 5-minute break indoors, stretch, and drink water."
        if precip > 0.2:
            return "It's raining outside — take an indoor stretch and coffee break."
        if temp is not None and temp >= 38:
            return f"It's very hot ({temp:.0f}°C) — rest indoors and hydrate."
        if aqi is not None and aqi <= 75:
            return f"Weather is clear and AQI is good ({aqi}) — great time for a quick 5-minute walk outside!"
        return f"It's {temp:.0f}°C outside ({w.get('condition', '').lower()}) — stretch your eyes and grab some water."
    except Exception:
        return "Stand up, stretch, and hydrate for 5 minutes."


def _timer_worker(minutes: int, label: str, player=None) -> None:
    while not _STOP.is_set():
        with _LOCK:
            rem = _STATE["end_ts"] - time.monotonic()
        if rem <= 0:
            with _LOCK:
                _STATE["running"] = False
            _record_session(minutes, label)
            advice = _break_advice()
            try:
                from core import inputlock
                inputlock.speak(
                    f"Your {minutes}-minute focus timer for {label or 'Focus'} is complete. {advice}"
                )
            except Exception:
                pass
            if player:
                try:
                    player.write_log(f"Focus Timer: {minutes}m '{label or 'Focus'}' done — {advice}")
                    player.show_content("FOCUS COMPLETE", f"Completed {minutes} minutes on: {label or 'Focus'}\n\nBreak Coach: {advice}")
                except Exception:
                    pass
            return
        time.sleep(min(1.0, max(0.1, rem)))


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        action = str((parameters or {}).get("action") or "status").strip().lower()

        if action == "stats":
            if not _STATS_FILE.is_file():
                return outcome.done("focus_timer", sessions=0, total_minutes=0)
            data = json.loads(_STATS_FILE.read_text(encoding="utf-8"))
            total = sum(int(x.get("minutes") or 0) for x in data)
            return outcome.done("focus_timer", sessions=len(data), total_minutes=total)

        with _LOCK:
            if action == "status":
                if not _STATE["running"]:
                    return outcome.done("focus_timer", running=False)
                rem_s = max(0, int(_STATE["end_ts"] - time.monotonic()))
                return outcome.done(
                    "focus_timer",
                    running=True,
                    label=_STATE["label"],
                    remaining=f"{rem_s // 60}m {rem_s % 60}s",
                )

            if action == "stop":
                _STOP.set()
                _STATE["running"] = False
                return outcome.done("focus_timer", action="stop", stopped=True)

            if action == "start":
                if _STATE["running"]:
                    rem_s = max(0, int(_STATE["end_ts"] - time.monotonic()))
                    return outcome.done("focus_timer", already_running=True, remaining=f"{rem_s // 60}m {rem_s % 60}s")
                minutes = max(1, min(180, int((parameters or {}).get("minutes") or 25)))
                label = str((parameters or {}).get("label") or "Deep Work").strip()
                _STOP.clear()
                _STATE.update({
                    "running": True,
                    "label": label,
                    "minutes": minutes,
                    "end_ts": time.monotonic() + minutes * 60,
                })
                threading.Thread(
                    target=_timer_worker, args=(minutes, label, player), daemon=True, name="focus-timer"
                ).start()
                if player:
                    try:
                        player.write_log(f"Focus Timer: Started {minutes}m for '{label}'.")
                    except Exception:
                        pass
                return outcome.started("focus_timer", minutes=minutes, label=label)

        return outcome.failed("focus_timer", f"unknown action '{action}'")
    except Exception as e:
        return outcome.failed("focus_timer", f"Focus Timer error: {e}")
