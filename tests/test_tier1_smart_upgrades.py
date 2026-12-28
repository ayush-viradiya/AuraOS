from __future__ import annotations

import numpy as np
import pytest

from core import briefing, face_guard as fg, face_memory as fm, live_location as ll, lock_seal, return_briefing, voice_id
from plugins import aura_diagnostics, face_lock, sentry_mode


def test_sentry_v4_biometrics_guest_and_spoof(monkeypatch):
    vec = np.ones(128, dtype=np.float32) / np.sqrt(128.0)
    q = fm.FaceQuality(
        ok=True, reason="", det_score=0.95, width=120, height=120,
        sharpness=100.0, brightness=130.0, contrast=45.0,
        yaw=0.0, pitch=0.0, roll=0.0, pose_bucket="front",
        quality_score=88.0, geometry=[],
    )
    fake_face = fm.DetectedFace(bbox=(0, 0, 120, 120), landmarks=[], embedding=vec, quality=q)
    monkeypatch.setattr(fm, "detect_and_extract_all", lambda *a, **k: [fake_face])
    monkeypatch.setattr(fm, "load_registry", lambda: {"people": [{"id": "owner", "embedding": vec.tolist()}]})
    monkeypatch.setattr(fg, "assess_frame_quality", lambda *a, **k: fg.QualityReport(True, "", 85.0, 130.0, 45.0, 90.0, 0.0, 0.0))

    frame = np.full((120, 120, 3), 128, dtype=np.uint8)

    # Spoof blocked by moiré/glare guard
    monkeypatch.setattr(fg, "detect_screen_moire_and_replay", lambda *a, **k: fg.ReplayCheckResult(False, 0.2, 40.0, 0.1, 0.0, "Digital screen moiré pattern detected."))
    kind, _score, note = sentry_mode._detect_faces_and_match(None, None, None, frame, vec)
    assert kind == "spoof"
    assert "moiré" in note.lower()

    # Known guest recognized politely (no intruder alarm!)
    monkeypatch.setattr(fg, "detect_screen_moire_and_replay", lambda *a, **k: fg.ReplayCheckResult(True, 0.85, 5.0, 0.2, 0.0, "ok"))
    monkeypatch.setattr(fm, "match_face", lambda *a, **k: fm.MatchResult(
        status="known", person_id="p1", name="Rohan", role="friend",
        combined_score=0.71, centroid_cos=0.71, sub_centroid_cos=0.70, pose_cos=0.70,
        topk_cos=0.70, l2=0.6, geo_sim=0.9, margin=0.2, reason="ok",
    ))
    kind2, _s2, note2 = sentry_mode._detect_faces_and_match(None, None, None, frame, vec)
    assert kind2 == "guest"
    assert "Rohan" in note2


def test_voice_id_neural_branch_schema_and_logging(monkeypatch, tmp_path):
    events = []
    monkeypatch.setattr(voice_id, "_log_event", lambda ev: events.append(ev))
    monkeypatch.setattr(voice_id, "_record_heard", lambda *a, **k: None)

    v_owner = np.zeros(512, dtype=np.float32)
    v_owner[0] = 1.0
    v_other = np.zeros(512, dtype=np.float32)
    v_other[1] = 1.0

    fake_reg = {
        "speakers": [{
            "id": "owner", "name": "Ayush", "role": "owner",
            "embedding": (np.ones(55, dtype=np.float32) / np.sqrt(55.0)).tolist(),
            "campplus_v1": v_owner.tolist(),
        }]
    }
    monkeypatch.setattr(voice_id, "_load_registry_unlocked", lambda: fake_reg)

    # Match returns full uniform schema
    ok_res = voice_id.identify_speaker({"speaker_vector": v_owner.tolist(), "pitch_hz": 125.0})
    assert ok_res["status"] == "owner"
    for key in ("id", "name", "role", "priority", "score", "confidence_pct", "margin", "pitch_hz", "reason"):
        assert key in ok_res

    # Rejection returns full schema AND logs unknown_voice event
    bad_res = voice_id.identify_speaker({"speaker_vector": v_other.tolist(), "pitch_hz": 190.0})
    assert bad_res["status"] == "unknown"
    assert "confidence_pct" in bad_res and "priority" in bad_res
    assert any(e.get("event") == "unknown_voice" and e.get("mode") == "neural" for e in events)

    # Neural extract_voiceprint includes acoustic embedding when speech present
    from core import speaker_model
    monkeypatch.setattr(speaker_model, "analyze", lambda x: {"vector": v_owner.tolist(), "speech_ms": 900})
    sr = voice_id.SAMPLE_RATE
    t = np.linspace(0, 1.0, sr, endpoint=False, dtype=np.float32)
    tone = 0.25 * np.sin(2 * np.pi * 140.0 * t)
    vp = voice_id.extract_voiceprint(tone, sr=sr, neural=True)
    assert vp is not None
    assert "speaker_vector" in vp
    assert "embedding" in vp and len(vp["embedding"]) == 55


def test_return_briefing_and_news_briefing_use_live_location(monkeypatch):
    fake_snap = {
        "ok": True,
        "country": "India",
        "city": "Ahmedabad",
        "short_place": "Daskroi Taluka, Ahmedabad",
        "source_badge": "WIFI ±79M",
        "weather": {
            "temp_c": 15.0, "condition": "Overcast",
            "aqi": 114, "aqi_label": "SENSITIVE",
            "sunrise": "07:18", "sunset": "18:01",
        },
        "advisory": "Moderate-high AQI (114) — sensitive folks take care.",
    }
    monkeypatch.setattr(ll, "_load_cached_snapshot", lambda: fake_snap)
    monkeypatch.setattr(lock_seal, "status_summary", lambda: {"tampered": True})

    msg = return_briefing.build_return_briefing(owner_name="Ayush", blocked_attempts=1, threat_level="ELEVATED", hour=8)
    assert "Ayush" in msg
    assert "15°C" in msg
    assert "AQI 114" in msg
    assert "tamper" in msg.lower()

    assert briefing.country() == "IN"
    assert briefing.local_city() == "Ahmedabad"


def test_face_lock_strict_hours_sunset_sunrise_sync(monkeypatch):
    import time as _t
    monkeypatch.setattr(face_lock, "_get_strict_hours_cfg", lambda: {"enabled": True, "start_hour": 22, "end_hour": 7})
    monkeypatch.setattr(ll, "_load_cached_snapshot", lambda: {
        "ok": True,
        "weather": {"sunrise": "07:18", "sunset": "18:01"},
    })
    # 19:00 is after real sunset (18:01) even though before hardcoded 22:00
    monkeypatch.setattr(_t, "localtime", lambda *a: _t.struct_time((2026, 12, 26, 19, 0, 0, 5, 360, 0)))
    assert face_lock._is_strict_hour_now() is True
    # 12:00 is clearly daytime
    monkeypatch.setattr(_t, "localtime", lambda *a: _t.struct_time((2026, 12, 26, 12, 0, 0, 5, 360, 0)))
    assert face_lock._is_strict_hour_now() is False


def test_aura_diagnostics_readiness_unified_nervous_system():
    res = aura_diagnostics.run({"action": "readiness"})
    for field in (
        "lock_seal_locked",
        "lock_seal_tampered",
        "lock_code_integrity_ok",
        "live_location_ready",
        "live_location_source",
        "live_weather_aqi",
        "dream_insights",
    ):
        assert field in res
