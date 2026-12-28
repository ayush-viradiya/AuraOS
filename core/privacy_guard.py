"""Explicit minimize and restore actions. Never send sensitive window titles to tools."""
from __future__ import annotations

import sys
import threading
import time
from typing import Any

DEFAULT_SENSITIVE_KEYWORDS = (
    "whatsapp", "gmail", "outlook", "mail", "bank", "banking", "razorpay",
    "stripe", "password", "bitwarden", "1password", "keepass", "vault",
    "telegram", "signal", "secret", ".env", "api_keys", "incognito", "inprivate",
)

_LOCK = threading.RLock()
_STATE: dict[str, Any] = {
    "hidden_hwnds": {},       # hwnd -> (process ID, thread ID, window class)
    "active": False,
    "last_action": "",
}


def is_sensitive_title(title: str, keywords: tuple[str, ...] = DEFAULT_SENSITIVE_KEYWORDS) -> bool:
    low = str(title or "").strip().lower()
    if not low:
        return False
    return any(k in low for k in keywords)


def _list_visible_windows() -> list[tuple[int, str]]:
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    out: list[tuple[int, str]] = []

    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _lparam):
        handle = wintypes.HWND(hwnd)
        if user32.IsWindowVisible(handle) and not user32.IsIconic(handle):
            length = user32.GetWindowTextLengthW(handle)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(handle, buf, length + 1)
                title = buf.value.strip()
                if title:
                    out.append((int(hwnd), title))
        return True

    if not user32.EnumWindows(EnumWindowsProc(_cb), 0):
        raise OSError("Cannot enumerate windows")
    return out


def _window_identity(hwnd):
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    pid = wintypes.DWORD()
    handle = wintypes.HWND(hwnd)
    tid = u.GetWindowThreadProcessId(handle, ctypes.byref(pid))
    cls = ctypes.create_unicode_buffer(256)
    if tid and pid.value and u.GetClassNameW(handle, cls, len(cls)):
        return pid.value, tid, cls.value
    return None


def _minimized(hwnd):
    import ctypes
    return bool(ctypes.windll.user32.IsIconic(ctypes.c_void_p(hwnd)))


def _change(hwnd, minimize):
    import ctypes
    # ShowWindow's return value describes the *previous* visibility.
    ctypes.windll.user32.ShowWindow(ctypes.c_void_p(hwnd), 6 if minimize else 9)
    return _minimized(hwnd) == minimize


def hide_sensitive_windows(dry_run: bool = False) -> dict[str, Any]:
    """A preview only counts candidates. Never add preview windows to the restore set."""
    with _LOCK:
        matches = {hwnd for hwnd, title in _list_visible_windows() if is_sensitive_title(title)}
        if dry_run:
            return dict(dry_run=True, would_hide=len(matches), hidden_count=0, failed_count=0)
        hidden = _STATE["hidden_hwnds"]
        count = 0
        for hwnd in matches:
            try:
                key = _window_identity(hwnd)
                if key and not _minimized(hwnd) and _change(hwnd, True):
                    hidden[hwnd] = key
                    count += 1
            except OSError:
                continue
        _STATE["active"] = bool(hidden)
        _STATE["last_action"] = f"hid {count} window(s) at {time.strftime('%H:%M:%S')}"
        return dict(dry_run=False, hidden_count=count, failed_count=len(matches) - count)


def restore_hidden_windows(dry_run: bool = False) -> dict[str, Any]:
    """Skip closed, replaced and manually restored windows. Keep failures for retry."""
    with _LOCK:
        hidden = _STATE["hidden_hwnds"]
        count = skipped = failed = 0
        for hwnd, key in list(hidden.items()):
            try:
                if _window_identity(hwnd) != key or not _minimized(hwnd):
                    skipped += 1
                elif dry_run or _change(hwnd, False):
                    count += 1
                else:
                    failed += 1
                    continue
            except OSError:
                failed += 1
                continue
            if not dry_run:
                del hidden[hwnd]
        if dry_run:
            return dict(dry_run=True, would_restore=count, restored_count=0,
                        skipped_count=skipped, failed_count=failed)
        _STATE["active"] = bool(hidden)
        _STATE["last_action"] = f"restored {count} window(s) at {time.strftime('%H:%M:%S')}"
        return dict(dry_run=False, restored_count=count, skipped_count=skipped, failed_count=failed)


def healthy() -> bool:
    """Check Win32 accessibility without changing window state or collecting titles."""
    if sys.platform != "win32":
        return False
    import ctypes
    with _LOCK:
        return bool(ctypes.windll.user32.GetDesktopWindow()) and all(
            _window_identity(hwnd) == key and _minimized(hwnd)
            for hwnd, key in _STATE["hidden_hwnds"].items()
        )


def status() -> dict[str, Any]:
    with _LOCK:
        return {
            "active": bool(_STATE["active"]),
            "hidden_count": len(_STATE["hidden_hwnds"]),
            "last_action": _STATE["last_action"],
        }
