"""Tests for live Royal Owner-First Presence, Hinglish detection, and runtime wiring."""
from __future__ import annotations

from core import multi_brain, owner_presence


def test_owner_prompt_block_identity_and_rationing():
    block = owner_presence.owner_prompt_block(owner_name="Ayush", assistant_name="J.A.R.V.I.S")
    assert "OWNER-FIRST PRESENCE" in block
    assert "Ayush" in block
    assert "2-3 times" in block
    assert "never bypass explicit confirmation" in block.lower()


def test_last_hop_identity_swap():
    out = owner_presence.last_hop_identity_swap("I was created by my creator.", "Ayush")
    assert out == "I was created by Ayush."
    out2 = owner_presence.last_hop_identity_swap("Created by your creator to assist.", "Ayush")
    assert "Ayush" in out2


def test_hinglish_detection_accuracy():
    assert owner_presence.is_hinglish_or_hindi("नमस्ते आज मौसम कैसा है")
    assert owner_presence.is_hinglish_or_hindi("Bhai aaj weather kaisa hai batao")
    assert not owner_presence.is_hinglish_or_hindi("What is the weather in Pune today?")
    assert not owner_presence.is_hinglish_or_hindi("Open Visual Studio Code and run pytest")


def test_ambient_greeting():
    g = owner_presence.ambient_greeting("Ayush")
    assert "Ayush" in g and "ready" in g.lower()


def test_multi_brain_env_key_lookup(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-SYNTHETICTESTKEY123456")
    st = multi_brain.status()
    by_name = {p["name"]: p for p in st["providers"]}
    assert by_name["openrouter"]["configured"] is True
    assert "SYNTHETICTESTKEY" not in str(st)
