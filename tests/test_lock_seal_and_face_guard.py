from __future__ import annotations

import json
import numpy as np
import pytest

from core import face_guard as fg
from core import inputlock, lock_seal


def _isolate_seal(monkeypatch, tmp_path):
    primary = tmp_path / "primary" / "lock_state.sealed"
    mirror = tmp_path / "mirror" / "lock_seal.dat"
    key_p = tmp_path / "primary" / ".lock_seal.key"
    key_m = tmp_path / "mirror" / ".lock_seal.key"
    watched_file = tmp_path / "app" / "face_lock.py"
    watched_file.parent.mkdir(parents=True, exist_ok=True)
    watched_file.write_text("# original lock module\n", encoding="utf-8")

    monkeypatch.setattr(lock_seal, "_PRIMARY_PATH", primary)
    monkeypatch.setattr(lock_seal, "_MIRROR_PATH", mirror)
    monkeypatch.setattr(lock_seal, "_KEY_PRIMARY", key_p)
    monkeypatch.setattr(lock_seal, "_KEY_MIRROR", key_m)
    monkeypatch.setattr(
        lock_seal, "_LEGACY_PRIMARY_PATH", tmp_path / "repo" / "memory" / "lock_state.sealed"
    )
    monkeypatch.setattr(
        lock_seal, "_LEGACY_KEY_PRIMARY", tmp_path / "repo" / "memory" / ".lock_seal.key"
    )
    monkeypatch.setattr(lock_seal, "_USE_REGISTRY", False)
    monkeypatch.setattr(lock_seal, "_BASE_DIR", tmp_path / "app")
    monkeypatch.setattr(lock_seal, "_WATCHED_FILES", ("face_lock.py",))
    return primary, mirror, key_p, key_m, watched_file


def test_clean_first_run_is_unlocked(monkeypatch, tmp_path):
    _isolate_seal(monkeypatch, tmp_path)
    st = lock_seal.check_startup_lock()
    assert st["locked"] is False
    assert st["tampered"] is False
    assert st["code_integrity_ok"] is True


def test_legacy_repo_seal_is_rotated_out_of_source_tree(monkeypatch, tmp_path):
    primary, mirror, key_p, key_m, _watched = _isolate_seal(monkeypatch, tmp_path)
    legacy_state = lock_seal._LEGACY_PRIMARY_PATH
    legacy_key = lock_seal._LEGACY_KEY_PRIMARY
    legacy_state.parent.mkdir(parents=True, exist_ok=True)

    old_key = b"o" * lock_seal._KEY_BYTES
    legacy_key.write_text(lock_seal._protect_key_bytes(old_key), encoding="utf-8")
    payload = lock_seal._default_payload()
    payload.update(
        {
            "locked": True,
            "holders": {"face_lock": {"title": "Locked", "line": "Verify", "fallback": True}},
            "reason": "manual_lock",
            "seq": 7,
        }
    )
    legacy_state.write_text(lock_seal._sign_envelope(payload, old_key), encoding="utf-8")

    st = lock_seal.check_startup_lock()

    assert st["locked"] is True
    assert st["tampered"] is False
    assert not legacy_state.exists()
    assert not legacy_key.exists()
    assert primary.is_file() and mirror.is_file()
    new_key = lock_seal._reveal_key_bytes(key_p.read_text(encoding="utf-8"))
    assert new_key is not None and new_key != old_key
    assert lock_seal._reveal_key_bytes(key_m.read_text(encoding="utf-8")) == new_key


def test_lock_persists_across_restart_and_unlocks_cleanly(monkeypatch, tmp_path):
    _isolate_seal(monkeypatch, tmp_path)
    lock_seal.seal_locked(holder="face_lock", reason="manual_lock", title="Locked", line="Verify")

    # Simulated close & reopen check
    st = lock_seal.check_startup_lock()
    assert st["locked"] is True
    assert st["tampered"] is False
    assert "face_lock" in st["holders"]
    assert st["code_integrity_ok"] is True

    # Authorized unlock clears state cleanly
    lock_seal.seal_unlocked(authorized_by="owner_face", remove_holder="face_lock")
    st2 = lock_seal.check_startup_lock()
    assert st2["locked"] is False
    assert st2["tampered"] is False


def test_deleting_primary_seal_fails_closed_and_heals(monkeypatch, tmp_path):
    primary, mirror, *_ = _isolate_seal(monkeypatch, tmp_path)
    lock_seal.seal_locked(holder="face_lock", reason="manual_lock")
    assert primary.is_file() and mirror.is_file()

    # Attacker deletes primary seal file in repo
    primary.unlink()
    st = lock_seal.check_startup_lock()
    assert st["locked"] is True
    assert st["tampered"] is True
    assert any("seal_copy_missing:primary" in r for r in st["tamper_reasons"])
    # Auto-healed missing primary copy
    assert primary.is_file()


def test_corrupting_seal_hmac_fails_closed(monkeypatch, tmp_path):
    primary, mirror, *_ = _isolate_seal(monkeypatch, tmp_path)
    lock_seal.seal_locked(holder="face_lock", reason="manual_lock")

    env = json.loads(primary.read_text(encoding="utf-8"))
    env["payload"]["locked"] = False  # attacker flips locked->false without valid HMAC
    primary.write_text(json.dumps(env), encoding="utf-8")

    st = lock_seal.check_startup_lock()
    assert st["locked"] is True
    assert st["tampered"] is True
    assert any("hmac_mismatch" in r for r in st["tamper_reasons"])


def test_rollback_attack_detected(monkeypatch, tmp_path):
    primary, mirror, *_ = _isolate_seal(monkeypatch, tmp_path)
    lock_seal.seal_unlocked(authorized_by="init")
    old_unlocked_backup = primary.read_text(encoding="utf-8")

    # Lock after backup
    lock_seal.seal_locked(holder="face_lock", reason="manual_lock")
    # Attacker restores old unlocked backup over primary
    primary.write_text(old_unlocked_backup, encoding="utf-8")

    st = lock_seal.check_startup_lock()
    assert st["locked"] is True
    assert st["tampered"] is True
    assert any("rollback" in r for r in st["tamper_reasons"])


def test_missing_hmac_key_fails_closed(monkeypatch, tmp_path):
    _primary, _mirror, key_p, key_m, _watched = _isolate_seal(monkeypatch, tmp_path)
    lock_seal.seal_locked(holder="face_lock", reason="manual_lock")
    key_p.unlink()
    key_m.unlink()

    st = lock_seal.check_startup_lock()
    assert st["locked"] is True
    assert st["tampered"] is True
    assert "hmac_key_missing_while_seal_exists" in st["tamper_reasons"]


def test_source_code_tamper_while_locked_detected(monkeypatch, tmp_path):
    _primary, _mirror, _kp, _km, watched = _isolate_seal(monkeypatch, tmp_path)
    lock_seal.seal_locked(holder="face_lock", reason="manual_lock")

    # Attacker edits face_lock.py while locked
    watched.write_text("# bypassed!\n", encoding="utf-8")
    st = lock_seal.check_startup_lock()
    assert st["locked"] is True
    assert st["tampered"] is True
    assert st["code_integrity_ok"] is False
    assert any("code_tamper:face_lock.py:modified" in r for r in st["tamper_reasons"])


def test_persistent_bruteforce_backoff(monkeypatch, tmp_path):
    _isolate_seal(monkeypatch, tmp_path)
    lock_seal.seal_locked(holder="face_lock", reason="manual_lock")
    f1, rem1 = lock_seal.record_failed_attempt("pin")
    f2, rem2 = lock_seal.record_failed_attempt("pin")
    f3, rem3 = lock_seal.record_failed_attempt("pin")
    assert (f1, f2, f3) == (1, 2, 3)
    assert rem1 == 0 and rem2 == 0 and rem3 >= 25
    assert lock_seal.remaining_lockout_s() >= 25

    # Only authorized unlock/reset clears it
    lock_seal.reset_attempts()
    assert lock_seal.remaining_lockout_s() == 0


def test_inputlock_refuses_unsealed_face_lock_release(monkeypatch, tmp_path):
    _isolate_seal(monkeypatch, tmp_path)
    monkeypatch.setattr(inputlock, "_holds", {})
    inputlock.hold("face_lock", title="Locked", line="Verify", fallback=True, persist=True)
    assert inputlock.held() is True

    # Direct unsealed release attempt must be refused
    assert inputlock.release("face_lock") is False
    assert inputlock.held() is True

    # After seal is properly unlocked, release succeeds
    lock_seal.seal_unlocked(authorized_by="owner_face", remove_holder="face_lock")
    assert inputlock.release("face_lock") is True
    assert inputlock.held() is False


def test_face_guard_quality_gate():
    dark = np.full((120, 120, 3), 10, dtype=np.uint8)
    assert fg.assess_frame_quality(dark).ok is False

    bright = np.full((120, 120, 3), 252, dtype=np.uint8)
    assert fg.assess_frame_quality(bright).ok is False

    flat = np.full((120, 120, 3), 128, dtype=np.uint8)
    assert fg.assess_frame_quality(flat).ok is False

    # Crisp textured checkerboard-like image
    yy, xx = np.mgrid[:120, :120]
    tex = (((xx // 4) + (yy // 4)) % 2 * 90 + 80).astype(np.uint8)
    crisp = np.stack([tex, tex, tex], axis=-1)
    q = fg.assess_frame_quality(crisp)
    assert q.ok is True
    assert q.quality_score > 60.0


def test_face_guard_moire_and_glare_detection():
    # Heavy glare frame
    glare = np.full((120, 120, 3), 250, dtype=np.uint8)
    r_glare = fg.detect_screen_moire_and_replay(glare)
    assert r_glare.safe is False

    # Periodic synthetic LCD pixel-grid moiré wave
    yy, xx = np.mgrid[:128, :128]
    grid = (128 + 65 * np.sin(2 * np.pi * xx / 4.0) + 65 * np.sin(2 * np.pi * yy / 4.0)).clip(0, 255).astype(np.uint8)
    moire = np.stack([grid, grid, grid], axis=-1)
    r_moire = fg.detect_screen_moire_and_replay(moire)
    assert r_moire.safe is False
    assert "moiré" in r_moire.reason.lower() or "moire" in r_moire.reason.lower()


def test_face_guard_temporal_consensus_and_adaptive_policy():
    rng = np.random.default_rng(7)
    base = rng.normal(size=128).astype(np.float32)
    base /= np.linalg.norm(base)
    near1 = base + 0.05 * rng.normal(size=128).astype(np.float32)
    near2 = base + 0.05 * rng.normal(size=128).astype(np.float32)
    near3 = base + 0.05 * rng.normal(size=128).astype(np.float32)
    other = -base

    tc = fg.TemporalConsensus(window=5, required=3, min_avg_score=0.56, min_avg_margin=0.09)
    assert tc.push(matched=True, score=0.72, margin=0.22, embedding=near1).unlocked is False
    assert tc.push(matched=False, score=0.31, margin=0.02, embedding=near2).unlocked is False
    assert tc.push(matched=True, score=0.75, margin=0.25, embedding=near2).unlocked is False
    cs = tc.push(matched=True, score=0.78, margin=0.27, embedding=near3)
    assert cs.unlocked is True
    assert cs.matched_votes == 3
    assert cs.consistency > 0.85

    # Single spoof frame hard-resets consensus immediately
    spoof_cs = tc.push(matched=False, score=0.0, margin=0.0, spoof=True)
    assert spoof_cs.unlocked is False
    assert spoof_cs.matched_votes == 0
    assert spoof_cs.window_size == 0

    # Photo-swap inconsistent embeddings fail consensus
    tc.reset()
    tc.push(matched=True, score=0.75, margin=0.20, embedding=base)
    tc.push(matched=True, score=0.75, margin=0.20, embedding=other)
    bad = tc.push(matched=True, score=0.75, margin=0.20, embedding=base)
    assert bad.unlocked is False
    assert bad.reason == "embedding_inconsistent"

    # Adaptive threat escalation
    low = fg.adaptive_policy("LOW")
    high = fg.adaptive_policy("HIGH")
    crit = fg.adaptive_policy("CRITICAL")
    assert high["required"] > low["required"]
    assert high["require_challenge"] is True
    assert crit["score_floor"] > high["score_floor"]
