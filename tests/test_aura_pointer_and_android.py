"""Unit tests for Aura's Skydive-style pointer, upgraded open_app, and Android control."""
from __future__ import annotations

from unittest.mock import patch

from actions import open_app
from core import android_bridge, aura_pointer, installed_apps
from plugins import android_control, screen_agent


class _FakePlayer:
    def __init__(self):
        self.logs: list[str] = []
        self.pointer_cmds: list[dict] = []

    def write_log(self, text: str) -> None:
        self.logs.append(text)

    def update_aura_pointer(self, cmd: dict) -> None:
        self.pointer_cmds.append(dict(cmd))


def test_aura_pointer_emit_and_abort():
    player = _FakePlayer()
    aura_pointer.reset_abort()
    aura_pointer.label("Testing", player=player)
    assert player.pointer_cmds and player.pointer_cmds[-1]["label"] == "Testing"
    aura_pointer.hide(player=player)
    assert player.pointer_cmds[-1]["op"] == "hide"

    aura_pointer.abort()
    assert aura_pointer.is_aborted() is True
    aura_pointer.reset_abort()


def test_aura_pointer_bezier_endpoints():
    p0, p1, p2, p3 = (0, 0), (10, 50), (90, 50), (100, 100)
    assert aura_pointer._cubic_bezier(p0, p1, p2, p3, 0.0) == (0.0, 0.0)
    assert aura_pointer._cubic_bezier(p0, p1, p2, p3, 1.0) == (100.0, 100.0)
    assert aura_pointer._ease_in_out_cubic(0.0) == 0.0
    assert aura_pointer._ease_in_out_cubic(1.0) == 1.0


def test_installed_apps_running_snapshot():
    names = installed_apps.running_apps(limit=25)
    assert isinstance(names, list)
    assert len(names) <= 25


def test_open_app_smart_web_url():
    assert open_app._smart_web_url("YouTube") == "https://www.youtube.com"
    assert open_app._smart_web_url("Figma") == "https://www.figma.com"
    assert "google.com/search?q=" in open_app._smart_web_url("SomeRareUninstalledTool")


def test_screen_agent_schema_and_stop():
    assert screen_agent.PLUGIN["name"] == "screen_agent"
    assert screen_agent._to_px(0, 1920) == 0
    assert screen_agent._to_px(500, 1920) == 960
    assert screen_agent._to_px(1000, 1080) == 1080
    assert screen_agent._is_sensitive_label("Click Pay Now button") is True
    assert screen_agent._is_sensitive_label("Click Export") is False
    res = screen_agent.run({"action": "stop", "goal": "x"})
    assert "aborted" in res
    aura_pointer.reset_abort()


def test_android_bridge_package_resolution():
    fake_pkgs = [
        "com.whatsapp",
        "com.whatsapp.w4b",
        "com.instagram.android",
        "com.google.android.youtube",
        "org.telegram.messenger",
    ]
    with patch.object(android_bridge, "list_packages", return_value=fake_pkgs):
        assert android_bridge.resolve_package("whatsapp") == "com.whatsapp"
        assert android_bridge.resolve_package("whatsapp business") == "com.whatsapp.w4b"
        assert android_bridge.resolve_package("WB") == "com.whatsapp.w4b"
        assert android_bridge.resolve_package("IG") == "com.instagram.android"
        assert android_bridge.resolve_package("youtube") == "com.google.android.youtube"
        assert android_bridge.resolve_package("nonexistent_app_xyz") is None


def test_android_find_search_trigger_skips_camera():
    els = [
        {"text": "", "desc": "Camera", "res_id": "menuitem_camera", "clickable": True, "cls": "ImageView", "x": 800, "y": 120},
        {"text": "", "desc": "Ask Meta AI or Search", "res_id": "meta_search", "clickable": True, "cls": "TextView", "x": 500, "y": 240},
        {"text": "", "desc": "Search", "res_id": "menuitem_search", "clickable": True, "cls": "ImageView", "x": 920, "y": 120},
    ]
    picked = android_bridge._find_search_trigger(els)
    assert picked is not None
    assert picked["res_id"] == "menuitem_search"


def test_aura_cursor_no_dict_get_on_theme():
    import pathlib

    src = pathlib.Path("gui/aura_cursor.py").read_text(encoding="utf-8")
    assert "C.get(" not in src


def test_android_watch_notifications_toggle():
    res_stop = android_control.run({"action": "stop_watch_notifications"})
    assert "stopped" in res_stop.lower()
    with patch.object(android_bridge, "get_wifi_ip", return_value="192.168.1.55"), \
         patch.object(android_bridge, "pick_device", return_value="abc123"), \
         patch.object(android_bridge, "_run", return_value=(0, "restarting in TCP mode", "")), \
         patch.object(android_bridge, "connect_wireless", return_value="connected to 192.168.1.55:5555"):
        res_w = android_control.run({"action": "enable_wireless"})
        assert "192.168.1.55:5555" in res_w


def test_android_control_plugin_schema_and_missing_args():
    assert android_control.PLUGIN["name"] == "android_control"
    res = android_control.run({"action": "tap"})
    assert "failed" in res.lower() or "required" in res.lower()
    res2 = android_control.run({"action": "unknown_xyz"})
    assert "unknown" in res2.lower() or "failed" in res2.lower()
