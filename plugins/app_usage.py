"""
plugins/app_usage.py — Privacy-first local Focus & App Usage Tracker for Aura OS.

Inspired by OpenUltron's `app_tracker.py`:
- Polls the active foreground app every 5 seconds on Windows.
- Skips tracking whenever the user has been idle >= 120 seconds.
- Stores **ONLY** friendly app names and seconds per day in
  `memory/app_usage.sqlite3` — NEVER stores window titles, URLs, or text!
"""
from __future__ import annotations

import ctypes
import datetime
import sqlite3
import sys
import threading
import time
from pathlib import Path

from core import outcome

_DB_PATH = Path(__file__).resolve().parent.parent / "memory" / "app_usage.sqlite3"
_POLL_S = 5.0
_IDLE_LIMIT_S = 120.0
_LOCK = threading.Lock()
_STATE = {"running": False, "stop": None, "thread": None}

PLUGIN = {
    "name": "app_usage",
    "description": (
        "Privacy-first local Focus & App Usage tracker. Records ONLY friendly app "
        "names and active minutes per day (skips idle time, NEVER stores window "
        "titles or URLs). Actions: start, stop, today, status, clear."
    ),
    "tier": "extra",
    "brief": "Track daily active minutes per app privately (no window titles stored).",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: start, stop, today, status, clear",
            },
        },
    },
}


def _connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = Path(db_path or _DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS usage (
            day TEXT NOT NULL,
            app TEXT NOT NULL,
            seconds REAL NOT NULL DEFAULT 0,
            PRIMARY KEY (day, app)
        )
        """
    )
    return conn


def _idle_seconds() -> float:
    if sys.platform != "win32":
        return 0.0
    try:
        class _LII(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
        lii = _LII()
        lii.cbSize = ctypes.sizeof(_LII)
        if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
            millis = ctypes.windll.kernel32.GetTickCount() - lii.dwTime
            return max(0.0, millis / 1000.0)
    except Exception:
        pass
    return 0.0


def _active_app_name() -> str:
    """Return ONLY the friendly process/app name — NEVER the window title."""
    if sys.platform != "win32":
        return ""
    try:
        import psutil
        import win32gui
        import win32process
        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return ""
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        if not pid:
            return ""
        exe = psutil.Process(pid).name()
        raw = exe[:-4] if exe.lower().endswith(".exe") else exe
        try:
            from core import windows_sense
            return windows_sense.canonical_app_name(raw)
        except Exception:
            return raw
    except Exception:
        return ""


def record_seconds(app: str, seconds: float, day: str = "", db_path: Path | None = None) -> None:
    clean = str(app or "").strip()
    if not clean or seconds <= 0:
        return
    d = day or datetime.date.today().isoformat()
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO usage (day, app, seconds) VALUES (?, ?, ?)
            ON CONFLICT(day, app) DO UPDATE SET seconds = usage.seconds + excluded.seconds
            """,
            (d, clean, float(seconds)),
        )


def get_day_summary(day: str = "", limit: int = 12, db_path: Path | None = None) -> list[dict]:
    d = day or datetime.date.today().isoformat()
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT app, seconds FROM usage WHERE day = ? ORDER BY seconds DESC LIMIT ?",
            (d, max(1, int(limit))),
        ).fetchall()
        return [{"app": r["app"], "minutes": round(r["seconds"] / 60.0, 1)} for r in rows]


def _loop(stop_ev: threading.Event) -> None:
    while not stop_ev.is_set():
        stop_ev.wait(_POLL_S)
        if stop_ev.is_set():
            break
        if _idle_seconds() >= _IDLE_LIMIT_S:
            continue
        app = _active_app_name()
        if app:
            try:
                record_seconds(app, _POLL_S)
            except Exception:
                pass


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        action = str((parameters or {}).get("action") or "today").strip().lower()
        if action == "start":
            with _LOCK:
                if _STATE["running"]:
                    return outcome.done("app_usage", running=True, message="Already tracking.")
                ev = threading.Event()
                t = threading.Thread(target=_loop, args=(ev,), daemon=True, name="aura-app-usage")
                _STATE.update({"running": True, "stop": ev, "thread": t})
                t.start()
            return outcome.done("app_usage", running=True, privacy="app_names_only")

        if action == "stop":
            with _LOCK:
                ev = _STATE.get("stop")
                if ev:
                    ev.set()
                _STATE.update({"running": False, "stop": None, "thread": None})
            return outcome.done("app_usage", running=False)

        if action == "status":
            with _LOCK:
                return outcome.done("app_usage", running=bool(_STATE["running"]), privacy="app_names_only")

        if action == "clear":
            with _connect() as conn:
                conn.execute("DELETE FROM usage")
            return outcome.done("app_usage", cleared=True)

        if action == "today":
            items = get_day_summary()
            if player and hasattr(player, "show_content") and items:
                try:
                    text = "\n".join(f"- {r['app']}: {r['minutes']} min" for r in items)
                    player.show_content("Today's App Usage (Private)", text)
                except Exception:
                    pass
            return outcome.done("app_usage", day=datetime.date.today().isoformat(), top_apps=items)

        return outcome.failed("app_usage", f"Unknown action '{action}'.")
    except Exception as e:
        return outcome.failed("app_usage", str(e))
