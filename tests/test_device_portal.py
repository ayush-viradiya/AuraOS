"""Unit tests for Aura Shadow Sync (plugins/device_portal.py)."""
from __future__ import annotations

from unittest.mock import patch

from core import android_bridge
from plugins import device_portal


class _Hud:
    def __init__(self):
        self.shown = []

    def show_content(self, title: str, text: str) -> None:
        self.shown.append((title, text))


def test_device_portal_bridge_status():
    hud = _Hud()
    fake_phone = {
        "connected": True,
        "model": "CPH2729",
        "android": "16",
        "battery": 75,
        "charging": False,
        "screen_awake": True,
        "locked": False,
        "foreground_app": "WhatsApp",
        "resolution": "1080x2400",
    }
    with patch.object(android_bridge, "get_status", return_value=fake_phone):
        res = device_portal.run({"action": "bridge_status"}, player=hud)
    assert "status=done" in res
    assert hud.shown and "CPH2729" in hud.shown[0][1]


def test_device_portal_handoff_url():
    with patch.object(android_bridge, "pick_device", return_value="abc"), \
         patch.object(android_bridge, "press_key", return_value=True), \
         patch.object(android_bridge, "_run", return_value=(0, "", "")):
        res = device_portal.run({"action": "handoff_to_phone", "url_or_text": "https://github.com"})
    assert "status=done" in res
    assert "mode=url" in res


def test_device_portal_unknown_action():
    res = device_portal.run({"action": "nope"})
    assert "status=failed" in res
