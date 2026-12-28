"""Session-level behaviour without live devices, remote calls or personal settings."""
import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import adaptive, live_draft, live_session, tool_router
from core.session_progress import Progress
from memory import config_manager
from plugins import adaptive_assistant
from providers.engine_pipeline import PipelineEngine


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setattr(live_draft, "_draft", None)
    monkeypatch.setattr(live_draft, "_previous", None)
    return live_session.LiveSession(Mock())


def checklist(live):
    items = ["Test microphone", "Fix dashboard", "Check external microphone", "Preview report"]
    live_draft.run({"action": "create", "items": items}, live.player)


@pytest.mark.parametrize("first,reply,target", [
    ("Open GitHub or Gmail", "dusra wala", "https://mail.google.com"),
    ("Open GitHub or Gmail", "Git Hub", "https://github.com"),
    ("GitHub ya Gmail kholo", "pehla wala", "https://github.com"),
    ("Jarvis, GitHub या Gmail खोलो", "दूसरा वाला", "https://mail.google.com"),
    ("Open Notepad or Calculator", "the second one", "Calculator"),
    ("Open VS Code or Chrome", "option 1", "Visual Studio Code"),
])
def test_answer_after_clarification_and_interruption(live, first, reply, target):
    assert "status=ask" in live.speech(first)
    assert not live.turn.opening
    live.interrupt(answering=True)
    assert live.speech(reply) == "Open " + target
    assert live.turn.target == target
    assert not live._choice
    assert "status=ask" in asyncio.run(live.intercept(live.turn, "open_app", {"app_name": "other"}))
    assert asyncio.run(live.intercept(live.turn, "open_app", {"app_name": target})) is None


def test_correction_opens_once_and_does_not_authorize_another_target(live, monkeypatch):
    launch = Mock(return_value="status=started verified=false")
    monkeypatch.setattr(live_session, "_launch", launch)

    async def check():
        live.early = True
        live.speech("Open GitHub or Gmail?")
        assert "status=ask" in await live.intercept(live.turn, "open_app", {"app_name": "Gmail"})
        launch.assert_not_called()
        live.speech("third one")
        assert live.turn.clarification
        live.speech("first one")
        result = await live.intercept(live.turn, "browser_control", {"action": "go_to", "url": "github.com"})
        assert result.startswith("status=started")
        launch.assert_called_once_with("https://github.com")
        assert "completion unknown" in live.speech("What have you done so far?")
        assert "completion unknown" in await live.intercept(live.turn, "session_status", {})
        launch.assert_called_once()
        live.close()
    asyncio.run(check())


def test_late_alternative_does_not_relaunch_the_first_choice(live, monkeypatch):
    launch = Mock(return_value="status=started verified=false")
    monkeypatch.setattr(live_session, "_launch", launch)

    async def check():
        live.early = True
        live.partial("Open GitHub")
        await asyncio.sleep(.2)
        await live.turn.opening
        live.commit("Open GitHub or Gmail")
        assert "launch_requested=true" in live.turn.clarification
        live.finish()
        live.partial("Open GitHub")
        await asyncio.sleep(.2)
        live.speech("Open GitHub")
        assert "status=started" in await live.intercept(live.turn, "open_app", {"app_name": "GitHub"})
        launch.assert_called_once()
        live.close()
    asyncio.run(check())


@pytest.mark.parametrize("reset", ["timeout", "escape", "cancel", "new topic", "don't open GitHub"])
def test_context_clears_before_late_or_unrelated_answer(live, reset):
    live.speech("Open GitHub or Gmail")
    if reset == "timeout":
        live._choice_until = 0
    elif reset == "escape":
        live.interrupt()
    else:
        live.speech(reset)
    reply = live.speech("first one")
    if reset == "timeout":
        assert "expired" in reply
        assert "status=ask" in asyncio.run(live.intercept(live.turn, "open_app", {"app_name": "GitHub"}))
    else:
        assert reply == "first one"
    assert not live.turn.target


def test_named_edits_follow_order_and_current_wording(live):
    checklist(live)
    live.speech("Move the external microphone task to the top")
    live.speech("Microphone wala task hata do")
    assert "status=ask" in live.turn.clarification
    options = live.player.show_content.call_args.args[1]
    assert options.startswith("1. Check external microphone\n2. Test microphone")
    live.speech("Dusra wala")
    assert "Test microphone" not in live.player.show_content.call_args.args[1]
    assert "Check external microphone" in live.player.show_content.call_args.args[1]
    live.speech("Microphone wala task wapas lao")
    assert "Test microphone" in live.player.show_content.call_args.args[1]
    live.speech("Replace task two with Repair the dock")
    live.speech("Remove the dashboard task")
    assert "matches=0" in live.turn.clarification
    live.speech("Remove the dock task")
    assert "Repair the dock" not in live.player.show_content.call_args.args[1]
    live.speech("Undo the last draft edit")
    assert "Repair the dock" in live.player.show_content.call_args.args[1]


def test_parallel_edit_invalidates_displayed_choices(live):
    checklist(live)
    live.speech("remove the microphone task")
    live_draft.run({"action": "edit", "exclude": [2]}, live.player)
    live.speech("option two")
    assert "list changed" in live.turn.clarification
    assert live_draft.draft_status().startswith("Task draft · 3 remaining")
    blocked = asyncio.run(live.intercept(live.turn, "live_draft", {"action": "edit", "exclude": [3]}))
    assert "status=ask" in blocked


@pytest.mark.parametrize("phrase", [
    "don't remove the microphone task", "how to remove the dashboard task",
    "if I say remove the dashboard task", "remove all tasks", "move the dashboard file to the top",
    "remove the dashboard and report task", "microphone wala task mat hata do",
])
def test_not_a_draft_instruction(live, phrase):
    checklist(live)
    before = live_draft._draft
    live.speech(phrase)
    assert live_draft._draft is before and live._choice is None


def test_report_is_bounded_and_does_not_repeat_private_text(live):
    checklist(live)
    for _ in range(15):
        live.progress.begin("web_search").finish("status=done private-value")
    live.progress.begin("send_message").finish("status=failed reason=private-value")
    live.progress.begin("browser_control").finish("status=done verified=false")
    live.progress.begin("file_controller")
    live.speech("Dashboard wala task hata do")
    snapshot = live.speech("Ab tak kya kiya?")
    assert "actions=12" in snapshot and "3 remaining of 4" in snapshot and "unsaved" in snapshot
    assert "Failed" in snapshot and "Unverified" in snapshot and "In progress" in snapshot
    assert "private-value" not in snapshot and "microphone" not in snapshot
    assert "Hide task" in snapshot
    assert "No recorded" in Progress().report(None, drafts=False)
    live.can_open = lambda: False
    assert "status=ask" in live.speech("session status")


def test_activity_tracks_actual_tool_execution_during_work(live):
    from main import JarvisLive
    from providers.base import FunctionCall

    async def check():
        jarvis = JarvisLive.__new__(JarvisLive)
        jarvis._engine = None
        jarvis._interrupted = False
        jarvis._pending_vision = None
        entered, resume = asyncio.Event(), asyncio.Event()
        async def execute(call):
            entered.set()
            await resume.wait()
            return SimpleNamespace(response={"result": "status=failed action=web_search reason=private"})
        async def send(**kwargs):
            pass
        jarvis._execute_tool = execute
        jarvis.session = SimpleNamespace(send_tool_response=send)
        q = asyncio.Queue()
        q.put_nowait(([FunctionCall("1", "web_search", {"query": "private"})], live.turn, live.revision))
        worker = asyncio.create_task(jarvis._run_tool_batches(q, live))
        try:
            await asyncio.wait_for(entered.wait(), 2)
            assert "Web search · In progress" in live.speech("What are you doing?")
            resume.set()
            await asyncio.wait_for(q.join(), 2)
            text = live.speech("Abhi tak kya hua?")
            assert "Web search · Failed" in text and "private" not in text
        finally:
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)
    asyncio.run(check())


def test_hinglish_style_is_explicit_and_reversible(tmp_path, monkeypatch):
    monkeypatch.setattr(config_manager, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config_manager, "CONFIG_FILE", tmp_path / "settings.json")
    assert adaptive.style_prompt() == ""
    assert "status=done" in adaptive_assistant.run({"action": "set", "language": "hinglish"})
    assert "Hinglish" in adaptive.style_prompt()
    assert "status=failed" in adaptive_assistant.run({"action": "set", "language": "bad"})
    assert adaptive.preferences()["language"] == "hinglish"
    adaptive_assistant.run({"action": "reset"})
    assert adaptive.style_prompt() == ""


@pytest.mark.parametrize("phrase,expected", [
    ("Mera test lo", "study_coach"), ("Kitna kaam hua?", "session_status"),
    ("Hamesha Hinglish mein reply karo", "adaptive_assistant"),
    ("Remove the microphone task", "live_draft"), ("Mission roko", "mission_control"),
])
def test_one_tool_provider_can_still_reach_the_correct_skill(phrase, expected):
    decls = [dict(name="open_app", description="Launch", tier="core"),
             dict(name=expected, description="Specific", tier="extra")]
    model = SimpleNamespace(caps={"tools": True, "tool_format": "openai", "max_tools": 1})
    cfg = SimpleNamespace(system_instruction="BASE", tools=[{"function_declarations": decls}])
    engine = PipelineEngine(model, config=cfg)
    engine._route_turn(phrase)
    assert engine.tool_names() == [expected]
    engine._route_turn("open notepad")
    assert engine.tool_names() == ["open_app"]
    assert not tool_router.followup_context("naya topic, uska kya?", [{"role": "user", "content": "abc"}])


def test_hinglish_mission_controls_require_an_explicit_mission():
    for text, action in [("Jarvis mission roko", "pause"), ("mission resume karo", "continue"),
                         ("मिशन रद्द करो", "cancel"), ("mission cancel mat karo", ""),
                         ("how do I say mission roko", "")]:
        assert live_session.mission_command(text) == action
