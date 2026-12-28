from __future__ import annotations

import json
import time

from core import owner_presence, smart_memory as sm
from memory import chat_history


def _isolate(monkeypatch, tmp_path):
    monkeypatch.setattr(sm, "_DB_PATH", tmp_path / "smart_mem.sqlite3")
    monkeypatch.setattr(sm, "_CTX_PATH", tmp_path / "working_ctx.json")
    monkeypatch.setattr(chat_history, "_PATH", tmp_path / "chat_history.jsonl")


def test_permanent_vs_seven_day_ephemeral_and_noise(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    t0 = time.time()

    # Noise skipped
    assert sm.remember("haan", now=t0) is None
    assert sm.remember("ok", now=t0) is None

    # Permanent facts
    p1 = sm.remember("Mera naam Ayush Patel hai aur main Ahmedabad mein rehta hu", now=t0)
    p2 = sm.remember("Yaad rakhna mujhe dark cyan theme pasand hai", now=t0)
    assert p1["tier"] == "permanent"
    assert p2["tier"] == "permanent"

    # Casual ephemeral info
    e1 = sm.remember("Aaj thodi thandi lag rahi hai room mein", now=t0)
    assert e1["tier"] == "ephemeral"

    # Jump 8 days ahead -> ephemeral auto-deletes, permanent survives!
    t_8d = t0 + 8 * 86400
    pruned = sm.prune_expired(now=t_8d)
    assert pruned == 1
    st = sm.stats(now=t_8d)
    assert st["permanent"] == 2
    assert st["ephemeral"] == 0

    # Secret never persisted raw
    sm.remember("My github token is ghp_1234567890abcdefghijklmnopqrstuvwxyz for repo", force_tier="permanent", now=t_8d)
    hits = sm.search("github", now=t_8d)
    assert hits
    assert "ghp_1234567890" not in hits[0]["text"]


def test_reinforcement_promotes_ephemeral_to_permanent(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    t0 = time.time()
    r1 = sm.remember("I use VS Code for Flutter builds", now=t0)
    assert r1["tier"] == "ephemeral"
    r2 = sm.remember("I use VS Code for Flutter builds", now=t0 + 100)
    assert r2["tier"] == "permanent"
    assert r2["hits"] == 2


def test_chat_clear_preserves_permanent_memory_and_prunes_old_logs(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    now = time.time()
    old_ts = now - 10 * 86400

    # Seed old (10d) + fresh messages
    lines = [
        json.dumps({"type": "message", "tag": "you", "label": "You", "text": "My birthday is 15 March", "at": old_ts}),
        json.dumps({"type": "message", "tag": "you", "label": "You", "text": "Random 10 day old chatter about chips", "at": old_ts}),
        json.dumps({"type": "message", "tag": "you", "label": "You", "text": "Yaad rakhna mera favorite editor VS Code hai", "at": now}),
    ]
    chat_history._PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Clear chat UI!
    chat_history.clear_view()
    assert chat_history.visible_messages() == []

    # Permanent facts from BOTH fresh AND pruned 10-day-old chat survived!
    assert sm.search("birthday")
    assert sm.search("VS Code")
    # Casual 10-day-old line did NOT enter permanent memory
    assert sm.search("chips") == []


def test_continuity_anchor_last_two_commands(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    t0 = time.time()
    sm.record_turn("Open Calculator and add 12 and 30", "Result is 42.", tool="screen_agent", outcome_text="42 shown", now=t0)
    sm.record_turn("What is the weather here?", "15C overcast.", tool="live_location", outcome_text="15C AQI 114", now=t0 + 5)

    # Clear chat UI — immediate last-2 context STILL works!
    chat_history.clear_view()
    block = sm.continuity_prompt_block(max_turns=2)
    assert "IMMEDIATE PREVIOUS CONTEXT" in block
    assert "12 and 30" in block
    assert "weather here" in block
    assert "IMMEDIATE PREVIOUS CONTEXT" in owner_presence.owner_prompt_block("Ayush")
