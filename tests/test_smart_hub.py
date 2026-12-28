from __future__ import annotations

from core import camera_hub, fast_commands, power_sense, return_briefing, security_sync
from plugins import voice_control


def test_fast_command_matching():
    assert fast_commands.match_fast_command("Jarvis lock karo") == ("face_lock", {"action": "lock"})
    assert fast_commands.match_fast_command("panic lockdown") == ("face_lock", {"action": "lockdown"})
    assert fast_commands.match_fast_command("security check") == ("face_lock", {"action": "security_check"})
    assert fast_commands.match_fast_command("who is here?") == ("face_memory", {"action": "scan"})
    assert fast_commands.match_fast_command("switch voice to algieba") == ("voice_control", {"action": "switch", "voice": "Algieba"})
    assert fast_commands.match_fast_command("set voice tone to calm") == ("voice_control", {"action": "mode", "mode": "calm"})
    assert fast_commands.match_fast_command("explain quantum physics") is None


def test_power_sense_scaling():
    ps = power_sense.power_state()
    assert ps["mode"] in ("performance", "balanced", "battery_saver")
    assert power_sense.scaled_interval(2.0) >= 2.0


def test_return_briefing_context():
    txt = return_briefing.build_return_briefing(
        owner_name="Ayush",
        blocked_attempts=3,
        threat_level="HIGH",
        guests=["Rahul", "Rahul"],
        hour=9,
    )
    assert "Good morning, Ayush" in txt
    assert "3 unauthorized attempt(s)" in txt
    assert "Rahul" in txt


def test_voice_reconnect_hook(monkeypatch):
    monkeypatch.setattr("memory.config_manager.save_voice", lambda v: None)
    called = []
    hook = lambda v: called.append(v)
    voice_control._RECONNECT_HOOKS.clear()
    voice_control.register_reconnect_hook(hook)
    res = voice_control.run({"action": "switch", "voice": "Orus"})
    assert "hot_reloaded" in res and called == ["Orus"]
    voice_control._RECONNECT_HOOKS.clear()


def test_camera_hub_and_security_sync_safe():
    h = camera_hub.CameraHub(target_fps=10.0)
    assert h.active_consumers() == []
    assert h.latest_frame() is None
    # Emitting security event with no Telegram manager must safely no-op
    security_sync.emit_security_event("lock_engaged", "unit test")
