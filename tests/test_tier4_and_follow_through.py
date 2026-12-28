from __future__ import annotations

import base64
import json
import time

from core import dream_engine, follow_through as ft, live_location as ll
from plugins import focus_timer, laptop_rewind, posture_guard, recall_all, smart_clipboard


def test_follow_through_detects_promises_and_blocks_policy_loosening():
    assert ft.detect_unfulfilled_promise(
        "Ek baar phir se verify karte hain, directly camera ko dekhte hue.",
        tools_called_in_turn=0,
    ) == ("face_lock", {"action": "verify"})

    # No duplicate trigger if tool was already called!
    assert ft.detect_unfulfilled_promise(
        "Ek baar phir se verify karte hain.",
        tools_called_in_turn=1,
    ) is None

    assert ft.detect_unfulfilled_promise("Location refresh karte hain.", 0) == ("live_location", {"action": "refresh"})
    assert ft.detect_unfulfilled_promise("Mausam check karte hain.", 0) == ("live_location", {"action": "weather"})

    assert ft.has_policy_loosening_claim(
        "Main verification policy ko test karne ke liye thoda loose karta hoon temporarily."
    ) is True
    assert ft.has_policy_loosening_claim("Verification complete, score 0.72.") is False

    cue = ft.spoken_pose_cue("left", captured=6, goal=20)
    assert "6 of 20" in cue and "left" in cue.lower()

    # Exact replay of Ayush's real 07:25:37 stalled enrollment log!
    assert ft.detect_unfulfilled_promise(
        "Alright Ayush, owner enrollment ke liye main ready hoon. Main shots lena shuru kar raha hoon, tumhein guide karta rahunga.",
        tools_called_in_turn=0,
        user_text="mera face achhe se scan kr lo, enroll krdo as a OWNER, guide krna",
    ) == ("face_memory", {"action": "enroll", "role": "owner"})

    # Does NOT false-trigger when user didn't ask to enroll
    assert ft.detect_unfulfilled_promise(
        "Main guide karunga, bas hilna mat.",
        tools_called_in_turn=0,
        user_text="what is the weather today",
    ) is None

    # Exact replay of Ayush's real 07:37:57 post-verify retry line (EVEN when tool ran in same turn!)
    assert ft.detect_unfulfilled_promise(
        "Abhi bhi verify nahi hua, but score pehle se better hai. Ek aur baar perfectly seedha dekho camera ki taraf, bina hile.",
        tools_called_in_turn=1,
    ) == ("face_lock", {"action": "verify"})

    # Universal Layer 2 — ANY domain promise across all plugins/actions!
    assert ft.detect_general_follow_through("Main Chrome khol raha hoon, bas ek second.", 0) is True
    assert ft.detect_general_follow_through("Let me search Google for the latest Python release.", 0) is True
    assert ft.detect_general_follow_through("Ruk jao, Downloads folder check karta hoon.", 0) is True
    assert ft.detect_general_follow_through("Search fail hua, ek aur baar retry karte hain.", 1) is True
    # Normal factual answers & questions are NOT false-triggered
    assert ft.detect_general_follow_through("The temperature in Ahmedabad is 15 degrees Celsius.", 0) is False
    assert ft.detect_general_follow_through("Kya aap kuchh aur karna chahte ho?", 0) is False
    # Destructive / financial / outward actions are HARD BLOCKED!
    assert ft.is_unsafe_to_auto_run("Main aapke saare files delete kar raha hoon.") is True
    assert ft.detect_general_follow_through("Main aapke saare files delete kar raha hoon.", 0) is False
    assert ft.detect_general_follow_through("I'll send email to your boss now.", 0) is False
    # Layer 3 nudge contains full context cleanly
    nudge = ft.build_auto_continue_nudge("Let me check your clipboard.", "debug my error", last_tool="smart_clipboard")
    assert "smart_clipboard" in nudge and "debug my error" in nudge


def test_smart_clipboard_jwt_offline_url_clean_and_redaction(monkeypatch):
    def _b64(obj):
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")

    tok = f"{_b64({'alg':'HS256','typ':'JWT'})}.{_b64({'sub':'ayush','exp': time.time() + 3600})}.sig123"
    assert smart_clipboard._classify_text(tok) == "jwt"
    dec = smart_clipboard.decode_jwt_offline(tok)
    assert dec["payload"]["sub"] == "ayush"
    assert "VALID" in dec["expiry"]

    cleaned, removed = smart_clipboard.clean_tracking_url(
        "https://example.com/item?id=42&utm_source=ig&fbclid=xyz123&gclid=abc"
    )
    assert removed == 3
    assert cleaned == "https://example.com/item?id=42"


def test_focus_timer_break_coach_uses_weather_and_aqi(monkeypatch):
    monkeypatch.setattr(ll, "_load_cached_snapshot", lambda: {
        "ok": True, "weather": {"aqi": 180, "precip_mm": 0.0, "temp_c": 26.0, "condition": "Haze"}
    })
    assert "indoors" in focus_timer._break_advice().lower()

    monkeypatch.setattr(ll, "_load_cached_snapshot", lambda: {
        "ok": True, "weather": {"aqi": 42, "precip_mm": 0.0, "temp_c": 22.0, "condition": "Clear"}
    })
    assert "walk outside" in focus_timer._break_advice().lower()


def test_posture_guard_real_sky_brightness_curve():
    b_day = posture_guard._target_brightness_for_luma(140.0, hour=12)
    b_night = posture_guard._target_brightness_for_luma(140.0, hour=23)
    assert b_day > b_night
    assert 25 <= b_night <= 58


def test_laptop_rewind_has_no_legacy_secret_regex_and_has_recap(monkeypatch):
    assert not hasattr(laptop_rewind, "_SECRET_RE")
    monkeypatch.setattr(laptop_rewind, "_query_timeline", lambda *a, **k: [
        {"app": "VS Code", "title": "main.py"},
        {"app": "Chrome", "title": "Docs"},
    ])
    res = laptop_rewind.run({"action": "recap", "minutes_ago": 120})
    assert "vs code" in res.lower() or "chrome" in res.lower()


def test_dream_engine_environment_correlations(monkeypatch, tmp_path):
    monkeypatch.setattr(ll, "get_history", lambda limit=20: [
        {"label": "Home"}, {"label": "Home"}, {"label": "College"}
    ])
    corr = dream_engine.correlate_environment()
    assert any("Home" in c for c in corr)
