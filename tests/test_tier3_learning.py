from __future__ import annotations

from core import fast_commands, learned_router, pilot_memory
from plugins import live_location as ll_plugin


def test_pilot_muscle_memory_records_hints_and_redacts(monkeypatch, tmp_path):
    monkeypatch.setattr(pilot_memory, "_STORE_FILE", tmp_path / "pilot_mem.json")

    saved = pilot_memory.record_win(
        "Calculator",
        "Add 12 and 30 using Calculator token ghp_1234567890abcdefghijklmnopqrstuvwxyz",
        ["click_names:['One','Two','Plus','Three','Zero','Equals']"],
        steps_used=2,
    )
    assert saved is not None
    assert "ghp_1234567890" not in saved["goal_preview"]
    assert "[REDACTED]" in saved["goal_preview"]

    # Second similar win updates running average & win count
    saved2 = pilot_memory.record_win(
        "Calculator",
        "Add 12 and 30 using Calculator token [REDACTED]",
        ["click_names:['One','Two','Plus','Three','Zero','Equals']"],
        steps_used=1,
    )
    assert saved2["wins"] == 2
    assert saved2["avg_steps"] == 1.5

    hint = pilot_memory.hint_for("Calculator", "Add 12 and 30 in Calculator")
    assert "MUSCLE MEMORY HINT" in hint
    assert "Equals" in hint
    assert pilot_memory.stats()["total_wins"] == 2


def test_learned_phrase_router_promotes_only_safe_commands(monkeypatch, tmp_path):
    monkeypatch.setattr(learned_router, "_PHRASE_STORE", tmp_path / "learned_cmds.json")

    # Destructive / non-allowlisted action is NEVER learned
    assert learned_router.observe_command_phrase("wipe everything", "face_lock", {"action": "clear"}) is False
    assert learned_router.match_learned_command("wipe everything") is None

    # Safe read-only phrase promotes cleanly on 2nd consistent observation
    assert learned_router.observe_command_phrase("mera mausam dikhao", "live_location", {"action": "weather"}) is True
    assert learned_router.match_learned_command("mera mausam dikhao") is None  # only 1 hit
    assert learned_router.observe_command_phrase("mera mausam dikhao", "live_location", {"action": "weather"}) is True
    assert fast_commands.match_fast_command("mera mausam dikhao") == ("live_location", {"action": "weather"})
    assert learned_router.learned_phrases_count() == 1


def test_fast_commands_executes_live_location(monkeypatch):
    monkeypatch.setattr(ll_plugin, "run", lambda params, player=None: f"LOC_OK:{params['action']}")
    res = fast_commands.execute_match("live_location", {"action": "weather"})
    assert res == "LOC_OK:weather"
    assert fast_commands.desktop_report("mausam kaisa hai") == ("live_location", {"action": "weather"})
