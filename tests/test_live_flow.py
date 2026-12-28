"""Voice receiver, launch and correction regressions. No live mic, accounts or uploads."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
import time

import pytest

from core import live_draft, live_session as voice
from core.live_operator import parse_amendments
from core.windows_prefix import WindowsPrefix
from plugins import live_operator
from providers.base import Msg, FunctionCall


PROJECT = (
    "Open GitHub and prepare a new repository named JARVIS, no sorry JARVIS Version 2, "
    "actually let's call it AuraOS Intelligence, and I want to upload my AuraOS folder, "
    "wait actually use JARVIS-OS folder instead, keep the repository public, no make it "
    "private for now, and before doing anything else show me what you understood and which files you found."
)


def test_automatic_review_reuses_last_spoken_values(tmp_path, monkeypatch):
    folder = tmp_path / "JARVIS-OS"
    folder.mkdir()
    (folder / "demo.py").touch()
    monkeypatch.setattr(live_operator, "_roots", lambda _: [tmp_path])
    ui = Mock()
    live = voice.LiveSession(ui, auto_review=True)

    async def check():
        live.partial(PROJECT)
        ui.show_content.assert_not_called()
        assert "private" in ui.show_operator_hint.call_args.args[0]
        live.speech(PROJECT)
        turn = live.turn
        assert turn.review == {"repo_name": "AuraOS Intelligence", "folder": "JARVIS-OS",
                               "visibility": "private"}
        live.finish()
        await asyncio.wait_for(turn.review_job, 2)
        result = await live.intercept(turn, "live_operator", {"folder": "AuraOS"})
        assert "uploaded=false" in result and "matches=1" in result
        ui.show_content.assert_called_once()
        assert "demo.py" in ui.show_content.call_args.args[1]
        live.speech("Actually name it Friday AI")
        assert live.turn.review == {**turn.review, "repo_name": "Friday AI"}
        live.speech("Actually change its name to Friday AI Version 2 and make it public")
        assert live.turn.review == {**turn.review, "repo_name": "Friday AI Version 2", "visibility": "public"}
        await asyncio.gather(*live._jobs)
        assert ui.show_content.call_count == 2
        assert "Friday AI Version 2" in ui.show_content.call_args.args[1]
        live.close()

    asyncio.run(check())


def test_progressive_launch_correction_and_deduplication(monkeypatch):
    launch = Mock(return_value="status=started")
    monkeypatch.setattr(voice, "_launch", launch)

    async def check():
        live = voice.LiveSession(Mock(), early=True)
        live.partial("Open Git")
        live.local_prefix("Open Gmail")
        assert not live._pending
        live.local_prefix("Open Git Hub")
        await asyncio.sleep(.18)
        await live.turn.opening
        assert not live.turn.text
        live.commit("Open GitHub, actually sorry, open Gmail instead.")
        assert live.turn.corrected_target == "https://mail.google.com"
        assert "switched" in await live.intercept(live.turn, "browser_control",
                                                  {"action": "go_to", "url": "github.com/"})
        assert "started" in await live.intercept(live.turn, "browser_control",
                                                 {"action": "go_to", "url": "https://mail.google.com/"})
        assert [call.args[0] for call in launch.call_args_list] == ["https://github.com", "https://mail.google.com"]
        live.close()

    asyncio.run(check())


@pytest.mark.parametrize("chunks", [
    ["Op", "en", "Git", "Hub", "and sign in"],
    ["Open", "Open Git", "GitHub and sign in"],
    ["Open GitHub", "GitHub and sign in"],
    ["Open G", "it", "Hub and sign in"],
])
def test_split_or_overlapping_fragments(chunks):
    text = ""
    for chunk in chunks:
        text = voice.merge_chunk(text, chunk)
    assert text == "Open GitHub and sign in"


def test_noisy_room_keeps_all_twelve_speech_blocks():
    buffer = voice.BargeBuffer()
    assert not buffer.feed(b"echo", False, 12)
    for i in range(11):
        assert not buffer.feed(i, True, 12)
    assert buffer.feed(11, True, 12) == tuple(range(12))


def test_final_recognition_can_correct_local_target_without_losing_the_rest(monkeypatch):
    launch = Mock(return_value="status=started")
    monkeypatch.setattr(voice, "_launch", launch)

    async def check():
        live = voice.LiveSession(Mock(), early=True)
        live.local_prefix("Open Gmail")
        await asyncio.sleep(.2)
        await live.turn.opening
        request = live.speech("Open GitHub and prepare a repository named Orion")
        await live.turn.opening
        assert "Orion" in request
        assert [call.args[0] for call in launch.call_args_list] == ["https://mail.google.com", "https://github.com"]
        live.close()
    asyncio.run(check())


@pytest.mark.parametrize("phrase", [
    "Tell me how to open GitHub", "Open GitHub or Gmail", "Open GitHub on my phone",
    "Don't open GitHub", "If I say open GitHub what happens?",
])
def test_model_must_not_turn_mentions_into_launch(phrase):
    live = voice.LiveSession(Mock(), early=True)
    live.speech(phrase)
    assert not live.turn.opening
    assert asyncio.run(live.intercept(live.turn, "browser_control",
                                     {"action": "go_to", "url": "github.com"})).startswith("status=ask")


def test_preview_recovers_from_constant_background():
    live = voice.LiveSession(Mock(), early=True)
    detector = WindowsPrefix(live, lambda: True)
    detector._ready = True
    for _ in range(100):
        detector.feed(b"\x60\x01" * 1024)
    assert not detector._next and detector._queue.empty()
    for _ in range(18):
        detector.feed(b"\x00\x20" * 1024)
    assert detector._queue.qsize() == 1


def _desktop():
    from main import JarvisLive
    jarvis = JarvisLive.__new__(JarvisLive)
    jarvis._engine = None
    jarvis._phone_active = jarvis._wake_enabled = jarvis._ptt_enabled = False
    jarvis._interrupted = False
    jarvis._turn_done_event = asyncio.Event()
    jarvis._visemes = Mock()
    jarvis.ui = Mock(muted=False)
    jarvis.out_queue = asyncio.Queue(maxsize=5)
    return jarvis


def test_slow_send_does_not_stall_local_mic_or_bypass_mute(monkeypatch):
    launch = Mock(return_value="status=started")
    monkeypatch.setattr(voice, "_launch", launch)

    async def check():
        jarvis = _desktop()
        blocked = asyncio.Event()
        async def send(**kw):
            blocked.set()
            await asyncio.Event().wait()
        jarvis.session = Mock(send_realtime_input=send)
        live = voice.LiveSession(jarvis.ui, early=True)
        preview = Mock()
        preview.feed.side_effect = lambda _: live.local_prefix("open github")
        jarvis.out_queue.put_nowait({"data": b"prior"})
        sender = asyncio.create_task(jarvis._send_realtime())
        try:
            await asyncio.wait_for(blocked.wait(), 2)
            jarvis.ui.muted = True
            jarvis._queue_mic(b"muted", time.monotonic(), preview)
            jarvis.ui.muted = False
            jarvis._queue_mic(b"allowed", time.monotonic(), preview)
            await asyncio.sleep(.2)
            await live.turn.opening
            preview.feed.assert_called_once_with(b"allowed")
            launch.assert_called_once_with("https://github.com")
            assert jarvis.out_queue.qsize() == 1
        finally:
            live.close()
            sender.cancel()
            await asyncio.gather(sender, return_exceptions=True)
    asyncio.run(check())


def test_receiver_empty_final_marker_and_repeated_after_tool(monkeypatch):
    launch = Mock(return_value="status=started")
    monkeypatch.setattr(voice, "_launch", launch)

    async def check():
        jarvis = _desktop()
        jarvis._pending_vision = None
        jarvis._live = voice.LiveSession(jarvis.ui, early=True)
        responded = asyncio.Event()
        async def receive():
            yield Msg.heard("Open G")
            yield Msg.heard("itHub")
            final = Msg.heard("")
            final.server_content.input_transcription.finished = True
            yield final
            assert jarvis._live.turn.text == "Open GitHub"
            yield Msg.calls([FunctionCall("a", "browser_control", {"action": "go_to", "url": "github.com"})])
            await responded.wait()
            yield Msg.heard("Open GitHub")
            await asyncio.sleep(.2)
            raise asyncio.CancelledError
        jarvis._execute_tool = AsyncMock()
        jarvis.session = SimpleNamespace(receive=receive, send_tool_response=AsyncMock(
            side_effect=lambda **_: responded.set()))
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(jarvis._receive_audio(), 3)
        launch.assert_called_once_with("https://github.com")
        jarvis._execute_tool.assert_not_called()
    asyncio.run(check())


@pytest.mark.parametrize("tool, allowed", [("web_search", True), ("computer_control", False)])
def test_receiver_can_launch_during_lookup_but_never_steal_desktop_focus(monkeypatch, tool, allowed):
    async def check():
        jarvis = _desktop()
        jarvis._live = voice.LiveSession(jarvis.ui, early=True)
        started = asyncio.Event()
        release = asyncio.Event()
        launch = Mock(return_value="status=started")
        monkeypatch.setattr(voice, "_launch", launch)

        async def execute(fc):
            started.set()
            await release.wait()

        async def receive():
            yield Msg.heard("first request")
            yield Msg.calls([FunctionCall("a", tool, {})])
            await started.wait()
            yield Msg.heard("Open GitHub")
            await asyncio.sleep(.22)
            if allowed:
                await jarvis._live.turn.opening
                launch.assert_called_once_with("https://github.com")
            else:
                launch.assert_not_called()
            assert not jarvis._live.turn.text
            raise asyncio.CancelledError

        jarvis._execute_tool = execute
        jarvis.session = SimpleNamespace(receive=receive)
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(jarvis._receive_audio(), 3)
    asyncio.run(check())


def test_new_input_after_local_interruption_starts_fresh_turn():
    async def check():
        jarvis = _desktop()
        jarvis._live = voice.LiveSession(jarvis.ui)
        jarvis._cut_playback = Mock()
        jarvis._receiving_reply = True

        async def receive():
            yield Msg.heard("old instruction")
            jarvis._interrupt_on_loop()
            new = Msg.heard("Open GitHub")
            new.server_content.input_transcription.finished = True
            yield new
            assert not jarvis._interrupted
            assert jarvis._live.turn.text == "Open GitHub"
            raise asyncio.CancelledError
        jarvis.session = SimpleNamespace(receive=receive)
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(jarvis._receive_audio(), 3)
    asyncio.run(check())


@pytest.mark.parametrize("cmd, numbers", [
    ("Remove task four and task seven", [4, 7]),
    ("Task 1 aur task 4 hata do", [1, 4]),
    ("Remove task two, actually task seven instead", [7]),
    ("Remove tasks two, four and seven, no sorry eight", [2, 4, 8]),
])
def test_spoken_task_edits(cmd, numbers):
    assert [a.value for a in parse_amendments(cmd)] == numbers


def test_screen_draft_hinglish_and_interrupt(monkeypatch):
    import threading
    from actions import screen_processor
    start, finish = threading.Event(), threading.Event()
    monkeypatch.setattr(live_draft, "_draft", None)
    monkeypatch.setattr(live_draft, "_previous", None)
    monkeypatch.setattr(screen_processor, "_capture_screen", lambda: (b"demo", "image/jpeg"))
    def read(_):
        start.set()
        assert finish.wait(3)
        return ("One", "Two"), frozenset()
    monkeypatch.setattr(live_draft, "_read_screen", read)
    ui = Mock()
    live = voice.LiveSession(ui, auto_draft=True)
    live.speech("Meri screen par tasks ki list mat bana do")
    assert not live_draft.active()
    try:
        live.speech("Meri screen dekh kar pending tasks ki list bana do")
        assert start.wait(2)
        live.speech("Ruk jao")
        assert not live_draft.active()
    finally:
        finish.set()
        until = time.monotonic() + 3
        while live_draft._scanning and time.monotonic() < until:
            time.sleep(.01)
    assert not live_draft.active()
    ui.show_content.assert_not_called()
    live_draft.run({"action": "create", "items": ["One", "Two", "Three"]}, ui)
    live.speech("Pehla task ho gaya aur sabse upar suggestions add kar do")
    live.speech("Replace task two with Check the microphone")
    shown = ui.show_content.call_args.args[1]
    assert "One" not in shown and "Check the microphone" in shown and "## Suggestions" in shown
