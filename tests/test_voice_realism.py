from __future__ import annotations

import numpy as np

from core import voice_realism as vr
from plugins import voice_control


def test_humanize_for_speech():
    raw = "**Done!** Updated `D:\\AuraOS\\plugins\\face_lock.py` (2.5 GB, e.g. faster) — https://example.com 🔥"
    out = vr.humanize_for_speech(raw)
    assert "face_lock.py" in out
    assert "D:\\AuraOS" not in out
    assert "2.5 gigabytes" in out
    assert "for example" in out
    assert "the link" in out
    assert "**" not in out and "`" not in out and "🔥" not in out


def test_emotion_classification_and_cues():
    assert vr.analyze_vocal_emotion("Intruder alert! Lockdown active.")["emotion"] == "urgent"
    assert vr.analyze_vocal_emotion("Awesome, it finally works!")["emotion"] == "excited"
    assert vr.analyze_vocal_emotion("Good morning, welcome back.")["emotion"] == "warm"
    assert vr.analyze_vocal_emotion("You sound really tired today, sorry.")["emotion"] == "empathetic"
    assert vr.analyze_vocal_emotion("Haha that's a funny joke")["emotion"] == "playful"
    assert vr.analyze_vocal_emotion("What do you think about this?")["emotion"] == "curious"
    assert vr.analyze_vocal_emotion("Good night, sleep well.")["emotion"] == "calm"
    assert vr.analyze_vocal_emotion("The file is ready.", tone_mode="auto", hour=23)["emotion"] == "calm"
    assert "[URGENT]" in vr.live_voice_cue("Critical tamper detected!")


def test_master_voice_audio_chain():
    # Signal with DC offset + spike + silence
    t = np.linspace(0, 0.25, 6000, dtype=np.float32)
    sig = 0.25 + 0.6 * np.sin(2 * np.pi * 220 * t)
    sig[3000] = 2.0
    out = vr.master_voice_audio(sig, sample_rate=24_000)
    assert out.shape == sig.shape
    assert out.dtype == np.float32
    assert abs(float(np.mean(out))) < 0.08
    assert float(np.max(np.abs(out))) <= 1.0
    assert abs(float(out[0])) < 1e-4  # fade-in removes start click
    assert abs(float(out[-1])) < 1e-4  # fade-out removes end click


def test_voice_control_preview_and_profiles():
    prof = voice_control.run({"action": "profiles"})
    assert "8 emotion vocal profiles" in prof
    prev = voice_control.run({"action": "preview", "text": "Welcome back! Check D:\\AuraOS\\main.py"})
    assert "warm" in prev and "main.py" in prev
