"""
core/workspace_map.py — Permission-scoped, session-aware Workspace Map for Aura OS.

Keeps a lightweight live snapshot of:
- Active window (title + HWND, auto-invalidates stale UI targets on focus change)
- Open browser tabs (from Chrome Bridge if connected)
- Last created/referenced artifact file
- Last observed UI target (with age; invalidated if window changed or >30s old)
- Connected Android phone foreground app

Users can inspect or clear this context anytime.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Optional

_LOCK = threading.Lock()
_TARGET_TTL_S = 30.0
_STATE: dict[str, Any] = {
    "last_hwnd": 0,
    "last_window": "",
    "last_target": None,   # {"label": ..., "hwnd": ..., "at": ...}
    "last_file": None,     # {"path": ..., "at": ...}
    "updated_at": 0.0,
}


def _foreground_window() -> tuple[int, str]:
    try:
        import ctypes
        u32 = ctypes.windll.user32
        hwnd = int(u32.GetForegroundWindow() or 0)
        if not hwnd:
            return 0, ""
        n = int(u32.GetWindowTextLengthW(hwnd) or 0)
        if n <= 0:
            return hwnd, ""
        buf = ctypes.create_unicode_buffer(n + 1)
        u32.GetWindowTextW(hwnd, buf, n + 1)
        return hwnd, " ".join(buf.value.split())[:90]
    except Exception:
        return 0, ""


def _sync_focus() -> tuple[int, str]:
    hwnd, title = _foreground_window()
    now = time.monotonic()
    with _LOCK:
        if hwnd and _STATE["last_hwnd"] and hwnd != _STATE["last_hwnd"]:
            # Focus changed -> invalidate stale target immediately.
            _STATE["last_target"] = None
        if hwnd:
            _STATE["last_hwnd"] = hwnd
            _STATE["last_window"] = title
            _STATE["updated_at"] = now
    return hwnd, title


def record_target(label: str, hwnd: Optional[int] = None) -> None:
    cur_hwnd, _ = _foreground_window()
    with _LOCK:
        _STATE["last_target"] = {
            "label": str(label or "").strip()[:80],
            "hwnd": cur_hwnd if hwnd is None else int(hwnd),
            "at": time.monotonic(),
        }


def record_file(path: str) -> None:
    p = str(path or "").strip()
    if not p:
        return
    with _LOCK:
        _STATE["last_file"] = {"path": p, "at": time.monotonic()}


def clear() -> None:
    with _LOCK:
        _STATE["last_target"] = None
        _STATE["last_file"] = None
        _STATE["last_hwnd"] = 0
        _STATE["last_window"] = ""
        _STATE["updated_at"] = 0.0


def snapshot(include_browser: bool = True, include_phone: bool = True) -> dict[str, Any]:
    now = time.monotonic()
    hwnd, title = _sync_focus()

    with _LOCK:
        tgt = _STATE["last_target"]
        if tgt and ((now - tgt["at"]) > _TARGET_TTL_S or (hwnd and tgt.get("hwnd") and tgt["hwnd"] != hwnd)):
            tgt = None
            _STATE["last_target"] = None
        last_file = dict(_STATE["last_file"]) if _STATE["last_file"] else None

    out: dict[str, Any] = {
        "active_window": title or "",
        "active_hwnd": hwnd,
        "last_target": (
            {"label": tgt["label"], "age_s": round(now - tgt["at"], 1)} if tgt else None
        ),
        "last_file": (
            {"path": last_file["path"], "age_s": round(now - last_file["at"], 1)} if last_file else None
        ),
        "browser_tabs": [],
        "phone_app": "",
    }

    if include_browser:
        try:
            from core import chrome_bridge
            resp = chrome_bridge.request("list_tabs", timeout=2.0)
            if isinstance(resp, dict) and isinstance(resp.get("tabs"), list):
                out["browser_tabs"] = [
                    {"id": t.get("id"), "title": str(t.get("title") or "")[:60], "active": bool(t.get("active"))}
                    for t in resp["tabs"][:8]
                ]
        except Exception:
            pass

    if include_phone:
        try:
            from core import android_bridge
            if android_bridge.pick_device():
                st = android_bridge.get_status()
                if st.get("connected"):
                    out["phone_app"] = str(st.get("foreground_app") or "")
        except Exception:
            pass

    return out


def situation_line() -> str:
    """Fast compact line for `core.situation` (zero blocking network/ADB calls)."""
    now = time.monotonic()
    with _LOCK:
        parts = []
        if _STATE["last_target"] and (now - _STATE["last_target"]["at"]) <= _TARGET_TTL_S:
            parts.append(f"Last target: {_STATE['last_target']['label']}")
        if _STATE["last_file"] and (now - _STATE["last_file"]["at"]) <= 600.0:
            from pathlib import Path
            parts.append(f"Last file: {Path(_STATE['last_file']['path']).name}")
    return " | ".join(parts)
