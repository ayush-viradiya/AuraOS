"""
plugins/workspace_map.py — Session-Aware Workspace Map plugin for Aura OS.

Lets you inspect or clear Aura's live grounded context (active window, open
Chrome tabs, connected phone app, last created file, and last UI target with
automatic focus-change invalidation).
"""
from __future__ import annotations

from core import outcome, situation, workspace_map

# Register non-blocking context line into Aura's live situation awareness.
situation.register("workspace_map", workspace_map.situation_line)

PLUGIN = {
    "name": "workspace_map",
    "description": (
        "Inspect or clear Aura OS's session-aware Workspace Map (active window, "
        "open Chrome tabs, connected Android app, last created file, and last "
        "observed UI target — auto-invalidated when window focus changes). "
        "Actions: inspect (default), record_file, record_target, clear."
    ),
    "tier": "core",
    "brief": "Inspect or clear live context map (window, tabs, phone app, last file/target).",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: inspect (default), record_file, record_target, clear",
            },
            "value": {
                "type": "STRING",
                "description": "File path (for record_file) or UI target label (for record_target).",
            },
        },
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "inspect").strip().lower()
        value = str(params.get("value") or "").strip()

        if action == "clear":
            workspace_map.clear()
            return outcome.done("workspace_map", cleared=True)

        if action == "record_file":
            workspace_map.record_file(value)
            return outcome.done("workspace_map", recorded_file=value)

        if action == "record_target":
            workspace_map.record_target(value)
            return outcome.done("workspace_map", recorded_target=value)

        snap = workspace_map.snapshot(include_browser=True, include_phone=True)
        lines = [
            "=== AURA WORKSPACE MAP ===",
            f"Active Window: {snap['active_window'] or '(none)'}",
            f"Last UI Target: {snap['last_target']['label'] + ' (' + str(snap['last_target']['age_s']) + 's ago)' if snap['last_target'] else '(none)'}",
            f"Last File: {snap['last_file']['path'] + ' (' + str(snap['last_file']['age_s']) + 's ago)' if snap['last_file'] else '(none)'}",
            f"Phone App: {snap['phone_app'] or '(disconnected/none)'}",
        ]
        if snap["browser_tabs"]:
            lines.append("Open Chrome Tabs:")
            for t in snap["browser_tabs"]:
                mark = "*" if t["active"] else "-"
                lines.append(f"  {mark} [{t['id']}] {t['title']}")
        text = "\n".join(lines)
        if player and hasattr(player, "show_content"):
            try:
                player.show_content("Aura Workspace Map", text)
            except Exception:
                pass
        return outcome.done("workspace_map", **snap)
    except Exception as e:
        return outcome.failed("workspace_map", str(e))
