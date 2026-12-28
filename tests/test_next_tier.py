from __future__ import annotations

import numpy as np

from core import behavior_guard, fast_commands, live_speaker_gate, privacy_guard, watchdog
from core import voice_id as vid
from plugins import smart_desk


def test_privacy_guard_title_matching_and_dry_run(monkeypatch):
    assert privacy_guard.is_sensitive_title("WhatsApp Web - Google Chrome") is True
    assert privacy_guard.is_sensitive_title("Gmail - Inbox") is True
    assert privacy_guard.is_sensitive_title("my_secrets.env - VS Code") is True
    assert privacy_guard.is_sensitive_title("YouTube - Lo-fi Music") is False

    monkeypatch.setattr(
        privacy_guard,
        "_list_visible_windows",
        lambda: [(101, "WhatsApp Web"), (102, "YouTube"), (103, "Gmail - Inbox")],
    )
    hid = privacy_guard.hide_sensitive_windows(dry_run=True)
    assert hid["would_hide"] == 2 and hid["hidden_count"] == 0
    assert privacy_guard.status()["active"] is False
    rest = privacy_guard.restore_hidden_windows(dry_run=True)
    assert rest["would_restore"] == rest["restored_count"] == 0
    assert privacy_guard.status()["active"] is False


def test_behavior_guard_anomaly_scoring():
    bg = behavior_guard.BehaviorGuard()
    for i in range(25):
        bg.record_window_title(f"App {i}", ts=100.0 + i * 1.0)
    # Normal check with no sensitive procs
    calm = behavior_guard.BehaviorGuard().evaluate(process_names=["explorer.exe", "chrome.exe"], hour=14)
    assert calm["level"] == "NORMAL" and calm["score"] == 0

    # Suspicious late-night admin tool burst
    hot = behavior_guard.BehaviorGuard().evaluate(
        process_names=["powershell.exe", "cmd.exe", "regedit.exe", "taskmgr.exe"],
        hour=3,
    )
    assert hot["score"] >= 48 and hot["level"] in ("WATCH", "ANOMALY")


def test_watchdog_auto_recovery():
    wd = watchdog.LiveWatchdog(recovery_cooldown_s=1.0)
    state = {"ok": False, "repaired": 0}

    def probe():
        return state["ok"]

    def recover():
        state["ok"] = True
        state["repaired"] += 1

    wd.register("mock_cam", probe=probe, recover=recover)
    rep = wd.check_all(auto_recover=True)
    assert rep["all_healthy"] is True
    assert rep["services"]["mock_cam"]["recovered"] is True
    assert state["repaired"] == 1


def test_live_speaker_gate_passthrough_and_owner_only(monkeypatch, tmp_path):
    monkeypatch.setattr(vid, "REGISTRY_FILE", tmp_path / "vr.json")
    g = live_speaker_gate.LiveSpeakerGate()
    res = g.feed_pcm(np.zeros(800, dtype=np.float32))
    assert res["allow"] and res["status"] == "passthrough" and not res["privileged_ok"]
    # Never report an active owner filter when no voice can be matched.
    g = live_speaker_gate.LiveSpeakerGate(owner_only=True)
    assert not g.feed_pcm(np.zeros(800, dtype=np.float32))["allow"]
    assert "status=failed" in smart_desk.run({"action": "speaker_gate", "owner_only": True})


def test_smart_desk_and_fast_commands():
    assert fast_commands.match_fast_command("system health") == ("smart_desk", {"action": "health"})
    assert fast_commands.match_fast_command("privacy hide") == ("smart_desk", {"action": "privacy_hide"})
    assert fast_commands.match_fast_command("owner voice only") == ("smart_desk", {"action": "speaker_gate", "enabled": True, "owner_only": True})
    assert "health" in smart_desk.run({"action": "health"})
    assert "desk_mode" in smart_desk.run({"action": "arrive", "dry_run": True})
    assert "hidden_windows" in smart_desk.run({"action": "leave", "dry_run": True})
    assert "speaker_gate" in smart_desk.run({"action": "speaker_gate", "enabled": True, "owner_only": False})
