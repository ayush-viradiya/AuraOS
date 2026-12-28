"""Regression tests for Aura Operator concurrency, focus guards, and Follow-Through pausing."""
from __future__ import annotations

from core import follow_through
from plugins import screen_agent


def test_screen_agent_refuses_concurrent_second_launch(monkeypatch):
    with screen_agent._STOP_LOCK:
        screen_agent._ACTIVE["running"] = True
        screen_agent._ACTIVE["goal"] = "Arrange VS Code and Chrome"
    try:
        assert screen_agent.is_running() is True
        assert "VS Code" in screen_agent.current_goal()
        res = screen_agent.run({"goal": "Open Visual Studio Code and create index.html"})
        assert "already_running" in res
        assert "Arrange VS Code and Chrome" in res
    finally:
        with screen_agent._STOP_LOCK:
            screen_agent._ACTIVE["running"] = False
            screen_agent._ACTIVE["goal"] = ""
    assert screen_agent.is_running() is False


def test_normalize_window_query_strips_taskbar_suffix():
    assert screen_agent._normalize_window_query("Visual Studio Code - 1 running window") == "Visual Studio Code"
    assert screen_agent._normalize_window_query("Google Chrome - 3 running windows") == "Google Chrome"
    assert screen_agent._normalize_window_query("Notepad") == "Notepad"


def test_ensure_target_focused_refuses_wrong_window(monkeypatch):
    # Target is VS Code (hwnd=200), foreground is stuck on Chrome (hwnd=100), _focus_window fails.
    monkeypatch.setattr(screen_agent, "_foreground_info", lambda: (100, "Google - Google Chrome", 9999))
    monkeypatch.setattr(screen_agent, "_focus_window", lambda hwnd: False)
    ok, cur_title = screen_agent._ensure_target_focused(200, "main.py - AuraOS - Visual Studio Code")
    assert ok is False
    assert cur_title == "Google - Google Chrome"


def test_ensure_target_focused_allows_exact_target(monkeypatch):
    monkeypatch.setattr(screen_agent, "_foreground_info", lambda: (200, "main.py - AuraOS - Visual Studio Code", 9999))
    ok, cur_title = screen_agent._ensure_target_focused(200, "main.py - AuraOS - Visual Studio Code")
    assert ok is True
    assert "Visual Studio Code" in cur_title


def test_ensure_target_focused_refuses_own_auraos_window(monkeypatch):
    monkeypatch.setattr(screen_agent, "_foreground_info", lambda: (300, "J.A.R.V.I.S - AuraOS", 9999))
    ok, cur_title = screen_agent._ensure_target_focused(0, "")
    assert ok is False
    assert "AuraOS" in cur_title


def test_is_own_window_does_not_misclassify_vscode_or_chrome_auraos_project():
    assert screen_agent._is_own_window("main.py - AuraOS - Visual Studio Code", 9999) is False
    assert screen_agent._is_own_window("AuraOS - Google Chrome", 9999) is False
    assert screen_agent._is_own_window("AuraOS - File Explorer", 9999) is False
    assert screen_agent._is_own_window("AuraOS - HUD", 9999) is True
    assert screen_agent._is_own_window("J.A.R.V.I.S - HUD", 0) is True


def test_follow_through_pauses_when_operator_busy():
    msg = "Main pointer ke through dono windows ko arrange karne ki koshish kar raha hoon."
    assert follow_through.detect_general_follow_through(msg, tools_called_in_turn=0, operator_busy=True) is False
    assert (
        follow_through.detect_unfulfilled_promise(
            "Ek baar phir se verify karte hain.",
            tools_called_in_turn=0,
            operator_busy=True,
        )
        is None
    )


def test_follow_through_skips_progress_only_narration_after_tool_call():
    msg = "Main pointer ke through dono windows ko arrange karne ki koshish kar raha hoon. Ek baar ho jaaye toh coding start karte hain."
    assert follow_through.detect_general_follow_through(msg, tools_called_in_turn=1, operator_busy=False) is False


def test_windows_sense_vscode_new_window_guidance():
    from core import windows_sense
    pb = windows_sense.build_context_playbook("make a 3d animated website in new vs code window")
    assert "ctrl+shift+n" in pb.lower()
    assert "dev_agent" in pb
