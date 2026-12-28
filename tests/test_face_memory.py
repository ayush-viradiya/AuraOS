from __future__ import annotations

import json
import numpy as np
import pytest

from core import face_memory as fm
from plugins import face_lock, face_memory as face_memory_plugin


def _make_vec(seed: int, dim: int = 128) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return fm.normalize_vec(rng.standard_normal(dim).astype(np.float32)).ravel()


def _perturb(base: np.ndarray, noise: float, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    v = base + rng.standard_normal(base.shape).astype(np.float32) * noise
    return fm.normalize_vec(v).ravel()


def _blend(a: np.ndarray, b: np.ndarray, alpha: float) -> np.ndarray:
    return fm.normalize_vec(a * alpha + b * (1.0 - alpha)).ravel()


def _patch_paths(monkeypatch, tmp_path):
    monkeypatch.setattr(fm, "REGISTRY_FILE", tmp_path / "face_registry.json")
    monkeypatch.setattr(fm, "LEGACY_OWNER_FILE", tmp_path / "face_owner.json")
    monkeypatch.setattr(fm, "OBSERVATIONS_FILE", tmp_path / "face_observations.jsonl")


def test_pose_estimation_buckets():
    # Frontal symmetric landmarks:
    # (4,5)=right_eye, (6,7)=left_eye, (8,9)=nose, (10,11)=right_mouth, (12,13)=left_mouth
    front = [0, 0, 120, 120, 100, 100, 180, 100, 140, 140, 110, 175, 170, 175, 0.95]
    yaw, pitch, roll, bucket, geom = fm.estimate_pose_and_geometry(front)
    assert bucket == "front"
    assert abs(yaw) < 2.0
    assert abs(roll) < 1.0
    assert len(geom) == 4

    # Turned right (nose shifted toward left_eye x=180)
    right = [0, 0, 120, 120, 100, 100, 180, 100, 162, 140, 115, 175, 175, 175, 0.95]
    _, _, _, bucket_r, _ = fm.estimate_pose_and_geometry(right)
    assert bucket_r == "right"

    # Turned left (nose shifted toward right_eye x=100)
    left = [0, 0, 120, 120, 100, 100, 180, 100, 118, 140, 105, 175, 165, 175, 0.95]
    _, _, _, bucket_l, _ = fm.estimate_pose_and_geometry(left)
    assert bucket_l == "left"


def test_deep_profile_stats_and_multi_person_persistence(monkeypatch, tmp_path):
    _patch_paths(monkeypatch, tmp_path)
    owner_base = _make_vec(1)
    samples = [_perturb(owner_base, 0.03, i + 10) for i in range(18)]
    poses = ["front"] * 6 + ["left"] * 3 + ["right"] * 3 + ["up"] * 3 + ["down"] * 3
    quals = [85.0] * 18
    geoms = [[0.9, 0.7, 0.55, 0.0]] * 18

    owner = fm.save_person_profile("Ayush", "owner", samples, poses, quals, geoms, notes="Primary owner")
    assert owner["depth_score"] > 90.0
    assert owner["sample_count"] == 18
    assert len(owner["pose_centroids"]) == 5
    assert fm.LEGACY_OWNER_FILE.is_file()

    # Enroll second person
    friend_base = _make_vec(99)
    f_samples = [_perturb(friend_base, 0.03, i + 50) for i in range(12)]
    f_poses = ["front"] * 4 + ["left"] * 2 + ["right"] * 2 + ["up"] * 2 + ["down"] * 2
    fm.save_person_profile("Rahul", "friend", f_samples, f_poses, [80.0] * 12, [[0.95, 0.72, 0.54, 0.0]] * 12)

    people = fm.list_people()
    assert len(people) == 2
    assert {p["name"] for p in people} == {"Ayush", "Rahul"}

    # Update & record observation
    updated = fm.update_person_meta("Rahul", notes="College friend", role="trusted")
    assert updated is not None and updated["role"] == "trusted"
    fm.record_seen(updated["id"], 0.84, pose="front", quality=82.0, event="scan")
    obs = fm.recent_observations(5)
    assert len(obs) == 1 and obs[0]["name"] == "Rahul"

    # Forget friend keeps owner intact
    assert fm.delete_person("Rahul") == "Rahul"
    assert len(fm.list_people()) == 1
    assert fm.get_owner()["name"] == "Ayush"


def test_strict_face_lock_rejects_similar_and_ambiguous_faces(monkeypatch, tmp_path):
    _patch_paths(monkeypatch, tmp_path)
    owner_base = _make_vec(7)
    brother_base = _blend(owner_base, _make_vec(42), alpha=0.62)  # Close lookalike (~0.62 cosine)

    owner_samples = [_perturb(owner_base, 0.025, 100 + i) for i in range(18)]
    poses_o = ["front"] * 6 + ["left"] * 3 + ["right"] * 3 + ["up"] * 3 + ["down"] * 3
    fm.save_person_profile("Owner", "owner", owner_samples, poses_o, [88.0] * 18, [])

    brother_samples = [_perturb(brother_base, 0.025, 200 + i) for i in range(12)]
    poses_b = ["front"] * 4 + ["left"] * 2 + ["right"] * 2 + ["up"] * 2 + ["down"] * 2
    fm.save_person_profile("Brother", "family", brother_samples, poses_b, [84.0] * 12, [])

    # Genuine owner frame should unlock cleanly
    owner_query = _perturb(owner_base, 0.03, 999)
    res_ok = fm.match_face(owner_query, pose_bucket="front", strict=True, owner_only=True)
    assert res_ok.status == "owner", res_ok

    # Lookalike with ~0.48 similarity (would have passed old 0.45 threshold!) must be REJECTED
    lookalike = _blend(owner_base, _make_vec(777), alpha=0.48)
    res_bad = fm.match_face(lookalike, pose_bucket="front", strict=True, owner_only=True)
    assert res_bad.status in ("unknown", "ambiguous"), res_bad

    # Face right between owner & brother must be flagged AMBIGUOUS and refused
    tween = _blend(owner_base, brother_base, alpha=0.52)
    res_amb = fm.match_face(tween, pose_bucket="front", strict=True, owner_only=True)
    assert res_amb.status == "ambiguous", res_amb

    # Similarity diagnostics warns about close sibling
    warnings = fm.find_similar_people("owner")
    assert any(w["name"] == "Brother" for w in warnings)


def test_legacy_owner_migration(monkeypatch, tmp_path):
    _patch_paths(monkeypatch, tmp_path)
    vec = _make_vec(123)
    fm.LEGACY_OWNER_FILE.write_text(
        json.dumps({"embedding": vec.tolist(), "samples": [vec.tolist()]}),
        encoding="utf-8",
    )
    owner = fm.get_owner()
    assert owner is not None
    assert owner["enrollment_mode"] == "legacy_shallow"
    assert fm.REGISTRY_FILE.is_file()


def test_plugins_contracts_and_status(monkeypatch, tmp_path):
    _patch_paths(monkeypatch, tmp_path)
    assert face_lock.PLUGIN["name"] == "face_lock"
    assert face_memory_plugin.PLUGIN["name"] == "face_memory"

    s1 = face_lock.run({"action": "status"})
    assert isinstance(s1, str) and "enrolled" in s1

    s2 = face_memory_plugin.run({"action": "list"})
    assert isinstance(s2, str) and "No faces" in s2


def test_outlier_pruning_and_sub_centroids(monkeypatch, tmp_path):
    _patch_paths(monkeypatch, tmp_path)
    base = _make_vec(11)
    # 12 genuine samples + 2 poisoned outlier frames
    samples = [_perturb(base, 0.025, 300 + i) for i in range(12)]
    samples.append(_make_vec(555))  # random stranger outlier
    samples.append(_make_vec(666))  # random stranger outlier
    poses = ["front"] * 6 + ["left"] * 4 + ["right"] * 4
    quals = [85.0] * len(samples)
    geoms = [[0.90, 0.70, 0.55, 0.0]] * len(samples)

    profile = fm.save_person_profile("Ayush", "owner", samples, poses, quals, geoms)
    assert profile["outliers_pruned"] >= 2
    assert profile["sample_count"] == 12
    assert len(profile["sub_centroids"]) >= 2


def test_geometry_sanity_and_safe_adaptive_learning(monkeypatch, tmp_path):
    _patch_paths(monkeypatch, tmp_path)
    base = _make_vec(21)
    samples = [_perturb(base, 0.025, 400 + i) for i in range(18)]
    poses = ["front"] * 6 + ["left"] * 4 + ["right"] * 4 + ["up"] * 2 + ["down"] * 2
    geoms = [[0.90, 0.70, 0.55, 0.0]] * 18
    profile = fm.save_person_profile("Owner", "owner", samples, poses, [88.0] * 18, geoms)
    core_len = len(profile["samples"])

    # Drastically different facial proportions must be rejected in strict lock mode
    q = _perturb(base, 0.02, 888)
    bad_geo = [1.45, 1.15, 0.85, 0.25]
    res_geo = fm.match_face(q, pose_bucket="front", strict=True, owner_only=True, query_geometry=bad_geo)
    assert res_geo.status == "unknown", res_geo

    # Unsafe adaptive update (low quality / low confidence / not live) must be ignored
    assert fm.maybe_adapt_profile("owner", _perturb(base, 0.06, 901), 60.0, 0.80, 0.25, True) is False
    assert fm.maybe_adapt_profile("owner", _perturb(base, 0.06, 902), 85.0, 0.55, 0.25, True) is False
    assert fm.maybe_adapt_profile("owner", _perturb(base, 0.06, 903), 85.0, 0.85, 0.25, False) is False

    # Safe high-confidence live adaptive update adds to adaptive_samples WITHOUT touching core samples
    novel_same = _perturb(base, 0.05, 904)
    assert fm.maybe_adapt_profile("owner", novel_same, 86.0, 0.82, 0.30, True) is True
    updated = fm.get_owner()
    assert len(updated["samples"]) == core_len
    assert len(updated["adaptive_samples"]) == 1


def test_multi_face_tracker_and_biometric_audit(monkeypatch, tmp_path):
    _patch_paths(monkeypatch, tmp_path)
    owner_v = _make_vec(31)
    rival_v = _blend(owner_v, _make_vec(32), alpha=0.55)
    fm.save_person_profile(
        "Owner", "owner",
        [_perturb(owner_v, 0.02, i) for i in range(18)],
        ["front"] * 6 + ["left"] * 4 + ["right"] * 4 + ["up"] * 2 + ["down"] * 2,
        [86.0] * 18, [],
    )
    fm.save_person_profile(
        "Lookalike", "family",
        [_perturb(rival_v, 0.02, 100 + i) for i in range(6)],
        ["front"] * 6,
        [60.0] * 6, [],
    )

    # Audit detects lookalike pair + weak profile
    audit = fm.biometric_audit()
    assert audit["total_people"] == 2
    assert len(audit["close_pairs"]) >= 1
    assert audit["health_score"] < 100.0
    msg = face_memory_plugin.run({"action": "audit"})
    assert "Biometric health" in msg

    # Tracker maintains stable track_id across two frames
    tracker = fm.FaceTracker(max_age_s=5.0)
    q = fm.FaceQuality(
        ok=True, reason="", det_score=0.95, width=140, height=140,
        sharpness=100.0, brightness=130.0, contrast=45.0,
        yaw=0.0, pitch=0.0, roll=0.0, pose_bucket="front",
        quality_score=88.0, geometry=[],
    )
    f1 = fm.DetectedFace(bbox=(100, 100, 140, 140), landmarks=[], embedding=_perturb(owner_v, 0.02, 501), quality=q)
    f2 = fm.DetectedFace(bbox=(106, 102, 140, 140), landmarks=[], embedding=_perturb(owner_v, 0.02, 502), quality=q)
    t1 = tracker.update([f1])
    t2 = tracker.update([f2])
    assert t1[0].track_id == t2[0].track_id
    assert t2[0].frames_seen == 2
    assert t2[0].name == "Owner"


def test_face_lock_security_guards_and_snapshots(monkeypatch, tmp_path):
    _patch_paths(monkeypatch, tmp_path)
    sec_log = tmp_path / "security_events.jsonl"
    intruder_dir = tmp_path / "intruders"
    monkeypatch.setattr(face_lock, "_SECURITY_LOG", sec_log)
    monkeypatch.setattr(face_lock, "_INTRUDER_DIR", intruder_dir)
    monkeypatch.setattr(face_lock, "_MAX_INTRUDER_SNAPS", 3)

    # Exponential cooldown backoff
    assert face_lock._cooldown_duration(4) == 0.0
    assert face_lock._cooldown_duration(5) == 15.0
    assert face_lock._cooldown_duration(6) == 30.0
    assert face_lock._cooldown_duration(7) == 60.0
    assert face_lock._cooldown_duration(12) == 120.0

    # Multi-face bystander guard
    q = fm.FaceQuality(
        ok=True, reason="", det_score=0.95, width=120, height=120,
        sharpness=100.0, brightness=130.0, contrast=45.0,
        yaw=0.0, pitch=0.0, roll=0.0, pose_bucket="front",
        quality_score=85.0, geometry=[],
    )
    f_big = fm.DetectedFace(bbox=(10, 10, 120, 120), landmarks=[], embedding=_make_vec(1), quality=q)
    f_tiny = fm.DetectedFace(bbox=(200, 10, 40, 40), landmarks=[], embedding=_make_vec(2), quality=q)
    f_close = fm.DetectedFace(bbox=(150, 10, 90, 90), landmarks=[], embedding=_make_vec(3), quality=q)
    assert face_lock._has_bystander([f_big]) is False
    assert face_lock._has_bystander([f_big, f_tiny]) is False
    assert face_lock._has_bystander([f_big, f_close]) is True

    # Security events & intruder snapshot pruning
    face_lock._log_security_event("lock_engaged", "test")
    face_lock._log_security_event("denied", "unknown face")
    events = face_lock._recent_security_events(10)
    assert len(events) == 2
    assert events[0]["event"] == "denied"

    for i in range(5):
        face_lock._save_intruder_snapshot(b"jpgbytes", f"denied_{i}")
    snaps = face_lock._list_intruder_snapshots()
    assert len(snaps) == 3

    assert "intruders" in face_lock.run({"action": "intruders"}) or "snapshot" in face_lock.run({"action": "intruders"})
    assert "security events" in face_lock.run({"action": "history"})
    assert "removed" in face_lock.run({"action": "clear_intruders"})
    assert face_lock._list_intruder_snapshots() == []

    status = face_lock.run({"action": "status"})
    assert "strict_v3_guard" in status


def test_face_lock_threat_scoring_tamper_and_repeat_intruder(monkeypatch, tmp_path):
    _patch_paths(monkeypatch, tmp_path)
    monkeypatch.setattr(face_lock, "_SECURITY_LOG", tmp_path / "sec.jsonl")
    monkeypatch.setattr(face_lock, "_INTRUDER_PROFILES_FILE", tmp_path / "intruder_profiles.json")
    with face_lock._STATE_LOCK:
        face_lock._SESSION_STATS["threat_score"] = 0
        face_lock._SESSION_STATS["high_alert"] = False
        face_lock._SESSION_STATS["blocked_attempts"] = 0

    # Threat escalation triggers high_alert exactly once when crossing 45
    s1, l1, esc1 = face_lock._bump_threat(28)
    assert s1 == 28 and l1 == "ELEVATED" and esc1 is False
    s2, l2, esc2 = face_lock._bump_threat(20)
    assert s2 == 48 and l2 == "HIGH" and esc2 is True
    s3, l3, esc3 = face_lock._bump_threat(30)
    assert s3 == 78 and l3 == "CRITICAL" and esc3 is False

    # Camera tamper detection
    dark_frame = np.zeros((120, 160, 3), dtype=np.uint8)
    bright_frame = np.full((120, 160, 3), 255, dtype=np.uint8)
    normal_frame = np.random.default_rng(42).integers(40, 200, size=(120, 160, 3), dtype=np.uint8)
    assert "covered" in face_lock._detect_camera_tamper(dark_frame)
    assert "blinded" in face_lock._detect_camera_tamper(bright_frame)
    assert face_lock._detect_camera_tamper(normal_frame) == ""

    # Repeat-intruder fingerprinting clusters same stranger & separates different one
    stranger_a = _make_vec(701)
    stranger_b = _make_vec(702)
    r1 = face_lock._record_intruder_fingerprint(stranger_a, "denied")
    r2 = face_lock._record_intruder_fingerprint(_perturb(stranger_a, 0.04, 703), "denied")
    r3 = face_lock._record_intruder_fingerprint(stranger_b, "ambiguous")
    assert r1["is_repeat"] is False and r1["attempts"] == 1
    assert r2["is_repeat"] is True and r2["attempts"] == 2 and r2["id"] == r1["id"]
    assert r3["is_repeat"] is False and r3["id"] != r1["id"]

    rep_msg = face_lock.run({"action": "threat_report"})
    assert "CRITICAL" in rep_msg and "2 intruder fingerprint" in rep_msg


def test_security_log_hash_chain_and_posture_check(monkeypatch, tmp_path):
    _patch_paths(monkeypatch, tmp_path)
    sec_log = tmp_path / "chained_sec.jsonl"
    monkeypatch.setattr(face_lock, "_SECURITY_LOG", sec_log)
    monkeypatch.setattr(face_lock, "_INTRUDER_DIR", tmp_path / "intruders_chain")

    assert face_lock._verify_security_log_integrity() == ("EMPTY", 0)
    face_lock._log_security_event("lock_engaged", "manual")
    face_lock._log_security_event("denied", "stranger")
    face_lock._log_security_event("lock_unlocked", "owner")

    state, count = face_lock._verify_security_log_integrity()
    assert state == "VERIFIED" and count == 3

    msg = face_lock.run({"action": "security_check"})
    assert "Security score is" in msg and "VERIFIED" in msg

    # Tampering with an existing log entry must be caught immediately
    raw = sec_log.read_text(encoding="utf-8")
    sec_log.write_text(raw.replace("stranger", "nobody"), encoding="utf-8")
    state_bad, _ = face_lock._verify_security_log_integrity()
    assert state_bad == "TAMPERED"


def test_challenge_liveness_strict_hours_and_hardware_tamper():
    ch = {"direction": "left", "prompt": "", "passed": False}
    assert face_lock._challenge_passed(ch, -12.0, 0.0) is True
    assert face_lock._challenge_passed(ch, 5.0, 0.0) is False
    ch_up = {"direction": "up", "prompt": "", "passed": False}
    assert face_lock._challenge_passed(ch_up, 0.0, -10.0) is True
    assert face_lock._challenge_passed(ch_up, 0.0, 4.0) is False
    rand_ch = face_lock._build_challenge()
    assert rand_ch["direction"] in ("left", "right", "up", "down")

    # Hardware tamper detection
    before = {"plugged": True, "drives": {"C:\\"}}
    after = {"plugged": False, "drives": {"C:\\", "E:\\"}}
    alerts = face_lock._diff_hardware(before, after)
    assert "power_unplugged" in alerts
    assert any(a.startswith("usb_inserted:") for a in alerts)

    # Strict hours default (22:00 - 07:00)
    assert face_lock._is_strict_hour_now(23) is True
    assert face_lock._is_strict_hour_now(3) is True
    assert face_lock._is_strict_hour_now(14) is False


def test_duress_pin_and_passphrase_isolated(monkeypatch):
    from core import inputlock
    store: dict = {}

    def fake_load():
        return dict(store)

    def fake_update(**kw):
        store.update(kw)

    monkeypatch.setattr("memory.config_manager.load_api_keys", fake_load)
    monkeypatch.setattr("memory.config_manager.update_config", fake_update)

    # Reset inputlock state cleanly for test
    inputlock._reset_for_tests()
    assert inputlock.set_pin("1234") is True
    # Duress PIN must differ from normal PIN
    assert inputlock.set_duress_pin("1234") is False
    assert inputlock.set_duress_pin("9876") is True

    fired = []
    import threading
    ev = threading.Event()
    inputlock.on_duress(lambda: (fired.append(True), ev.set()))
    inputlock.hold("face_lock", title="Test", line="Locked", fallback=True)
    ok, wait = inputlock.unlock_with_licence("9876")
    assert ok is True and wait == 0 and not inputlock.held()
    assert ev.wait(timeout=2.0) and fired == [True]

    # Secondary passphrase 2FA
    assert face_lock._set_passphrase("alpha omega") is True
    assert face_lock._verify_passphrase("alpha omega") is True
    assert face_lock._verify_passphrase("ALPHA OMEGA") is True
    assert face_lock._verify_passphrase("wrong") is False


def test_voice_control_and_drift_privacy_greeting(monkeypatch, tmp_path):
    _patch_paths(monkeypatch, tmp_path)
    from plugins import voice_control

    lst = voice_control.run({"action": "list"})
    assert "Orus" in lst and "Algieba" in lst
    st = voice_control.run({"action": "status"})
    assert "active_voice" in st and "time_mood" in st
    bad = voice_control.run({"action": "switch", "voice": "NonExistentVoice"})
    assert "failed" in bad or "unknown" in bad

    mood_m, _ = voice_control.current_time_mood(8)
    mood_n, _ = voice_control.current_time_mood(23)
    assert mood_m == "morning_warm" and mood_n == "night_soft"

    # Profile drift & smart greetings
    base = _make_vec(88)
    samples = [_perturb(base, 0.02, i) for i in range(18)]
    owner = fm.save_person_profile("Ayush", "owner", samples, ["front"] * 18, [88.0] * 18, [])
    assert owner["permission_level"] == "full"
    assert "Good morning, Ayush" in fm.welcome_greeting(owner, hour=9)
    assert "late night, Ayush" in fm.welcome_greeting(owner, hour=23)

    for _ in range(5):
        fm.record_seen("owner", 0.55, pose="front", quality=75.0, event="scan")
    drift = fm.check_profile_drift("owner")
    assert drift["refresh_recommended"] is True

    priv = face_memory_plugin.run({"action": "privacy_status"})
    assert "privacy_status" in priv


def test_v4_compare_exemplars_and_visitor_promotion(monkeypatch, tmp_path):
    _patch_paths(monkeypatch, tmp_path)
    monkeypatch.setattr(fm, "UNKNOWN_VISITORS_FILE", tmp_path / "unknown_visitors.json")

    # Calibrated confidence sanity
    assert fm.calibrated_confidence_pct(0.85, 0.25, strict=True) > fm.calibrated_confidence_pct(0.55, 0.02, strict=True)

    # Diverse exemplar pruning caps pool cleanly
    base = _make_vec(61)
    many = [_perturb(base, 0.04, i) for i in range(30)]
    s_out, p_out, q_out, g_out = fm.select_diverse_exemplars(
        many, ["front"] * 30, [80.0 + (i % 10) for i in range(30)], [[] for _ in range(30)], max_keep=18
    )
    assert len(s_out) == 18 and len(p_out) == 18 and len(q_out) == 18 and len(g_out) == 18

    # Compare distinct vs lookalike
    distinct_v = _make_vec(62)
    lookalike_v = _blend(base, _make_vec(63), alpha=0.58)
    fm.save_person_profile("Ayush", "owner", [_perturb(base, 0.02, i) for i in range(12)], ["front"] * 12, [85.0] * 12, [])
    fm.save_person_profile("Karan", "friend", [_perturb(distinct_v, 0.02, 50 + i) for i in range(12)], ["front"] * 12, [85.0] * 12, [])
    fm.save_person_profile("Twin", "family", [_perturb(lookalike_v, 0.02, 100 + i) for i in range(12)], ["front"] * 12, [85.0] * 12, [])

    c_dist = fm.compare_people("Ayush", "Karan")
    c_twin = fm.compare_people("Ayush", "Twin")
    assert c_dist["risk"] == "DISTINCT"
    assert c_twin["risk"] in ("MODERATE_SIMILARITY", "HIGH_RISK_LOOKALIKE")
    assert "Ayush vs Karan" in face_memory_plugin.run({"action": "compare", "name": "Ayush", "other_name": "Karan"})

    # Unknown visitor clustering & one-command promotion
    stranger = _make_vec(909)
    v1 = fm.record_unknown_visitor(stranger, pose="front", quality=78.0)
    v2 = fm.record_unknown_visitor(_perturb(stranger, 0.05, 910), pose="left", quality=80.0)
    assert v1["is_returning"] is False and v2["is_returning"] is True and v2["seen_count"] == 2
    assert "Visitor #1" in face_memory_plugin.run({"action": "visitors"})

    promo = face_memory_plugin.run({
        "action": "promote_visitor",
        "visitor_id": v1["id"],
        "name": "Aman",
        "role": "friend",
    })
    assert "Aman" in promo
    assert fm.find_person("Aman") is not None
    assert fm.list_unknown_visitors() == []
