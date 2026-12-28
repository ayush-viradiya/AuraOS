"""Voice-loop checks with fake recognition, tool receipts and model streams."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from providers.base import FunctionCall
from providers.engine_pipeline import PipelineEngine
from providers.stt_whisper import WhisperSTT


class Model:
    def __init__(self, calls=()):
        self.calls = calls
        self.history = []

    async def chat(self, messages, tools):
        self.history.append(messages)
        if len(self.history) == 1 and self.calls:
            yield {"tool_calls": self.calls}
        else:
            yield {"text": "Okay."}


def result(id_):
    return SimpleNamespace(id=id_, response={"result": "received"})


async def input_text(engine, text):
    await engine.send_client_content(turns={"parts": [{"text": text}]})


async def say(engine):
    await engine.send_realtime_input(audio={"data": bytes(6400)})
    return await engine.flush_microphone()


def test_typed_steering_and_turn_boundaries_during_queued_speech():
    async def run():
        commits = []
        stt = WhisperSTT({"backend": "local"})
        stt.transcribe = AsyncMock(return_value="start a different draft")
        model = Model([FunctionCall("1", "lookup", {})])
        engine = PipelineEngine(model, stt=stt, on_speech=commits.append,
                                on_partial=lambda _: pytest.fail("preview while busy"),
                                on_turn_end=lambda: commits.append("end"))

        async def typed(text):
            await engine.send_client_content(turns={"parts": [{"text": text}]}, user_text=True)

        await typed("get my tasks")
        await engine._gen
        await engine.send_realtime_input(audio={"data": bytes(96000)})
        await asyncio.sleep(0)
        assert not stt.transcribe.called
        await engine.flush_microphone()
        await typed("skip the first task")
        await typed("hello")
        assert commits == ["get my tasks", "skip the first task"]
        await engine.send_tool_response(function_responses=[result("1")])
        for _ in range(3):
            await engine._gen
        assert commits == ["get my tasks", "skip the first task", "end",
                           "start a different draft", "end", "hello", "end"]
        await engine.close()
        events = [m async for m in engine.receive()]
        heard = [m.server_content.input_transcription.text for m in events
                 if m.server_content and m.server_content.input_transcription]
        assert heard == ["start a different draft"]
    asyncio.run(run())


def test_steer_now_keep_receipts_together_and_defer_alert():
    async def run():
        texts = ["skip the first task", "add suggestions at the top"]
        stt = SimpleNamespace(transcribe=AsyncMock(side_effect=texts))
        model = Model([FunctionCall(str(i), "lookup", {"q": i}) for i in range(2)])
        observed = []

        def on_speech(text):
            observed.append(text)
            return "updated " + text

        engine = PipelineEngine(model, stt=stt, on_speech=on_speech)
        await input_text(engine, "get my tasks")
        await engine._gen
        await input_text(engine, "[SYSTEM_ALERT] no save")
        assert not engine.superseded("0")
        await say(engine)
        assert engine.superseded("0") and engine.superseded("1")
        assert not engine.superseded("other")
        await engine.send_tool_response(function_responses=[result("1")])
        assert engine.superseded("0") and not engine.superseded("1")
        await say(engine)
        assert observed == texts
        assert len(model.history) == 1
        assert [m["role"] for m in engine._history] == ["user", "assistant", "tool"]
        await engine.send_tool_response(function_responses=[result("0")])
        assert not engine.superseded("0")
        await engine._gen
        await engine._gen
        assert [m["role"] for m in model.history[1]] == [
            "user", "assistant", "tool", "tool", "user", "user"]
        assert [m["content"] for m in model.history[1][-2:]] == ["updated " + t for t in texts]
        assert model.history[2][-1]["content"].startswith("[SYSTEM_ALERT]")
        await engine.close()
        events = [m async for m in engine.receive()]
        assert [m.server_content.input_transcription.text for m in events
                if m.server_content and m.server_content.input_transcription] == texts
    asyncio.run(run())


def test_superseded_id_can_be_reused_by_a_later_batch():
    async def run():
        class Reuse:
            async def chat(self, messages, tools):
                yield {"tool_calls": [FunctionCall("1", "lookup", {"query": messages[-1]["content"]})]}

        engine = PipelineEngine(Reuse(), on_speech=lambda _: None)
        await input_text(engine, "first")
        await engine._gen
        engine.interrupt()
        assert engine.superseded("1")
        await input_text(engine, "second")
        await engine.send_tool_response(function_responses=[result("1")])
        await engine._gen
        assert "1" in engine._awaiting and not engine.superseded("1")
        await engine.close()
    asyncio.run(run())


def test_receipt_during_recognition_waits_for_correction():
    async def run():
        entered = asyncio.Event()
        release = asyncio.Event()

        async def recognize(*args):
            entered.set()
            await release.wait()
            return "open Chrome, actually Firefox"

        model = Model([FunctionCall("1", "lookup", {})])
        engine = PipelineEngine(model, stt=SimpleNamespace(transcribe=recognize),
                                on_speech=lambda _: None)
        await input_text(engine, "find my browser")
        await engine._gen
        pending = asyncio.create_task(say(engine))
        await asyncio.wait_for(entered.wait(), 2)
        await engine.send_tool_response(function_responses=[result("1")])
        await asyncio.sleep(0)
        assert len(model.history) == 1
        release.set()
        await pending
        await engine._gen
        assert len(model.history) == 2 and model.history[1][-1]["content"] == "open Firefox"
        await engine.close()
    asyncio.run(run())


def test_amendment_supersedes_stale_model_call():
    async def run():
        entered = asyncio.Event()

        class Slow:
            async def chat(self, messages, tools):
                if len(messages) > 1:
                    yield {"text": "Updated."}
                    return
                entered.set()
                try:
                    await asyncio.Event().wait()
                except asyncio.CancelledError:
                    yield {"tool_calls": [FunctionCall("1", "old_target", {})]}

        stt = SimpleNamespace(transcribe=AsyncMock(return_value="skip the first task"))
        engine = PipelineEngine(Slow(), stt=stt, on_speech=lambda _: None)
        await input_text(engine, "draft")
        await asyncio.wait_for(entered.wait(), 2)
        old = engine._gen
        await say(engine)
        await asyncio.wait_for(asyncio.gather(old, engine._gen), 2)
        await engine.close()
        events = [m async for m in engine.receive()]
        assert not any(m.tool_call for m in events)
        assert engine._history[-1]["content"] == "Updated."
    asyncio.run(run())


def test_speech_after_interrupt_cannot_resurrect_queued_edit():
    async def run():
        model = Model([FunctionCall("1", "lookup", {})])
        stt = SimpleNamespace(transcribe=AsyncMock(side_effect=["skip the first task", "what time is it"]))
        engine = PipelineEngine(model, stt=stt, on_speech=lambda _: None)
        await input_text(engine, "get tasks")
        await engine._gen
        await say(engine)
        engine.interrupt()
        await say(engine)
        await engine.send_tool_response(function_responses=[result("1")])
        await engine._gen
        assert model.history[1][-1]["content"] == "what time is it"
        assert not any(m["content"] == "skip the first task" for m in model.history[1])
        await engine.close()
    asyncio.run(run())


@pytest.mark.parametrize("auto_turn", [False, True])
def test_local_preview_once_and_never_a_model_turn(auto_turn):
    async def run():
        observed = []
        final = []
        stt = WhisperSTT({"backend": "local"})
        stt.transcribe = AsyncMock(side_effect=["open GitHub", "open GitHub and check projects"])
        model = Model()
        engine = PipelineEngine(model, stt=stt, on_speech=final.append, on_partial=observed.append)
        engine.auto_turn = auto_turn
        frame = b"\x00\x40" * 1600
        for _ in range(37):
            await engine.send_realtime_input(audio={"data": frame})
            await asyncio.sleep(0)
        assert observed == ["open GitHub"] and not final and not model.history
        assert not engine._history and engine._queue.empty()
        await engine.flush_microphone()
        await engine._gen
        assert stt.transcribe.await_count == 2
        assert stt.transcribe.await_args.args[0] == frame * 37
        assert final == ["open GitHub and check projects"]
        assert len(model.history) == 1
        await engine.close()
    asyncio.run(run())


@pytest.mark.parametrize("mode", ["api", "disabled", "unknown"])
def test_no_extra_transcriptions(mode):
    async def run():
        stt = (SimpleNamespace(backend="local") if mode == "unknown"
               else WhisperSTT({"backend": "api" if mode == "api" else "local"}))
        stt.transcribe = AsyncMock(return_value="hello")
        engine = PipelineEngine(Model(), stt=stt, on_partial=lambda _: pytest.fail("unexpected preview"))
        if mode == "disabled":
            engine.on_partial = None
        await engine.send_realtime_input(audio={"data": bytes(96000)})
        await asyncio.sleep(0)
        assert not stt.transcribe.called
        await engine.flush_microphone()
        await engine._gen
        stt.transcribe.assert_awaited_once()
        await engine.close()
    asyncio.run(run())


@pytest.mark.parametrize("event", ["flush", "interrupt", "disable", "mode"])
def test_stale_prefix_never_dispatched(event):
    async def run():
        observed = []
        started, release = asyncio.Event(), asyncio.Event()
        stt = WhisperSTT({"backend": "local"})
        calls = []

        async def recognize(*args):
            calls.append("transcribe")
            started.set()
            await release.wait()
            return "open GitHub"

        stt.transcribe = recognize
        engine = PipelineEngine(Model(), stt=stt, on_partial=observed.append)
        await engine.send_realtime_input(audio={"data": bytes(96000)})
        await asyncio.wait_for(started.wait(), 2)
        if event == "flush":
            final = asyncio.create_task(engine.flush_microphone())
            await asyncio.sleep(0)
        elif event == "interrupt":
            engine.interrupt()
        elif event == "mode":
            engine.set_auto_turn(True)
        else:
            engine.on_partial = None
        assert len(calls) == 1
        release.set()
        await engine._preview_task
        if event == "flush":
            await final
            assert len(calls) == 2
        assert not observed
        await engine.close()
    asyncio.run(run())
