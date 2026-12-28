"""Exercise the early launch path with no Gemini events or live microphone."""
import asyncio
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from core import live_session, windows_prefix as prefix


def model_for(text, score=-.2, silence=.02):
    segment = SimpleNamespace(text=text, avg_logprob=score, no_speech_prob=silence)
    return Mock(transcribe=Mock(return_value=([segment], None)))


def preview_process(*messages):
    return SimpleNamespace(
        stdin=Mock(drain=AsyncMock()), stdout=Mock(readline=AsyncMock(side_effect=messages)),
        wait=AsyncMock(return_value=0), returncode=None, kill=Mock())


@pytest.mark.parametrize("phrase", [
    "Open GitHub and tell me", "Open Git Hub, and check", "Jarvis, open GitHub and",
    "Hey Jarvis, open GitHub then", "Please open GitHub and sign in.",
])
def test_only_a_fixed_target_leaves_decoder(phrase):
    assert prefix._decode(model_for(phrase), bytes(32768)) == ("github", True)


@pytest.mark.parametrize("phrase", [
    "Don't open GitHub", "Do I open GitHub?", "Open GitHub on my phone", "Open GitHub Desktop",
    "Open GitHub and then cancel", "Open GitHub or Gmail", "Open GitHub.example",
    "Open GitHub, actually no", "Open GitHub?", "Open GitHub and don't open it",
    "What if I say open GitHub and", "GitHub and",
])
def test_no_implicit_or_negated_early_open(phrase):
    assert prefix._decode(model_for(phrase), bytes(32768)) is None


def test_uncertain_or_silent_rejected():
    for model in [model_for("Open GitHub and", score=-1.4), model_for("Open GitHub and", silence=.9)]:
        assert prefix._decode(model, bytes(32768)) is None


@pytest.mark.parametrize("case", ["continuation", "repeat", "mute", "cancel", "provider", "late"])
def test_voice_to_launch_without_waiting_for_final_text(monkeypatch, case):
    async def check():
        allowed = True
        live = live_session.LiveSession(Mock(), early=True)
        launch = Mock(return_value="status=started")
        reply = b"bare github\n" if case == "repeat" else b"continued github\n"
        proc = preview_process(b"READY\n", reply, reply)
        monkeypatch.setattr(live_session, "_launch", launch)
        monkeypatch.setattr(prefix, "_start_neural", AsyncMock(return_value=proc))
        detector = prefix.WindowsPrefix(live, lambda: allowed)
        task = asyncio.create_task(detector._listen_local())
        try:
            async with asyncio.timeout(3):
                while not detector._neural_ready:
                    await asyncio.sleep(.005)
                live.partial("Op")
                live.partial("Open Git")
                for _ in range(13):
                    detector.feed(b"\x00\x20" * 1024)
                if case == "mute":
                    allowed = False
                elif case == "cancel":
                    live.interrupt()
                elif case == "provider":
                    live.partial("Open GitHub on my phone")
                elif case == "late":
                    detector.reset()
                elif case == "repeat":
                    await asyncio.sleep(.16)
                    assert not live.turn.opening
                    for _ in range(5):
                        detector.feed(b"\x00\x20" * 1024)
                await asyncio.sleep(.2)
                if case in ("continuation", "repeat"):
                    assert not live.turn.text
                    assert live.turn.launch_source == "Whisper"
                    await live.turn.opening
                    live.commit("Open GitHub and explain how repositories work")
                    await live.intercept(live.turn, "browser_control",
                                         {"action": "go_to", "url": "https://github.com"})
                    launch.assert_called_once_with("https://github.com")
                else:
                    launch.assert_not_called()
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            live.close()
        proc.stdin.close.assert_called_once()
        proc.wait.assert_awaited_once()

    asyncio.run(check())


def test_noisy_start_rearms_before_the_command():
    live = live_session.LiveSession(Mock(), early=True)
    detector = prefix.WindowsPrefix(live, lambda: True)
    detector._neural_ready = True
    for _ in range(5):
        detector.feed(b"\x00\x20" * 1024)
    for _ in range(18):
        detector.feed(bytes(2048))
    assert detector._neural.empty() and not detector._pcm
    for _ in range(13):
        detector.feed(b"\x00\x20" * 1024)
    assert detector._neural.qsize() == 1


@pytest.mark.parametrize("reply", [b"", b"continued arbitrary\n", b"wrong github\n"])
def test_native_worker_failure_keeps_other_recognition_alive(monkeypatch, reply):
    async def check():
        live = live_session.LiveSession(Mock(), early=True)
        detector = prefix.WindowsPrefix(live, lambda: True)
        detector._ready = True
        proc = preview_process(b"READY\n", reply)
        monkeypatch.setattr(prefix, "_start_neural", AsyncMock(return_value=proc))
        launch = Mock(return_value="status=started")
        monkeypatch.setattr(live_session, "_launch", launch)
        task = asyncio.create_task(detector._listen_local())
        async with asyncio.timeout(3):
            while not detector._neural_ready:
                await asyncio.sleep(.005)
            for _ in range(13):
                detector.feed(b"\x00\x20" * 1024)
            await task
            assert not detector._neural_ready and detector._ready
            assert not live.turn.opening and not live._pending
            live.partial("Open GitHub and")
            await asyncio.sleep(.2)
            await live.turn.opening
            launch.assert_called_once_with("https://github.com")
        live.close()
    asyncio.run(check())


@pytest.mark.skipif(sys.platform != "win32" or not (prefix._MODEL_DIR / "model.bin").exists(),
                    reason="Needs the optional Windows Whisper preview installation")
def test_qt_loaded_before_real_preview_startup(monkeypatch):
    # The bundled Qt runtime and CTranslate2 crashed in the same process.
    pytest.importorskip("PyQt6.QtWidgets")
    from importlib.util import find_spec
    if find_spec("faster_whisper") is None:
        pytest.skip("Optional faster-whisper package missing")
    monkeypatch.setattr(prefix, "_load_local_model",
                        lambda: pytest.fail("Model must not be loaded by the Qt process"))

    async def check():
        proc = await prefix._start_neural()
        try:
            assert (await asyncio.wait_for(proc.stdout.readline(), 25)).strip() == b"READY"
            assert await prefix._neural_result(proc, bytes(prefix._WHISPER[0])) is None
        finally:
            await prefix._stop_worker(proc)
        assert proc.returncode == 0
    asyncio.run(check())
