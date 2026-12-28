"""Unit tests for Smart Proactive Autopilot (plugins/autopilot.py)."""
from __future__ import annotations

from plugins import autopilot


def test_autopilot_error_headline_extraction():
    tb = (
        "Traceback (most recent call last):\n"
        '  File "app.py", line 12, in <module>\n'
        "ModuleNotFoundError: No module named 'foo'\n"
    )
    assert autopilot._ERROR_RE.search(tb)
    assert "ModuleNotFoundError" in autopilot._extract_error_headline(tb)


def test_autopilot_lifecycle():
    from unittest.mock import patch
    from core import android_bridge

    assert autopilot.PLUGIN["name"] == "autopilot"
    r_stop = autopilot.run({"action": "stop"})
    assert "status=done" in r_stop
    with patch.object(android_bridge, "pick_device", return_value=None):
        r_scan = autopilot.run({"action": "scan_now"})
    assert "status=done" in r_scan
    r_st = autopilot.run({"action": "status"})
    assert "running=false" in r_st
