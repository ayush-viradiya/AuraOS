"""Voice tool for an unsaved, revisable Markdown checklist."""
from core import live_draft


PLUGIN = {
    "name": "live_draft",
    "tier": "core",
    "brief": "Draft a task checklist from dictation or an explicitly requested screen read, edit, then save.",
    "description": (
        "Prepare an editable Markdown task list. create uses supplied items. Use screen only "
        "when the user asks to read tasks on their current screen. It sends one visible "
        "frame to the configured vision service. Use more only if the user explicitly asks "
        "to read another page after scrolling, leaving a unique task visible on both pages. "
        "Use chrome only on an explicit request to read a checklist across the active "
        "Chrome page using the browser extension. Preview partial lists before saving. "
        "Use original numbers for corrections, even after moving or hiding tasks. "
        "Use diff to compare with the previous revision, undo to restore it. "
        "Apply corrections with edit even while reading. Preview and ask about further "
        "changes. Save only on a separate explicit request. Discard only if requested."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "create, screen, more, chrome, edit, undo, diff, preview, save or discard"},
            "title": {"type": "STRING", "description": "Optional heading on create, screen or chrome."},
            "items": {"type": "ARRAY", "items": {"type": "STRING"},
                      "description": "Original ordered tasks on create, additional tasks on edit."},
            "exclude": {"type": "ARRAY", "items": {"type": "INTEGER"},
                        "description": "Remove by original number, starting at 1. Use -1 for last."},
            "include": {"type": "ARRAY", "items": {"type": "INTEGER"},
                        "description": "Restore by original number."},
            "move": {"type": "OBJECT", "properties": {
                "from": {"type": "INTEGER", "description": "Original task number, starting at 1 (-1 for last)."},
                "to": {"type": "INTEGER", "description": "Position in full list including hidden rows, starting at 1 (-1 for last)."},
            }, "description": "Move one task to a new position on edit."},
            "replace": {"type": "OBJECT", "properties": {
                "number": {"type": "INTEGER", "description": "Original task number (-1 for last)."},
                "text": {"type": "STRING", "description": "New wording for that task."},
            }, "description": "Reword one task without changing its number or completion status."},
            "section": {"type": "STRING", "description": "Named section heading to add, replace, or remove on edit."},
            "section_items": {"type": "ARRAY", "items": {"type": "STRING"},
                              "description": "Bullet lines for section (empty list removes the section)."},
            "suggest": {"type": "BOOLEAN", "description": "Show or hide suggestions above the tasks."},
            "suggestions": {"type": "ARRAY", "items": {"type": "STRING"},
                            "description": "Optional specific suggestions to put first."},
            "filename": {"type": "STRING", "description": "New .md name on save, no folders."},
        },
        "required": ["action"],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    return live_draft.run(parameters, player, initial_instruction=getattr(session_memory, "text", ""))
