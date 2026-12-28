"""
core/inputlock.py — hold the computer's own input until a plugin lets go.

WHAT IT IS
    One shared capability any plugin may use: while something HOLDS the lock,
    the assistant does not listen to this computer. The first holder is Face
    Lock (plugins/face_lock.py), which keeps it until it has seen the owner.

    hold(owner, title, line)    take the lock (one per owner; any held = locked)
    release(owner)              let go of it
    held() / holder()           is anything holding it, and who
    show(owner, ...)            what the lock screen says: English, with
                                {placeholders} filled from `values` after it is
                                put in the interface language (core/i18n.phrase;
                                a plugin lists its lines in PLUGIN "phrases")
    frame(owner, jpeg)          a picture for the lock screen (a camera view)

WHAT IS HELD, AND WHAT IS NOT
    Held: this computer's microphone (main.py drops its audio before anything,
    the wake word included), the window (gui/lock_screen covers all of it:
    typing, buttons, settings, the plugin manager), and the things the
    assistant would say to the room by itself (routines wait - an opening
    briefing is not for whoever happens to sit down).
    Not held: requests from the phone. They arrive through the owner's own
    linked account, and somebody away from the computer has no face to show.

THE WAY BACK IN
    A camera breaks, a face changes, the light is wrong: the owner must never
    be locked out of what they pay for. The lock screen offers "unlock another
    way": the licence key this computer is signed in with, compared here in
    constant time and never logged. Wrong keys are slowed down. Without a saved
    licence (the open-source edition) there is no such way, so a holder that
    locks at start should check fallback_available() before it does.
    A hold with fallback=False (a short scan the user just asked for) shows no
    such offer: it ends by itself.

    It is a lock against people at the keyboard, not against a program running
    as this user, which can do anything this one can.

THE INTERFACE FOR HOLDERS
    A plugin is handed the interface with a tool call; a lock taken at start
    comes before any. main.py attaches it here once it exists (attach), with
    a test for "can something be said now" (can_speak), and holders wait for it
    with interface().
"""
from __future__ import annotations

import hmac
import threading
import time
from typing import Callable, Optional

_lock = threading.RLock()
_holds: dict[str, dict] = {}            # owner -> {"title", "line", "values", "tone", "fallback", "n"}
_order = [0]                            # holds taken so far: the newest is shown
_screen: dict[str, Callable] = {}       # the window's callbacks (bind_screen)
_on_release: list[Callable[[], None]] = []
_on_duress: list[Callable[[], None]] = []
_ui = None
_ui_ready = threading.Event()
_can_speak: Callable[[], bool] = lambda: False
_speak_fn: Optional[Callable[[str], None]] = None

# Wrong licence keys: a pause after a few, growing, so guessing is slow.
_FREE_TRIES = 5
_PAUSE_FIRST = 30.0
_PAUSE_MOST = 300.0
_tries = {"wrong": 0, "until": 0.0}

TONES = ("idle", "busy", "ok", "bad")


# ── holding ──────────────────────────────────────────────────────────────────

def hold(owner: str, title: str = "", line: str = "", fallback: bool = True,
         persist: bool = True, high_alert: bool = False,
         strict_hours: bool = False, reason: str = "hold") -> None:
    """Take the lock for `owner` (again: only updates its texts)."""
    owner = str(owner or "").strip()
    if not owner:
        raise ValueError("a hold needs an owner")
    with _lock:
        _holds[owner] = {"title": str(title or ""), "line": str(line or ""), "values": {},
                         "tone": "idle", "fallback": bool(fallback), "n": _order[0]}
        _order[0] += 1
    if persist:
        try:
            from core import lock_seal
            lock_seal.seal_locked(
                holder=owner,
                reason=reason,
                title=str(title or ""),
                line=str(line or ""),
                fallback=bool(fallback),
                high_alert=bool(high_alert),
                strict_hours=bool(strict_hours),
            )
        except Exception as e:
            print(f"[Lock] seal persist warning: {type(e).__name__}: {e}", flush=True)
    print(f"[Lock] held by {owner}", flush=True)
    _paint()


def release(owner: str) -> bool:
    """Let go; True when it was holding. The last one out unlocks.
    Sealed face_lock holds can only be released once lock_seal is unlocked
    for that holder (prevents rogue/accidental in-process bypasses).
    """
    owner = str(owner or "")
    if owner == "face_lock":
        try:
            from core import lock_seal
            st = lock_seal.check_startup_lock()
            if st.get("locked") and ("face_lock" in (st.get("holders") or {})):
                print("[Lock] REFUSED unsealed release of face_lock", flush=True)
                return False
        except Exception as e:
            print(f"[Lock] seal check error on release (failing closed): {e}", flush=True)
            return False
    else:
        try:
            from core import lock_seal
            lock_seal.seal_unlocked(authorized_by=f"release:{owner}", remove_holder=owner)
        except Exception:
            pass
    with _lock:
        was = _holds.pop(owner, None) is not None
        free = not _holds
    if was:
        print(f"[Lock] released by {owner}", flush=True)
        if free:
            _unlocked()
        else:
            _paint()
    return was


def restore_from_seal() -> dict:
    """Restore any persisted/sealed lock state on startup (fail-closed)."""
    try:
        from core import lock_seal
        st = lock_seal.check_startup_lock()
    except Exception as e:
        print(f"[Lock] restore_from_seal error: {type(e).__name__}: {e}", flush=True)
        return {"locked": False, "tampered": False, "tamper_reasons": [], "holders": {}}

    if not st.get("locked"):
        return st

    holders = st.get("holders") or {
        "face_lock": {
            "title": "Face Lock — Security Restored",
            "line": "Session was locked before restart. Present your face or enter your PIN.",
            "fallback": True,
        }
    }
    with _lock:
        for owner, meta in holders.items():
            title = str((meta or {}).get("title") or "Security Lock")
            line = str((meta or {}).get("line") or "Authorization required to resume.")
            if st.get("tampered"):
                title = "SECURITY LOCKDOWN — Tamper Detected"
                line = "Lock state or code was tampered with. Verify owner face or enter PIN."
            _holds[str(owner)] = {
                "title": title,
                "line": line,
                "values": {},
                "tone": "bad" if st.get("tampered") else "idle",
                "fallback": bool((meta or {}).get("fallback", True)),
                "n": _order[0],
            }
            _order[0] += 1
    print(
        f"[Lock] RESTORED sealed lock (holders={', '.join(holders)}, tampered={st.get('tampered')})",
        flush=True,
    )
    _paint()
    return st


def held() -> bool:
    with _lock:
        return bool(_holds)


def holds(owner: str) -> bool:
    """Is `owner` holding it (a licence key may have let go for everyone)."""
    with _lock:
        return str(owner or "") in _holds


def holder() -> Optional[str]:
    """The newest holder - the one the lock screen shows."""
    with _lock:
        if not _holds:
            return None
        return max(_holds, key=lambda o: _holds[o]["n"])


def show(owner: str, title: Optional[str] = None, line: Optional[str] = None,
         tone: Optional[str] = None, values: Optional[dict] = None) -> None:
    """Change what the lock screen says while `owner` holds it. `tone` is one
    of TONES (its colour); `values` fill the {placeholders} of title and line."""
    with _lock:
        h = _holds.get(str(owner or ""))
        if h is None:
            return
        if title is not None:
            h["title"] = str(title)
        if line is not None:
            h["line"] = str(line)
        if tone is not None:
            h["tone"] = tone if tone in TONES else "idle"
        if values is not None:
            h["values"] = {str(k): str(v) for k, v in dict(values).items()}
        top = owner == holder()
    if top:
        _paint()


def frame(owner: str, jpeg: bytes) -> None:
    """A picture for the lock screen (the newest holder's only)."""
    if not jpeg or owner != holder():
        return
    cb = _screen.get("frame")
    if cb is not None:
        try:
            cb(bytes(jpeg))
        except Exception:
            pass


def on_release(fn: Callable[[], None]) -> None:
    """Called (on the releasing thread) each time the last holder lets go."""
    with _lock:
        _on_release.append(fn)


def on_duress(fn: Callable[[], None]) -> None:
    """Called silently (on a daemon thread) when the emergency duress PIN is entered."""
    with _lock:
        if fn not in _on_duress:
            _on_duress.append(fn)


def _unlocked() -> None:
    cb = _screen.get("hide")
    if cb is not None:
        try:
            cb()
        except Exception:
            pass
    with _lock:
        fns = list(_on_release)
    for fn in fns:
        try:
            fn()
        except Exception as e:
            print(f"[Lock] after unlock: {type(e).__name__}: {e}")


def _state() -> Optional[dict]:
    with _lock:
        top = holder()
        if top is None:
            return None
        h = dict(_holds[top])
        h["values"] = dict(h.get("values") or {})
    h["owner"] = top
    h["fallback"] = bool(h.get("fallback")) and fallback_available()
    return h


def _paint() -> None:
    state = _state()
    if state is None:
        return
    cb = _screen.get("show")
    if cb is not None:
        try:
            cb(state)
        except Exception:
            pass


# ── the window ───────────────────────────────────────────────────────────────

def bind_screen(show: Callable[[dict], None], hide: Callable[[], None],
                frame: Callable[[bytes], None]) -> None:
    """The window's lock screen: show(state) / hide() / frame(jpeg). They are
    called from any thread - the window turns them into its own signals."""
    with _lock:
        _screen.update(show=show, hide=hide, frame=frame)
    _paint()


# ── the way back in ──────────────────────────────────────────────────────────

# Jarvis has no licence key. "Unlock another way" takes the user's own PIN
# instead, set in the window's settings (set_pin). Only a salted PBKDF2 hash is
# kept (config `lock_pin`): the PIN itself is never written anywhere. The same
# pause after wrong tries as for a licence key (_tries) keeps it from being
# guessed at the lock screen.
_PIN_ROUNDS = 200_000


def _pin_hash(pin: str, salt: bytes) -> str:
    import hashlib
    return hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, _PIN_ROUNDS).hex()


def _saved_pin() -> dict:
    try:
        from memory.config_manager import load_api_keys
        v = load_api_keys().get("lock_pin")
        return v if isinstance(v, dict) and v.get("hash") and v.get("salt") else {}
    except Exception:
        return {}


def has_pin() -> bool:
    return bool(_saved_pin())


def pin_problem(pin: str) -> str:
    """"" when `pin` can be used, else why not (in English, for the caller)."""
    pin = str(pin or "").strip()
    if len(pin) < 4:
        return "at least 4 characters"
    if len(set(pin)) == 1:
        return "not one character repeated"
    return ""


def set_pin(pin: str, current: str = "") -> bool:
    """Save a new PIN. When one is set already, `current` must be it."""
    import os
    from memory.config_manager import update_config
    pin = str(pin or "").strip()
    if pin_problem(pin):
        return False
    saved = _saved_pin()
    if saved and not _pin_matches(current, saved):
        return False
    salt = os.urandom(16)
    update_config(lock_pin={"salt": salt.hex(), "hash": _pin_hash(pin, salt)})
    return True


def _saved_duress_pin() -> dict:
    try:
        from memory.config_manager import load_api_keys
        v = load_api_keys().get("duress_pin")
        return v if isinstance(v, dict) and v.get("hash") and v.get("salt") else {}
    except Exception:
        return {}


def has_duress_pin() -> bool:
    return bool(_saved_duress_pin())


def set_duress_pin(pin: str) -> bool:
    """Save a silent emergency duress PIN (must differ from normal lock PIN)."""
    import os
    from memory.config_manager import update_config
    pin = str(pin or "").strip()
    if pin_problem(pin):
        return False
    normal = _saved_pin()
    if normal and _pin_matches(pin, normal):
        return False
    salt = os.urandom(16)
    update_config(duress_pin={"salt": salt.hex(), "hash": _pin_hash(pin, salt)})
    return True


def clear_duress_pin() -> None:
    from memory.config_manager import update_config
    update_config(duress_pin={})


def _pin_matches(typed: str, saved: dict) -> bool:
    try:
        got = _pin_hash(str(typed or "").strip(), bytes.fromhex(saved["salt"]))
    except Exception:
        return False
    return hmac.compare_digest(got, str(saved.get("hash") or ""))


def _saved_licence() -> str:
    """Kept for the name: Jarvis has no licence key."""
    return ""


def fallback_name() -> str:
    """What "unlock another way" takes here, in words a plugin can say
    (Torvis has no such call and says "licence key")."""
    return "unlock PIN"


def fallback_available() -> bool:
    """A PIN is set, so "unlock another way" can be offered."""
    return has_pin()


def wait_seconds() -> int:
    """How long before another licence key may be tried (0: now).
    Checks both in-memory timer and persistent lock_seal wall-clock timer
    so restarting AuraOS never resets brute-force cooldowns.
    """
    with _lock:
        mem_wait = max(0, int(round(_tries["until"] - time.monotonic())))
    try:
        from core import lock_seal
        seal_wait = int(lock_seal.remaining_lockout_s())
    except Exception:
        seal_wait = 0
    return max(mem_wait, seal_wait)


def unlock_with_licence(typed: str) -> tuple[bool, int]:
    """(unlocked, seconds to wait). The right PIN (or silent duress PIN) releases
    every hold. If the duress PIN matches, silent duress callbacks fire in the
    background without showing any alarm on screen."""
    rem = wait_seconds()
    if rem:
        return False, rem
    raw = str(typed or "").strip()
    saved = _saved_pin()
    duress = _saved_duress_pin()
    is_duress = bool(duress) and bool(raw) and _pin_matches(raw, duress)
    ok = is_duress or (bool(saved) and bool(raw) and _pin_matches(raw, saved))
    owners: list = []
    duress_cbs: list = []
    with _lock:
        if not ok:
            _tries["wrong"] += 1
            over = _tries["wrong"] - _FREE_TRIES
            if over >= 0:
                _tries["until"] = time.monotonic() + min(_PAUSE_MOST, _PAUSE_FIRST * (2 ** over))
        else:
            _tries.update(wrong=0, until=0.0)
            owners = list(_holds)
            _holds.clear()
            if is_duress:
                duress_cbs = list(_on_duress)
    if not ok:
        try:
            from core import lock_seal
            lock_seal.record_failed_attempt("pin")
        except Exception:
            pass
        print("[Lock] a PIN that does not match", flush=True)
        return False, wait_seconds()
    try:
        from core import lock_seal
        lock_seal.reset_attempts()
        lock_seal.seal_unlocked(authorized_by="duress_pin" if is_duress else "owner_pin")
    except Exception as e:
        print(f"[Lock] seal unlock warning: {type(e).__name__}: {e}", flush=True)
    print(f"[Lock] unlocked with {'duress ' if is_duress else ''}PIN (held by {', '.join(owners) or 'nobody'})", flush=True)
    if owners:
        _unlocked()
        speak("PIN accepted. Security lock disengaged. Welcome back.")
    if is_duress and duress_cbs:
        for cb in duress_cbs:
            threading.Thread(target=cb, daemon=True, name="duress-alert").start()
    return True, 0


# ── the interface, for holders ───────────────────────────────────────────────

def attach(ui, can_speak: Optional[Callable[[], bool]] = None,
           speak: Optional[Callable[[str], None]] = None) -> None:
    """main.py: the interface exists (request_announce, write_log, ...)."""
    global _ui, _can_speak, _speak_fn
    _ui = ui
    if can_speak is not None:
        _can_speak = can_speak
    if speak is not None:
        _speak_fn = speak
    _ui_ready.set()


def speak(instruction: str) -> None:
    """Ask JARVIS to speak a short status line (used on lock / unlock)."""
    fn = _speak_fn
    if fn is not None and can_speak():
        try:
            fn(str(instruction))
            return
        except Exception:
            pass
    ui = _ui
    if ui is not None:
        try:
            ui.write_log(f"SYS: {instruction}")
        except Exception:
            pass


def interface(timeout: Optional[float] = None):
    """The interface once attached (waits up to `timeout`), or None."""
    _ui_ready.wait(timeout)
    return _ui


def can_speak() -> bool:
    try:
        return bool(_can_speak())
    except Exception:
        return False


def _reset_for_tests() -> None:
    global _ui, _can_speak
    with _lock:
        _holds.clear()
        _screen.clear()
        _on_release.clear()
        _on_duress.clear()
        _tries.update(wrong=0, until=0.0)
    _ui = None
    _can_speak = lambda: False
    _ui_ready.clear()
