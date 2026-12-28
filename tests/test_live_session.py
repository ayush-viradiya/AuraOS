"""Offline wiring checks. No microphone, real launches, captures or network."""
import asyncio
import threading
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from core import live_session as voice, mission_control
from plugins import live_operator, mission_control as mission_tool
from providers.base import FunctionCall, Msg

GITHUB = ("Open github, sign in with my email and password and make a new repo named "
          "'JARVIS' no sorry 'JARVIS v1.0' and upload 'AuraOS' folder in this repo, "
          "actually upload 'JARVIS-OS' folder not 'AuraOS' and public it")
TASKS = ("Make a .md file of my remaining task by viewing my current screen and write them "
         "all perfectly with perfect alignment and sequence. I already completed my first "
         "task from it so do not include it in file. Also add some suggestions at the top.")


def test_corrected_review_checks_only_final_directory(tmp_path, monkeypatch):
    for name in ("AuraOS", "JARVIS-OS"):
        (tmp_path / name).mkdir()
    monkeypatch.setattr(live_operator, "_roots", lambda _: [tmp_path])
    ui = Mock()
    live = voice.LiveSession(ui)
    assert "JARVIS-OS" in live.speech(GITHUB)
    result = live_operator.run({"repo_name": "JARVIS", "folder": "AuraOS"}, ui, live.turn)
    assert "matches=1" in result and "uploaded=false" in result
    report = ui.show_content.call_args.args[1]
    assert "JARVIS v1.0" in report and "public" in report and "JARVIS-OS" in report
    assert "AuraOS" not in report and "password" not in report
    assert not list((tmp_path / "JARVIS-OS").iterdir())
    assert "status=ask" in asyncio.run(live.intercept(live.turn, "shell_exec", {}))


def test_folder_ambiguity_and_path_rejection(tmp_path, monkeypatch):
    roots = [tmp_path / "desktop", tmp_path / "documents"]
    for root in roots:
        (root / "Jarvis").mkdir(parents=True)
    monkeypatch.setattr(live_operator, "_roots", lambda _: roots)
    assert "matches=2" in live_operator.run({"repo_name": "app", "folder": "Jarvis"})
    assert "status=ask" in live_operator.run({"repo_name": "app", "folder": "../Jarvis"})


def test_early_open_cancel_and_reuse(monkeypatch):
    launch = Mock(return_value="status=started verified=false")
    monkeypatch.setattr(voice, "_launch", launch)

    async def check():
        live = voice.LiveSession(Mock(), early=True)
        live.partial("open GitHub")
        live.partial("open GitHub, actually cancel")
        await asyncio.sleep(.4)
        launch.assert_not_called()
        live.finish()
        for partial in ("open", "open Git", "open GitHub", "open GitHub, sign in"):
            live.partial(partial)
        await asyncio.sleep(.4)
        live.partial("open GitHub, sign in and create a project")
        live.commit(GITHUB)
        result = await live.intercept(live.turn, "browser_control",
                                      {"action": "go_to", "url": "https://github.com/"})
        assert "status=started" in result
        launch.assert_called_once_with("https://github.com")
        live.finish()
        assert await live.intercept(live.turn, "open_app", {"app_name": "GitHub"}) is None
        live.close()
    asyncio.run(check())


def test_early_open_can_be_disabled_and_checks_mute_again(monkeypatch):
    launch = Mock()
    monkeypatch.setattr(voice, "_launch", launch)

    async def check():
        live = voice.LiveSession(Mock())
        live.partial("open GitHub")
        assert not live._pending
        live.early = True
        for phrase in ("don't open GitHub", "example: open GitHub", TASKS, "open GitHub on my phone"):
            live.partial(phrase)
            assert not live._pending
        live.partial("open github")
        live.can_open = lambda: False
        await asyncio.sleep(.4)
        launch.assert_not_called()
        live.close()
    asyncio.run(check())


def test_final_transcript_fast_launch_and_follow_up(monkeypatch):
    launch = Mock(return_value="status=started verified=false")
    monkeypatch.setattr(voice, "_launch", launch)

    async def check():
        live = voice.LiveSession(Mock(), early=True)
        live.speech("GitHub खोलो एंड उसमें साइन इन करो।")
        receipt = await live.intercept(live.turn, "open_app", {"app_name": "Git Hub"})
        assert receipt.startswith("status=started")
        launch.assert_called_once_with("https://github.com")
        live.finish()
        assert live.speech("no sorry Firefox") == "Open Firefox"
        assert "switched" in await live.intercept(live.turn, "open_app", {"app_name": "GitHub"})
        assert await live.intercept(live.turn, "open_app", {"app_name": "Firefox"}) is None
        live.finish()
        live.speech("open Chrome no sorry Firefox")
        assert "switched" in await live.intercept(live.turn, "open_app", {"app_name": "Chrome"})
        live.speech("what is the weather?")
        live.speech("actually open Notepad")
        assert live.turn.discarded_target == ""
        live.close()
    asyncio.run(check())


def test_project_corrections_expire_and_do_not_spill_to_other_turns():
    live = voice.LiveSession(Mock())
    live.speech(GITHUB)
    live.speech("actually upload 'Nimbus' folder")
    assert live.turn.review == {"repo_name": "JARVIS v1.0", "folder": "Nimbus", "visibility": "public"}
    live.speech("make it private")
    assert live.turn.review["visibility"] == "private"
    live._review_until = 0
    live.speech("make it public")
    assert not live.turn.review
    live.speech("Open GitHub and create a repo named 'Alpha'")
    live.speech("no sorry 'Alpha Two'")
    assert live.turn.review["repo_name"] == "Alpha Two"
    assert not live.turn.corrected_target


@pytest.mark.parametrize("status,url,expected", [
    ("done", "https://github.com/", "status=done"),
    ("done", "https://github.com/login", "status=unverified"),
    ("unverified", "", "status=unverified"),
])
def test_slow_or_redirected_tab_is_never_opened_twice(monkeypatch, status, url, expected):
    from core import chrome_bridge
    import webbrowser
    fallback = Mock()
    monkeypatch.setattr(webbrowser, "open", fallback)
    request = Mock(return_value={"status": status, "verified": True, "tab": {"active": True, "url": url}})
    monkeypatch.setattr(chrome_bridge, "request", request)
    assert voice._launch("https://github.com").startswith(expected)
    assert request.call_count == 1
    fallback.assert_not_called()


def test_edit_during_screen_read_and_undo_only_once(monkeypatch):
    from core import live_draft
    from actions import screen_processor
    entered, resume = threading.Event(), threading.Event()
    capture = Mock(return_value=(b"demo", "image/jpeg"))
    monkeypatch.setattr(screen_processor, "_capture_screen", capture)
    monkeypatch.setattr(live_draft, "_draft", None)
    monkeypatch.setattr(live_draft, "_previous", None)

    def read(image):
        entered.set()
        assert resume.wait(3)
        return ("Fix code", "Write report", "Test app"), frozenset()

    monkeypatch.setattr(live_draft, "_read_screen", read)
    ui = Mock()
    live = voice.LiveSession(ui, auto_draft=True)
    try:
        live.partial(TASKS)
        capture.assert_not_called()
        live.speech(TASKS)
        assert entered.wait(2)
        assert "started" in asyncio.run(live.intercept(live.turn, "live_draft", {"action": "screen"}))
        assert "status=ask" in asyncio.run(live.intercept(live.turn, "open_app", {"app_name": "Notepad"}))
        live.speech("Move task three to first")
        live.speech('Replace task 2 with "Write the final report"')
    finally:
        resume.set()
        until = time.monotonic() + 4
        while live_draft._scanning and time.monotonic() < until:
            time.sleep(.01)
    assert not live_draft._scanning
    capture.assert_called_once()
    shown = ui.show_content.call_args.args[1]
    assert "Fix code" not in shown
    assert shown.index("## Suggestions") < shown.index("1. [ ] Test app") < shown.index("Write the final report")
    live.speech("Restore task one")
    live.speech("Show draft changes")
    assert "Fix code" in ui.show_content.call_args.args[1]
    live.speech("Undo last draft edit")
    before = ui.show_content.call_count
    result = asyncio.run(live.intercept(live.turn, "live_draft", {"action": "undo"}))
    assert "undone=true" in result and ui.show_content.call_count == before
    assert "Fix code" not in ui.show_content.call_args.args[1]


@pytest.mark.parametrize("phrase", [
    "don't read tasks from my screen", "if I say read tasks on my screen",
    "Explain how to create a task list from the screen", "Read tasks without viewing my screen",
    "Make a Markdown file", "Read all tasks from the book", 'Write "Read tasks from my screen" as a title',
])
def test_no_unrequested_scan(monkeypatch, phrase):
    from core import live_draft
    scan = Mock()
    monkeypatch.setattr(live_draft, "run", scan)
    live = voice.LiveSession(Mock(), auto_draft=True)
    live.speech(phrase)
    scan.assert_not_called()


def test_draft_needs_explicit_source_and_separate_save():
    async def check():
        live = voice.LiveSession(Mock())
        for phrase, action, allowed in [
            (TASKS, "screen", True), (TASKS, "save", False), (TASKS, "chrome", False),
            ("don't scan my screen", "screen", False), ("make a list", "screen", False),
            ("read the next screen", "more", True),
            ("scroll through my Chrome checklist", "chrome", True),
            ("save the draft", "save", True), ("do not save it", "save", False),
            ("should I save it?", "save", False),
        ]:
            live.speech(phrase)
            result = await live.intercept(live.turn, "live_draft", {"action": action})
            assert (result is None) == allowed, phrase
    asyncio.run(check())


def test_overlap_and_barge_threshold():
    assert voice.merge_chunk("Open Git", "Hub") == "Open GitHub"
    assert voice.merge_chunk("open", "open GitHub") == "open GitHub"
    assert voice.merge_chunk("open GitHub", "GitHub") == "open GitHub"
    barge = voice.BargeBuffer()
    for _ in range(100):
        assert not barge.feed(b"echo", False, 3)
        assert not barge.feed(b"noise", True, 3)
    barge.reset()
    assert not barge.feed(b"one", True, 3)
    assert not barge.feed(b"two", True, 3)
    assert barge.feed(b"three", True, 3) == (b"one", b"two", b"three")
    assert not barge.feed(b"four", True, 3)


def test_real_receiver_hears_correction_while_tool_busy():
    from main import JarvisLive

    async def check():
        live = JarvisLive.__new__(JarvisLive)
        live._engine = None
        live._interrupted = False
        live._pending_vision = None
        live._turn_done_event = asyncio.Event()
        live.ui = Mock()
        live._visemes = Mock()
        entered, release, returned = asyncio.Event(), asyncio.Event(), asyncio.Event()
        calls = [FunctionCall("first", "lookup", {}),
                 FunctionCall("old", "open_app", {"app_name": "Chrome"})]

        async def receive():
            yield Msg.heard("look this up then open Chrome")
            yield Msg.calls(calls)
            await entered.wait()
            yield Msg.heard("open Chrome, actually Firefox")
            yield Msg.calls([FunctionCall("new", "open_app", {"app_name": "Firefox"})])
            release.set()
            await returned.wait()
            raise asyncio.CancelledError

        async def execute(fc):
            if fc.id == "first":
                entered.set()
                await release.wait()
            assert fc.id != "old"
            return SimpleNamespace(response={"result": "ok"})

        batches = []
        async def respond(function_responses):
            batches.append(function_responses)
            if len(batches) == 2:
                returned.set()

        live.session = SimpleNamespace(receive=receive, send_tool_response=respond)
        live._execute_tool = AsyncMock(side_effect=execute)
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(live._receive_audio(), 3)
        assert [c.args[0].id for c in live._execute_tool.await_args_list] == ["first", "new"]
        assert "interrupted" in batches[0][1].response["result"]
    asyncio.run(check())


@pytest.mark.parametrize("command", ["continue mission", "stop mission"])
def test_pause_between_mission_steps(tmp_path, monkeypatch, command):
    monkeypatch.setattr(mission_control, "_MISSIONS_DIR", tmp_path)
    entered = threading.Event()
    release = threading.Event()
    calls = []

    def execute(step, **kwargs):
        calls.append(step["id"])
        if step["id"] == "one":
            entered.set()
            assert release.wait(4)
        return True, "ok"

    monkeypatch.setattr(mission_control, "_execute_step", execute)
    mid = mission_control.start_mission("pause", [{"id": k, "kind": "note"} for k in ("one", "two")])["id"]
    live = voice.LiveSession(Mock())
    try:
        assert entered.wait(3)
        live.speech("pause the mission")
        assert "paused" in mission_tool.run({"action": "status", "mission_id": mid}).lower()
        release.set()
        time.sleep(.08)
        assert calls == ["one"]
        live.speech(command)
        until = time.monotonic() + 4
        while mission_control._CURRENT_ID and time.monotonic() < until:
            time.sleep(.01)
        expected = "done" if command.startswith("continue") else "aborted"
        assert mission_control.load_mission(mid)["status"] == expected
        assert calls == (["one", "two"] if expected == "done" else ["one"])
    finally:
        release.set()
        mission_control.abort_current()


def test_retarget_only_pending_and_persist_before_resume(tmp_path, monkeypatch):
    monkeypatch.setattr(mission_control, "_MISSIONS_DIR", tmp_path)
    entered, resume = threading.Event(), threading.Event()
    calls = []

    def execute(step, **kwargs):
        calls.append(step["args"]["app_name"])
        if step["id"] == "first":
            entered.set()
            assert resume.wait(4)
        return True, "ok"

    monkeypatch.setattr(mission_control, "_execute_step", execute)
    steps = [{"id": name, "kind": "open_app", "args": {"app_name": app}}
             for name, app in [("first", "Notepad"), ("web", "Chrome"), ("a", "Edge"), ("b", "Edge")]]
    mid = mission_control.start_mission("test", steps)["id"]

    def change(old, new):
        return mission_tool.run(dict(action="change", kind="open_app", mission_id=mid,
                                     old_target=old, new_target=new))
    try:
        assert entered.wait(3)
        assert mission_control.pause_current(True) == mid
        assert "status=failed" in change("Notepad", "Code")
        assert "status=failed" in change("Edge", "Other")
        assert "status=failed" in change("Chrome", "../Other")
        assert "changed_step=2" in change("Chrome", "Firefox")
        saved = mission_control.load_mission(mid)
        assert saved["steps"][1]["args"]["app_name"] == "Firefox"
        assert saved["steps"][1]["id"] == "web"
        mission_control.pause_current(False)
        resume.set()
        until = time.monotonic() + 4
        while mission_control._CURRENT_ID and time.monotonic() < until:
            time.sleep(.01)
        assert calls == ["Notepad", "Firefox", "Edge", "Edge"]
        assert "status=failed" in change("Firefox", "Chrome")
    finally:
        resume.set()
        mission_control.abort_current()
