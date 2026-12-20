"""
plugins/holo_desk.py — Holo Desk HUD workspace & live telemetry/weather/notes board.

Renders an interactive, consolidated HUD command board in the content panel
combining live system telemetry, weather for the active city, and quick desk notes.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from core import outcome

PLUGIN = {
    "name": "holo_desk",
    "description": (
        "Open or update the Holo Desk workspace panel showing live system stats, "
        "local weather, and pinned desk notes."
    ),
    "tier": "extra",
    "brief": "Show the Holo Desk workspace panel (stats, weather, notes).",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: show, pin_note, clear_notes",
            },
            "note": {
                "type": "STRING",
                "description": "Note text to pin onto Holo Desk (for 'pin_note')",
            },
        },
        "required": [],
    },
}

_NOTES_FILE = Path(__file__).resolve().parent.parent / "memory" / "holo_desk_notes.txt"


def _read_notes() -> list[str]:
    if not _NOTES_FILE.is_file():
        return []
    return [ln.strip() for ln in _NOTES_FILE.read_text(encoding="utf-8").splitlines() if ln.strip()]


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        action = str((parameters or {}).get("action") or "show").strip().lower()

        if action == "clear_notes":
            if _NOTES_FILE.is_file():
                _NOTES_FILE.unlink()
            return outcome.done("holo_desk", action="clear_notes")

        if action == "pin_note":
            note = str((parameters or {}).get("note") or "").strip()
            if not note:
                return outcome.ask("holo_desk", "what note you want to pin to Holo Desk")
            _NOTES_FILE.parent.mkdir(parents=True, exist_ok=True)
            with _NOTES_FILE.open("a", encoding="utf-8") as f:
                f.write(f"[{datetime.now().strftime('%H:%M')}] {note}\n")

        lines = [f"HOLO DESK — {datetime.now().strftime('%A %H:%M')}"]
        try:
            from actions.system_monitor import get_system_status
            lines.append(f"SYSTEM: {get_system_status()}")
        except Exception:
            pass

        try:
            from actions.weather_report import facts_for, last_city
            city = last_city()
            if city:
                lines.append(facts_for(city, "now").splitlines()[1])
        except Exception:
            pass

        notes = _read_notes()
        if notes:
            lines.append("\nPINNED NOTES:")
            lines.extend(f"• {n}" for n in notes[-10:])

        board = "\n".join(lines)
        if player:
            try:
                player.show_content("HOLO DESK", board)
            except Exception:
                pass
        return outcome.done("holo_desk", action=action, summary=board)
    except Exception as e:
        return outcome.failed("holo_desk", f"Holo Desk error: {e}")
