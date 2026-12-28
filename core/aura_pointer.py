"""
core/aura_pointer.py — Thread-safe autonomous pointer controller for Aura OS.

Drives BOTH:
1. Aura's glowing on-screen visual pointer overlay (`gui/aura_cursor.py`), via
   the thread-safe `player.update_aura_pointer(...)` signal on JarvisUI.
2. Real OS mouse/keyboard input (`pyautogui` / Win32 `ctypes` fallback),
   moving smoothly along human-like cubic ease-in-out Bezier curves.

Instant abort: pressing Escape anytime (or calling `abort()`) immediately
halts the pointer glide or loop so the user stays in full control.
"""
from __future__ import annotations

import math
import platform
import random
import threading
import time
from typing import Optional, Tuple

_SYSTEM = platform.system()
_abort_event = threading.Event()
_lock = threading.Lock()
_bound_player = None
_last_pos: Tuple[int, int] = (960, 540)


def bind_player(player) -> None:
    """Bind the default JarvisUI player for visual pointer updates."""
    global _bound_player
    _bound_player = player


def _resolve_player(player=None):
    return player if player is not None else _bound_player


def _emit(payload: dict, player=None) -> None:
    p = _resolve_player(player)
    if p is None:
        return
    fn = getattr(p, "update_aura_pointer", None)
    if callable(fn):
        try:
            fn(payload)
        except Exception:
            pass


def reset_abort() -> None:
    _abort_event.clear()


def abort() -> None:
    _abort_event.set()
    _emit({"op": "hide"})


def _escape_pressed() -> bool:
    if _SYSTEM != "Windows":
        return False
    try:
        import ctypes

        # VK_ESCAPE = 0x1B; high bit means currently pressed.
        return bool(ctypes.windll.user32.GetAsyncKeyState(0x1B) & 0x8000)
    except Exception:
        return False


def is_aborted() -> bool:
    if _abort_event.is_set():
        return True
    if _escape_pressed():
        _abort_event.set()
        _emit({"op": "hide"})
        return True
    return False


def _screen_size() -> Tuple[int, int]:
    try:
        import ctypes

        if _SYSTEM == "Windows":
            u32 = ctypes.windll.user32
            return int(u32.GetSystemMetrics(0)), int(u32.GetSystemMetrics(1))
    except Exception:
        pass
    try:
        import pyautogui

        sz = pyautogui.size()
        return int(sz.width), int(sz.height)
    except Exception:
        return 1920, 1080


def get_cursor_pos() -> Tuple[int, int]:
    if _SYSTEM == "Windows":
        try:
            import ctypes

            class _POINT(ctypes.Structure):
                _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

            pt = _POINT()
            if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
                return int(pt.x), int(pt.y)
        except Exception:
            pass
    try:
        import pyautogui

        p = pyautogui.position()
        return int(p.x), int(p.y)
    except Exception:
        return _last_pos


def _set_os_cursor(x: int, y: int) -> None:
    if _SYSTEM == "Windows":
        try:
            import ctypes

            ctypes.windll.user32.SetCursorPos(int(x), int(y))
            return
        except Exception:
            pass
    try:
        import pyautogui

        pyautogui.moveTo(int(x), int(y), _pause=False)
    except Exception:
        pass


def _cubic_bezier(p0, p1, p2, p3, t: float) -> Tuple[float, float]:
    mt = 1.0 - t
    x = mt**3 * p0[0] + 3 * mt**2 * t * p1[0] + 3 * mt * t**2 * p2[0] + t**3 * p3[0]
    y = mt**3 * p0[1] + 3 * mt**2 * t * p1[1] + 3 * mt * t**2 * p2[1] + t**3 * p3[1]
    return x, y


def _ease_in_out_cubic(t: float) -> float:
    return 4 * t**3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def smooth_move(
    x: int,
    y: int,
    label: str = "",
    duration: float = 0.45,
    move_os_cursor: bool = True,
    player=None,
) -> bool:
    """Glide Aura's pointer smoothly along a human-like curve to (x, y).
    Returns False if aborted by Escape/abort()."""
    global _last_pos
    tx, ty = int(x), int(y)
    sx, sy = get_cursor_pos()

    dist = math.hypot(tx - sx, ty - sy)
    if dist < 4:
        if move_os_cursor:
            _set_os_cursor(tx, ty)
        _emit({"op": "move", "x": tx, "y": ty, "label": label, "physical": True}, player)
        _last_pos = (tx, ty)
        return not is_aborted()

    # Scale duration slightly by distance so short hops stay snappy.
    eff_dur = max(0.16, min(1.0, float(duration) * (0.55 + dist / 1800.0)))
    steps = max(12, min(48, int(eff_dur * 60)))

    # Subtle human arc perpendicular to travel vector.
    dx, dy = tx - sx, ty - sy
    nx, ny = -dy / dist, dx / dist
    arc = min(90.0, dist * 0.14) * random.choice([-1.0, 1.0])
    c1 = (sx + dx * 0.30 + nx * arc * 0.8, sy + dy * 0.30 + ny * arc * 0.8)
    c2 = (sx + dx * 0.72 + nx * arc * 0.35, sy + dy * 0.72 + ny * arc * 0.35)

    start = time.monotonic()
    with _lock:
        for i in range(1, steps + 1):
            if is_aborted():
                return False
            t = _ease_in_out_cubic(i / steps)
            cx, cy = _cubic_bezier((sx, sy), c1, c2, (tx, ty), t)
            ix, iy = int(round(cx)), int(round(cy))
            if move_os_cursor:
                _set_os_cursor(ix, iy)
            _emit({"op": "move", "x": ix, "y": iy, "label": label, "physical": True}, player)
            _last_pos = (ix, iy)
            target_t = start + eff_dur * (i / steps)
            sleep_s = target_t - time.monotonic()
            if sleep_s > 0.001:
                time.sleep(sleep_s)

    if move_os_cursor:
        _set_os_cursor(tx, ty)
    _emit({"op": "move", "x": tx, "y": ty, "label": label, "physical": True}, player)
    _last_pos = (tx, ty)
    return not is_aborted()


def _os_click(button: str = "left", x: Optional[int] = None, y: Optional[int] = None) -> None:
    btn = str(button or "left").strip().lower()
    if x is not None and y is not None:
        _set_os_cursor(int(x), int(y))
    if _SYSTEM == "Windows":
        try:
            import ctypes

            u32 = ctypes.windll.user32
            if btn == "right":
                u32.mouse_event(0x0008, 0, 0, 0, 0)  # RIGHTDOWN
                time.sleep(0.02)
                u32.mouse_event(0x0010, 0, 0, 0, 0)  # RIGHTUP
                return
            if btn == "double":
                for _ in range(2):
                    u32.mouse_event(0x0002, 0, 0, 0, 0)
                    time.sleep(0.015)
                    u32.mouse_event(0x0004, 0, 0, 0, 0)
                    time.sleep(0.06)
                return
            u32.mouse_event(0x0002, 0, 0, 0, 0)  # LEFTDOWN
            time.sleep(0.02)
            u32.mouse_event(0x0004, 0, 0, 0, 0)  # LEFTUP
            return
        except Exception:
            pass
    try:
        import pyautogui

        if btn == "right":
            pyautogui.rightClick(x, y)
        elif btn == "double":
            pyautogui.doubleClick(x, y)
        else:
            pyautogui.click(x, y)
    except Exception:
        pass


def click(
    x: int,
    y: int,
    button: str = "left",
    label: str = "",
    duration: float = 0.42,
    player=None,
) -> bool:
    """Glide smoothly to (x, y), show click ripple, and perform real click."""
    if not smooth_move(x, y, label=label, duration=duration, move_os_cursor=True, player=player):
        return False
    _emit(
        {
            "op": "click",
            "x": int(x),
            "y": int(y),
            "button": str(button or "left").lower(),
            "label": label,
            "physical": True,
        },
        player,
    )
    time.sleep(0.06)
    _os_click(button=button, x=int(x), y=int(y))
    return not is_aborted()


def type_text(
    text: str,
    label: str = "",
    interval: float = 0.025,
    press_enter: bool = False,
    player=None,
) -> bool:
    """Type text smoothly while showing the typing pill on Aura's pointer."""
    if is_aborted():
        return False
    shown_label = label or (f"Typing: {text[:24]}" + ("…" if len(text) > 24 else ""))
    _emit({"op": "type", "label": shown_label}, player)
    try:
        import pyautogui

        pyautogui.FAILSAFE = False
        if text.isascii():
            pyautogui.write(text, interval=max(0.005, float(interval)))
        else:
            import pyperclip

            old = ""
            try:
                old = pyperclip.paste()
            except Exception:
                pass
            pyperclip.copy(text)
            time.sleep(0.04)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.08)
            try:
                pyperclip.copy(old)
            except Exception:
                pass
        if press_enter and not is_aborted():
            time.sleep(0.08)
            pyautogui.press("enter")
        return not is_aborted()
    except Exception as e:
        print(f"[AuraPointer] type_text failed: {e}")
        return False


def hotkey(*keys: str, label: str = "", player=None) -> bool:
    if is_aborted():
        return False
    _emit({"op": "label", "label": label or f"Keys: {'+'.join(keys)}"}, player)
    try:
        import pyautogui

        pyautogui.FAILSAFE = False
        pyautogui.hotkey(*keys)
        return not is_aborted()
    except Exception as e:
        print(f"[AuraPointer] hotkey failed: {e}")
        return False


def scroll(clicks: int, x: Optional[int] = None, y: Optional[int] = None, label: str = "", player=None) -> bool:
    if x is not None and y is not None:
        if not smooth_move(x, y, label=label or "Scrolling", duration=0.35, player=player):
            return False
    else:
        _emit({"op": "label", "label": label or "Scrolling"}, player)
    try:
        import pyautogui

        pyautogui.FAILSAFE = False
        pyautogui.scroll(int(clicks))
        return not is_aborted()
    except Exception as e:
        print(f"[AuraPointer] scroll failed: {e}")
        return False


def drag(
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    label: str = "Dragging",
    duration: float = 0.55,
    player=None,
) -> bool:
    if not smooth_move(x1, y1, label=label, duration=0.35, player=player):
        return False
    try:
        import pyautogui

        pyautogui.FAILSAFE = False
        pyautogui.mouseDown(x1, y1)
        ok = smooth_move(x2, y2, label=label, duration=duration, move_os_cursor=True, player=player)
        pyautogui.mouseUp(x2, y2)
        return ok
    except Exception as e:
        print(f"[AuraPointer] drag failed: {e}")
        return False


def hide(player=None) -> None:
    _emit({"op": "hide"}, player)


def label(text: str, player=None) -> None:
    _emit({"op": "label", "label": str(text or "")}, player)


def find_windows_search_box() -> Optional[Tuple[int, int]]:
    """Locate the Windows 10/11 taskbar Search button/box center in physical px."""
    if _SYSTEM != "Windows":
        return None
    # Try UI Automation first for pixel-exact coordinates.
    try:
        from pywinauto import Desktop

        tb = Desktop(backend="uia").window(class_name="Shell_TrayWnd")
        if tb.exists(timeout=0.6):
            for ctrl in tb.descendants():
                try:
                    name = (ctrl.window_text() or "").strip().lower()
                    aid = ""
                    try:
                        aid = (ctrl.element_info.automation_id or "").lower()
                    except Exception:
                        pass
                    if "search" in aid or name in ("search", "type here to search"):
                        r = ctrl.rectangle()
                        cx = (r.left + r.right) // 2
                        cy = (r.top + r.bottom) // 2
                        if r.width() > 20 and r.height() > 16 and cy > 100:
                            return int(cx), int(cy)
                except Exception:
                    continue
    except Exception:
        pass

    # Fallback: center-left of the Windows 11 taskbar (or classic bottom-left).
    w, h = _screen_size()
    return int(w * 0.42), int(h - 24)
