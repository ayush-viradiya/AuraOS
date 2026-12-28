"""
core/lock_seal.py — Tamper-Evident, Fail-Closed Persistent Lock Seal.

Fixes the close-and-reopen lock bypass:
1. OS-bound HMAC-SHA256 key (Windows DPAPI user+machine bound via
   core.secretstore, or core.oskey on non-Windows) stored in two locations.
2. Triple-redundant sealed lock state outside the source tree (primary and
   mirror under %LOCALAPPDATA%/AuraOS/ on Windows, plus the HKCU registry
   anchor). Runtime key/state files must never live in the repository.
3. Fail-closed verification:
   - Any single copy saying locked=True keeps AuraOS locked.
   - Any corrupted / invalid-HMAC / missing-mirror / rollback copy fails
     closed (locked=True, tampered=True) instead of silently unlocking.
   - Missing mirror copies are automatically repaired from valid locked state.
4. Source-file SHA-256 integrity seal: hashes critical lock/auth files at lock
   time; modifying those files while locked flags tampered=True and keeps the
   lock engaged.
5. Persistent brute-force backoff (wall-clock epoch) so restarting the app
   never resets wrong-PIN or failed-attempt cooldown timers.

Honesty note: no pure-Python module on a PC can physically stop an OS
Administrator from editing Python source code or wiping their own Windows
account/files. This module closes the close-and-reopen bypass, accidental
resets, state-file deletion, tampering, and brute-force restart tricks.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any

_BASE_DIR = Path(__file__).resolve().parent.parent


def _default_mirror_dir() -> Path:
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(local) / "AuraOS"
    xdg = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(xdg) / "auraos"


_STATE_DIR = _default_mirror_dir()
_PRIMARY_PATH = _STATE_DIR / "primary" / "lock_state.sealed"
_MIRROR_PATH = _STATE_DIR / "lock_seal.dat"
_KEY_PRIMARY = _STATE_DIR / "primary" / ".lock_seal.key"
_KEY_MIRROR = _STATE_DIR / ".lock_seal.key"
# Legacy locations inside the source tree. They are read only to migrate and
# rotate an exposed key, then deleted; new state is never written there.
_LEGACY_PRIMARY_PATH = _BASE_DIR / "memory" / "lock_state.sealed"
_LEGACY_KEY_PRIMARY = _BASE_DIR / "memory" / ".lock_seal.key"
_REGISTRY_KEY = r"Software\AuraOS\SecurityLock"
_REGISTRY_VALUE = "Seal"
_REGISTRY_KEY_VALUE = "Key"
_USE_REGISTRY = sys.platform == "win32"

_DEFAULT_PRIMARY_PATH = _PRIMARY_PATH
_DEFAULT_MIRROR_PATH = _MIRROR_PATH

_WATCHED_FILES: tuple[str, ...] = (
    "plugins/face_lock.py",
    "core/inputlock.py",
    "core/lock_seal.py",
    "core/face_memory.py",
    "core/face_guard.py",
    "gui/lock_screen.py",
    "main.py",
)

_KEY_BYTES = 32
_KEY_ENTROPY_NAME = "auraos.lock_seal.hmac_key.v1"
_LOCK = threading.RLock()


# ── Backoff policy (wall-clock epoch, persists across restarts) ──────────────

def _backoff_seconds(failed_attempts: int) -> float:
    n = int(failed_attempts)
    if n < 3:
        return 0.0
    if n < 5:
        return 30.0
    if n < 8:
        return 120.0
    return 600.0


def _using_default_paths() -> bool:
    return _PRIMARY_PATH == _DEFAULT_PRIMARY_PATH and _MIRROR_PATH == _DEFAULT_MIRROR_PATH


def _registry_active() -> bool:
    return bool(_USE_REGISTRY and sys.platform == "win32" and _using_default_paths())


# ── Windows Registry Anchor (best-effort 3rd copy) ───────────────────────────

def _reg_read(value_name: str) -> str | None:
    if not _registry_active():
        return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _REGISTRY_KEY, 0, winreg.KEY_READ) as k:
            val, _ = winreg.QueryValueEx(k, value_name)
            return str(val) if val else None
    except FileNotFoundError:
        return None
    except Exception:
        return None


def _reg_write(value_name: str, data: str) -> bool:
    if not _registry_active():
        return False
    try:
        import winreg
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _REGISTRY_KEY, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, value_name, 0, winreg.REG_SZ, str(data))
        return True
    except Exception:
        return False


# ── OS-Bound HMAC Key Management ─────────────────────────────────────────────

def _protect_key_bytes(raw: bytes) -> str:
    b64 = base64.b64encode(raw).decode("ascii")
    try:
        from core import secretstore
        if secretstore.available():
            return secretstore.protect(b64, _KEY_ENTROPY_NAME)
    except Exception:
        pass
    return f"raw1:{b64}"


def _reveal_key_bytes(stored: str) -> bytes | None:
    if not stored or not isinstance(stored, str):
        return None
    s = stored.strip()
    try:
        if s.startswith("raw1:"):
            raw = base64.b64decode(s[5:])
            return raw if len(raw) == _KEY_BYTES else None
        from core import secretstore
        b64 = secretstore.reveal(s, _KEY_ENTROPY_NAME, cache=False)
        if not b64:
            return None
        raw = base64.b64decode(b64)
        return raw if len(raw) == _KEY_BYTES else None
    except Exception:
        return None


def _write_text_atomic(path: Path, text: str) -> bool:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(str(tmp), str(path))
        return True
    except Exception:
        try:
            path.write_text(text, encoding="utf-8")
            return True
        except Exception:
            return False


def _read_text_safe(path: Path) -> str | None:
    try:
        if not path.is_file():
            return None
        return path.read_text(encoding="utf-8")
    except Exception:
        return None


def _load_existing_key() -> tuple[bytes | None, dict[str, bool]]:
    """Read key from primary, mirror, and registry. Returns (key_or_none, present_map)."""
    present = {"primary": False, "mirror": False, "registry": False}
    candidates: list[bytes] = []

    p_txt = _read_text_safe(_KEY_PRIMARY)
    if p_txt is not None:
        present["primary"] = True
        k = _reveal_key_bytes(p_txt)
        if k:
            candidates.append(k)

    m_txt = _read_text_safe(_KEY_MIRROR)
    if m_txt is not None:
        present["mirror"] = True
        k = _reveal_key_bytes(m_txt)
        if k:
            candidates.append(k)

    if _registry_active():
        r_txt = _reg_read(_REGISTRY_KEY_VALUE)
        if r_txt is not None:
            present["registry"] = True
            k = _reveal_key_bytes(r_txt)
            if k:
                candidates.append(k)

    return (candidates[0] if candidates else None), present


def _migrate_legacy_repo_seal() -> None:
    """Rotate a legacy in-repo lock key and move state outside the source tree.

    Older builds stored the primary key/state under ``memory/`` in the
    repository. If those files are present, treat the key as exposed: verify
    the best existing payload with an old key candidate, re-seal it under a
    fresh key in the OS state directory, then delete the legacy files. If the
    payload cannot be verified, leave everything untouched so the normal
    fail-closed checks still apply.
    """
    legacy_state = _read_text_safe(_LEGACY_PRIMARY_PATH)
    legacy_key_text = _read_text_safe(_LEGACY_KEY_PRIMARY)
    if legacy_state is None and legacy_key_text is None:
        return

    # Already rotated: a different primary key exists outside the repo, so
    # the in-repo files are stale leftovers and can simply be removed.
    current_primary_text = _read_text_safe(_KEY_PRIMARY)
    current_primary_key = (
        _reveal_key_bytes(current_primary_text) if current_primary_text else None
    )
    legacy_key = _reveal_key_bytes(legacy_key_text) if legacy_key_text else None
    if current_primary_key is not None and legacy_key is not None \
            and not hmac.compare_digest(current_primary_key, legacy_key):
        for path in (_LEGACY_PRIMARY_PATH, _LEGACY_KEY_PRIMARY):
            try:
                path.unlink(missing_ok=True)
            except Exception:
                pass
        return

    key_texts = [legacy_key_text, _read_text_safe(_KEY_MIRROR)]
    if _registry_active():
        key_texts.append(_reg_read(_REGISTRY_KEY_VALUE))
    old_keys: list[bytes] = []
    for text in key_texts:
        if not text:
            continue
        key = _reveal_key_bytes(text)
        if key is not None and key not in old_keys:
            old_keys.append(key)

    raw_copies = [legacy_state, _read_text_safe(_PRIMARY_PATH),
                  _read_text_safe(_MIRROR_PATH)]
    if _registry_active():
        raw_copies.append(_reg_read(_REGISTRY_VALUE))
    existing_copies = [raw for raw in raw_copies if raw is not None]

    payload: dict[str, Any] | None = None
    for key in old_keys:
        valid: list[dict[str, Any]] = []
        for raw in existing_copies:
            candidate, status = _verify_envelope(raw, key)
            if status == "ok" and candidate is not None:
                valid.append(candidate)
        if valid:
            payload = max(
                valid,
                key=lambda p: (int(p.get("seq", 0)), 1 if p.get("locked") else 0),
            )
            break

    if existing_copies and payload is None:
        return
    if payload is None and not old_keys:
        return

    new_key = os.urandom(_KEY_BYTES)
    stored = _protect_key_bytes(new_key)
    if not _write_text_atomic(_KEY_PRIMARY, stored):
        return
    if not _write_text_atomic(_KEY_MIRROR, stored):
        return
    if _registry_active():
        _reg_write(_REGISTRY_KEY_VALUE, stored)
    if payload is not None:
        _persist_payload(dict(payload), key=new_key)

    for path in (_LEGACY_PRIMARY_PATH, _LEGACY_KEY_PRIMARY):
        try:
            path.unlink(missing_ok=True)
        except Exception:
            pass


def _ensure_key() -> bytes:
    """Return existing HMAC key or generate and mirror a new OS-bound one."""
    _migrate_legacy_repo_seal()
    existing, present = _load_existing_key()
    if existing is not None:
        stored = _protect_key_bytes(existing)
        if not present["primary"]:
            _write_text_atomic(_KEY_PRIMARY, stored)
        if not present["mirror"]:
            _write_text_atomic(_KEY_MIRROR, stored)
        if _registry_active() and not present["registry"]:
            _reg_write(_REGISTRY_KEY_VALUE, stored)
        return existing

    # Non-Windows fallback can also borrow oskey if available
    if sys.platform != "win32":
        try:
            from core import oskey
            ok = oskey.key()
            if ok and len(ok) >= _KEY_BYTES:
                return ok[:_KEY_BYTES]
        except Exception:
            pass

    new_key = os.urandom(_KEY_BYTES)
    stored = _protect_key_bytes(new_key)
    _write_text_atomic(_KEY_PRIMARY, stored)
    _write_text_atomic(_KEY_MIRROR, stored)
    if _registry_active():
        _reg_write(_REGISTRY_KEY_VALUE, stored)
    return new_key


# ── Code Integrity Hashing ───────────────────────────────────────────────────

def compute_code_hashes(base_dir: Path | None = None,
                        files: tuple[str, ...] | None = None) -> dict[str, str]:
    root = base_dir or _BASE_DIR
    targets = files if files is not None else _WATCHED_FILES
    out: dict[str, str] = {}
    for rel in targets:
        p = root / rel
        try:
            if p.is_file():
                out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
        except Exception:
            out[rel] = "UNREADABLE"
    return out


def verify_code_integrity(
    expected_hashes: dict[str, str] | None = None,
    base_dir: Path | None = None,
) -> tuple[bool, list[str]]:
    """Verify SHA-256 digests of monitored lock/security files."""
    if expected_hashes is None:
        state = _read_verified_best_payload()
        if not state:
            return True, []
        expected_hashes = state.get("code_hashes") or {}
    if not expected_hashes:
        return True, []
    root = base_dir or _BASE_DIR
    changed: list[str] = []
    for rel, expected in expected_hashes.items():
        p = root / rel
        try:
            if not p.is_file():
                changed.append(f"{rel}:missing")
                continue
            got = hashlib.sha256(p.read_bytes()).hexdigest()
            if not hmac.compare_digest(got, str(expected)):
                changed.append(f"{rel}:modified")
        except Exception:
            changed.append(f"{rel}:unreadable")
    return (len(changed) == 0), changed


# ── Seal Envelope Signing / Verification ─────────────────────────────────────

def _canonical_json(obj: dict[str, Any]) -> bytes:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _sign_envelope(payload: dict[str, Any], key: bytes) -> str:
    body = _canonical_json(payload)
    mac = hmac.new(key, body, hashlib.sha256).hexdigest()
    env = {"payload": payload, "hmac": mac}
    return json.dumps(env, sort_keys=True, ensure_ascii=False, indent=2)


def _verify_envelope(raw: str, key: bytes) -> tuple[dict[str, Any] | None, str]:
    try:
        env = json.loads(raw)
        if not isinstance(env, dict):
            return None, "invalid_envelope"
        payload = env.get("payload")
        got_mac = env.get("hmac")
        if not isinstance(payload, dict) or not isinstance(got_mac, str):
            return None, "missing_fields"
        body = _canonical_json(payload)
        exp_mac = hmac.new(key, body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(got_mac, exp_mac):
            return None, "hmac_mismatch"
        return payload, "ok"
    except Exception:
        return None, "corrupt_json"


def _read_all_raw() -> dict[str, str | None]:
    raw: dict[str, str | None] = {
        "primary": _read_text_safe(_PRIMARY_PATH),
        "mirror": _read_text_safe(_MIRROR_PATH),
    }
    if _registry_active():
        raw["registry"] = _reg_read(_REGISTRY_VALUE)
    return raw


def _write_all_copies(envelope_text: str) -> dict[str, bool]:
    res = {
        "primary": _write_text_atomic(_PRIMARY_PATH, envelope_text),
        "mirror": _write_text_atomic(_MIRROR_PATH, envelope_text),
    }
    if _registry_active():
        res["registry"] = _reg_write(_REGISTRY_VALUE, envelope_text)
    return res


def _read_verified_best_payload() -> dict[str, Any] | None:
    key, _ = _load_existing_key()
    if key is None:
        return None
    raw = _read_all_raw()
    valid: list[dict[str, Any]] = []
    for txt in raw.values():
        if txt is None:
            continue
        payload, status = _verify_envelope(txt, key)
        if status == "ok" and payload is not None:
            valid.append(payload)
    if not valid:
        return None
    valid.sort(key=lambda p: (int(p.get("seq", 0)), 1 if p.get("locked") else 0), reverse=True)
    return valid[0]


def _default_payload() -> dict[str, Any]:
    return {
        "version": 1,
        "locked": False,
        "holders": {},
        "reason": "",
        "locked_at": "",
        "strict_hours": False,
        "high_alert": False,
        "failed_attempts": 0,
        "lockout_until": 0.0,
        "seq": 0,
        "code_hashes": {},
        "last_tamper": "",
    }


def _persist_payload(payload: dict[str, Any], key: bytes | None = None) -> dict[str, Any]:
    k = key if key is not None else _ensure_key()
    payload["seq"] = int(payload.get("seq", 0)) + 1
    env_text = _sign_envelope(payload, k)
    _write_all_copies(env_text)
    return dict(payload)


# ── Public API ───────────────────────────────────────────────────────────────

def check_startup_lock() -> dict[str, Any]:
    """Inspect all redundant lock copies and verify HMAC + anti-rollback + code integrity.

    Fail-closed guarantee:
    - If ZERO seal files exist anywhere -> unlocked, clean (first run).
    - If ANY copy exists and key is missing, HMAC fails, JSON is corrupt,
      rollback is detected, a copy was deleted, or code changed while locked
      -> returns locked=True, tampered=True.
    """
    with _LOCK:
        _migrate_legacy_repo_seal()
        raw = _read_all_raw()
        existing_sources = [name for name, txt in raw.items() if txt is not None]
        missing_sources = [name for name, txt in raw.items() if txt is None]

        if not existing_sources:
            return {
                "locked": False,
                "tampered": False,
                "tamper_reasons": [],
                "holders": {},
                "reason": "",
                "high_alert": False,
                "strict_hours": False,
                "failed_attempts": 0,
                "lockout_remaining_s": 0,
                "seq": 0,
                "code_integrity_ok": True,
            }

        key, _key_present = _load_existing_key()
        if key is None:
            return {
                "locked": True,
                "tampered": True,
                "tamper_reasons": ["hmac_key_missing_while_seal_exists"],
                "holders": {"face_lock": {"title": "SECURITY LOCKDOWN", "line": "Lock key missing/tampered. Authorization required.", "fallback": True}},
                "reason": "tamper_key_missing",
                "high_alert": True,
                "strict_hours": True,
                "failed_attempts": 0,
                "lockout_remaining_s": 0,
                "seq": 0,
                "code_integrity_ok": False,
            }

        tamper_reasons: list[str] = []
        valid_copies: list[tuple[str, dict[str, Any]]] = []
        for name, txt in raw.items():
            if txt is None:
                tamper_reasons.append(f"seal_copy_missing:{name}")
                continue
            payload, status = _verify_envelope(txt, key)
            if status != "ok" or payload is None:
                tamper_reasons.append(f"seal_invalid:{name}:{status}")
            else:
                valid_copies.append((name, payload))

        if not valid_copies:
            return {
                "locked": True,
                "tampered": True,
                "tamper_reasons": tamper_reasons or ["all_seal_copies_invalid"],
                "holders": {"face_lock": {"title": "SECURITY LOCKDOWN", "line": "Lock seal tampered. Enter PIN or verify owner face.", "fallback": True}},
                "reason": "tamper_all_invalid",
                "high_alert": True,
                "strict_hours": True,
                "failed_attempts": 0,
                "lockout_remaining_s": 0,
                "seq": 0,
                "code_integrity_ok": False,
            }

        # Check rollback / divergence across valid copies
        seqs = [int(p.get("seq", 0)) for _, p in valid_copies]
        max_seq = max(seqs)
        min_seq = min(seqs)
        if max_seq != min_seq:
            tamper_reasons.append(f"seal_rollback_or_divergence:{min_seq}!={max_seq}")

        any_locked = any(bool(p.get("locked")) for _, p in valid_copies)
        latest = max(
            (p for _, p in valid_copies),
            key=lambda p: (int(p.get("seq", 0)), 1 if p.get("locked") else 0),
        )

        # If any copy says locked, or if any tampering occurred, fail closed!
        locked = bool(any_locked or latest.get("locked"))
        code_ok = True
        if locked:
            code_ok, changed = verify_code_integrity(latest.get("code_hashes") or {})
            if not code_ok:
                tamper_reasons.extend([f"code_tamper:{c}" for c in changed])

        if tamper_reasons:
            locked = True

        # Auto-heal missing/corrupted mirrors whenever a valid state is known
        if tamper_reasons and (any(s.startswith("seal_copy_missing:") or s.startswith("seal_invalid:") for s in tamper_reasons)):
            try:
                healed = dict(latest)
                healed["locked"] = True
                healed["high_alert"] = True
                healed["last_tamper"] = "; ".join(tamper_reasons[:5])
                if not healed.get("holders"):
                    healed["holders"] = {
                        "face_lock": {
                            "title": "SECURITY LOCKDOWN — Tamper Detected",
                            "line": "Security state was modified. Verify owner face or enter PIN.",
                            "fallback": True,
                        }
                    }
                _persist_payload(healed, key=key)
            except Exception:
                pass

        now = time.time()
        lockout_rem = max(0, int(round(float(latest.get("lockout_until", 0.0)) - now)))
        holders = dict(latest.get("holders") or {})
        if locked and not holders:
            holders = {
                "face_lock": {
                    "title": "Face Lock — Security Restored",
                    "line": "Session was locked before restart. Present your face or enter your PIN.",
                    "fallback": True,
                }
            }

        return {
            "locked": locked,
            "tampered": bool(tamper_reasons),
            "tamper_reasons": tamper_reasons,
            "holders": holders,
            "reason": str(latest.get("reason") or ("tamper" if tamper_reasons else "")),
            "high_alert": bool(latest.get("high_alert") or tamper_reasons),
            "strict_hours": bool(latest.get("strict_hours") or tamper_reasons),
            "failed_attempts": int(latest.get("failed_attempts", 0)),
            "lockout_remaining_s": lockout_rem,
            "seq": int(latest.get("seq", 0)),
            "code_integrity_ok": code_ok,
        }


def seal_locked(
    holder: str = "face_lock",
    reason: str = "manual_lock",
    title: str = "",
    line: str = "",
    fallback: bool = True,
    high_alert: bool = False,
    strict_hours: bool = False,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Persistently seal AuraOS into a locked state across all redundant copies."""
    with _LOCK:
        key = _ensure_key()
        cur = _read_verified_best_payload() or _default_payload()
        holders = dict(cur.get("holders") or {})
        holders[str(holder or "face_lock")] = {
            "title": str(title or "Face Lock"),
            "line": str(line or "Present your face or enter your PIN."),
            "fallback": bool(fallback),
        }
        cur["version"] = 1
        cur["locked"] = True
        cur["holders"] = holders
        cur["reason"] = str(reason or "manual_lock")
        cur["locked_at"] = cur.get("locked_at") or time.strftime("%Y-%m-%d %H:%M:%S")
        cur["high_alert"] = bool(high_alert or cur.get("high_alert"))
        cur["strict_hours"] = bool(strict_hours or cur.get("strict_hours"))
        # Record fresh integrity hashes only when transitioning from unlocked->locked
        # or if none exist yet, so edits while already locked cannot overwrite baseline!
        if not cur.get("code_hashes"):
            cur["code_hashes"] = compute_code_hashes()
        if extra:
            cur["extra"] = dict(extra)
        return _persist_payload(cur, key=key)


def seal_unlocked(
    authorized_by: str = "owner_face",
    remove_holder: str | None = None,
) -> dict[str, Any]:
    """Release a sealed holder (or all holders when remove_holder is None)."""
    with _LOCK:
        key = _ensure_key()
        cur = _read_verified_best_payload() or _default_payload()
        holders = dict(cur.get("holders") or {})
        if remove_holder:
            holders.pop(str(remove_holder), None)
        else:
            holders.clear()
        still_locked = bool(holders)
        cur["locked"] = still_locked
        cur["holders"] = holders
        cur["reason"] = str(authorized_by or "unlocked")
        if not still_locked:
            cur["locked_at"] = ""
            cur["high_alert"] = False
            cur["strict_hours"] = False
            cur["failed_attempts"] = 0
            cur["lockout_until"] = 0.0
            cur["code_hashes"] = {}
            cur["last_tamper"] = ""
        return _persist_payload(cur, key=key)


def record_failed_attempt(kind: str = "pin") -> tuple[int, int]:
    """Persistently increment wrong attempt counter and compute wall-clock lockout."""
    with _LOCK:
        key = _ensure_key()
        cur = _read_verified_best_payload() or _default_payload()
        fails = int(cur.get("failed_attempts", 0)) + 1
        backoff = _backoff_seconds(fails)
        cur["failed_attempts"] = fails
        cur["last_fail_kind"] = str(kind or "pin")
        cur["last_fail_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        if backoff > 0:
            cur["lockout_until"] = max(float(cur.get("lockout_until", 0.0)), time.time() + backoff)
        _persist_payload(cur, key=key)
        rem = max(0, int(round(float(cur.get("lockout_until", 0.0)) - time.time())))
        return fails, rem


def remaining_lockout_s() -> int:
    """Seconds remaining in persistent brute-force lockout (survives restarts)."""
    with _LOCK:
        _migrate_legacy_repo_seal()
        cur = _read_verified_best_payload()
        if not cur:
            return 0
        return max(0, int(round(float(cur.get("lockout_until", 0.0)) - time.time())))


def reset_attempts() -> None:
    """Reset persisted wrong-attempt counter after successful owner verification."""
    with _LOCK:
        _migrate_legacy_repo_seal()
        cur = _read_verified_best_payload()
        if not cur:
            return
        if int(cur.get("failed_attempts", 0)) == 0 and float(cur.get("lockout_until", 0.0)) == 0.0:
            return
        cur["failed_attempts"] = 0
        cur["lockout_until"] = 0.0
        _persist_payload(cur)


def status_summary() -> dict[str, Any]:
    """Compact diagnostic snapshot of the lock seal subsystem."""
    st = check_startup_lock()
    return {
        "sealed_locked": st["locked"],
        "tampered": st["tampered"],
        "tamper_reasons": st["tamper_reasons"],
        "code_integrity_ok": st["code_integrity_ok"],
        "failed_attempts": st["failed_attempts"],
        "lockout_remaining_s": st["lockout_remaining_s"],
        "seq": st["seq"],
        "holders": sorted(st["holders"].keys()),
        "registry_anchor_enabled": _registry_active(),
    }
