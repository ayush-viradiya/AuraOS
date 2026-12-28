"""Unit tests for session-aware Workspace Map (core/workspace_map.py & plugin)."""
from __future__ import annotations

from unittest.mock import patch

from core import workspace_map
from plugins import workspace_map as wm_plugin


def test_workspace_map_invalidates_target_on_focus_change():
    workspace_map.clear()
    with patch.object(workspace_map, "_foreground_window", return_value=(101, "Chrome")):
        workspace_map.record_target("Sign in button", hwnd=101)
        snap1 = workspace_map.snapshot(include_browser=False, include_phone=False)
        assert snap1["last_target"] is not None
        assert snap1["last_target"]["label"] == "Sign in button"

    # Focus moves to Notepad -> old Chrome button target must be invalidated!
    with patch.object(workspace_map, "_foreground_window", return_value=(202, "Notepad")):
        snap2 = workspace_map.snapshot(include_browser=False, include_phone=False)
        assert snap2["last_target"] is None
        assert snap2["active_window"] == "Notepad"


def test_workspace_map_plugin_record_and_clear():
    res = wm_plugin.run({"action": "record_file", "value": "D:\\report.pdf"})
    assert "status=done" in res
    assert "report.pdf" in workspace_map.situation_line()
    clr = wm_plugin.run({"action": "clear"})
    assert "cleared=true" in clr
    assert workspace_map.situation_line() == ""
