"""Tests for Phase 2 Turbo Pilot DSL, safety rules, anti-hallucination, and fast commands."""
from __future__ import annotations

from core import fast_commands, pilot_dsl, pilot_rules
from plugins import screen_agent


def test_pilot_rules_blocks_sensitive_apps():
    assert pilot_rules.is_blocked_app("Open 1Password and copy my login")
    assert pilot_rules.is_blocked_app("HDFC NetBanking")
    assert pilot_rules.is_blocked_app("Bitwarden Vault")
    assert pilot_rules.is_blocked_app("PhonePe UPI")
    assert not pilot_rules.is_blocked_app("Open Calculator and add 12 and 30")
    assert not pilot_rules.is_blocked_app("VS Code")


def test_pilot_rules_risky_actions_and_secret_fields():
    assert pilot_rules.is_risky_action("Pay Now")
    assert pilot_rules.is_risky_action("Delete permanently")
    assert pilot_rules.is_risky_action("Free trial")
    assert pilot_rules.is_risky_action("payment karo")
    assert pilot_rules.is_secret_field("Enter OTP")
    assert pilot_rules.is_secret_field("Password")
    assert not pilot_rules.is_risky_action("Next page")
    assert not pilot_rules.is_secret_field("Search bar")


def test_pilot_rules_unproved_numbers():
    assert pilot_rules.unproved_numbers("The total is 42.", "Display: 42") == []
    assert pilot_rules.unproved_numbers("The balance is 9850.", "Display: 1200") == ["9850"]
    # Trivial digits 0-10 ignored
    assert pilot_rules.unproved_numbers("Clicked 2 times.", "Empty screen") == []


def test_pilot_rules_question_only():
    assert pilot_rules.is_question_only("What is the capital of France?")
    assert pilot_rules.is_question_only("Explain recursion")
    assert not pilot_rules.is_question_only("Open Calculator and add 12 and 30")


def test_pilot_dsl_parse_lines():
    c1 = pilot_dsl.parse_line('open "Calculator"')
    assert c1 and c1.op == "open" and c1.args["target"] == "Calculator"

    c2 = pilot_dsl.parse_line('click "Equals" double')
    assert c2 and c2.op == "click" and c2.args == {"target": "Equals", "button": "double"}

    c3 = pilot_dsl.parse_line("point 500 250 right")
    assert c3 and c3.op == "point" and c3.args == {"x": 500, "y": 250, "button": "right"}

    c4 = pilot_dsl.parse_line('type "hello world" enter')
    assert c4 and c4.op == "type" and c4.args == {"text": "hello world", "enter": True}

    c5 = pilot_dsl.parse_line("press ctrl+s")
    assert c5 and c5.op == "press" and c5.args == {"keys": "ctrl+s"}

    c6 = pilot_dsl.parse_line("scroll down 6")
    assert c6 and c6.op == "scroll" and c6.args == {"direction": "down", "amount": 6}

    c7 = pilot_dsl.parse_line('done "Result is 42"')
    assert c7 and c7.op == "done" and c7.args == {"text": "Result is 42"}

    assert pilot_dsl.parse_line("# comment") is None
    assert pilot_dsl.parse_line("unknown_op foo") is None


def test_pilot_dsl_streaming_line_buffer():
    buf = pilot_dsl.LineBuffer()
    assert buf.feed('open "Note') == []
    cmds = buf.feed('pad"\nclick "Save"\nwait ')
    assert [c.op for c in cmds] == ["open", "click"]
    tail = buf.feed("0.5\n")
    assert len(tail) == 1 and tail[0].op == "wait" and tail[0].args["seconds"] == 0.5
    assert buf.flush() == []


def test_screen_agent_blocks_protected_app():
    res = screen_agent.run({"goal": "Open Bitwarden and read my passwords"})
    assert res.startswith("status=failed action=screen_agent")


def test_screen_agent_own_window_guard():
    import os
    assert screen_agent._is_own_window("J.A.R.V.I.S - HUD", 0)
    assert screen_agent._is_own_window("AuraOS", 0)
    assert screen_agent._is_own_window("Any Title", os.getpid())
    assert not screen_agent._is_own_window("Calculator", 999999)


def test_screen_agent_format_elements():
    elems = [
        {"id": 1, "type": "Button", "name": "One", "auto_id": "num1Button", "cx": 100, "cy": 200},
        {"id": 2, "type": "Text", "name": "Display is 42", "auto_id": "", "cx": 150, "cy": 100},
    ]
    out = screen_agent._format_elements(elems)
    assert '#1 [Button] "One" id=num1Button' in out
    assert '#2 [Text] "Display is 42"' in out


def test_screen_agent_extract_leading_app():
    assert screen_agent._extract_leading_app("open Calculator and add 12 and 30") == "Calculator"
    assert screen_agent._extract_leading_app("please launch VS Code to check git") == "VS Code"
    assert screen_agent._extract_leading_app("click the Save button") == ""


def test_screen_agent_state_diff():
    d1 = screen_agent._state_diff("Calculator", "Display is 0", "Calculator", "Display is 42")
    assert d1.startswith("CHANGED") and "Display is 42" in d1
    d2 = screen_agent._state_diff("Calculator", "Display is 0", "Calculator", "Display is 0")
    assert d2 == "NO_VISIBLE_CHANGE"
    d3 = screen_agent._state_diff("Desktop", "", "Calculator", "Display is 0")
    assert "window:" in d3 and "Calculator" in d3


def test_screen_agent_resolve_control_by_name():
    elems = [
        {"id": 1, "type": "Button", "name": "Five", "auto_id": "num5Button", "cx": 10, "cy": 20},
        {"id": 2, "type": "Button", "name": "Plus", "auto_id": "plusButton", "cx": 30, "cy": 20},
        {"id": 3, "type": "Button", "name": "Equals", "auto_id": "equalButton", "cx": 50, "cy": 20},
    ]
    assert screen_agent._resolve_control_by_name("Five", elems)["id"] == 1
    assert screen_agent._resolve_control_by_name("5", elems)["id"] == 1
    assert screen_agent._resolve_control_by_name("+", elems)["id"] == 2
    assert screen_agent._resolve_control_by_name("equalButton", elems)["id"] == 3
    assert screen_agent._resolve_control_by_name("#3", elems)["id"] == 3
    assert screen_agent._resolve_control_by_name("nonexistent", elems) is None


def test_screen_agent_mouse_takeover_guard(monkeypatch):
    monkeypatch.setattr(screen_agent, "_get_cursor_pos", lambda: (500, 500))
    assert not screen_agent._user_moved_mouse((500, 500))
    assert not screen_agent._user_moved_mouse((540, 540))  # ~56px < 90px
    assert screen_agent._user_moved_mouse((100, 100))      # user grabbed mouse!


def test_screen_agent_list_open_windows():
    wins = screen_agent._list_open_windows()
    assert isinstance(wins, list)
    for hwnd, title in wins:
        assert isinstance(hwnd, int) and isinstance(title, str) and title


def test_windows_sense_module():
    from core import windows_sense
    assert "TASKBAR" in windows_sense.WINDOWS_SENSE_PROMPT
    assert "switch_window" in windows_sense.WINDOWS_SENSE_PROMPT
    assert "Notepad" in windows_sense.WINDOWS_SENSE_PROMPT
    assert "Calculator" in windows_sense.WINDOWS_SENSE_PROMPT
    tb = windows_sense.list_taskbar_apps()
    assert isinstance(tb, list)


def test_windows_sense_dynamic_playbooks():
    from core import windows_sense
    assert "social_media" in windows_sense.matched_domains("Open YouTube and search lo-fi music")
    assert "browser_web" in windows_sense.matched_domains("Open Chrome and check Amazon cart")
    assert "windows_os" in windows_sense.matched_domains("Open File Explorer and create a folder in Downloads")
    assert "software_pro" in windows_sense.matched_domains("Switch to VS Code and save file")
    assert "builtin_apps" in windows_sense.matched_domains("Calculate 12+5 in Calculator")

    pb_yt = windows_sense.build_context_playbook("Search YouTube and pause video", "Google Chrome")
    assert "SOCIAL MEDIA & MESSAGING PLAYBOOK" in pb_yt
    assert "WEB BROWSER & RANDOM WEBPAGE PLAYBOOK" in pb_yt
    # Unknown custom app still gets universal + OS + web basics
    pb_unknown = windows_sense.build_context_playbook("Do something in MyWeirdApp")
    assert "UNIVERSAL DESKTOP & UI REASONING PLAYBOOK" in pb_unknown
    assert "WINDOWS 10/11 OS & SYSTEM PLAYBOOK" in pb_unknown


def test_phase2_hardened_dsl_aliases_and_fast_commands():
    from core import windows_sense
    c_sw = pilot_dsl.parse_line('switch "Notepad"')
    assert c_sw and c_sw.op == "switch" and c_sw.args["target"] == "Notepad"
    c_cn = pilot_dsl.parse_line('click_names "One" "Two" "Plus"')
    assert c_cn and c_cn.op == "click_names" and c_cn.args["names"] == ["One", "Two", "Plus"]
    c_vf = pilot_dsl.parse_line('verify "Display is 42"')
    assert c_vf and c_vf.op == "verify" and c_vf.args["expected"] == "Display is 42"

    assert windows_sense.canonical_app_name("calc") == "Calculator"
    assert windows_sense.canonical_app_name("vscode") == "Visual Studio Code"
    assert windows_sense.canonical_app_name("yt") == "YouTube"
    assert fast_commands.match_fast_command("skills dikhao") == ("skill_packs", {"action": "list"})
    assert "482910" not in pilot_rules.sanitize_step_for_log("typed OTP: 482910")


def test_fast_commands_diagnostics_and_readiness():
    assert fast_commands.match_fast_command("aura diagnostics") == ("aura_diagnostics", {"action": "report"})
    assert fast_commands.match_fast_command("readiness check") == ("aura_diagnostics", {"action": "readiness"})
    assert fast_commands.match_fast_command("mcp status") == ("aura_diagnostics", {"action": "mcp"})
    assert fast_commands.desktop_report("readiness check") == ("aura_diagnostics", {"action": "readiness"})
