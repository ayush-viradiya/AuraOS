"""Offline conversation tests with deterministic speech, model and tool events."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from core.conversation import correction, user_request
from providers.base import FunctionCall, Msg
from providers.engine_pipeline import PipelineEngine


@pytest.mark.parametrize("original,expected", [
    ("Search for Python—actually, JavaScript tutorials", "Search for JavaScript tutorials"),
    ("Jarvis, open Chrome, actually open Firefox.", "Jarvis, open Firefox"),
    ("open Notes no actually Calculator", "open Calculator"),
    ("open Chrome, mera matlab Firefox", "open Firefox"),
    ("launch A, I meant B, make that C", "launch C"),
])
def test_clear_corrections(original, expected):
    assert user_request(original) == expected


@pytest.mark.parametrize("text", [
    "search for what actually happened",
    'search for "Python, actually JavaScript"',
    "open Chrome and Firefox, actually Edge",
    "open Chrome, actually the other one",
    "open Chrome, actually stop",
    "open Chrome, actually search for Firefox",
    "send Alex a message saying Python, actually JavaScript",
    "[SYSTEM_ALERT] open Chrome, actually Edge",
])
def test_ambiguous_or_literal_text_is_preserved(text):
    assert user_request(text) == text


def test_only_superseded_target_is_blocked():
    change = correction("open Chrome, actually Firefox")
    assert change.supersedes("open_app", {"app_name": "chrome"})
    assert not change.supersedes("open_app", {"app_name": "Firefox"})
    assert not change.supersedes("web_search", {"query": "Chrome"})


async def submit(engine, text):
    await engine.send_client_content(turns={"role": "user", "parts": [{"text": text}]})


class Echo:
    caps = {}

    async def chat(self, messages, tools):
        yield {"text": messages[-1]["content"]}


def test_recognized_speech_logged_verbatim_but_model_gets_final_target():
    async def check():
        text = "search for python, actually javascript"
        engine = PipelineEngine(Echo(), stt=SimpleNamespace(transcribe=AsyncMock(return_value=text)))
        engine._mic = [bytes(1600)]
        assert await engine.flush_microphone() == text
        await engine._gen
        assert engine._queue.get_nowait().server_content.input_transcription.text == text
        assert engine._history[0]["content"] == "search for javascript"
        await engine.close()
    asyncio.run(check())


def test_interrupt_finishes_turn_and_next_reply_is_audible():
    async def check():
        entered = asyncio.Event()

        class Voice:
            async def speak(self, text):
                if text == "First.":
                    entered.set()
                    await asyncio.Event().wait()
                yield b"sound"

        engine = PipelineEngine(Echo(), tts=Voice())
        await submit(engine, "First.")
        await asyncio.wait_for(entered.wait(), 2)
        engine.interrupt()
        await submit(engine, "Next.")
        await engine._gen
        await engine.close()
        messages = [m async for m in engine.receive()]
        ends = [m.server_content.interrupted for m in messages
                if m.server_content and m.server_content.turn_complete]
        assert ends == [True, False]
        assert [m.data for m in messages if m.data] == [b"sound"]
    asyncio.run(check())


@pytest.mark.parametrize("cut", [False, True])
def test_waiting_tool_keeps_followup_out_of_history(cut):
    async def check():
        class Tools:
            caps = {}

            async def chat(self, messages, tools):
                if len(messages) == 1:
                    yield {"tool_calls": [FunctionCall("one", "lookup", {})]}
                else:
                    yield {"text": "Received."}

        engine = PipelineEngine(Tools())
        await submit(engine, "check")
        await engine._gen
        if cut:
            engine.interrupt()
        await submit(engine, "next question")
        assert [m["role"] for m in engine._history] == ["user", "assistant"]
        reply = SimpleNamespace(id="one", name="lookup", response={"result": "found"})
        await engine.send_tool_response(function_responses=[reply])
        await engine._gen
        await engine._gen
        roles = [m["role"] for m in engine._history]
        assert roles == ["user", "assistant", "tool"] + ([] if cut else ["assistant"]) + ["user", "assistant"]
        await engine.send_tool_response(function_responses=[reply])
        assert len(engine._history) == len(roles)
        await engine.close()
    asyncio.run(check())


def test_continuous_audio_respects_maximum_turn(monkeypatch):
    from providers import engine_pipeline
    monkeypatch.setattr(engine_pipeline, "_VAD_MAX_TURN_S", 0.3)

    async def check():
        engine = PipelineEngine(Echo(), stt=SimpleNamespace(transcribe=AsyncMock(return_value="")))
        engine.auto_turn = True
        for _ in range(3):
            await engine.send_realtime_input(audio={"data": b"\x00\x40" * 1600})
        assert not engine._mic and not engine._vad_started
        engine._stt.transcribe.assert_awaited_once()
        await engine.close()
    asyncio.run(check())


def test_prompt_tool_json_is_never_spoken():
    async def check():
        class Model:
            caps = {"tools": True, "tool_format": "prompt"}

            async def chat(self, messages, tools):
                yield {"text": '{"tool":"lookup","args":{"query":"First sentence. '}
                yield {"text": 'Second sentence."}}'}

        config = SimpleNamespace(tools=[{"function_declarations": [{"name": "lookup"}]}])
        engine = PipelineEngine(Model(), config=config)
        await submit(engine, "look up the sentences")
        await engine._gen
        event = engine._queue.get_nowait()
        assert event.tool_call.function_calls[0].name == "lookup"
        assert engine._queue.empty()
        await engine.close()
    asyncio.run(check())


def test_same_batch_keeps_distinct_actions_only():
    async def check():
        class Model:
            caps = {}

            async def chat(self, messages, tools):
                yield {"tool_calls": [FunctionCall(str(i), "lookup", {"query": name})
                                      for i, name in enumerate(["one", "one", "two"])]}

        engine = PipelineEngine(Model())
        await submit(engine, "compare")
        await engine._gen
        calls = engine._queue.get_nowait().tool_call.function_calls
        assert [c.id for c in calls] == ["0", "2"]
        await engine.close()
    asyncio.run(check())


def test_ptt_mode_change_discards_partial_input():
    engine = PipelineEngine(Echo())
    engine._mic = [b"old"]
    engine._mic_bytes = 3
    engine._vad_started = True
    engine.set_auto_turn(True)
    assert engine.auto_turn and not engine._mic and not engine._mic_bytes and not engine._vad_started


def test_receive_loop_blocks_old_target_and_skips_remaining_calls_after_escape():
    from main import JarvisLive

    async def check():
        jarvis = JarvisLive.__new__(JarvisLive)
        jarvis._interrupted = False
        jarvis._pending_vision = None
        jarvis._turn_done_event = asyncio.Event()
        jarvis._visemes = Mock()
        jarvis._engine = Mock()
        jarvis._cut_playback = Mock()
        jarvis.ui = Mock()
        calls = [FunctionCall(str(i), "open_app", {"app_name": app})
                 for i, app in enumerate(["Chrome", "Firefox", "Calculator"])]

        async def receive():
            yield Msg.heard("open Chrome, actually Firefox")
            yield Msg.calls(calls)
            yield Msg.turn_end(interrupted=True)
            raise asyncio.CancelledError

        async def execute(fc):
            jarvis._interrupt_on_loop()
            return SimpleNamespace(response={"result": "called"})

        jarvis.session = SimpleNamespace(receive=receive, send_tool_response=AsyncMock())
        jarvis._execute_tool = AsyncMock(side_effect=execute)
        with pytest.raises(asyncio.CancelledError):
            await jarvis._receive_audio()
        jarvis._execute_tool.assert_awaited_once_with(calls[1])
        results = jarvis.session.send_tool_response.await_args.kwargs["function_responses"]
        assert len(results) == 3 and "interrupted" in results[2].response["result"]
        assert not jarvis._interrupted
    asyncio.run(check())
