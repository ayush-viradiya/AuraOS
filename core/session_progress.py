"""Short, factual progress reports owned by the live session's event loop."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import re

from core import outcome


_QUERY = re.compile(
    r"(?:(?:hey )?(?:aura|jarvis|जार्विस)[, ]+)?(?:please )?"
    r"(?:what (?:have you done|did you do)(?: so far)?|what are you (?:doing|working on)(?: now)?|"
    r"(?:show|give)(?: me)? (?:the |my |your )?(?:session progress|session status|recent actions|progress so far)|"
    r"session status|what failed(?: this session)?|ab(?:hi)? tak (?:tumne )?kya (?:kya )?(?:kiya|hua)(?: hai)?|"
    r"abhi kya kar rahe ho|kitna kaam hua(?: hai)?|progress dikhao|"
    r"अब तक क्या (?:किया|हुआ)(?: है)?|अभी क्या कर रहे हो)[.!?। ]*", re.I)


def is_progress_query(text):
    return bool(_QUERY.fullmatch(text.strip()))


_LABELS = {
    "live_operator": "Repository review (preview only)",
    "live_draft": "Task draft",
    "web_search": "Web search",
    "browser_control": "Browser action",
    "mission_control": "Mission command",
    "background_tasks": "Background task request",
    "recall_all": "Memory lookup",
    "recall_memory": "Memory lookup",
    "screen_process": "Screen or camera request",
    "open_app": "App launch",
}
_STATES = {
    "running": "In progress", "started": "Requested, completion unknown",
    "done": "Confirmed", "failed": "Failed",
    "unverified": "Unverified", "cancelled": "Interrupted, check for changes",
    "queued": "Queued during scan", "ask": "Asked for clarification",
}


@dataclass
class Activity:
    label: str
    state: str = "running"

    def finish(self, result):
        # Never retain arbitrary output, arguments, file names or contact details.
        header = str(result or "").partition("\n")[0][:320]
        match = re.match(r"^status=(done|failed|started|ask|unverified)(?:\s|$)", header)
        self.state = match[1] if match else "unverified"
        if self.state == "done" and " verified=false" in header:
            self.state = "unverified"
        if self.state == "done" and " edits_queued=true" in header:
            self.state = "queued"


class Progress:
    def __init__(self):
        self.entries = deque(maxlen=12)

    def begin(self, tool, *, destination=""):
        label = _LABELS.get(tool)
        if not label:
            label = (tool.replace("_", " ").capitalize()
                     if re.fullmatch(r"[a-z][a-z_0-9]{0,48}", tool or "") else "Tool")
        if destination:
            # Callers supply only a fixed launch destination.
            label = f"Open {destination}"
        entry = Activity(label)
        self.entries.append(entry)
        return entry

    def draft(self, action, result):
        label = {
            "exclude": "Hide task", "include": "Restore task", "first": "Move task to top",
            "last": "Move task to end", "edit": "Edit checklist", "move": "Move task",
            "replace": "Rename task", "undo": "Undo draft change", "diff": "Compare draft",
            "preview": "Show draft", "chrome": "Read Chrome checklist",
            "screen": "Read visible tasks", "more": "Read next screen",
        }.get(action, "Task draft")
        entry = Activity(label)
        entry.finish(result)
        self.entries.append(entry)

    def report(self, player, *, drafts=True):
        rows = [f"{entry.label} · {_STATES[entry.state]}" for entry in reversed(self.entries)]
        if not rows:
            rows.append("No recorded actions in this voice session.")
        if drafts:
            from core.live_draft import draft_status
            current = draft_status()
            if current:
                rows.insert(0, current)
        text = "\n".join(rows)
        if player is not None:
            player.show_content("Session progress · latest first", text)
        return outcome.done("session_status", actions=len(self.entries), latest_first=True) + "\n" + text
