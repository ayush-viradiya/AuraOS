"""Tests for professional-grade core/owner_voice_guard.py."""
from __future__ import annotations

import numpy as np

from core import owner_voice_guard as ovg


def _tone(seconds: float = 1.6, amp: float = 0.4, sr: int = 16000) -> np.ndarray:
    t = np.linspace(0, seconds, int(sr * seconds), dtype=np.float32)
    return amp * np.sin(2.0 * np.pi * 220.0 * t)


def test_speech_seconds_ignores_silence():
    sr = 16000
    voiced = _tone(0.6, 0.5, sr)
    silence = np.zeros(int(sr * 1.0), dtype=np.float32)
    clip = np.concatenate([silence, voiced, silence])
    s = ovg.speech_seconds(clip, sr=sr)
    assert 0.5 <= s <= 0.7


def test_owner_clear_accepts_and_other_rejects():
    owner = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    other = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    clip = _tone(1.6)

    dec_ok = ovg.evaluate_owner_priority(clip, lambda _a: owner, owner)
    assert dec_ok.allow is True and dec_ok.status == "owner_clear"

    dec_no = ovg.evaluate_owner_priority(clip, lambda _a: other, owner)
    assert dec_no.allow is False and dec_no.status == "reject_other"


def test_overlapping_speaker_prioritizes_owner():
    owner = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    other = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    mixed = np.array([0.25, 0.96, 0.0], dtype=np.float32)  # full clip diluted below threshold!
    clip = _tone(1.6)
    calls = {"n": 0}

    def fake_embed(arr):
        calls["n"] += 1
        # Full clip looks diluted; alternating sub-windows contain owner + other speaker!
        if arr.size == clip.size:
            return mixed
        return owner if (calls["n"] % 2 == 0) else other

    dec = ovg.evaluate_owner_priority(clip, fake_embed, owner)
    assert dec.allow is True
    assert dec.overlap is True
    assert dec.status == "owner_priority_overlap"
    assert dec.privileged_ok is False  # honest invariant!


def test_too_short_clip_and_lease():
    owner = np.array([1.0, 0.0], dtype=np.float32)
    short = _tone(0.15)
    dec = ovg.evaluate_owner_priority(short, lambda _a: owner, owner)
    assert dec.status == "too_short"

    lease = ovg.OwnerMatchLease(ttl_s=15.0)
    lease.record("draft_42", now=100.0)
    assert not lease.consume("draft_99", now=102.0)  # wrong draft clears lease
    lease.record("draft_42", now=100.0)
    assert not lease.consume("draft_42", now=116.0)  # expired
    lease.record("draft_42", now=100.0)
    assert lease.consume("draft_42", now=105.0)      # valid once
    assert not lease.consume("draft_42", now=106.0)  # one-use only!
