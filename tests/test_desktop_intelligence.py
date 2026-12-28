"""Desktop mic, report routing and guard regressions. No hardware or provider calls."""
import asyncio
import threading
import time
from unittest.mock import Mock

import numpy as np
import pytest

from core import camera_hub, fast_commands, inputlock, live_session, privacy_guard
from core import voice_id as vid, watchdog
from core.live_speaker_gate import LiveSpeakerGate, MicFilter
from core.tool_router import preferred_tool
from memory import config_manager
from plugins import smart_desk, voice_control, voice_id

FRAME = b"\x00\x10" * 1024
BATCH = (FRAME,) * 16


async def wait_until(predicate):
    async with asyncio.timeout(3):
        while not predicate():
            await asyncio.sleep(.005)


def test_normal_mic_never_touches_voice_registry(monkeypatch):
    out = Mock()
    matcher = Mock(side_effect=AssertionError)
    monkeypatch.setattr(vid, "identify_speaker", matcher)
    MicFilter(LiveSpeakerGate(), lambda: True, out).submit((FRAME,))
    out.assert_called_once_with((FRAME,), False)
    matcher.assert_not_called()


def test_owner_filter_alternating_speakers_barge_and_errors(monkeypatch):
    async def check():
        gate = LiveSpeakerGate(owner_only=True)
        out = Mock()
        mic = MicFilter(gate, lambda: True, out)
        worker = asyncio.create_task(mic.run())
        try:
            for i in range(5):
                mic.submit(BATCH)
                await wait_until(lambda: out.call_count == i+1)
            assert out.call_args_list[0].args == (BATCH, False)
            for call in out.call_args_list[1:]:
                assert all(not any(f) for f in call.args[0])
            mic.submit(BATCH, True)
            mic.submit(BATCH, True)
            await wait_until(lambda: out.call_count == 6)
            assert out.call_args.args == (BATCH, True)
            assert not gate.status()["privileged_ok"]
        finally:
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)

    monkeypatch.setattr(vid, "extract_voiceprint", lambda *a, **k: {"sample": 1})
    matcher = Mock(side_effect=[{"status": "owner"}, {"status": "known"}, {"status": "unknown"},
                                {"status": "ambiguous"}, ValueError(), {"status": "known"}, {"status": "owner"}])
    monkeypatch.setattr(vid, "identify_speaker", matcher)
    asyncio.run(check())
    assert matcher.call_count == 7


@pytest.mark.parametrize("operation", ["mute", "reset", "disable"])
def test_cancel_during_matching_never_releases_buffer(operation, monkeypatch, tmp_path):
    monkeypatch.setattr(vid, "REGISTRY_FILE", tmp_path / "voices.json")
    async def check():
        gate = LiveSpeakerGate(owner_only=True)
        started = threading.Event()
        finish = threading.Event()
        def classify(chunk):
            started.set()
            finish.wait(2)
            return {"status": "owner", "allow": True}
        gate.feed_pcm = classify
        available = True
        out = Mock()
        mic = MicFilter(gate, lambda: available, out)
        worker = asyncio.create_task(mic.run())
        try:
            mic.submit(BATCH, True)
            await wait_until(started.is_set)
            if operation == "reset":
                mic.reset()
            elif operation == "disable":
                gate.configure(enabled=False)
            else:
                available = False
            finish.set()
            await asyncio.sleep(.07)
            out.assert_not_called()
        finally:
            finish.set()
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)
    asyncio.run(check())


def test_live_mic_filters_before_provider_and_local_preview(monkeypatch):
    import main
    from core import live_speaker_gate
    async def check():
        app = main.JarvisLive.__new__(main.JarvisLive)
        monkeypatch.setattr("core.speaker_model.prepare", lambda: None)
        app._wake_enabled = app._phone_active = app._ptt_enabled = app._is_speaking = False
        app._speaking_lock = threading.Lock()
        app._tail_active = lambda: False
        app._echo = Mock(_hist=[])
        app.ui = Mock(muted=False)
        app.out_queue = asyncio.Queue()
        gate = LiveSpeakerGate(owner_only=True)
        gate.feed_pcm = Mock(side_effect=[dict(allow=False, status="unknown"), dict(allow=True, status="owner")])
        monkeypatch.setattr(live_speaker_gate, "gate", lambda: gate)
        preview = Mock()
        callback = []
        class FakeStream:
            def __init__(self, **kwargs):
                callback.append(kwargs["callback"])
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
        monkeypatch.setattr(main.sd, "InputStream", FakeStream)
        monkeypatch.setattr(main, "get_input_device", lambda: "")
        monkeypatch.setattr(main.audio_devices, "resolve", lambda *args: None)
        job = asyncio.create_task(app._listen_audio(preview))
        try:
            await wait_until(lambda: callback)
            for _ in range(2 * len(BATCH)):
                callback[0](np.frombuffer(FRAME, "<i2"), 1024, None, None)
            await wait_until(lambda: app.out_queue.qsize() == 2 * len(BATCH))
            expected = [bytes(len(FRAME))] * len(BATCH) + list(BATCH)
            assert [app.out_queue.get_nowait()["data"] for _ in expected] == expected
            assert [call.args[0] for call in preview.feed.call_args_list] == expected
        finally:
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)
    asyncio.run(check())


@pytest.mark.parametrize("text", ["privacy restore", "lock", "switch voice to Orus", "owner voice only",
                                  "system health and restore windows", "I am back", "privacy status mat dikhao"])
def test_local_reports_never_auto_run_changes(text):
    assert fast_commands.desktop_report(text) is None


def test_hinglish_report_uses_one_worker_and_one_result(monkeypatch):
    thread = threading.get_ident()
    def report(params, player=None, **kwargs):
        assert threading.get_ident() != thread
        assert params == {"action": "health"}
        return "status=done action=health"
    run = Mock(side_effect=report)
    monkeypatch.setattr(smart_desk, "run", run)
    monkeypatch.setattr(config_manager, "get_plugin_enabled", lambda name: True)
    async def check():
        text = "Hey Jarvis, system health dikhao please!"
        assert preferred_tool(text) == "smart_desk"
        live = live_session.LiveSession(Mock(), local_reports=True)
        turn = live.commit(text)
        live.commit(text)
        for args in ({"action": "health"}, {"action": "privacy_restore"}):
            assert await live.intercept(turn, "smart_desk", args) == "status=done action=health"
        run.assert_called_once()
        assert live.progress.entries[-1].state == "done"
        live.close()
    asyncio.run(check())


def test_disabled_plugin_and_mute(monkeypatch):
    monkeypatch.setattr(config_manager, "get_plugin_enabled", lambda name: False)
    run = Mock()
    monkeypatch.setattr(smart_desk, "run", run)
    assert fast_commands.try_fast_command("system health").startswith("status=failed")
    live = live_session.LiveSession(Mock(), local_reports=True, can_open=lambda: False)
    assert not live.commit("system health").report_job
    run.assert_not_called()


def test_preview_retry_and_reused_window_handles(monkeypatch):
    pg = privacy_guard
    state = {"hidden_hwnds": {}, "active": False, "last_action": ""}
    monkeypatch.setattr(pg, "_STATE", state)
    windows = {42: "Gmail private subject", 43: "passwords"}
    ids = {42: "old", 43: "keep"}
    mini = set()
    monkeypatch.setattr(pg, "_list_visible_windows", lambda: list(windows.items()))
    monkeypatch.setattr(pg, "_window_identity", ids.get)
    monkeypatch.setattr(pg, "_minimized", mini.__contains__)
    monkeypatch.setattr(pg, "_change", lambda hwnd, hide: not mini.add(hwnd) if hide else False)
    assert pg.hide_sensitive_windows()["hidden_count"] == 2
    assert "private subject" not in str(pg.status())
    assert pg.restore_hidden_windows(True)["would_restore"] == 2
    assert pg.status()["hidden_count"] == 2
    ids[42] = "other app"
    res = pg.restore_hidden_windows()
    assert res["skipped_count"] == res["failed_count"] == 1 and not res["restored_count"]
    assert list(state["hidden_hwnds"]) == [43]
    monkeypatch.setattr(pg, "_change", lambda hwnd, hide: not mini.remove(hwnd))
    assert pg.restore_hidden_windows()["restored_count"] == 1
    assert mini == {42}


def test_locked_desktop_restore_is_blocked(monkeypatch):
    monkeypatch.setattr(inputlock, "held", lambda: True)
    restore = Mock()
    monkeypatch.setattr(privacy_guard, "restore_hidden_windows", restore)
    for action in ("arrive", "privacy_restore"):
        assert smart_desk.run({"action": action}).startswith("status=failed")
    restore.assert_not_called()


def test_health_card_reports_broken_registry_and_keeps_original(monkeypatch, tmp_path):
    broken = tmp_path / "voices.json"
    broken.write_text("{invalid")
    monkeypatch.setattr(vid, "REGISTRY_FILE", broken)
    monkeypatch.setattr(watchdog, "_WATCHDOG", watchdog.LiveWatchdog())
    result = smart_desk.run({"action": "health"})
    assert result.startswith("status=done") and "voice_id" in result
    with pytest.raises(ValueError):
        vid.save_speaker_profile("test", "friend", [{"embedding": np.ones(55)}])
    assert broken.read_text() == "{invalid"


def test_watchdog_does_not_count_unsuccessful_repair():
    wd = watchdog.LiveWatchdog()
    recover = Mock()
    wd.register("test", lambda: False, recover)
    for _ in range(2):
        row = wd.check_all()["services"]["test"]
        assert not row["healthy"] and not row["recovered"] and row["recoveries"] == 0
    recover.assert_called_once()


def test_camera_shared_release_without_hardware(monkeypatch):
    hub = camera_hub.CameraHub()
    closed = threading.Event()
    cam = Mock(read=lambda: np.ones((2, 2)), release=closed.set)
    monkeypatch.setattr(camera_hub, "_HUB", hub)
    monkeypatch.setattr(camera_hub.cameras, "chosen", lambda: None)
    monkeypatch.setattr(camera_hub.cameras, "Camera", lambda _: cam)
    one, two = camera_hub.HubStream("same"), camera_hub.HubStream("same")
    try:
        one.release()
        one.release()
        assert hub.active_consumers() == ["same"]
        assert two.read_fresh() is not None
        assert hub.healthy()
    finally:
        two.release()
    assert closed.wait(2)
    assert hub.latest_frame() is None


def test_saved_tone_reaches_live_instruction_and_reloads_once(monkeypatch):
    from core.voice_realism import live_tone_instruction
    cfg = {}
    monkeypatch.setattr(config_manager, "load_api_keys", lambda: cfg)
    monkeypatch.setattr(config_manager, "update_config", cfg.update)
    reload = Mock()
    monkeypatch.setattr(voice_control, "_RECONNECT_HOOKS", [reload])
    assert live_tone_instruction() == ""
    for _ in range(2):
        assert voice_control.run({"action": "mode", "mode": "calm"}).startswith("status=done")
    assert "[CALM]" in live_tone_instruction()
    reload.assert_called_once()


def test_no_stale_or_claimed_owner():
    heard = {"role": "owner", "event": "heard", "ts": "2020-01-01 00:00:00"}
    assert voice_id._recent_match([heard], {"heard"}, True) == "unknown"
    heard["ts"] = time.strftime("%Y-%m-%d %H:%M:%S")
    assert voice_id._recent_match([heard], {"heard"}, True) == "owner"
    assert voice_id._recent_match([heard], {"heard"}, False) == "unknown"
    assert not vid.is_action_allowed_for_speaker("delete file", "unknown", "owner")[0]


def test_voice_enrollment_bad_input_or_worker_failure_can_retry(monkeypatch, tmp_path):
    monkeypatch.setattr(vid, "REGISTRY_FILE", tmp_path / "missing.json")
    monkeypatch.setattr(voice_id, "_ENROLLING", False)
    start = Mock(side_effect=RuntimeError("no worker"))
    monkeypatch.setattr(voice_id.threading.Thread, "start", start)
    for samples in ("bad", 3, 5):
        result = voice_id.run(dict(action="enroll", role="owner", samples=samples))
        assert result.startswith("status=failed") and not voice_id._ENROLLING
    assert start.call_count == 2


def test_selected_microphone_and_overflow(monkeypatch):
    from core import audio_devices
    import sounddevice
    from unittest.mock import MagicMock
    stream = MagicMock()
    stream.__enter__.return_value.read.side_effect = [
        (np.zeros((16000, 1)), False), (np.zeros((16000, 1)), True)]
    opening = Mock(return_value=stream)
    resolve = Mock(return_value=7)
    monkeypatch.setattr(config_manager, "get_input_device", lambda: "headset")
    monkeypatch.setattr(audio_devices, "resolve", resolve)
    monkeypatch.setattr(sounddevice, "InputStream", opening)
    assert vid.record_utterance(1).shape == (16000,)
    resolve.assert_called_once_with("headset", "input")
    assert opening.call_args.kwargs["device"] == 7
    assert vid.record_utterance(1) is None


def test_speaker_filter_enrollment_and_dry_run(monkeypatch, tmp_path):
    from core import live_speaker_gate
    monkeypatch.setattr(vid, "REGISTRY_FILE", tmp_path / "registry.json")
    monkeypatch.setattr(vid, "EVENTS_FILE", tmp_path / "events.jsonl")
    vid.save_speaker_profile("owner", "owner", [{"embedding": np.ones(55), "speaker_vector": np.ones(512)}] * 3)
    gate = LiveSpeakerGate()
    monkeypatch.setattr(live_speaker_gate, "gate", lambda: gate)
    cmd = {"action": "speaker_gate", "owner_only": True, "enabled": True}
    assert "dry_run=true" in smart_desk.run(dict(cmd, dry_run=True))
    assert not gate.policy[1]
    assert "enabled=true" in smart_desk.run(cmd)
    assert gate.policy[1]
    assert "enabled=false" in smart_desk.run(dict(action="speaker_gate", enabled=False))


def test_desktop_snapshot_masks_sensitive_title_even_after_truncation(monkeypatch):
    import ctypes
    from core import behavior_guard, situation
    title = "Private meeting " * 7 + " — Gmail"
    u32 = Mock()
    u32.GetForegroundWindow.return_value = 4321
    u32.GetWindowTextLengthW.return_value = len(title)
    u32.GetWindowTextW.side_effect = lambda h, buf, n: setattr(buf, "value", title)
    monkeypatch.setattr(ctypes, "windll", Mock(user32=u32), raising=False)
    monkeypatch.setattr(situation._live_desktop_snapshot, "_cache", None, raising=False)
    guard = behavior_guard.BehaviorGuard()
    monkeypatch.setattr(behavior_guard, "_GUARD", guard)
    result = situation._live_desktop_snapshot()
    assert "[private]" in result and "Private meeting" not in result
    assert guard._last_title == "4321"
