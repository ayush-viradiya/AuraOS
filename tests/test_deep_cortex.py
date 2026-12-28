"""Unit tests for Aura Deep Cortex (plugins/deep_cortex.py)."""
from __future__ import annotations

from unittest.mock import patch

from core import android_bridge, gemini
from plugins import deep_cortex


def test_deep_cortex_executive_brief():
    with patch.object(android_bridge, "find_adb", return_value=None):
        res = deep_cortex.run({"action": "executive_brief"})
    assert "status=done" in res
    assert "Aura OS Executive Briefing" in res


def test_deep_cortex_solve_screen_error_mocked():
    with patch.object(deep_cortex, "_screen_pil", return_value=None), \
         patch.object(android_bridge, "pick_device", return_value=None), \
         patch.object(gemini, "text", return_value="1. Missing import\n2. Add import os"):
        res = deep_cortex.run({"action": "solve_screen_error", "question": "fix this"})
    assert "status=done" in res
    assert "Missing import" in res
