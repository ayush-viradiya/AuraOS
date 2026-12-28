import asyncio
import threading
import time
from types import SimpleNamespace

import pytest

from core import mission_control as missions
from core.telegram import TelegramRemote
from providers.engine_pipeline import PipelineEngine


@pytest.fixture
def mission_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(missions, "_MISSIONS_DIR", tmp_path)
    yield
    missions.abort_current()


def finished(m):
    end = time.monotonic() + 3
    while time.monotonic() < end:
        record = missions.load_mission(m["id"])
        if record["status"] != "running":
            return record
        time.sleep(0.01)
    pytest.fail("Mission never reached a terminal state")


def test_abort_during_final_wait(mission_dir):
    m = missions.start_mission("wait", [{"kind": "wait", "args": {"seconds": 10}}])
    with pytest.raises(RuntimeError):
        missions.start_mission("overlap", [{"kind": "note"}])
    assert missions.abort_current()
    assert finished(m)["status"] == "aborted"
    assert not missions.abort_current()


def test_abort_during_action_preserves_result(mission_dir, monkeypatch):
    entered, release = threading.Event(), threading.Event()

    def execute(*args, **kwargs):
        entered.set()
        assert release.wait(2)
        return True, "action finished"

    monkeypatch.setattr(missions, "_execute_step", execute)
    m = missions.start_mission("cancel", [{"kind": "note"}, {"kind": "note"}])
    assert entered.wait(2)
    assert missions.abort_current()
    release.set()
    result = finished(m)
    assert result["status"] == "aborted"
    assert [s["status"] for s in result["steps"]] == ["done", "pending"]


def test_step_exception_persisted(mission_dir):
    m = missions.start_mission("bad wait", [{"kind": "wait", "args": {"seconds": "oops"}}])
    result = finished(m)
    assert result["status"] == "failed"
    assert "ValueError" in result["steps"][0]["result"]


def test_reject_invalid_plan_before_start(mission_dir):
    with pytest.raises(ValueError):
        missions.start_mission("bad", [{"kind": "note"}, {"kind": "typo"}])
    assert not missions.list_missions()


@pytest.mark.parametrize("status", ["started", "unverified", "ask", "failed"])
def test_phone_action_never_repeated_or_assumed_done(mission_dir, monkeypatch, status):
    from plugins import android_control
    calls = []

    def run(*args, **kwargs):
        calls.append(args)
        return f"status={status} action=android_control"

    monkeypatch.setattr(android_control, "run", run)
    m = missions.start_mission("phone", [{"kind": "phone_op"}, {"kind": "note"}])
    result = finished(m)
    assert result["status"] == ("failed" if status == "failed" else "blocked")
    assert result["steps"][1]["status"] == "pending"
    assert len(calls) == 1


@pytest.mark.parametrize("appears", [True, False])
def test_mission_waits_for_launch_verification(mission_dir, monkeypatch, appears):
    from actions import open_app as app
    monkeypatch.setattr(app, "_startable", lambda name: True)
    monkeypatch.setattr(app.installed_apps, "find", lambda name: None)
    monkeypatch.setattr(app.appidentity, "launcher_name", lambda name: name)
    monkeypatch.setattr(app.appidentity, "running", lambda *a, **kw: [])
    monkeypatch.setattr(app.appidentity, "snapshot", set)
    monkeypatch.setitem(app._LAUNCHERS, app._SYSTEM, lambda name: True)
    window = SimpleNamespace(label="Example") if appears else None
    monkeypatch.setattr(app.appidentity, "wait_for_launch", lambda *a, **kw: window)
    plan = [{"kind": "open_app", "args": {"app": "Example"}}, {"kind": "note"}]
    result = finished(missions.start_mission("verify", plan))
    assert result["status"] == ("done" if appears else "blocked")
    assert result["steps"][1]["status"] == ("done" if appears else "pending")


def test_missing_attachment_never_sends_previous_file(tmp_path, monkeypatch):
    from plugins import telegram_beam
    monkeypatch.setattr(telegram_beam, "run", lambda *a, **kw: pytest.fail("wrong attachment"))
    step = {"kind": "telegram", "args": {"file_path": str(tmp_path / "missing.pdf")}}
    ok, _ = missions._execute_step(step, last_output=__file__)
    assert not ok


def test_telegram_destinations(monkeypatch):
    remote = TelegramRemote()
    monkeypatch.setattr(remote, "_authorized_chat_ids", lambda: {11, 22})
    monkeypatch.setattr(remote, "_authorized_ids", lambda: {33})
    assert remote.resolve_tool_chat("me", 11) == 11
    assert remote.resolve_tool_chat("22") == 22
    for recipient, source in [("", None), ("33", None), ("22", 11), ("unknown", 11)]:
        with pytest.raises(ValueError):
            remote.resolve_tool_chat(recipient, source)
    monkeypatch.setattr(remote, "_authorized_chat_ids", lambda: set())
    assert remote.resolve_tool_chat() == 33


@pytest.mark.parametrize("fmt", ["openai", "prompt"])
def test_routing_changes_with_turn_and_preserves_core(fmt):
    requests = []

    class Model:
        caps = {"tools": True, "tool_format": fmt, "max_tools": 2}

        async def chat(self, messages, tools):
            requests.append((messages[0]["content"], tools))
            yield {"text": "OK."}

    async def check():
        decls = [SimpleNamespace(name=name, description=name, parameters={})
                 for name in ("open_app", "calendar", "gmail")]
        cfg = SimpleNamespace(system_instruction="BASE", tools=[{"function_declarations": decls}])
        engine = PipelineEngine(Model(), config=cfg)
        for name in ("gmail", "calendar"):
            await engine.send_client_content(turns={"parts": [{"text": f"check {name}"}]})
            await engine._gen
            assert set(engine.tool_names()) == {"open_app", name}
            system, tools = requests[-1]
            if fmt == "prompt":
                assert system.count("BASE") == system.count("open_app(") == 1
                assert f"{name}(" in system
            else:
                assert {t["function"]["name"] for t in tools} == {"open_app", name}
        await engine.close()

    asyncio.run(check())
