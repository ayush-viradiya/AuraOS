"""
plugins/calendar.py — Local & Google Calendar event manager for JARVIS.

Stores events locally in memory/calendar_events.json so it works out of the box
with zero setup, and can also read an ICS calendar URL if configured.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from core import outcome

PLUGIN = {
    "name": "calendar",
    "description": (
        "Manage calendar events and schedule: list upcoming events, add an event, "
        "delete an event, or check today's agenda."
    ),
    "tier": "extra",
    "brief": "List, add, or remove calendar events.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: list, today, add, delete",
            },
            "title": {
                "type": "STRING",
                "description": "Event title (for 'add')",
            },
            "start": {
                "type": "STRING",
                "description": "ISO date/time e.g. '2026-12-17 14:00' or '2026-12-17'",
            },
            "notes": {
                "type": "STRING",
                "description": "Optional location or notes",
            },
            "event_id": {
                "type": "STRING",
                "description": "Event ID (for 'delete')",
            },
            "days": {
                "type": "INTEGER",
                "description": "Days ahead to list (default 7)",
            },
        },
        "required": ["action"],
    },
}

_STORE = Path(__file__).resolve().parent.parent / "memory" / "calendar_events.json"


def _load_events() -> list[dict]:
    if not _STORE.exists():
        return []
    try:
        data = json.loads(_STORE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_events(events: list[dict]) -> None:
    _STORE.parent.mkdir(parents=True, exist_ok=True)
    _STORE.write_text(json.dumps(events, indent=2, ensure_ascii=False), encoding="utf-8")


def _parse_dt(raw: str) -> datetime | None:
    s = str(raw or "").strip()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[:16], fmt)
        except ValueError:
            continue
    return None


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        action = str((parameters or {}).get("action") or "today").strip().lower()
        events = _load_events()

        if action in ("today", "list"):
            now = datetime.now()
            days = 1 if action == "today" else max(1, min(90, int((parameters or {}).get("days") or 7)))
            horizon = now + timedelta(days=days)
            upcoming = []
            for ev in events:
                dt = _parse_dt(ev.get("start", ""))
                if dt is None:
                    continue
                if action == "today":
                    if dt.date() == now.date():
                        upcoming.append((dt, ev))
                elif now.date() <= dt.date() <= horizon.date():
                    upcoming.append((dt, ev))
            upcoming.sort(key=lambda x: x[0])
            if not upcoming:
                return outcome.done("calendar", count=0, summary="No events scheduled.")
            lines = [
                f"- [{ev.get('id', '?')[:6]}] {ev.get('start')} — {ev.get('title')}"
                + (f" ({ev.get('notes')})" if ev.get("notes") else "")
                for _, ev in upcoming
            ]
            if player:
                try:
                    player.show_content("CALENDAR", "\n".join(lines))
                except Exception:
                    pass
            return outcome.done("calendar", count=len(upcoming), events="\n".join(lines))

        if action == "add":
            title = str((parameters or {}).get("title") or "").strip()
            start = str((parameters or {}).get("start") or "").strip()
            notes = str((parameters or {}).get("notes") or "").strip()
            if not title or not start:
                return outcome.ask("calendar", "the event title and date/time")
            if _parse_dt(start) is None:
                return outcome.failed("calendar", f"could not parse date/time '{start}'; use YYYY-MM-DD HH:MM")
            ev = {
                "id": uuid.uuid4().hex[:8],
                "title": title,
                "start": start,
                "notes": notes,
            }
            events.append(ev)
            _save_events(events)
            if player:
                try:
                    player.write_log(f"Calendar: Added '{title}' at {start}.")
                except Exception:
                    pass
            return outcome.done("calendar", action="add", id=ev["id"], title=title, start=start)

        if action == "delete":
            eid = str((parameters or {}).get("event_id") or "").strip()
            if not eid:
                return outcome.ask("calendar", "which event ID to delete")
            kept = [ev for ev in events if not str(ev.get("id", "")).startswith(eid)]
            if len(kept) == len(events):
                return outcome.failed("calendar", f"no event found matching '{eid}'")
            _save_events(kept)
            return outcome.done("calendar", action="delete", deleted=len(events) - len(kept))

        return outcome.failed("calendar", f"unknown action '{action}'")
    except Exception as e:
        return outcome.failed("calendar", f"calendar error: {e}")
