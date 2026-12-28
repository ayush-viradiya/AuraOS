"""Exercise voice capture and routing without access to a physical mic."""
import asyncio
import threading
import time
from unittest.mock import Mock, MagicMock

import numpy as np
import pytest

from core import live_speaker_gate as gate, voice_enrollment as setup, voice_id as vid
from core import live_session, speaker_model


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(vid, "REGISTRY_FILE", tmp_path / "voices.json")
    monkeypatch.setattr(vid, "EVENTS_FILE", tmp_path / "events.jsonl")
    monkeypatch.setattr(vid, "PLAYBACK", threading.Event())


def sample(index, *, legacy=False):
    info = {"embedding": np.ones(55)}
    if not legacy:
        v = np.zeros(512)
        v[0] = 1
        v[index+1] = .2
        info["speaker_vector"] = v.tolist()
    return info


def test_old_profiles_require_deliberate_input_and_new_ones_persist():
    vid.save_speaker_profile("User", "owner", [sample(0, legacy=True)] * 10)
    first = gate.LiveSpeakerGate()
    assert first.restore() == "manual" and first.manual
    with pytest.raises(ValueError):
        first.configure(owner_only=True)
    vid.save_speaker_profile("User", "owner", [sample(i) for i in range(3)])
    assert first.restore() == "neural" and not first.manual
    assert gate.LiveSpeakerGate().restore() == "neural"
    first.configure(enabled=False)
    assert gate.LiveSpeakerGate().restore() == "off"
    first.configure(enabled=True)
    assert gate.LiveSpeakerGate().restore() == "neural"


def test_neural_match_does_not_use_similar_pitch_or_old_features():
    vid.save_speaker_profile("User", "owner", [sample(i) for i in range(3)])
    assert vid.identify_speaker(sample(5), False)["status"] == "owner"
    stranger = sample(5)
    stranger["speaker_vector"] = [0] * 511 + [1]
    assert vid.identify_speaker(stranger, False)["status"] == "unknown"
    vid.save_speaker_profile("Other", "friend", [sample(i+3) for i in range(3)])
    assert vid.identify_speaker(sample(5), False)["status"] == "ambiguous"


def test_no_speech_or_playback_does_not_count(monkeypatch):
    stream = Mock()
    stream.read.return_value = (np.zeros((4096, 1), dtype="f"), False)
    monkeypatch.setattr(speaker_model, "analyze", lambda *args: {"speech_ms": 0, "tail_ms": 0})
    for speaking in [False, True]:
        if speaking:
            vid.PLAYBACK.set()
        log = []
        vp, msg = setup.capture(stream, {"started": time.monotonic(), "line": "go"}, log.append)
        assert vp is None and "No clear" in msg
        assert log == ([] if speaking else ["go"])


def test_timeout_preserves_existing_profile(monkeypatch):
    vid.save_speaker_profile("Original", "owner", [sample(i) for i in range(3)])
    old = vid.REGISTRY_FILE.read_bytes()
    monkeypatch.setattr(speaker_model, "prepare", lambda: None)
    monkeypatch.setattr("sounddevice.InputStream", MagicMock())
    monkeypatch.setattr("memory.config_manager.get_input_device", lambda: "")
    replies = iter([(sample(1), ""), (sample(1), ""), (sample(2), "")] + [(None, "silence")] * 6)
    monkeypatch.setattr(setup, "capture", lambda *args: next(replies))
    log = []
    with pytest.raises(ValueError, match="Too few"):
        setup.collect("New", "owner", 3, "", log.append, wait_ready=lambda: None)
    assert vid.REGISTRY_FILE.read_bytes() == old
    assert [line for line in log if line.startswith("Accepted")] == ["Accepted 1/3.", "Accepted 2/3."]


def test_status_question_cannot_disable_filter():
    async def check():
        live = live_session.LiveSession(Mock())
        for text, block in [("voice filter status", True), ("voice filter band karo", False)]:
            turn = live.commit(text)
            result = await live.intercept(turn, "smart_desk", {"action": "speaker_gate", "enabled": False})
            assert bool(result) == block
            live.finish()
    asyncio.run(check())


def test_dashboard_chunks_are_checked_before_forwarding(monkeypatch):
    import main
    async def check():
        app = main.JarvisLive.__new__(main.JarvisLive)
        app._phone_active = app._is_speaking = app._ptt_enabled = False
        app.ui = Mock(muted=False)
        queue = asyncio.Queue()
        app._dashboard = Mock(_phone_audio_queue=queue)
        app.out_queue = asyncio.Queue()
        g = gate.LiveSpeakerGate(owner_only=True)
        g.feed_pcm = Mock(side_effect=[dict(status="unknown", allow=False), dict(status="owner", allow=True)])
        monkeypatch.setattr(gate, "gate", lambda: g)
        task = asyncio.create_task(app._relay_phone_audio())
        try:
            data = b"\x00\x20" * 1024
            for i in range(8):
                queue.put_nowait({"data": data * 4})
            async with asyncio.timeout(3):
                frames = [(await app.out_queue.get())["data"] for _ in range(32)]
            assert frames == [bytes(len(data))] * 16 + [data] * 16
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    asyncio.run(check())


def test_local_model_rejects_silence_and_noise():
    import importlib.util
    from pathlib import Path
    if not (importlib.util.find_spec("faster_whisper") and
            list((Path(__file__).resolve().parents[1] / "models/speaker").glob("*.onnx"))):
        pytest.skip("optional local speaker model unavailable")
    try:
        for x in [np.zeros(32000), np.random.default_rng(917).normal(0, .04, 32000)]:
            assert "vector" not in speaker_model.analyze(x, "enroll")
    finally:
        speaker_model.close()
