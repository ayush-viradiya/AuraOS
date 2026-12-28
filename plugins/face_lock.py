"""
plugins/face_lock.py — Hardened Smart Biometric Face Lock Security Plugin.

Powered by core/face_memory.py (v3 Multi-View TTA + 6-Signal Anti-Confusion):
- enroll: deep multi-pose, quality-gated owner enrollment (20 TTA samples)
- lock: acquire inputlock with full active-defense biometric monitoring:
    * 6-signal strict verification (centroid + sub-centroid + pose + top-K +
      L2 + 5-landmark facial geometry sanity + Hard-Negative Lookalike Margin)
    * Multi-face bystander guard (pauses unlock if a second person is in view)
    * Enhanced multi-cue liveness / anti-spoofing (micro-motion, eye blink delta,
      YCrCb skin-vs-screen chromaticity, glare & low-texture print detection)
    * Photo-swap resistance via rolling pose stability + averaged TTA consensus
    * Night-mode LAB-CLAHE low-light assist for genuine owner unlocks
    * Anti-brute-force exponential biometric cooldown after repeated denials
      (PIN fallback remains available for the owner at any time)
    * Intruder snapshot capture (capped & auto-pruned) + optional Telegram alert
    * Persistent security event log (memory/security_events.jsonl)
    * Smart unlock briefing alerting owner if unauthorized attempts occurred
    * Sleek OpenCV biometric HUD reticle overlay on lock screen frames
- verify / status / history / intruders / clear_intruders / clear
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

from core import face_guard as fg
from core import face_memory as fm
from core import inputlock, lock_seal, outcome, power_sense, return_briefing, security_sync

PLUGIN = {
    "name": "face_lock",
    "description": (
        "Lock or unlock AuraOS using hardened, intelligent biometric Face Lock "
        "(6-signal TTA, active head-turn challenge liveness, scheduled strict night hours, "
        "USB/charger tamper alerts, duress PIN, optional passphrase 2FA, bystander guard, "
        "camera-tamper detection, repeat-intruder fingerprinting, dynamic threat escalation, "
        "known-guest awareness, walk-away auto-lock, panic lockdown, tamper-evident log, "
        "and unified security check). Actions: lock, lockdown, arm_away, disarm_away, "
        "strict_hours, set_duress_pin, clear_duress_pin, set_passphrase, clear_passphrase, "
        "verify_passphrase, security_check, enroll, verify, status, threat_report, "
        "history, intruders, clear_intruders, clear."
    ),
    "tier": "extra",
    "brief": "Smart Face Lock with challenge liveness, USB/power alerts, duress PIN & strict hours.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": (
                    "One of: lock, lockdown, arm_away, disarm_away, strict_hours, "
                    "set_duress_pin, clear_duress_pin, set_passphrase, clear_passphrase, "
                    "verify_passphrase, security_check, enroll, verify, status, threat_report, "
                    "history, intruders, clear_intruders, clear"
                ),
            },
            "away_seconds": {
                "type": "INTEGER",
                "description": "Seconds owner must be absent before auto-lock triggers (for arm_away, default 25).",
            },
            "pin": {
                "type": "STRING",
                "description": "Emergency duress PIN (for action='set_duress_pin').",
            },
            "passphrase": {
                "type": "STRING",
                "description": "Secondary passphrase (for set_passphrase / verify_passphrase).",
            },
            "enabled": {
                "type": "BOOLEAN",
                "description": "Enable/disable scheduled strict hours (for action='strict_hours').",
            },
            "start_hour": {
                "type": "INTEGER",
                "description": "Start hour 0-23 for strict hours (default 22).",
            },
            "end_hour": {
                "type": "INTEGER",
                "description": "End hour 0-23 for strict hours (default 7).",
            },
            "name": {
                "type": "STRING",
                "description": "Optional owner display name (for action='enroll').",
            },
            "clear_all": {
                "type": "BOOLEAN",
                "description": "For action='clear', if true also removes other remembered faces.",
            },
            "limit": {
                "type": "INTEGER",
                "description": "Number of security events to return (for action='history').",
            },
        },
        "required": ["action"],
    },
}

_BASE_DIR = Path(__file__).resolve().parent.parent
_SECURITY_LOG = _BASE_DIR / "memory" / "security_events.jsonl"
_INTRUDER_DIR = _BASE_DIR / "memory" / "intruders"
_INTRUDER_PROFILES_FILE = _BASE_DIR / "memory" / "intruder_profiles.json"
_MAX_SECURITY_EVENTS = 300
_MAX_INTRUDER_SNAPS = 20
_MAX_INTRUDER_PROFILES = 12
_INTRUDER_MATCH_COS = 0.50

# Security guard tunables
_BYSTANDER_AREA_RATIO = 0.35      # Block unlock if 2nd face >= 35% of primary face area
_COOLDOWN_TRIGGER_FAILS = 5       # Start biometric cooldown after 5 consecutive failures
_COOLDOWN_BASE_S = 15.0           # 15s -> 30s -> 60s -> 120s cap
_COOLDOWN_MAX_S = 120.0
_INTRUDER_SNAP_THRESHOLD = 3      # Save snapshot after 3 consecutive bad attempts
_INTRUDER_SNAP_GAP_S = 20.0       # Minimum gap between snapshots / Telegram alerts
_MAX_POSE_JUMP_DEG = 24.0         # Reject sudden angle jump during verification streak
_HIGH_ALERT_THREAT_SCORE = 45     # Escalate verification strictness at HIGH threat
_TAMPER_STREAK_FRAMES = 6         # Consecutive dark/blinded frames before tamper alert

_WATCH_STOP = threading.Event()
_AWAY_STOP = threading.Event()
_AWAY_THREAD: threading.Thread | None = None
_STATE_LOCK = threading.Lock()
_ENROLLING = False
_WATCHING = False
_LOCK_AFTER_ENROLL = False
_AWAY_ARMED = False
_AWAY_SECONDS = 25

_SESSION_STATS: dict[str, Any] = {
    "blocked_attempts": 0,
    "spoof_attempts": 0,
    "ambiguous_attempts": 0,
    "bystander_events": 0,
    "tamper_events": 0,
    "guest_visits": [],
    "unique_intruders": 0,
    "threat_score": 0,
    "high_alert": False,
    "cooldown_until": 0.0,
    "last_unlock": "",
    "last_event": "",
}


# ── Security Logging, Snapshots & Cooldown Helpers ───────────────────────────

def _event_hash(prev_hash: str, payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(f"{prev_hash}|{canonical}".encode("utf-8")).hexdigest()[:24]


def _log_security_event(event_type: str, detail: str = "", **extra: Any) -> None:
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")
    payload = {"ts": now_str, "source": "face_lock", "event": event_type, "detail": detail, **extra}
    with _STATE_LOCK:
        _SESSION_STATS["last_event"] = f"{now_str} — {event_type}"
    try:
        _SECURITY_LOG.parent.mkdir(parents=True, exist_ok=True)
        lines = _SECURITY_LOG.read_text(encoding="utf-8").splitlines() if _SECURITY_LOG.is_file() else []
        prev_hash = "GENESIS"
        if lines:
            try:
                prev_hash = str(json.loads(lines[-1]).get("hash") or "GENESIS")
            except Exception:
                prev_hash = "GENESIS"
        entry = {**payload, "prev_hash": prev_hash, "hash": _event_hash(prev_hash, payload)}
        lines.append(json.dumps(entry, ensure_ascii=False))
        if len(lines) > _MAX_SECURITY_EVENTS:
            lines = lines[-_MAX_SECURITY_EVENTS:]
        _SECURITY_LOG.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except Exception:
        pass


def _verify_security_log_integrity() -> tuple[str, int]:
    """Verify SHA-256 hash chain across security_events.jsonl.
    Returns ('VERIFIED'|'TAMPERED'|'EMPTY'|'LEGACY', count).
    """
    if not _SECURITY_LOG.is_file():
        return "EMPTY", 0
    try:
        lines = [ln for ln in _SECURITY_LOG.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if not lines:
            return "EMPTY", 0
        # Only verify chained entries (older pre-upgrade lines may not have 'hash')
        chained = []
        for ln in lines:
            try:
                obj = json.loads(ln)
            except Exception:
                return "TAMPERED", len(lines)
            if "hash" in obj:
                chained.append(obj)
        if not chained:
            return "LEGACY", len(lines)
        for i, obj in enumerate(chained):
            got_hash = obj.get("hash", "")
            prev_hash = obj.get("prev_hash", "")
            payload = {k: v for k, v in obj.items() if k not in ("hash", "prev_hash")}
            expected = _event_hash(prev_hash, payload)
            if got_hash != expected:
                return "TAMPERED", len(chained)
            if i > 0 and prev_hash != chained[i - 1].get("hash"):
                return "TAMPERED", len(chained)
        return "VERIFIED", len(chained)
    except Exception:
        return "TAMPERED", 0


def _build_security_check() -> dict[str, Any]:
    """Unified AuraOS Security Posture Check (0-100)."""
    owner = fm.get_owner()
    audit = fm.biometric_audit()
    pin_ok = inputlock.fallback_available()
    snaps = _list_intruder_snapshots()
    log_state, log_count = _verify_security_log_integrity()
    threat = _build_threat_report()
    seal = lock_seal.status_summary()

    score = 0.0
    if owner:
        score += 30.0 * min(1.0, float(owner.get("depth_score", 0.0)) / 80.0)
    if pin_ok:
        score += 20.0
    if audit["health_score"] >= 70.0:
        score += 20.0
    else:
        score += 20.0 * (audit["health_score"] / 70.0)
    if log_state in ("VERIFIED", "EMPTY", "LEGACY"):
        score += 15.0
    if _AWAY_ARMED:
        score += 10.0
    if not threat["high_alert"] and threat["threat_level"] == "LOW":
        score += 5.0
    if log_state == "TAMPERED":
        score = max(0.0, score - 25.0)
    if seal["tampered"] or not seal["code_integrity_ok"]:
        score = max(0.0, score - 30.0)
    score = round(min(100.0, score), 1)

    tips = []
    if not owner:
        tips.append("Enroll your owner face deeply (20 multi-pose samples).")
    elif float(owner.get("depth_score", 0.0)) < 75.0:
        tips.append("Re-enroll owner face deeply for stronger anti-confusion defense.")
    if not pin_ok:
        tips.append("Set an UNLOCK PIN in Settings so Face Lock has a secure fallback.")
    if not _AWAY_ARMED:
        tips.append("Arm walk-away auto-lock (action='arm_away') to lock automatically when you leave.")
    if log_state == "TAMPERED":
        tips.append("WARNING: Security event log hash chain failed — inspect memory/security_events.jsonl!")
    if seal["tampered"]:
        tips.append(f"CRITICAL: Lock seal tamper detected ({', '.join(seal['tamper_reasons'][:3])})!")
    if not seal["code_integrity_ok"]:
        tips.append("CRITICAL: Lock source file hash changed while locked!")
    if threat["repeat_intruders"]:
        tips.append(f"{len(threat['repeat_intruders'])} repeat intruder fingerprint(s) recorded — review intruders.")
    if not tips:
        tips.append("All AuraOS biometric and security layers are optimal.")

    return {
        "overall_score": score,
        "owner_enrolled": bool(owner),
        "owner_depth": float(owner.get("depth_score", 0.0)) if owner else 0.0,
        "pin_set": pin_ok,
        "biometric_health": audit["health_score"],
        "log_integrity": log_state,
        "chained_events": log_count,
        "presence_guard_armed": _AWAY_ARMED,
        "away_seconds": _AWAY_SECONDS,
        "intruder_snapshots": len(snaps),
        "threat_level": threat["threat_level"],
        "locked": inputlock.held(),
        "seal_locked": seal["sealed_locked"],
        "seal_tampered": seal["tampered"],
        "code_integrity_ok": seal["code_integrity_ok"],
        "persistent_lockout_s": seal["lockout_remaining_s"],
        "tips": tips,
    }


def _presence_guard_loop(player=None, away_seconds: int = 25) -> None:
    """Smart background presence guard:
    - Auto-locks AuraOS when owner is absent continuously for `away_seconds`.
    - Discreetly alerts owner if an unknown bystander appears behind them while unlocked.
    """
    global _AWAY_ARMED
    last_owner_ts = time.monotonic()
    last_shoulder_alert = 0.0
    try:
        cv2, det, rec = fm.load_models(score_threshold=fm.MATCH_MIN_DET_SCORE)
        source, is_cam_obj = fm.open_camera()
        if source is None:
            if player:
                player.write_log("Presence Guard: could not open webcam.")
            return
        try:
            while not _AWAY_STOP.is_set():
                if inputlock.held():
                    last_owner_ts = time.monotonic()
                    if _AWAY_STOP.wait(2.0):
                        break
                    continue

                frame = fm.grab_frame(source, is_cam_obj)
                if frame is None:
                    if _AWAY_STOP.wait(1.5):
                        break
                    continue

                people = fm.load_registry()["people"]
                faces = fm.detect_and_extract_all(cv2, det, rec, frame, for_enroll=False, use_tta=False)
                owner_seen = False
                unknown_seen = False
                for face in faces:
                    res = fm.match_face(
                        face.embedding,
                        pose_bucket=face.quality.pose_bucket,
                        strict=False,
                        query_geometry=face.quality.geometry,
                        people=people,
                    )
                    if res.status == "owner":
                        owner_seen = True
                    elif res.status in ("unknown", "ambiguous"):
                        unknown_seen = True

                now = time.monotonic()
                eff_away = min(away_seconds, 15) if _is_strict_hour_now() else away_seconds
                if owner_seen:
                    last_owner_ts = now
                    if unknown_seen and (now - last_shoulder_alert) >= 35.0:
                        last_shoulder_alert = now
                        _log_security_event("shoulder_surf_alert", "unknown face appeared behind owner")
                        if player:
                            try:
                                player.write_log("Presence Guard: Heads up — an unknown face appeared behind you.")
                            except Exception:
                                pass
                elif (now - last_owner_ts) >= eff_away:
                    if fm.get_owner() and inputlock.fallback_available() and not inputlock.held():
                        strict_now = _is_strict_hour_now()
                        if strict_now:
                            with _STATE_LOCK:
                                _SESSION_STATS["threat_score"] = max(_SESSION_STATS["threat_score"], _HIGH_ALERT_THREAT_SCORE)
                                _SESSION_STATS["high_alert"] = True
                        _log_security_event("auto_lock_away", f"owner absent for {eff_away}s (strict_hours={strict_now})")
                        inputlock.hold(
                            "face_lock",
                            title="Face Lock — Night Auto-Lock" if strict_now else "Face Lock — Auto-Locked",
                            line="Locked automatically while you were away. Present your face to resume.",
                            fallback=True,
                            high_alert=strict_now,
                            strict_hours=strict_now,
                            reason="auto_lock_away",
                        )
                        inputlock.speak("You stepped away, so I engaged Face Lock automatically.")
                        threading.Thread(
                            target=_unlock_watcher,
                            args=(player, strict_now),
                            daemon=True,
                            name="face-watch",
                        ).start()
                        last_owner_ts = now
                if _AWAY_STOP.wait(power_sense.scaled_interval(2.0)):
                    break
        finally:
            source.release()
    except Exception as exc:
        if player:
            try:
                player.write_log(f"Presence Guard stopped: {exc}")
            except Exception:
                pass
    finally:
        with _STATE_LOCK:
            _AWAY_ARMED = False


def _recent_security_events(limit: int = 15) -> list[dict[str, Any]]:
    if not _SECURITY_LOG.is_file():
        return []
    try:
        lines = _SECURITY_LOG.read_text(encoding="utf-8").splitlines()
        out = []
        for raw in reversed(lines[-max(1, limit):]):
            try:
                out.append(json.loads(raw))
            except Exception:
                continue
        return out
    except Exception:
        return []


def _save_intruder_snapshot(jpg_bytes: bytes, reason: str) -> str:
    try:
        _INTRUDER_DIR.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        safe_reason = "".join(c for c in reason.lower() if c.isalnum() or c == "_")[:24] or "intruder"
        path = _INTRUDER_DIR / f"intruder_{stamp}_{safe_reason}.jpg"
        path.write_bytes(jpg_bytes)
        snaps = sorted(_INTRUDER_DIR.glob("intruder_*.jpg"), key=lambda p: p.stat().st_mtime)
        while len(snaps) > _MAX_INTRUDER_SNAPS:
            old = snaps.pop(0)
            try:
                old.unlink()
            except OSError:
                pass
        return str(path)
    except Exception:
        return ""


def _list_intruder_snapshots() -> list[dict[str, Any]]:
    if not _INTRUDER_DIR.is_dir():
        return []
    snaps = sorted(_INTRUDER_DIR.glob("intruder_*.jpg"), key=lambda p: p.stat().st_mtime, reverse=True)
    return [
        {
            "file": p.name,
            "path": str(p),
            "time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(p.stat().st_mtime)),
            "size_kb": round(p.stat().st_size / 1024.0, 1),
        }
        for p in snaps
    ]


def _notify_telegram_intruder(jpg_bytes: bytes, caption: str) -> None:
    """Best-effort async Telegram alert if Telegram remote is active."""
    def _send() -> None:
        try:
            from core import telegram
            mgr = telegram.manager()
            if mgr is None:
                return
            status = mgr.status()
            chat_id = status.get("chat_id") or status.get("active_chat_id")
            if not chat_id:
                ids = mgr._authorized_chat_ids()
                if ids:
                    chat_id = next(iter(ids))
            if not chat_id:
                return
            loop = getattr(mgr, "_loop", None)
            if loop and loop.is_running():
                import asyncio
                asyncio.run_coroutine_threadsafe(
                    mgr.send_photo_bytes(
                        int(chat_id),
                        jpg_bytes,
                        filename="facelock-intruder.jpg",
                        caption=caption,
                        source="face_lock",
                    ),
                    loop,
                )
        except Exception:
            pass

    threading.Thread(target=_send, daemon=True, name="facelock-tg-alert").start()


def _build_challenge() -> dict[str, Any]:
    """Generate a random active head-pose challenge to defeat video replay attacks."""
    import random
    direction = random.choice(("left", "right", "up", "down"))
    prompts = {
        "left": "Challenge: Turn your head slightly LEFT.",
        "right": "Challenge: Turn your head slightly RIGHT.",
        "up": "Challenge: Tilt your head slightly UP.",
        "down": "Challenge: Tilt your head slightly DOWN.",
    }
    return {"direction": direction, "prompt": prompts[direction], "passed": False}


def _challenge_passed(challenge: dict[str, Any], yaw: float, pitch: float) -> bool:
    d = challenge.get("direction", "")
    if d == "left":
        return yaw <= -9.0
    if d == "right":
        return yaw >= 9.0
    if d == "up":
        return pitch <= -8.0
    if d == "down":
        return pitch >= 8.0
    return True


def _get_strict_hours_cfg() -> dict[str, Any]:
    try:
        from memory.config_manager import load_api_keys
        cfg = load_api_keys().get("face_lock_strict_hours")
        if isinstance(cfg, dict):
            return {
                "enabled": bool(cfg.get("enabled", True)),
                "start_hour": int(cfg.get("start_hour", 22)) % 24,
                "end_hour": int(cfg.get("end_hour", 7)) % 24,
            }
    except Exception:
        pass
    return {"enabled": True, "start_hour": 22, "end_hour": 7}


def _is_strict_hour_now(hour: int | None = None) -> bool:
    """Check if strict biometric night hours are active.
    When `hour` is omitted and real local sunrise/sunset exist in live_location,
    automatically syncs strict hours to true sunset -> sunrise!
    """
    cfg = _get_strict_hours_cfg()
    if not cfg["enabled"]:
        return False
    if hour is None:
        try:
            from core import live_location as _ll
            snap = _ll._load_cached_snapshot()
            w = (snap.get("weather") or {}) if snap.get("ok") else {}
            sr, ss = str(w.get("sunrise") or ""), str(w.get("sunset") or "")
            if len(sr) == 5 and len(ss) == 5 and ":" in sr and ":" in ss:
                now_t = time.localtime()
                now_m = now_t.tm_hour * 60 + now_t.tm_min
                sr_m = int(sr[:2]) * 60 + int(sr[3:5])
                ss_m = int(ss[:2]) * 60 + int(ss[3:5])
                return now_m >= ss_m or now_m < sr_m
        except Exception:
            pass
    h = time.localtime().tm_hour if hour is None else (int(hour) % 24)
    start, end = cfg["start_hour"], cfg["end_hour"]
    if start == end:
        return True
    if start < end:
        return start <= h < end
    return h >= start or h < end


def _hardware_snapshot() -> dict[str, Any]:
    """Capture current charger & mounted drive state for tamper detection while locked."""
    plugged = None
    drives: set[str] = set()
    try:
        import psutil
        batt = psutil.sensors_battery()
        if batt is not None:
            plugged = bool(batt.power_plugged)
        for p in psutil.disk_partitions(all=False):
            drives.add(p.device)
    except Exception:
        pass
    return {"plugged": plugged, "drives": drives}


def _diff_hardware(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    alerts = []
    if before.get("plugged") is True and after.get("plugged") is False:
        alerts.append("power_unplugged")
    new_drives = sorted(set(after.get("drives") or ()) - set(before.get("drives") or ()))
    if new_drives:
        alerts.append(f"usb_inserted:{','.join(new_drives)}")
    return alerts


def _passphrase_hash(phrase: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", phrase.encode("utf-8"), salt, 150_000).hex()


def _saved_passphrase() -> dict[str, Any]:
    try:
        from memory.config_manager import load_api_keys
        v = load_api_keys().get("face_lock_passphrase")
        return v if isinstance(v, dict) and v.get("hash") and v.get("salt") else {}
    except Exception:
        return {}


def _set_passphrase(phrase: str) -> bool:
    import os
    from memory.config_manager import update_config
    clean = str(phrase or "").strip()
    if len(clean) < 4:
        return False
    salt = os.urandom(16)
    update_config(face_lock_passphrase={"salt": salt.hex(), "hash": _passphrase_hash(clean.lower(), salt)})
    return True


def _verify_passphrase(phrase: str) -> bool:
    import hmac
    saved = _saved_passphrase()
    if not saved:
        return False
    try:
        got = _passphrase_hash(str(phrase or "").strip().lower(), bytes.fromhex(saved["salt"]))
        return hmac.compare_digest(got, str(saved.get("hash") or ""))
    except Exception:
        return False


_DURESS_RUNNING = threading.Event()


def _on_duress_triggered() -> None:
    """Silent emergency action fired when the duress PIN is entered on lock screen."""
    if _DURESS_RUNNING.is_set():
        return
    _DURESS_RUNNING.set()
    try:
        _log_security_event("duress_pin_used", "SILENT EMERGENCY: duress PIN entered to unlock")
        cv2, _d, _r = fm.load_models()
        src, is_obj = fm.open_camera()
        if src is not None:
            try:
                fr = fm.grab_frame(src, is_obj)
                if fr is not None:
                    ok, buf = cv2.imencode(".jpg", fr, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
                    if ok:
                        jpg_b = buf.tobytes()
                        _save_intruder_snapshot(jpg_b, "duress_pin")
                        _notify_telegram_intruder(
                            jpg_b,
                            "SILENT DURESS ALERT: Emergency duress PIN was used to unlock AuraOS.",
                        )
            finally:
                src.release()
    except Exception:
        pass
    finally:
        _DURESS_RUNNING.clear()


inputlock.on_duress(_on_duress_triggered)


def _cooldown_duration(fail_count: int) -> float:
    """Exponential cooldown once consecutive failures cross trigger threshold."""
    if fail_count < _COOLDOWN_TRIGGER_FAILS:
        return 0.0
    step = fail_count - _COOLDOWN_TRIGGER_FAILS
    return min(_COOLDOWN_MAX_S, _COOLDOWN_BASE_S * (2 ** step))


def _threat_level(score: int) -> str:
    if score >= 75:
        return "CRITICAL"
    if score >= _HIGH_ALERT_THREAT_SCORE:
        return "HIGH"
    if score >= 20:
        return "ELEVATED"
    return "LOW"


def _bump_threat(points: int) -> tuple[int, str, bool]:
    with _STATE_LOCK:
        _SESSION_STATS["threat_score"] = min(100, int(_SESSION_STATS["threat_score"]) + max(0, points))
        score = int(_SESSION_STATS["threat_score"])
        was_high = bool(_SESSION_STATS["high_alert"])
        now_high = score >= _HIGH_ALERT_THREAT_SCORE
        _SESSION_STATS["high_alert"] = now_high
    return score, _threat_level(score), (now_high and not was_high)


def _detect_camera_tamper(frame: np.ndarray) -> str:
    """Return tamper reason if camera appears covered or blinded, else ''."""
    if frame is None or frame.size == 0:
        return "empty_frame"
    mean = float(frame.mean())
    std = float(frame.std())
    if mean < 12.0 and std < 8.0:
        return "Camera lens covered or blocked."
    if mean > 246.0 and std < 12.0:
        return "Camera blinded by bright light."
    return ""


def _record_intruder_fingerprint(embedding: np.ndarray, kind: str = "denied") -> dict[str, Any]:
    """Cluster repeat unknown faces locally so JARVIS knows if 1 person tried
    multiple times vs several different strangers."""
    vec = fm.normalize_vec(embedding).ravel()
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")
    profiles: list[dict[str, Any]] = []
    if _INTRUDER_PROFILES_FILE.is_file():
        try:
            loaded = json.loads(_INTRUDER_PROFILES_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                profiles = loaded
        except Exception:
            profiles = []

    best_idx = -1
    best_sim = -1.0
    for idx, p in enumerate(profiles):
        emb = p.get("embedding")
        if not emb:
            continue
        sim = fm.cosine_sim(vec, emb)
        if sim > best_sim:
            best_sim = sim
            best_idx = idx

    if best_idx >= 0 and best_sim >= _INTRUDER_MATCH_COS:
        p = profiles[best_idx]
        p["attempts"] = int(p.get("attempts", 1)) + 1
        p["last_seen"] = now_str
        p["last_kind"] = kind
        merged = fm.normalize_vec(np.asarray(p["embedding"], dtype=np.float32) * 0.75 + vec * 0.25).ravel()
        p["embedding"] = merged.tolist()
        info = {"id": p["id"], "attempts": p["attempts"], "is_repeat": True, "similarity": round(best_sim, 3)}
    else:
        next_num = (max((int(p.get("num", 0)) for p in profiles), default=0) + 1)
        pid = f"intruder_{next_num}"
        profiles.append({
            "id": pid,
            "num": next_num,
            "attempts": 1,
            "first_seen": now_str,
            "last_seen": now_str,
            "last_kind": kind,
            "embedding": vec.tolist(),
        })
        if len(profiles) > _MAX_INTRUDER_PROFILES:
            profiles = profiles[-_MAX_INTRUDER_PROFILES:]
        info = {"id": pid, "attempts": 1, "is_repeat": False, "similarity": 0.0}

    try:
        _INTRUDER_PROFILES_FILE.parent.mkdir(parents=True, exist_ok=True)
        _INTRUDER_PROFILES_FILE.write_text(json.dumps(profiles, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    return info


def _build_threat_report() -> dict[str, Any]:
    with _STATE_LOCK:
        score = int(_SESSION_STATS["threat_score"])
        level = _threat_level(score)
        blocked = int(_SESSION_STATS["blocked_attempts"])
        spoof = int(_SESSION_STATS["spoof_attempts"])
        amb = int(_SESSION_STATS["ambiguous_attempts"])
        bystander = int(_SESSION_STATS["bystander_events"])
        tamper = int(_SESSION_STATS["tamper_events"])
        guests = list(_SESSION_STATS["guest_visits"])
        high_alert = bool(_SESSION_STATS["high_alert"])
        cd_active = _SESSION_STATS["cooldown_until"] > time.monotonic()

    profiles: list[dict[str, Any]] = []
    if _INTRUDER_PROFILES_FILE.is_file():
        try:
            loaded = json.loads(_INTRUDER_PROFILES_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                profiles = loaded
        except Exception:
            profiles = []

    return {
        "threat_score": score,
        "threat_level": level,
        "high_alert": high_alert,
        "cooldown_active": cd_active,
        "blocked_attempts": blocked,
        "spoof_attempts": spoof,
        "ambiguous_attempts": amb,
        "bystander_events": bystander,
        "tamper_events": tamper,
        "known_guest_visits": guests,
        "tracked_intruder_profiles": len(profiles),
        "repeat_intruders": [
            {"id": p.get("id"), "attempts": p.get("attempts", 1), "last_seen": p.get("last_seen", "")}
            for p in profiles
            if int(p.get("attempts", 0)) >= 2
        ],
    }


def _has_bystander(faces: list[fm.DetectedFace]) -> bool:
    """True when a second prominent face is visible alongside the primary face."""
    if len(faces) < 2:
        return False
    a0 = faces[0].bbox[2] * faces[0].bbox[3]
    a1 = faces[1].bbox[2] * faces[1].bbox[3]
    return a0 > 0 and (a1 / a0) >= _BYSTANDER_AREA_RATIO


def _draw_hud_overlay(cv2, frame: np.ndarray, faces: list[fm.DetectedFace],
                      tone: str = "idle", label: str = "") -> np.ndarray:
    """Draw a clean, minimal biometric reticle overlay on the frame sent to the HUD."""
    out = frame.copy()
    palette = {
        "idle": (255, 200, 70),   # cyan-blue BGR
        "busy": (0, 195, 255),    # amber BGR
        "ok": (120, 235, 80),     # green BGR
        "bad": (75, 75, 245),     # red BGR
    }
    color = palette.get(tone, palette["idle"])
    for idx, face in enumerate(faces[:2]):
        x, y, w, h = face.bbox
        col = color if idx == 0 else (75, 75, 245)
        corner = max(12, min(28, int(min(w, h) * 0.22)))
        t = 2
        # Corner brackets
        pts = [
            ((x, y), (x + corner, y)), ((x, y), (x, y + corner)),
            ((x + w, y), (x + w - corner, y)), ((x + w, y), (x + w, y + corner)),
            ((x, y + h), (x + corner, y + h)), ((x, y + h), (x, y + h - corner)),
            ((x + w, y + h), (x + w - corner, y + h)), ((x + w, y + h), (x + w, y + h - corner)),
        ]
        for p1, p2 in pts:
            cv2.line(out, p1, p2, col, t, cv2.LINE_AA)
        # 5-landmark biometric dots on primary face
        if idx == 0:
            for lx, ly in face.landmarks:
                cv2.circle(out, (int(lx), int(ly)), 2, col, -1, cv2.LINE_AA)
            if label:
                cv2.putText(
                    out,
                    label[:32],
                    (x, max(18, y - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.5,
                    col,
                    1,
                    cv2.LINE_AA,
                )
    return out


# ── Active-Defense Biometric Unlock Watcher ──────────────────────────────────

def _unlock_watcher(player=None, keep_alert: bool = False) -> None:
    global _WATCHING
    with _STATE_LOCK:
        if _WATCHING:
            return
        _WATCHING = True
        _SESSION_STATS["blocked_attempts"] = 0
        _SESSION_STATS["spoof_attempts"] = 0
        _SESSION_STATS["ambiguous_attempts"] = 0
        _SESSION_STATS["bystander_events"] = 0
        _SESSION_STATS["tamper_events"] = 0
        _SESSION_STATS["guest_visits"] = []
        _SESSION_STATS["unique_intruders"] = 0
        if not keep_alert:
            _SESSION_STATS["threat_score"] = 0
            _SESSION_STATS["high_alert"] = False
        _SESSION_STATS["cooldown_until"] = 0.0

    _WATCH_STOP.clear()
    try:
        cv2, det, rec = fm.load_models(score_threshold=fm.MATCH_MIN_DET_SCORE)
        owner = fm.get_owner()
        if not owner:
            return
        people = fm.load_registry()["people"]
        source, is_cam_obj = fm.open_camera()
        if source is None:
            inputlock.show("face_lock", title="Face Lock", line="Camera unavailable — enter your PIN.", tone="bad")
            return

        liveness = fm.LivenessChecker(window=8)
        consensus = fg.TemporalConsensus(
            window=6 if keep_alert else 5,
            required=4 if keep_alert else 3,
            min_avg_score=fm.STRICT_COMBINED_COS + (0.03 if keep_alert else 0.0),
            min_avg_margin=0.11 if keep_alert else 0.09,
            min_consistency=0.65,
        )
        streak_yaws: list[float] = []
        streak_pose = "front"
        consec_fails = 0
        spoof_streak = 0
        last_fail_count_ts = 0.0
        tamper_streak = 0
        last_denied_log = 0.0
        last_snap_ts = 0.0
        last_hw_check = time.monotonic()
        hw_baseline = _hardware_snapshot()
        challenge: dict[str, Any] | None = _build_challenge() if keep_alert else None
        last_guest_log: dict[str, float] = {}
        owner_name = owner.get("name") or "Owner"

        def _push_frame(raw_frame: np.ndarray, faces: list[fm.DetectedFace], tone: str, label: str = "") -> None:
            try:
                vis = _draw_hud_overlay(cv2, raw_frame, faces, tone=tone, label=label) if faces else raw_frame
                _, jpg = cv2.imencode(".jpg", vis, [int(cv2.IMWRITE_JPEG_QUALITY), 72])
                inputlock.frame("face_lock", jpg.tobytes())
            except Exception:
                pass

        def _register_failure(
            raw_frame: np.ndarray,
            kind: str,
            reason: str,
            score: float = 0.0,
            embedding: np.ndarray | None = None,
        ) -> None:
            nonlocal consec_fails, last_fail_count_ts, last_denied_log, last_snap_ts
            now = time.monotonic()
            # Debounce ALL failure counting (including glare/spoof flashes) so one bad
            # second never triggers HIGH ALERT, snapshots, or 15s->30s->60s lockout!
            if (now - last_fail_count_ts) < 1.5:
                return
            last_fail_count_ts = now
            consec_fails += 1

            points = {"spoof": 28, "ambiguous": 20, "bystander": 15, "tamper": 22}.get(kind, 12)
            t_score, t_level, escalated = _bump_threat(points)

            intruder_info = None
            if embedding is not None and kind in ("denied", "ambiguous"):
                intruder_info = _record_intruder_fingerprint(embedding, kind=kind)

            with _STATE_LOCK:
                _SESSION_STATS["blocked_attempts"] += 1
                if kind == "spoof":
                    _SESSION_STATS["spoof_attempts"] += 1
                elif kind == "ambiguous":
                    _SESSION_STATS["ambiguous_attempts"] += 1

            if escalated:
                _log_security_event(
                    "high_alert_engaged",
                    f"Threat level {t_level} ({t_score}/100) — strict 4-frame verification active.",
                )
                if player:
                    try:
                        player.write_log(f"Face Lock: HIGH ALERT engaged (threat {t_score}/100 — {t_level}).")
                    except Exception:
                        pass

            cd = _cooldown_duration(consec_fails)
            if cd > 0:
                with _STATE_LOCK:
                    _SESSION_STATS["cooldown_until"] = now + cd
                _log_security_event("cooldown_triggered", f"{int(cd)}s pause after {consec_fails} failures", kind=kind)
                if player:
                    try:
                        player.write_log(f"Face Lock: Security cooldown {int(cd)}s triggered after {consec_fails} failed attempts.")
                    except Exception:
                        pass

            detail_txt = reason
            if intruder_info and intruder_info.get("is_repeat"):
                detail_txt = f"Repeat {intruder_info['id']} (#{intruder_info['attempts']}) — {reason}"

            if now - last_denied_log > 5.0:
                last_denied_log = now
                _log_security_event(
                    kind,
                    detail_txt,
                    score=round(score, 3),
                    consec_fails=consec_fails,
                    threat_score=t_score,
                    threat_level=t_level,
                )
                fm.append_observation({
                    "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "event": f"lock_{kind}",
                    "person_id": intruder_info["id"] if intruder_info else None,
                    "name": "Ambiguous" if kind == "ambiguous" else "Unknown",
                    "role": "unknown",
                    "confidence": round(score, 3),
                    "note": detail_txt,
                })

            if kind == "spoof" or consec_fails >= _INTRUDER_SNAP_THRESHOLD:
                try:
                    lock_seal.record_failed_attempt(kind)
                except Exception:
                    pass

            if consec_fails >= _INTRUDER_SNAP_THRESHOLD and (now - last_snap_ts) >= _INTRUDER_SNAP_GAP_S:
                last_snap_ts = now
                try:
                    ok, buf = cv2.imencode(".jpg", raw_frame, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
                    if ok:
                        jpg_b = buf.tobytes()
                        snap_path = _save_intruder_snapshot(jpg_b, kind)
                        _log_security_event(
                            "intruder_snapshot",
                            f"saved {Path(snap_path).name if snap_path else 'failed'}",
                            kind=kind,
                            threat_level=t_level,
                        )
                        _notify_telegram_intruder(
                            jpg_b,
                            f"FACE LOCK ALERT [{t_level} {t_score}/100]: {consec_fails} denied attempt(s) ({kind}).\n{detail_txt}",
                        )
                except Exception:
                    pass

        try:
            while not _WATCH_STOP.is_set() and inputlock.held():
                frame = fm.grab_frame(source, is_cam_obj)
                if frame is None:
                    time.sleep(0.14)
                    continue

                # Hardware tamper watch (USB / charger unplug while locked)
                if (time.monotonic() - last_hw_check) >= 2.5:
                    last_hw_check = time.monotonic()
                    hw_now = _hardware_snapshot()
                    hw_alerts = _diff_hardware(hw_baseline, hw_now)
                    if hw_alerts:
                        hw_baseline = hw_now
                        for ha in hw_alerts:
                            _bump_threat(25)
                            _log_security_event("hardware_tamper", ha)
                        try:
                            ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
                            if ok:
                                jpg_b = buf.tobytes()
                                _save_intruder_snapshot(jpg_b, "hw_tamper")
                                _notify_telegram_intruder(
                                    jpg_b,
                                    f"HARDWARE TAMPER ALERT while locked: {', '.join(hw_alerts)}",
                                )
                        except Exception:
                            pass

                # Check anti-brute-force biometric cooldown (persists across restarts via lock_seal)
                with _STATE_LOCK:
                    mem_cd_left = _SESSION_STATS["cooldown_until"] - time.monotonic()
                seal_cd_left = 0.0
                try:
                    seal_cd_left = float(lock_seal.remaining_lockout_s())
                except Exception:
                    pass
                cd_left = max(mem_cd_left, seal_cd_left)
                if cd_left > 0:
                    _push_frame(frame, [], tone="bad")
                    inputlock.show(
                        "face_lock",
                        title="Face Lock — Cooldown",
                        line=f"Too many failed attempts. Retry in {int(cd_left) + 1}s or enter PIN.",
                        tone="bad",
                    )
                    time.sleep(0.45)
                    continue

                # Camera tampering / obstruction detection
                tamper_reason = _detect_camera_tamper(frame)
                if tamper_reason:
                    tamper_streak += 1
                    consensus.reset()
                    streak_yaws.clear()
                    _push_frame(frame, [], tone="bad")
                    if tamper_streak >= _TAMPER_STREAK_FRAMES:
                        if tamper_streak == _TAMPER_STREAK_FRAMES:
                            with _STATE_LOCK:
                                _SESSION_STATS["tamper_events"] += 1
                            _bump_threat(22)
                            _log_security_event("camera_tamper", tamper_reason)
                        inputlock.show(
                            "face_lock",
                            title="Face Lock — Tamper Alert",
                            line=f"{tamper_reason} Enter your PIN to unlock.",
                            tone="bad",
                        )
                    time.sleep(0.25)
                    continue
                tamper_streak = 0

                # Night-mode CLAHE boost only when scene is genuinely dim
                detect_frame = frame
                if float(frame.mean()) < 82.0:
                    try:
                        detect_frame = fm._apply_clahe_bgr(cv2, frame)
                    except Exception:
                        detect_frame = frame

                # Two-stage fast+accurate pipeline:
                # Stage 1: fast single-pass screen (3-4x faster FPS on CPU).
                # Stage 2: upgrade passing face candidate to full Multi-View TTA before matching!
                faces = fm.detect_and_extract_all(cv2, det, rec, detect_frame, for_enroll=False, use_tta=False)
                if not faces:
                    streak_yaws.clear()
                    _push_frame(frame, [], tone="idle")
                    inputlock.show("face_lock", title="Face Lock", line="Present your face clearly to unlock.", tone="idle")
                    time.sleep(0.10)
                    continue

                # Bystander / shoulder-surfing guard
                if _has_bystander(faces):
                    consensus.reset()
                    streak_yaws.clear()
                    with _STATE_LOCK:
                        _SESSION_STATS["bystander_events"] += 1
                    _bump_threat(15)
                    _push_frame(frame, faces, tone="bad", label="MULTIPLE FACES")
                    inputlock.show(
                        "face_lock",
                        title="Face Lock",
                        line="Multiple faces detected — ensure only you are in view.",
                        tone="bad",
                    )
                    _log_security_event("multiple_faces_blocked", f"{len(faces)} faces in frame")
                    time.sleep(0.25)
                    continue

                face = faces[0]
                if not face.quality.ok:
                    streak_yaws.clear()
                    _push_frame(frame, faces, tone="idle", label=f"Q:{face.quality.quality_score:.0f}%")
                    inputlock.show("face_lock", title="Face Lock", line=face.quality.reason, tone="idle")
                    time.sleep(0.16)
                    continue

                # Extra FaceGuard frame-quality check (blur/glare/exposure clipping)
                qrep = fg.assess_frame_quality(detect_frame, bbox=face.bbox)
                if not qrep.ok:
                    streak_yaws.clear()
                    _push_frame(frame, faces, tone="idle", label=f"Q:{qrep.quality_score:.0f}%")
                    inputlock.show("face_lock", title="Face Lock", line=qrep.reason, tone="idle")
                    time.sleep(0.14)
                    continue

                # Multi-cue anti-spoofing + FFT screen moiré/replay detector fusion
                base_live, base_live_score, live_note = liveness.update(cv2, frame, face)
                replay_res = fg.detect_screen_moire_and_replay(frame, bbox=face.bbox)
                if live_note == "warming_up":
                    is_live, live_score = replay_res.safe, replay_res.confidence
                    if not replay_res.safe:
                        live_note = replay_res.reason
                else:
                    is_live, live_score, live_note = fg.fuse_liveness_scores(base_live, base_live_score, replay_res)
                if not is_live and live_note != "warming_up":
                    spoof_streak += 1
                    consensus.push(matched=False, score=0.0, margin=0.0, spoof=True)
                    streak_yaws.clear()
                    # Require 2+ consecutive spoof frames before firing alert/threat (ignores 1-frame light glare)
                    if spoof_streak >= 2:
                        _push_frame(frame, faces, tone="bad", label="SPOOF BLOCKED")
                        inputlock.show("face_lock", title="Face Lock", line=live_note, tone="bad")
                        _register_failure(frame, "spoof", live_note, score=0.0)
                    else:
                        _push_frame(frame, faces, tone="busy", label="ADJUST LIGHT")
                        inputlock.show("face_lock", title="Face Lock", line="Checking lighting — hold steady.", tone="busy")
                    time.sleep(0.18)
                    continue
                spoof_streak = 0

                # Stage 2: upgrade verified live candidate to full Multi-View TTA embedding
                # (original + horizontal flip + LAB-CLAHE + conditional gamma) for peak accuracy!
                try:
                    if face.raw is not None:
                        aligned_hq = rec.alignCrop(detect_frame, face.raw)
                        face.embedding = fm.extract_tta_embedding(cv2, rec, aligned_hq, use_tta=True)
                except Exception:
                    pass

                # 6-signal strict verification (check all people so known guests are politely recognized)
                res_all = fm.match_face(
                    face.embedding,
                    pose_bucket=face.quality.pose_bucket,
                    strict=True,
                    owner_only=False,
                    query_geometry=face.quality.geometry,
                    people=people,
                )

                # Dynamic Adaptive Threat Policy (LOW -> ELEVATED -> HIGH -> CRITICAL)
                with _STATE_LOCK:
                    cur_t_score = int(_SESSION_STATS["threat_score"])
                    high_alert = bool(_SESSION_STATS["high_alert"])
                pol = fg.adaptive_policy(_threat_level(cur_t_score), base_score_floor=fm.STRICT_COMBINED_COS)
                if high_alert and not pol["require_challenge"]:
                    pol = fg.adaptive_policy("HIGH", base_score_floor=fm.STRICT_COMBINED_COS)
                # Fast-track strong genuine owner matches (>= 0.70) in LOW threat: 2/4 frames (~0.4s!)
                # Also relax margin floor when runner-up is a self-duplicate (margin already cleared in match_face).
                eff_margin_floor = 0.0 if res_all.margin < 0.09 and res_all.status == "owner" else pol["margin_floor"]
                eff_required = 2 if (not pol["require_challenge"] and cur_t_score < 20 and res_all.combined_score >= 0.70) else pol["required"]
                consensus.configure(
                    window=pol["window"],
                    required=eff_required,
                    min_avg_score=pol["score_floor"],
                    min_avg_margin=eff_margin_floor,
                )
                needed = eff_required
                score_floor = pol["score_floor"]

                if res_all.status == "owner" and res_all.combined_score >= score_floor:
                    # Pose stability guard against rapid photo-swap attacks
                    if streak_yaws and abs(face.quality.yaw - streak_yaws[-1]) > _MAX_POSE_JUMP_DEG:
                        consensus.reset()
                        streak_yaws.clear()
                        _push_frame(frame, faces, tone="busy", label="HOLD STILL")
                        inputlock.show("face_lock", title="Face Lock", line="Hold your face steady to verify.", tone="busy")
                        time.sleep(0.15)
                        continue

                    streak_yaws.append(face.quality.yaw)
                    streak_pose = face.quality.pose_bucket

                    # Active challenge liveness in High-Alert / Critical mode (defeats video replays!)
                    if pol["require_challenge"] and challenge is None:
                        challenge = _build_challenge()
                    if challenge is not None and not challenge.get("passed"):
                        if _challenge_passed(challenge, face.quality.yaw, face.quality.pitch):
                            challenge["passed"] = True
                            _log_security_event("challenge_passed", f"direction={challenge['direction']}")
                        else:
                            _push_frame(frame, faces, tone="busy", label=f"TURN {challenge['direction'].upper()}")
                            inputlock.show(
                                "face_lock",
                                title="Face Lock — Liveness Check",
                                line=challenge["prompt"],
                                tone="busy",
                            )
                            time.sleep(0.16)
                            continue

                    cs = consensus.push(
                        matched=True,
                        score=res_all.combined_score,
                        margin=res_all.margin,
                        embedding=face.embedding,
                    )
                    badge = (
                        f"HIGH ALERT {cs.matched_votes}/{needed}"
                        if pol["require_challenge"]
                        else f"VERIFY {cs.matched_votes}/{needed}"
                    )
                    _push_frame(frame, faces, tone="busy", label=badge)

                    if cs.unlocked:
                        avg_emb = cs.averaged_embedding if cs.averaged_embedding is not None else face.embedding
                        final_res = fm.match_face(
                            avg_emb,
                            pose_bucket=streak_pose,
                            strict=True,
                            owner_only=True,
                            query_geometry=face.quality.geometry,
                            people=people,
                        )
                        if final_res.status == "owner" and final_res.combined_score >= score_floor:
                            _push_frame(frame, faces, tone="ok", label=f"{owner_name.upper()} OK")
                            fm.record_seen(
                                final_res.person_id or "owner",
                                final_res.combined_score,
                                pose=streak_pose,
                                quality=face.quality.quality_score,
                                event="lock_unlock",
                            )
                            fm.maybe_adapt_profile(
                                final_res.person_id or "owner",
                                avg_emb,
                                quality_score=face.quality.quality_score,
                                combined_score=final_res.combined_score,
                                margin=final_res.margin,
                                is_live=is_live,
                            )
                            with _STATE_LOCK:
                                blocked = _SESSION_STATS["blocked_attempts"]
                                t_score = _SESSION_STATS["threat_score"]
                                t_level = _threat_level(t_score)
                                guests = list(_SESSION_STATS["guest_visits"])
                                _SESSION_STATS["last_unlock"] = time.strftime("%Y-%m-%d %H:%M:%S")
                                _SESSION_STATS["cooldown_until"] = 0.0
                            _log_security_event(
                                "lock_unlocked",
                                f"{owner_name} verified (comb={final_res.combined_score:.2f}, live={live_score:.2f}, cons={cs.consistency:.2f}, threat={t_level})",
                                blocked_during_lock=blocked,
                                guests=guests,
                            )
                            inputlock.show(
                                "face_lock",
                                title="Face Lock",
                                line=f"Identity verified. Welcome back, {owner_name}.",
                                tone="ok",
                            )
                            time.sleep(0.75)
                            try:
                                lock_seal.reset_attempts()
                                lock_seal.seal_unlocked(authorized_by="owner_face", remove_holder="face_lock")
                            except Exception:
                                pass
                            inputlock.release("face_lock")
                            speech = return_briefing.build_return_briefing(
                                owner_name=owner_name,
                                blocked_attempts=blocked,
                                threat_level=t_level,
                                guests=guests,
                            )
                            inputlock.speak(speech)
                            security_sync.emit_security_event(
                                "lock_unlocked",
                                f"{owner_name} verified (blocked={blocked}, threat={t_level})",
                                level="info",
                            )
                            if player:
                                try:
                                    extra = f" | {blocked} blocked ({t_level})" if blocked > 0 else ""
                                    player.write_log(
                                        f"Face Lock: {owner_name} verified "
                                        f"(comb {final_res.combined_score:.2f}, sub {final_res.sub_centroid_cos:.2f}, "
                                        f"geo {final_res.geo_sim:.2f}, live {live_score:.2f}, cons {cs.consistency:.2f}){extra}."
                                    )
                                except Exception:
                                    pass
                            break

                        consensus.reset()
                        streak_yaws.clear()
                        inputlock.show("face_lock", title="Face Lock", line="Identity uncertain — hold still.", tone="busy")
                    else:
                        inputlock.show(
                            "face_lock",
                            title="Face Lock" + (" — High Alert" if pol["require_challenge"] else ""),
                            line=f"Verifying identity ({cs.matched_votes}/{needed})...",
                            tone="busy",
                        )
                elif res_all.status == "known" and res_all.role in ("family", "friend", "trusted", "colleague"):
                    # Smart polite recognition — never unlocks, avoids hostile intruder alarm
                    consensus.reset()
                    streak_yaws.clear()
                    _push_frame(frame, faces, tone="busy", label=f"{res_all.name.upper()} (GUEST)")
                    inputlock.show(
                        "face_lock",
                        title="Face Lock",
                        line=f"Recognized {res_all.name} ({res_all.role}) — owner authorization required.",
                        tone="busy",
                    )
                    now = time.monotonic()
                    if now - last_guest_log.get(res_all.name, 0.0) > 25.0:
                        last_guest_log[res_all.name] = now
                        with _STATE_LOCK:
                            _SESSION_STATS["guest_visits"].append(res_all.name)
                        fm.record_seen(
                            res_all.person_id or "",
                            res_all.combined_score,
                            pose=face.quality.pose_bucket,
                            quality=face.quality.quality_score,
                            event="lock_guest_visit",
                        )
                        _log_security_event("guest_visited", f"{res_all.name} ({res_all.role}) visited while locked")
                elif res_all.status == "ambiguous":
                    consensus.push(matched=False, score=0.0, margin=0.0, ambiguous=True)
                    streak_yaws.clear()
                    _push_frame(frame, faces, tone="bad", label="AMBIGUOUS")
                    inputlock.show(
                        "face_lock",
                        title="Face Lock",
                        line="Similar face detected — access denied.",
                        tone="bad",
                    )
                    _register_failure(frame, "ambiguous", res_all.reason, score=res_all.combined_score, embedding=face.embedding)
                else:
                    consensus.push(matched=False, score=res_all.combined_score, margin=res_all.margin)
                    streak_yaws.clear()
                    _push_frame(frame, faces, tone="bad", label="DENIED")
                    inputlock.show(
                        "face_lock",
                        title="Face Lock",
                        line="Face not recognized — access denied.",
                        tone="bad",
                    )
                    _register_failure(frame, "denied", res_all.reason, score=res_all.combined_score, embedding=face.embedding)

                time.sleep(0.16)
        finally:
            source.release()
    except Exception as e:
        print(f"[FaceLock] watcher stopped: {e}")
    finally:
        with _STATE_LOCK:
            _WATCHING = False


# ── Plugin Entry Point ───────────────────────────────────────────────────────

def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "status").strip().lower()

        if action == "status":
            owner = fm.get_owner()
            people = fm.list_people()
            similar = fm.find_similar_people(owner["id"]) if owner else []
            audit = fm.biometric_audit()
            snaps = _list_intruder_snapshots()
            with _STATE_LOCK:
                blocked = _SESSION_STATS["blocked_attempts"]
                last_unlock = _SESSION_STATS["last_unlock"]
                cd_active = _SESSION_STATS["cooldown_until"] > time.monotonic()
            seal = lock_seal.status_summary()
            return outcome.done(
                "face_lock",
                security_mode="strict_v3_guard",
                lock_seal_mode="v4_tamper_evident",
                enrolled=bool(owner),
                owner_name=(owner.get("name") if owner else None),
                enrollment_mode=(owner.get("enrollment_mode") if owner else None),
                sample_count=(owner.get("sample_count") if owner else 0),
                sub_clusters=(len(owner.get("sub_centroids") or []) if owner else 0),
                adaptive_count=(len(owner.get("adaptive_samples") or []) if owner else 0),
                pose_counts=(owner.get("pose_counts") if owner else {}),
                depth_score=(owner.get("depth_score") if owner else 0.0),
                avg_quality=(owner.get("avg_quality") if owner else 0.0),
                total_faces_memorized=len(people),
                similar_face_warnings=len(similar),
                biometric_health=audit["health_score"],
                intruder_snapshots=len(snaps),
                blocked_attempts_last_lock=blocked,
                cooldown_active=cd_active or seal["lockout_remaining_s"] > 0,
                persistent_lockout_s=seal["lockout_remaining_s"],
                seal_locked=seal["sealed_locked"],
                seal_tampered=seal["tampered"],
                code_integrity_ok=seal["code_integrity_ok"],
                last_unlock=last_unlock,
                models_ready=fm.models_ready(),
                pin_set=inputlock.fallback_available(),
                locked=inputlock.held(),
            )

        if action == "strict_hours":
            from memory.config_manager import update_config
            cfg = _get_strict_hours_cfg()
            if "enabled" in params or "start_hour" in params or "end_hour" in params:
                new_cfg = {
                    "enabled": bool(params.get("enabled", cfg["enabled"])),
                    "start_hour": int(params.get("start_hour", cfg["start_hour"])) % 24,
                    "end_hour": int(params.get("end_hour", cfg["end_hour"])) % 24,
                }
                update_config(face_lock_strict_hours=new_cfg)
                cfg = new_cfg
            return outcome.done(
                "face_lock",
                action="strict_hours",
                enabled=cfg["enabled"],
                start_hour=cfg["start_hour"],
                end_hour=cfg["end_hour"],
                active_now=_is_strict_hour_now(),
            )

        if action == "set_duress_pin":
            pin = str(params.get("pin") or "").strip()
            prob = inputlock.pin_problem(pin)
            if prob:
                return outcome.failed("face_lock", f"invalid duress PIN: {prob}")
            if not inputlock.set_duress_pin(pin):
                return outcome.failed("face_lock", "duress PIN must be different from your normal unlock PIN")
            _log_security_event("duress_pin_configured", "emergency silent duress PIN set")
            return outcome.done("face_lock", action="set_duress_pin", configured=True)

        if action == "clear_duress_pin":
            inputlock.clear_duress_pin()
            _log_security_event("duress_pin_cleared", "emergency duress PIN removed")
            return outcome.done("face_lock", action="clear_duress_pin", cleared=True)

        if action == "set_passphrase":
            if not _set_passphrase(str(params.get("passphrase") or "")):
                return outcome.failed("face_lock", "passphrase must be at least 4 characters")
            _log_security_event("passphrase_configured", "secondary passphrase 2FA enabled")
            return outcome.done("face_lock", action="set_passphrase", configured=True)

        if action == "clear_passphrase":
            from memory.config_manager import update_config
            update_config(face_lock_passphrase={})
            _log_security_event("passphrase_cleared", "secondary passphrase removed")
            return outcome.done("face_lock", action="clear_passphrase", cleared=True)

        if action == "verify_passphrase":
            ok = _verify_passphrase(str(params.get("passphrase") or ""))
            _log_security_event("passphrase_verify", f"result={'ok' if ok else 'failed'}")
            return outcome.done("face_lock", action="verify_passphrase", verified=ok)

        if action == "security_check":
            chk = _build_security_check()
            lines = [
                f"Overall AuraOS Security Score: {chk['overall_score']}/100",
                f"Owner Enrolled: {'YES' if chk['owner_enrolled'] else 'NO'} (depth {chk['owner_depth']:.0f}/100)",
                f"PIN Fallback Set: {'YES' if chk['pin_set'] else 'NO'}",
                f"Biometric Health: {chk['biometric_health']}/100",
                f"Security Log Integrity: {chk['log_integrity']} ({chk['chained_events']} chained event(s))",
                f"Persistent Lock Seal: {'LOCKED' if chk['seal_locked'] else 'READY'} | Tampered: {'YES' if chk['seal_tampered'] else 'NO'} | Code Integrity: {'OK' if chk['code_integrity_ok'] else 'MODIFIED'}",
                f"Walk-Away Auto-Lock: {'ARMED (' + str(chk['away_seconds']) + 's)' if chk['presence_guard_armed'] else 'OFF'}",
                f"Threat Level: {chk['threat_level']} | Intruder Snapshots: {chk['intruder_snapshots']}",
                "\nRecommendations:",
                *[f"  - {t}" for t in chk["tips"]],
            ]
            if player:
                try:
                    player.show_content("AuraOS Security Posture Check", "\n".join(lines))
                except Exception:
                    pass
            return (
                f"Security score is {chk['overall_score']}/100. Log integrity: {chk['log_integrity']}. "
                f"Walk-away guard: {'armed' if chk['presence_guard_armed'] else 'off'}. "
                f"Threat level: {chk['threat_level']}."
            )

        if action == "arm_away":
            global _AWAY_ARMED, _AWAY_THREAD, _AWAY_SECONDS
            if not fm.get_owner():
                return outcome.failed("face_lock", "enroll the owner face first before arming walk-away auto-lock")
            if not inputlock.fallback_available():
                return outcome.failed("face_lock", "set an UNLOCK PIN in Settings first before arming auto-lock")
            secs = max(10, min(300, int(params.get("away_seconds") or 25)))
            with _STATE_LOCK:
                _AWAY_SECONDS = secs
                if _AWAY_ARMED and _AWAY_THREAD is not None and _AWAY_THREAD.is_alive():
                    return outcome.done("face_lock", action="arm_away", armed=True, away_seconds=secs, already_armed=True)
                _AWAY_STOP.clear()
                _AWAY_ARMED = True
                _AWAY_THREAD = threading.Thread(
                    target=_presence_guard_loop,
                    args=(player, secs),
                    daemon=True,
                    name="face-presence-guard",
                )
                _AWAY_THREAD.start()
            _log_security_event("presence_guard_armed", f"auto-lock after {secs}s absence")
            return outcome.done(
                "face_lock",
                action="arm_away",
                armed=True,
                away_seconds=secs,
                message=f"Walk-away auto-lock and shoulder-surfing guard armed ({secs}s absence threshold).",
            )

        if action == "disarm_away":
            _AWAY_STOP.set()
            with _STATE_LOCK:
                _AWAY_ARMED = False
            _log_security_event("presence_guard_disarmed", "manual disarm")
            return outcome.done("face_lock", action="disarm_away", armed=False)

        if action == "lockdown":
            if not fm.get_owner():
                return outcome.failed("face_lock", "no owner face enrolled yet")
            if not inputlock.fallback_available():
                return outcome.failed("face_lock", "set an UNLOCK PIN in Settings first")
            with _STATE_LOCK:
                _SESSION_STATS["threat_score"] = 100
                _SESSION_STATS["high_alert"] = True
            _log_security_event("panic_lockdown", "maximum CRITICAL lockdown engaged")
            # Best-effort immediate snapshot
            try:
                cv2, _d, _r = fm.load_models()
                src, is_obj = fm.open_camera()
                if src is not None:
                    try:
                        fr = fm.grab_frame(src, is_obj)
                        if fr is not None:
                            ok, buf = cv2.imencode(".jpg", fr, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
                            if ok:
                                jpg_b = buf.tobytes()
                                _save_intruder_snapshot(jpg_b, "panic_lockdown")
                                _notify_telegram_intruder(jpg_b, "PANIC LOCKDOWN engaged on AuraOS (CRITICAL 100/100).")
                    finally:
                        src.release()
            except Exception:
                pass
            if not inputlock.held():
                inputlock.hold(
                    "face_lock",
                    title="LOCKDOWN — High Alert",
                    line="Maximum security lockdown active. 4-frame verification or PIN required.",
                    fallback=True,
                    high_alert=True,
                    strict_hours=True,
                    reason="panic_lockdown",
                )
                inputlock.speak("Panic lockdown engaged. Maximum biometric security is now active.")
                threading.Thread(
                    target=_unlock_watcher,
                    args=(player, True),
                    daemon=True,
                    name="face-watch",
                ).start()
            return outcome.done("face_lock", action="lockdown", locked=True, threat_level="CRITICAL", high_alert=True)

        if action == "threat_report":
            rep = _build_threat_report()
            lines = [
                f"Threat Level: {rep['threat_level']} ({rep['threat_score']}/100)",
                f"High-Alert Escalation: {'ACTIVE' if rep['high_alert'] else 'OFF'}",
                f"Cooldown Active: {'YES' if rep['cooldown_active'] else 'NO'}",
                f"Blocked Attempts: {rep['blocked_attempts']} (Spoof: {rep['spoof_attempts']}, Ambiguous: {rep['ambiguous_attempts']})",
                f"Bystander Blocks: {rep['bystander_events']} | Tamper Alerts: {rep['tamper_events']}",
                f"Tracked Intruder Fingerprints: {rep['tracked_intruder_profiles']}",
                f"Known Guest Visits: {', '.join(rep['known_guest_visits']) if rep['known_guest_visits'] else 'none'}",
            ]
            if rep["repeat_intruders"]:
                lines.append("\nRepeat Intruders:")
                for ri in rep["repeat_intruders"]:
                    lines.append(f"  - {ri['id']}: {ri['attempts']} attempts (last {ri['last_seen']})")
            if player:
                try:
                    player.show_content("Face Lock Threat Intelligence", "\n".join(lines))
                except Exception:
                    pass
            return (
                f"Threat level {rep['threat_level']} ({rep['threat_score']}/100). "
                f"{rep['blocked_attempts']} blocked attempt(s), {rep['tracked_intruder_profiles']} intruder fingerprint(s)."
            )

        if action in ("history", "events"):
            limit = max(1, min(50, int(params.get("limit") or 15)))
            events = _recent_security_events(limit=limit)
            if not events:
                return "No Face Lock security events recorded yet."
            lines = [
                f"{e.get('ts', '')} | {e.get('event', '')} | {e.get('detail', '')}"
                for e in events
            ]
            if player:
                try:
                    player.show_content(f"Face Lock Security Log ({len(events)})", "\n".join(lines))
                except Exception:
                    pass
            return f"Loaded {len(events)} Face Lock security events. Latest: {events[0].get('event')} at {events[0].get('ts')}."

        if action == "intruders":
            snaps = _list_intruder_snapshots()
            if not snaps:
                return "No intruder snapshots saved."
            lines = [f"- {s['time']} | {s['file']} ({s['size_kb']} KB)" for s in snaps]
            if player:
                try:
                    player.show_content(f"Intruder Snapshots ({len(snaps)})", "\n".join(lines))
                except Exception:
                    pass
            return f"{len(snaps)} intruder snapshot(s) saved. Most recent: {snaps[0]['time']} ({snaps[0]['file']})."

        if action == "clear_intruders":
            removed = 0
            if _INTRUDER_DIR.is_dir():
                for p in _INTRUDER_DIR.glob("intruder_*.jpg"):
                    try:
                        p.unlink()
                        removed += 1
                    except OSError:
                        pass
            return outcome.done("face_lock", action="clear_intruders", removed=removed)

        if action == "clear":
            if inputlock.held():
                _log_security_event("clear_blocked_while_locked", "attempted to clear owner biometrics while locked")
                return outcome.failed("face_lock", "cannot clear owner face while AuraOS is locked — unlock first")
            _WATCH_STOP.set()
            _AWAY_STOP.set()
            with _STATE_LOCK:
                _AWAY_ARMED = False
            clear_all = bool(params.get("clear_all", False))
            fm.clear_owner(clear_all=clear_all)
            if clear_all and _INTRUDER_PROFILES_FILE.is_file():
                try:
                    _INTRUDER_PROFILES_FILE.unlink()
                except OSError:
                    pass
            _log_security_event("owner_cleared", f"clear_all={clear_all}")
            return outcome.done("face_lock", action="clear", cleared=True, cleared_all=clear_all)

        if action == "verify":
            owner = fm.get_owner()
            if not owner:
                return outcome.failed("face_lock", "no owner face enrolled yet — run face_lock enroll first")
            cv2, det, rec = fm.load_models(score_threshold=fm.MATCH_MIN_DET_SCORE)
            source, is_cam_obj = fm.open_camera()
            if source is None:
                return outcome.failed("face_lock", "could not open webcam")
            try:
                # 5-frame burst quality-weighted TTA consensus (eliminates single-frame blink/blur misses!)
                candidates: list[fm.DetectedFace] = []
                last_reason = "no face visible"
                for _ in range(7):
                    f = fm.grab_frame(source, is_cam_obj)
                    if f is None:
                        time.sleep(0.06)
                        continue
                    # Night-mode CLAHE assist for dim rooms
                    proc_f = f
                    if float(f.mean()) < 85.0:
                        try:
                            proc_f = fm._apply_clahe_bgr(cv2, f)
                        except Exception:
                            proc_f = f
                    face = fm.extract_primary_face(cv2, det, rec, proc_f, for_enroll=False, use_tta=False)
                    if face is None:
                        time.sleep(0.06)
                        continue
                    if not face.quality.ok:
                        last_reason = face.quality.reason
                        time.sleep(0.06)
                        continue
                    qrep = fg.assess_frame_quality(proc_f, bbox=face.bbox, min_sharpness=18.0)
                    if not qrep.ok:
                        last_reason = qrep.reason
                        time.sleep(0.06)
                        continue
                    # Upgrade only clean, sharp frames to full Multi-View TTA!
                    if face.raw is not None:
                        try:
                            aligned_hq = rec.alignCrop(proc_f, face.raw)
                            face.embedding = fm.extract_tta_embedding(cv2, rec, aligned_hq, use_tta=True)
                        except Exception:
                            pass
                    candidates.append(face)
                    if len(candidates) >= 5:
                        break
                    time.sleep(0.07)

                if not candidates:
                    return outcome.done("face_lock", action="verify", verified=False, frames_used=0, reason=last_reason)

                weights = np.array([max(1.0, float(c.quality.quality_score)) for c in candidates], dtype=np.float32)
                weights /= float(weights.sum())
                mat = np.vstack([fm.normalize_vec(c.embedding).ravel() for c in candidates])
                fused_emb = fm.normalize_vec(np.sum(mat * weights[:, None], axis=0))
                best_face = max(candidates, key=lambda c: c.quality.quality_score)
                avg_q = round(sum(c.quality.quality_score for c in candidates) / len(candidates), 1)
                res = fm.match_face(
                    fused_emb,
                    pose_bucket=best_face.quality.pose_bucket,
                    strict=True,
                    owner_only=False,
                    query_geometry=best_face.quality.geometry,
                )
                return outcome.done(
                    "face_lock",
                    action="verify",
                    verified=(res.status == "owner"),
                    status=res.status,
                    name=res.name,
                    frames_used=len(candidates),
                    combined_score=res.combined_score,
                    centroid_cos=res.centroid_cos,
                    sub_centroid_cos=res.sub_centroid_cos,
                    topk_cos=res.topk_cos,
                    geo_sim=res.geo_sim,
                    l2=res.l2,
                    margin=res.margin,
                    pose=best_face.quality.pose_bucket,
                    quality=avg_q,
                    reason=res.reason,
                )
            finally:
                source.release()

        if action == "enroll":
            global _ENROLLING, _LOCK_AFTER_ENROLL
            with _STATE_LOCK:
                if _ENROLLING:
                    return outcome.done("face_lock", action="enroll", already_running=True)
                _ENROLLING = True
                _LOCK_AFTER_ENROLL = False

            owner_name = str(params.get("name") or "").strip()
            if not owner_name:
                existing = fm.get_owner()
                owner_name = (existing.get("name") if existing else "") or "Owner"

            def _do_enroll() -> None:
                global _ENROLLING, _LOCK_AFTER_ENROLL
                enrolled_ok = False
                coach_state = {"last_pose": "", "last_speak_ts": 0.0}
                try:
                    from core import follow_through as _ft

                    def _progress(msg: str, meta: dict) -> None:
                        if player:
                            try:
                                player.write_log(f"Face Lock: {msg}")
                            except Exception:
                                pass
                        # Speak live guided pose cues so user doesn't have to stare at the log!
                        target_pose = str((meta or {}).get("target_pose") or "").strip().lower()
                        captured = int((meta or {}).get("captured") or 0)
                        goal = int((meta or {}).get("goal") or fm.OWNER_TARGET_SAMPLES)
                        now = time.monotonic()
                        pose_changed = bool(target_pose and target_pose != coach_state["last_pose"])
                        if target_pose and captured < goal and (pose_changed or (now - coach_state["last_speak_ts"]) >= 7.5):
                            coach_state["last_pose"] = target_pose
                            coach_state["last_speak_ts"] = now
                            try:
                                cue = _ft.spoken_pose_cue(target_pose, captured=captured, goal=goal)
                                inputlock.speak(f"[ENROLL COACH — say this short line out loud right now]: {cue}")
                            except Exception:
                                pass

                    ok, info = fm.run_deep_enrollment(
                        name=owner_name,
                        role="owner",
                        notes="Deep biometric owner profile",
                        on_progress=_progress,
                    )
                    if ok:
                        enrolled_ok = True
                        poses_txt = ", ".join(f"{k}:{v}" for k, v in (info.get("pose_counts") or {}).items())
                        summary = (
                            f"Deep Owner Enrollment Complete\n"
                            f"Name: {info['name']}\n"
                            f"Samples: {info['sample_count']} (pruned {info.get('outliers_pruned', 0)} outliers)\n"
                            f"Poses: {poses_txt}\n"
                            f"Sub-Clusters: {info.get('sub_clusters', 0)}\n"
                            f"Depth Score: {info['depth_score']}/100\n"
                            f"Avg Quality: {info['avg_quality']}/100\n"
                            f"Intra-Consistency: {info['intra_mean_cos']:.3f}\n"
                        )
                        if info.get("similar_warnings"):
                            w_names = ", ".join(f"{w['name']} ({w['similarity']:.2f})" for w in info["similar_warnings"])
                            summary += f"\nHard-Negative Guard ACTIVE — close faces monitored: {w_names}\n"
                            dups = [w for w in info["similar_warnings"] if float(w.get("similarity", 0)) >= 0.90]
                            if dups:
                                d_txt = ", ".join(f"{w['name']} ({w['similarity']*100:.0f}%)" for w in dups)
                                summary += (
                                    f"\nCRITICAL DUPLICATE ALERT: {d_txt} looks like the EXACT SAME face! "
                                    "Remove the duplicate profile in face_memory so unlock doesn't block as 'ambiguous'.\n"
                                )
                                try:
                                    inputlock.speak(
                                        f"Warning: {d_txt} is almost identical to your owner face. "
                                        "Remove the duplicate profile so Face Lock unlocks smoothly."
                                    )
                                except Exception:
                                    pass
                        _log_security_event("owner_enrolled", f"{info['name']} depth={info['depth_score']}")
                        try:
                            inputlock.speak(
                                f"Face enrollment complete for {info['name']}! "
                                f"{info['sample_count']} samples saved, depth score {info['depth_score']} out of 100."
                            )
                        except Exception:
                            pass
                        if player:
                            try:
                                player.write_log(
                                    f"Face Lock: Owner '{info['name']}' deeply enrolled "
                                    f"({info['sample_count']} samples, depth {info['depth_score']}/100)."
                                )
                                player.show_content("Face Lock — Owner Enrolled", summary)
                            except Exception:
                                pass
                    else:
                        err_txt = str(info.get("error", "unknown error"))
                        try:
                            inputlock.speak(f"Face enrollment could not finish: {err_txt}")
                        except Exception:
                            pass
                        if player:
                            try:
                                player.write_log(f"Face Lock enroll failed: {err_txt}")
                            except Exception:
                                pass
                except Exception as exc:
                    if player:
                        try:
                            player.write_log(f"Face Lock enroll error: {exc}")
                        except Exception:
                            pass
                finally:
                    should_lock = False
                    with _STATE_LOCK:
                        _ENROLLING = False
                        should_lock = _LOCK_AFTER_ENROLL and enrolled_ok
                        _LOCK_AFTER_ENROLL = False
                    if should_lock and inputlock.fallback_available() and not inputlock.held():
                        time.sleep(0.35)
                        inputlock.hold(
                            "face_lock",
                            title="Face Lock",
                            line="Deep biometric scan active — present your face or enter your PIN.",
                            fallback=True,
                            reason="auto_lock_post_enroll",
                        )
                        _log_security_event("lock_engaged", "auto-locked after deep enrollment")
                        threading.Thread(target=_unlock_watcher, args=(player,), daemon=True, name="face-watch").start()

            threading.Thread(target=_do_enroll, daemon=True, name="face-enroll").start()
            return outcome.started(
                "face_lock",
                action="enroll",
                mode="deep_multi_pose_tta",
                target_samples=fm.OWNER_TARGET_SAMPLES,
                message=(
                    f"Deep owner face enrollment started for {owner_name}. "
                    "Look straight, then slowly turn slightly left, right, up, and down as prompted in the log."
                ),
            )

        if action == "lock":
            if inputlock.held():
                return outcome.done("face_lock", action="lock", locked=True, already_locked=True)
            with _STATE_LOCK:
                if _ENROLLING:
                    _LOCK_AFTER_ENROLL = True
                    return outcome.done(
                        "face_lock",
                        action="lock",
                        status="waiting_for_enroll",
                        message="Deep face enrollment is in progress. Will lock automatically once finished — do NOT call lock again.",
                    )
            if not fm.get_owner():
                return outcome.failed(
                    "face_lock",
                    "no owner face is enrolled yet — run face_lock with action='enroll' first",
                )
            if not inputlock.fallback_available():
                return outcome.failed(
                    "face_lock",
                    "set an UNLOCK PIN in SETUP first so you always have a fallback way in",
                )
            strict_now = _is_strict_hour_now()
            if strict_now:
                with _STATE_LOCK:
                    _SESSION_STATS["threat_score"] = max(_SESSION_STATS["threat_score"], _HIGH_ALERT_THREAT_SCORE)
                    _SESSION_STATS["high_alert"] = True
            _log_security_event("lock_engaged", f"manual lock (strict_hours={strict_now})")
            security_sync.emit_security_event(
                "lock_engaged",
                f"Face Lock engaged (night_strict={strict_now})",
                level="info",
            )
            inputlock.hold(
                "face_lock",
                title="Face Lock — Night Strict" if strict_now else "Face Lock",
                line="Deep biometric scan active — present your face or enter your PIN.",
                fallback=True,
                high_alert=strict_now,
                strict_hours=strict_now,
                reason="manual_lock",
            )
            inputlock.speak("Biometric security lock engaged. Present your face or enter your PIN to resume.")
            threading.Thread(
                target=_unlock_watcher,
                args=(player, strict_now),
                daemon=True,
                name="face-watch",
            ).start()
            return outcome.done("face_lock", action="lock", locked=True, strict_hours_active=strict_now)

        return outcome.failed("face_lock", f"unknown action '{action}'")
    except Exception as e:
        return outcome.failed("face_lock", f"Face Lock error: {e}")
