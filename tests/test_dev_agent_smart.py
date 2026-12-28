"""Regression tests for smart dev_agent web planning, safety guards, and Follow-Through questions."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from actions import dev_agent
from core import follow_through


def test_dev_agent_detects_web_projects_accurately():
    assert dev_agent._is_web_project("Build a 3D animated shoes brand website with Three.js", "python") is True
    assert dev_agent._is_web_project("Create a portfolio landing page", "") is True
    assert dev_agent._is_web_project("Build a shoe store", "html") is True
    assert dev_agent._is_web_project("Build a FastAPI backend for shoes", "python") is False
    assert dev_agent._is_web_project("Write a CLI expense tracker", "python") is False


def test_dev_agent_rejects_snake_case_name_placeholder():
    name = dev_agent._resolve_project_name("", "snake_case_name", "Create a 3D animated shoes brand website")
    assert name != "snake_case_name"
    assert "3D" in name or "shoe" in name.lower()


def test_dev_agent_status_word_never_starts_new_project(monkeypatch):
    called = []
    monkeypatch.setattr(dev_agent, "_start_build", lambda *a, **k: (called.append(True), "STARTED")[1])
    monkeypatch.setattr(dev_agent, "_status_report", lambda: "STATUS_OK")
    out = dev_agent.dev_agent({"description": "status"})
    assert out == "STATUS_OK"
    assert called == []


def test_dev_agent_blocks_auto_install_of_local_module_names(monkeypatch):
    ran = []
    monkeypatch.setattr(dev_agent.subprocess, "run", lambda *a, **k: ran.append(a))
    assert dev_agent._try_auto_install("ModuleNotFoundError: No module named 'core'", Path(".")) is False
    assert dev_agent._try_auto_install("ModuleNotFoundError: No module named 'utils'", Path(".")) is False
    assert ran == []


def test_dev_agent_web_plan_coerces_bad_python_plan(monkeypatch):
    bad_json = json.dumps({
        "project_name": "snake_case_name",
        "entry_point": "main.py",
        "files": [{"path": "main.py", "description": "python", "imports": []}],
        "run_command": "python main.py",
        "dependencies": ["requests"],
    })
    fake_model = SimpleNamespace(generate_content=lambda _p: SimpleNamespace(text=bad_json))
    monkeypatch.setattr(dev_agent, "_get_model", lambda *_a, **_k: fake_model)

    plan = dev_agent._plan_project("Build a 3D animated shoes brand website", "html")
    assert plan["entry_point"] == "index.html"
    assert plan["dependencies"] == []
    assert plan["run_command"] == ""
    assert any(f["path"].endswith(".html") for f in plan["files"])


def test_dev_agent_validate_web_project_catches_example_com_and_missing_assets(tmp_path: Path):
    (tmp_path / "index.html").write_text(
        '<!DOCTYPE html><html><body><img src="https://example.com/shoe1.jpg"><script src="app.js"></script></body></html>',
        encoding="utf-8",
    )
    out = dev_agent._validate_web_project(tmp_path, "index.html")
    assert dev_agent._has_error(out, "") is True
    assert "example.com" in out.lower()
    assert "app.js" in out.lower()

    (tmp_path / "app.js").write_text("console.log('ok');", encoding="utf-8")
    (tmp_path / "index.html").write_text(
        '<!DOCTYPE html><html><head><title>Shoes</title></head><body><h1>Aura Kicks 3D</h1><script src="app.js"></script></body></html>',
        encoding="utf-8",
    )
    ok = dev_agent._validate_web_project(tmp_path, "index.html")
    assert dev_agent._has_error(ok, "") is False


def test_follow_through_does_not_fire_on_polite_offer_question():
    msg = (
        "Project folder aapke desktop par saved hai, aap manually check kar sakte hain. "
        "Main VS Code mein open kar deta hoon?"
    )
    assert follow_through.detect_general_follow_through(msg, tools_called_in_turn=0, operator_busy=False) is False
    assert follow_through.detect_general_follow_through(msg, tools_called_in_turn=1, operator_busy=False) is False
