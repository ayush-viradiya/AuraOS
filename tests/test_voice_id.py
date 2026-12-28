from __future__ import annotations

import numpy as np

from core import fast_commands
from core import voice_id as vid
from plugins import voice_id as voice_id_plugin


def _synth_voice(f0: float, harmonics: list[float], duration: float = 1.6, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    sr = vid.SAMPLE_RATE
    t = np.linspace(0, duration, int(sr * duration), endpoint=False, dtype=np.float32)
    # Slow syllable-like amplitude envelope
    env = 0.55 + 0.45 * np.sin(2 * np.pi * 3.2 * t + float(rng.uniform(0, 1.0)))
    sig = np.zeros_like(t)
    for k, amp in enumerate(harmonics, start=1):
        sig += float(amp) * np.sin(2 * np.pi * (f0 * k) * t)
    sig *= env
    sig += rng.normal(0, 0.008, size=sig.shape).astype(np.float32)
    return sig.astype(np.float32)


def _patch_paths(monkeypatch, tmp_path):
    monkeypatch.setattr(vid, "REGISTRY_FILE", tmp_path / "voice_registry.json")
    monkeypatch.setattr(vid, "EVENTS_FILE", tmp_path / "voice_events.jsonl")


def test_voiceprint_extraction_and_speaker_recognition(monkeypatch, tmp_path):
    _patch_paths(monkeypatch, tmp_path)

    owner_harm = [1.0, 0.7, 0.45, 0.2, 0.1]
    roommate_harm = [0.6, 1.0, 0.85, 0.55, 0.35]
    stranger_harm = [0.25, 0.5, 0.9, 1.0, 0.8]

    owner_vps = [vid.extract_voiceprint(_synth_voice(115.0 + i * 1.5, owner_harm, seed=i)) for i in range(6)]
    room_vps = [vid.extract_voiceprint(_synth_voice(175.0 + i * 1.5, roommate_harm, seed=20 + i)) for i in range(4)]
    assert all(vp is not None for vp in owner_vps + room_vps)

    p_owner = vid.save_speaker_profile("Ayush", "owner", owner_vps, notes="Primary owner")
    p_room = vid.save_speaker_profile("Kabir", "roommate", room_vps, notes="Roommate")
    assert p_owner["priority"] == 100 and p_room["priority"] == 65
    assert abs(p_owner["pitch_hz"] - 118.0) < 12.0

    # Owner query
    q_owner = vid.extract_voiceprint(_synth_voice(117.0, owner_harm, seed=99))
    r_owner = vid.identify_speaker(q_owner)
    assert r_owner["status"] == "owner" and r_owner["name"] == "Ayush" and r_owner["priority"] == 100

    # Roommate query
    q_room = vid.extract_voiceprint(_synth_voice(177.0, roommate_harm, seed=100))
    r_room = vid.identify_speaker(q_room)
    assert r_room["status"] == "known" and r_room["name"] == "Kabir" and r_room["role"] == "roommate"

    # Stranger query
    q_stranger = vid.extract_voiceprint(_synth_voice(265.0, stranger_harm, seed=101))
    r_stranger = vid.identify_speaker(q_stranger)
    assert r_stranger["status"] == "unknown"

    # Owner-priority arbitration when both speak together
    arb = vid.arbitrate_speakers([r_room, r_owner])
    assert arb["primary"]["name"] == "Ayush"
    assert arb["owner_override"] is True
    assert arb["secondary"][0]["name"] == "Kabir"


def test_ownership_policy_and_dual_verdict():
    ok_owner, _ = vid.is_action_allowed_for_speaker("panic lockdown", "owner", "owner")
    ok_room_priv, reason = vid.is_action_allowed_for_speaker("delete files", "known", "roommate")
    ok_room_safe, _ = vid.is_action_allowed_for_speaker("what is the weather today", "known", "roommate")
    assert ok_owner is True
    assert ok_room_priv is False and "Owner" in reason
    assert ok_room_safe is True

    dual = vid.ownership_verdict("owner", "owner")
    assert dual["level"] == "VERIFIED_OWNER_DUAL" and dual["trust_score"] == 100
    assert vid.ownership_verdict("known", "unknown")["owner"] is False


def test_voice_id_plugin_and_fast_commands(monkeypatch, tmp_path):
    _patch_paths(monkeypatch, tmp_path)
    assert fast_commands.match_fast_command("kaun bol raha hai") == ("voice_id", {"action": "identify"})
    assert fast_commands.match_fast_command("ownership status") == ("voice_id", {"action": "ownership"})
    assert "No voice profiles" in voice_id_plugin.run({"action": "list"})
    assert "allowed" in voice_id_plugin.run({"action": "policy", "command": "lockdown", "speaker_status": "known", "role": "roommate"})
    assert "verdict" in voice_id_plugin.run({"action": "ownership"})
