"""
core/situation.py — what is going on right now that the model cannot see:
a line or two said with every request (at its end, with the time:
providers/engine_pipeline._time_hint), never kept in the history.

    register(name, fn)    fn() -> str ("" when there is nothing to say)
    unregister(name)
    lines()               what every source says now

    host(name, label, fn)     something covering the screen shows panels itself:
                              fn(kind, **options) -> True when it showed one
    unhost(name)
    show_panel(kind, **o)     the label of the host that showed it, "" when none did

WHY
    A plugin can put something on the screen the model knows nothing about.
    The Holo Desk fills the screen with the camera picture and panels: asked
    "what am I holding?", the model looked at the computer's own screen
    (the screen agent, under the desk) and said nothing was held (live,
    2026-10-28). Told "the Holo Desk is open; held: Weather", it asks the desk.

Any plugin may use it. A source that fails or is slow says nothing: each line
is cut to LINE characters, and a source is asked only while registered.

PANELS ON WHAT COVERS THE SCREEN (host / show_panel)
    The Holo Desk covers the HUD. Asked "open the weather panel" with it open,
    the model reached the HUD's own panel (live_panels, always in its tools)
    and the panel opened UNDER the desk, unseen (live, 2026-10-28). Telling the
    model was not enough; now a plugin that shows a panel asks show_panel
    first, and whatever covers the screen shows it there.
"""
from __future__ import annotations

import threading
from typing import Callable

LINE = 600

_lock = threading.Lock()
_sources: dict[str, Callable[[], str]] = {}


def register(name: str, fn: Callable[[], str]) -> None:
    with _lock:
        _sources[str(name)] = fn


def unregister(name: str) -> None:
    with _lock:
        _sources.pop(str(name), None)


_hosts: dict[str, tuple[str, Callable[..., bool]]] = {}


def host(name: str, label: str, fn: Callable[..., bool]) -> None:
    with _lock:
        _hosts[str(name)] = (str(label), fn)


def unhost(name: str) -> None:
    with _lock:
        _hosts.pop(str(name), None)


def show_panel(kind: str, **options) -> str:
    """Show a panel of `kind` on what covers the screen, if anything does and
    takes that kind: its label ("Holo Desk"), else ""."""
    with _lock:
        hosts = list(_hosts.items())
    for name, (label, fn) in hosts:
        try:
            if fn(str(kind), **options):
                return label
        except Exception as e:
            print(f"[Situation] {name} could not show {kind}: {type(e).__name__}: {e}")
    return ""


def _live_desktop_snapshot() -> str:
    """Fast (<5 ms, 3s-cached) situational snapshot: foreground window, battery, clipboard, WhatsApp watch."""
    import time as _t
    now = _t.monotonic()
    cached = getattr(_live_desktop_snapshot, "_cache", None)
    if cached and (now - cached[0]) < 3.0:
        return cached[1]

    parts: list[str] = []
    try:
        import ctypes
        u32 = ctypes.windll.user32
        hwnd = u32.GetForegroundWindow()
        if hwnd:
            from core import behavior_guard, privacy_guard
            # Count sampled focus changes without keeping window titles.
            behavior_guard.guard().record_window_title(str(hwnd))
            length = u32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                u32.GetWindowTextW(hwnd, buf, length + 1)
                title = ("[private]" if privacy_guard.is_sensitive_title(buf.value)
                         else " ".join(buf.value.split())[:70])
                if title:
                    parts.append(f"Active window: {title}")
                # Feed friendly app-name transitions ONLY (never window titles!) into Dream Engine.
                if not privacy_guard.is_sensitive_title(buf.value):
                    try:
                        import psutil
                        import win32process
                        from core import dream_engine, windows_sense
                        _, pid = win32process.GetWindowThreadProcessId(hwnd)
                        raw_exe = psutil.Process(pid).name()
                        clean_app = windows_sense.canonical_app_name(
                            raw_exe[:-4] if raw_exe.lower().endswith(".exe") else raw_exe
                        )
                        prev_app = getattr(_live_desktop_snapshot, "_last_app", "")
                        if clean_app and prev_app and clean_app != prev_app:
                            dream_engine.record_transition(prev_app, clean_app)
                        if clean_app:
                            _live_desktop_snapshot._last_app = clean_app
                    except Exception:
                        pass
    except Exception:
        pass

    try:
        import psutil
        bat = psutil.sensors_battery()
        if bat is not None:
            parts.append(f"Battery: {bat.percent}% ({'charging' if bat.power_plugged else 'on battery'})")
    except Exception:
        pass

    try:
        from plugins import whatsapp as _wa
        st = getattr(_wa, "_WATCH_STATE", {})
        if st.get("running"):
            ls = st.get("last_urgent_sender") or st.get("last_sender") or "none"
            parts.append(f"WhatsApp Watch: ON (auto_reply={bool(st.get('auto_reply'))}, last_sender={ls})")
    except Exception:
        pass

    line = " | ".join(parts)
    _live_desktop_snapshot._cache = (now, line)
    return line


def lines() -> list[str]:
    with _lock:
        fns = list(_sources.items())
    out = []
    snap = _live_desktop_snapshot()
    if snap:
        out.append(snap[:LINE])
    for name, fn in fns:
        try:
            text = " ".join(str(fn() or "").split())
        except Exception as e:
            print(f"[Situation] {name}: {type(e).__name__}: {e}")
            continue
        if text:
            out.append(text[:LINE])
    return out
