"""Streaming tests with synthetic PCM, an isolated recognizer and no real launches."""
import asyncio
from unittest.mock import Mock

import pytest

from core import live_session, windows_prefix


def test_primary_text_opens_before_user_finishes_and_only_once(monkeypatch):
    async def run():
        live = live_session.LiveSession(Mock(), early=True)
        started = asyncio.Event()
        loop = asyncio.get_running_loop()
        calls = []
        def launch(target):
            calls.append(target)
            loop.call_soon_threadsafe(started.set)
            return "status=started"
        monkeypatch.setattr(live_session, "_launch", launch)
        live.partial("Open")
        live.partial("Open GitHub")
        await asyncio.wait_for(started.wait(), .8)
        assert not live.turn.text
        for i in range(15):
            live.partial("Open GitHub, sign in and create a repository " + str(i))
        live.commit("Open GitHub, sign in and create a repo called Alpha, no sorry Bravo")
        assert "status=started" in await live.intercept(
            live.turn, "browser_control", {"action": "go_to", "url": "https://github.com/"})
        assert calls == ["https://github.com"]
        live.close()
    asyncio.run(run())


def test_late_stop_blocks_further_tools(monkeypatch):
    async def run():
        live = live_session.LiveSession(Mock(), early=True)
        launch = Mock(return_value="status=started")
        monkeypatch.setattr(live_session, "_launch", launch)
        live.local_prefix("open git hub")
        await asyncio.sleep(.2)
        live.commit("Open GitHub, actually don't open it")
        assert "cancelled" in await live.intercept(live.turn, "browser_control", {"action": "click"})
        launch.assert_called_once()
        live.close()
    asyncio.run(run())


@pytest.mark.parametrize("event", ["mute", "close", "speech", "interrupt", "busy", "normal"])
def test_worker_receives_only_gated_prefix_and_discards_late_result(monkeypatch, event):
    async def run():
        allowed = True
        live = live_session.LiveSession(Mock(), early=True)
        launch = Mock(return_value="status=started")
        monkeypatch.setattr(live_session, "_launch", launch)
        detector = windows_prefix.WindowsPrefix(live, lambda: allowed)
        submitted = asyncio.Event()
        replies = asyncio.Queue()
        replies.put_nowait(b"READY\r\n")
        proc = Mock()
        proc.stdout.readline = replies.get
        proc.stdin.write = Mock(side_effect=lambda _: submitted.set())
        proc.stdin.drain = lambda: asyncio.sleep(0)
        worker = asyncio.create_task(detector._recognize(proc))
        try:
            async with asyncio.timeout(2):
                while not detector._ready:
                    await asyncio.sleep(.001)
                for _ in range(60):
                    detector.feed(bytes(2048))
                assert detector._queue.empty()
                for _ in range(18):
                    detector.feed(b"\x00\x20" * 1024)
                await submitted.wait()
                assert len(windows_prefix.base64.b64decode(proc.stdin.write.call_args.args[0])) == 32768
                if event == "mute":
                    allowed = False
                elif event == "close":
                    live.finish()
                elif event == "interrupt":
                    live.interrupt()
                elif event == "speech":
                    live.partial("don't open GitHub")
                elif event == "busy":
                    live.busy = True
                else:
                    live.partial("open")
                replies.put_nowait(b"git hub\r\n")
                await asyncio.sleep(.25)
                if event == "normal":
                    launch.assert_called_once_with("https://github.com")
                    assert not live.turn.text
                else:
                    launch.assert_not_called()
        finally:
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)
            live.close()
    asyncio.run(run())


def test_silence_disabled_and_long_turns_remain_bounded():
    live = live_session.LiveSession(Mock(), early=False)
    detector = windows_prefix.WindowsPrefix(live, lambda: True)
    detector._ready = True
    loud = b"\x00\x20" * 1024
    for _ in range(100):
        detector.feed(loud)
    assert detector._queue.empty() and not detector._pcm
    live.early = True
    for _ in range(400):
        detector.feed(loud)
    assert detector._queue.qsize() == 1 and not detector._pcm
    assert len(detector._queue.get_nowait()[-1]) == 65536
    for _ in range(40):
        detector.feed(bytes(2048))
    assert not detector._pcm and not detector._next


def test_voice_loop_still_delivers_all_frames_if_preview_fails():
    from main import JarvisLive
    import time

    async def run():
        jarvis = JarvisLive.__new__(JarvisLive)
        jarvis.out_queue = asyncio.Queue()
        jarvis.ui = Mock(muted=False)
        jarvis._phone_active = jarvis._wake_enabled = jarvis._ptt_enabled = False
        prefix = Mock()
        prefix.feed.side_effect = RuntimeError("optional preview unavailable")
        delivered = []
        now = time.monotonic()
        for data, timestamp in [(b"phone", None), (b"old", now - 5), (b"mic", now), (b"continued", now)]:
            if timestamp is None:
                jarvis.out_queue.put_nowait({"data": data, "mime_type": "audio/pcm"})
            else:
                jarvis._queue_mic(data, timestamp, prefix)

        async def send(*, audio):
            delivered.append(audio.data)
            if len(delivered) == 4:
                raise asyncio.CancelledError

        jarvis.session = Mock(send_realtime_input=send)
        assert [call.args[0] for call in prefix.feed.call_args_list] == [b"mic", b"continued"]
        jarvis.ui.write_log.assert_called_once()
        with pytest.raises(asyncio.CancelledError):
            await jarvis._send_realtime()
        assert delivered == [b"phone", b"old", b"mic", b"continued"]

    asyncio.run(run())
