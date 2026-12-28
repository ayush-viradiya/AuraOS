"""
plugins/screen_agent.py — Smart, Skydive-grade UIA-first autonomous desktop operator.

Key intelligence layers:
    1. Instant local pre-launch/focus when a goal starts with "open <App> and ...".
    2. Per-Monitor DPI v2 + Windows UI Automation (`pywinauto`) control scanner:
       - Reads up to 140 real controls sorted top-to-bottom, left-to-right.
       - Separates `DISPLAY / READABLE TEXT` (so values like "Display is 42" are
         always front and center, never buried under window buttons).
    3. Explicit chain-of-thought (`thought` field) before every action so the
       planner checks what changed on screen and reasons about the next step.
    4. Real Before -> After State Diff after every action:
       - Reports `CHANGED` (new/changed text or window title) vs `NO_VISIBLE_CHANGE`.
    5. Loop / stuck detector:
       - Detects repeated ineffective actions and injects recovery hints
         (try UIA invoke fallback, keyboard shortcut, or scrolling).
    6. Fast `click_ids` batching (e.g., Calculator 1 2 + 3 0 = in one turn).
    7. Strict focus guard so AuraOS NEVER types into its own chat window.
    8. Hard safety (`core.pilot_rules`): blocks banking/UPI/password apps,
       pauses on risky/secret controls, redacts text, and verifies numeric claims
       in `done` summaries against actual live screen text.
    9. Press Escape anytime (or call action='stop') to abort instantaneously.
"""
from __future__ import annotations

import ctypes
import io
import os
import re
import sys
import threading
import time
from typing import Any

from core import aura_pointer, gemini, outcome, pilot_rules, windows_sense

PLUGIN = {
    "name": "screen_agent",
    "description": (
        "Smart, accurate, Skydive-grade autonomous desktop operator powered by "
        "Windows UI Automation, live state verification, chain-of-thought planning, "
        "and Aura's glowing visual pointer. Reads real buttons/fields and display "
        "text, verifies every click/type changed the screen, recovers from stuck "
        "loops, prevents typing into AuraOS itself, and blocks sensitive apps. "
        "Actions: run, stop."
    ),
    "tier": "core",
    "brief": "Smart UIA-first autonomous desktop operator with verification & recovery.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: run (default), stop",
            },
            "goal": {
                "type": "STRING",
                "description": "The full task to accomplish on the laptop",
            },
            "max_steps": {
                "type": "INTEGER",
                "description": "Maximum observe-act steps (default 12, max 15)",
            },
        },
        "required": ["goal"],
    },
}

_STOP_LOCK = threading.Lock()
_ACTIVE = {"running": False, "goal": ""}
_TASKBAR_SUFFIX_RE = re.compile(r"\s*-\s*\d+\s+running\s+windows?\s*$", re.I)


def is_running() -> bool:
    """Thread-safe check used by Follow-Through & callers to prevent concurrent operators."""
    with _STOP_LOCK:
        return bool(_ACTIVE["running"])


def current_goal() -> str:
    """Return the active Aura Operator goal, or empty string when idle."""
    with _STOP_LOCK:
        return str(_ACTIVE["goal"] or "") if _ACTIVE["running"] else ""


def _normalize_window_query(name: str) -> str:
    """Strip Windows taskbar suffixes like ' - 1 running window'."""
    return _TASKBAR_SUFFIX_RE.sub("", str(name or "").strip()).strip()


def _is_valid_window(hwnd: int) -> bool:
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        import win32gui
        return bool(win32gui.IsWindow(hwnd))
    except Exception:
        return False
_INTERACTIVE_TYPES = {
    "Button", "Edit", "ComboBox", "MenuItem", "TabItem", "ListItem",
    "Hyperlink", "CheckBox", "RadioButton", "Document", "Text", "SpinBox",
}
_OWN_TITLE_HINTS = ("aura os", "auraos", "j.a.r.v.i.s", "jarvis")
_EXTERNAL_APP_SUFFIXES = (
    " - visual studio code",
    " - cursor",
    " - google chrome",
    " - microsoft edge",
    " - mozilla firefox",
    " - brave",
    " - notepad",
    " - file explorer",
    " - windows terminal",
    " - powershell",
    " - command prompt",
    " - github",
)
_LEADING_APP_RE = re.compile(
    r"^\s*(?:please\s+)?(?:open|launch|start|switch\s+to|focus|go\s+to)\s+"
    r"([A-Za-z][A-Za-z0-9 .+_-]{1,30}?)"
    r"(?:\s+(?:and|then|to|aur|phir)\b|,|$)",
    re.I,
)
_WINDOW_CHROME_NAMES = frozenset({
    "minimize", "maximize", "restore", "close", "system",
    "minimize calculator", "maximize calculator", "close calculator",
})


def _ensure_dpi_aware() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # Per-monitor v2
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _extract_leading_app(goal: str) -> str:
    """Extract an obvious target app name from goals like 'open Calculator and add 12 and 30'."""
    m = _LEADING_APP_RE.match(str(goal or ""))
    if not m:
        return ""
    app = m.group(1).strip(" .,:;")
    if not app or app.lower() in ("it", "this", "that", "app", "window", "screen", "the"):
        return ""
    return app


def _is_own_window(title: str, pid: int = 0) -> bool:
    if pid and pid == os.getpid():
        return True
    low = (title or "").strip().lower()
    if not low:
        return False
    # Never misclassify VS Code / Chrome / Explorer windows whose open project
    # or folder happens to be named "AuraOS" or "JARVIS" as our own HUD window!
    if any(low.endswith(sfx) for sfx in _EXTERNAL_APP_SUFFIXES):
        return False
    return any(h in low for h in _OWN_TITLE_HINTS)


def _foreground_info() -> tuple[int, str, int]:
    """Return (hwnd, title, pid) of the current Windows foreground window."""
    if sys.platform != "win32":
        return 0, "", 0
    try:
        import win32gui
        import win32process
        hwnd = int(win32gui.GetForegroundWindow() or 0)
        if not hwnd:
            return 0, "", 0
        title = str(win32gui.GetWindowText(hwnd) or "")
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        return hwnd, title, int(pid or 0)
    except Exception:
        return 0, "", 0


def _list_open_windows(max_items: int = 20) -> list[tuple[int, str]]:
    """Return all visible non-AuraOS top-level windows so we never re-open running apps."""
    if sys.platform != "win32":
        return []
    out: list[tuple[int, str]] = []
    seen: set[str] = set()
    try:
        import win32gui
        import win32process

        def _enum(hwnd, _):
            if len(out) >= max_items:
                return
            if not win32gui.IsWindowVisible(hwnd):
                return
            title = str(win32gui.GetWindowText(hwnd) or "").strip()
            if not title or title.lower() in ("program manager", "microsoft text input application"):
                return
            try:
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
            except Exception:
                pid = 0
            if _is_own_window(title, pid):
                return
            key = title.lower()
            if key not in seen:
                seen.add(key)
                out.append((int(hwnd), title[:80]))

        win32gui.EnumWindows(_enum, None)
    except Exception:
        return []
    return out


def _get_cursor_pos() -> tuple[int, int] | None:
    if sys.platform != "win32":
        return None
    try:
        class _PT(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
        pt = _PT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
        return int(pt.x), int(pt.y)
    except Exception:
        return None


def _user_moved_mouse(expected_pos: tuple[int, int] | None, threshold_px: int = 90) -> bool:
    """Skydive-style takeover guard: abort if the user grabs the mouse (>90px drift)."""
    if expected_pos is None:
        return False
    cur = _get_cursor_pos()
    if cur is None:
        return False
    dx = cur[0] - expected_pos[0]
    dy = cur[1] - expected_pos[1]
    return (dx * dx + dy * dy) > (threshold_px * threshold_px)


def _find_window(name: str) -> tuple[int, str]:
    """Find best visible top-level window matching `name` (never matching AuraOS)."""
    if sys.platform != "win32" or not name:
        return 0, ""
    cleaned = _normalize_window_query(name)
    needle = windows_sense.canonical_app_name(cleaned).lower()
    aliases = {needle, cleaned.lower()}
    if "calculator" in needle:
        aliases.update(("calculator", "calc"))
    elif "visual studio code" in needle:
        aliases.update(("visual studio code", "vscode", "code"))
    elif "google chrome" in needle:
        aliases.update(("google chrome", "chrome"))
    elif "microsoft edge" in needle:
        aliases.update(("microsoft edge", "edge"))

    matches: list[tuple[int, int, str]] = []
    try:
        import win32gui
        import win32process

        def _enum(hwnd, _):
            if not win32gui.IsWindowVisible(hwnd):
                return
            title = str(win32gui.GetWindowText(hwnd) or "").strip()
            if not title:
                return
            try:
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
            except Exception:
                pid = 0
            if _is_own_window(title, pid):
                return
            tl = title.lower()
            best = 0
            for a in aliases:
                if not a:
                    continue
                if a == tl:
                    best = max(best, 100)
                elif tl.endswith(f"- {a}") or tl.endswith(f"– {a}") or tl.endswith(f"— {a}"):
                    best = max(best, 85)
                elif a in tl:
                    best = max(best, 60)
            if best:
                matches.append((best, hwnd, title))

        win32gui.EnumWindows(_enum, None)
    except Exception:
        return 0, ""
    if not matches:
        return 0, ""
    matches.sort(key=lambda x: x[0], reverse=True)
    return matches[0][1], matches[0][2]


def _focus_window(hwnd: int) -> bool:
    """Reliably bring `hwnd` to the foreground using AttachThreadInput + Alt fallback."""
    if sys.platform != "win32" or not hwnd or not _is_valid_window(hwnd):
        return False
    cur_hwnd, _, _ = _foreground_info()
    if cur_hwnd == hwnd:
        return True
    try:
        import win32con
        import win32gui
        import win32process

        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        else:
            win32gui.ShowWindow(hwnd, win32con.SW_SHOW)

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        cur_tid = int(kernel32.GetCurrentThreadId())
        fg_tid = int(win32process.GetWindowThreadProcessId(cur_hwnd)[0]) if cur_hwnd else 0
        target_tid = int(win32process.GetWindowThreadProcessId(hwnd)[0])
        attached_fg = False
        attached_target = False
        try:
            if fg_tid and fg_tid != cur_tid:
                attached_fg = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
            if target_tid and target_tid not in (cur_tid, fg_tid):
                attached_target = bool(user32.AttachThreadInput(cur_tid, target_tid, True))
            win32gui.BringWindowToTop(hwnd)
            win32gui.SetForegroundWindow(hwnd)
        except Exception:
            pass
        finally:
            if attached_target:
                user32.AttachThreadInput(cur_tid, target_tid, False)
            if attached_fg:
                user32.AttachThreadInput(cur_tid, fg_tid, False)

        time.sleep(0.18)
        now_hwnd, _, _ = _foreground_info()
        if now_hwnd == hwnd:
            return True

        # Fallback: brief Alt tap to satisfy Windows foreground lock, then retry once.
        try:
            user32.keybd_event(0x12, 0, 0, 0)  # VK_MENU down
            win32gui.BringWindowToTop(hwnd)
            win32gui.SetForegroundWindow(hwnd)
            user32.keybd_event(0x12, 0, 2, 0)  # VK_MENU up
        except Exception:
            pass
        time.sleep(0.14)
        now_hwnd, _, _ = _foreground_info()
        return now_hwnd == hwnd
    except Exception:
        return False


def _ensure_target_focused(target_hwnd: int, target_title: str = "") -> tuple[bool, str]:
    """Safety gate before sending hotkeys/text: refuse if wrong window or AuraOS has focus."""
    cur_hwnd, cur_title, cur_pid = _foreground_info()
    if _is_own_window(cur_title, cur_pid):
        return False, cur_title
    if not target_hwnd:
        return True, cur_title
    if cur_hwnd == target_hwnd:
        return True, cur_title
    if _focus_window(target_hwnd):
        now_hwnd, now_title, now_pid = _foreground_info()
        if not _is_own_window(now_title, now_pid) and now_hwnd == target_hwnd:
            return True, now_title
        return False, now_title
    _, after_title, _ = _foreground_info()
    return False, after_title


def _scan_uia_elements(hwnd: int, max_items: int = 140) -> tuple[list[dict[str, Any]], str]:
    """Read real accessible controls sorted visually (top-to-bottom, left-to-right)."""
    raw_items: list[dict[str, Any]] = []
    text_chunks: list[str] = []
    if sys.platform != "win32" or not hwnd:
        return raw_items, ""
    try:
        from pywinauto import Desktop
        win = Desktop(backend="uia").window(handle=hwnd)
        descendants = win.descendants()
    except Exception:
        return raw_items, ""

    seen_centers: set[tuple[int, int, str]] = set()
    for ctrl in descendants:
        try:
            ctype = str(ctrl.element_info.control_type or "")
            if ctype not in _INTERACTIVE_TYPES:
                continue
            if not ctrl.is_visible():
                continue
            rect = ctrl.rectangle()
            w = rect.right - rect.left
            h = rect.bottom - rect.top
            if w < 6 or h < 6 or w > 3840 or h > 2160:
                continue
            name = str(ctrl.element_info.name or "").strip()
            auto_id = str(getattr(ctrl.element_info, "automation_id", "") or "").strip()
            label = name or auto_id
            if not label:
                continue
            safe_label = pilot_rules.mask_screen_text(label[:120])
            cx = int((rect.left + rect.right) // 2)
            cy = int((rect.top + rect.bottom) // 2)
            key = (cx // 8, cy // 8, safe_label.lower())
            if key in seen_centers:
                continue
            seen_centers.add(key)

            # Skip redundant window-chrome buttons if they just add clutter
            is_chrome = safe_label.lower() in _WINDOW_CHROME_NAMES
            raw_items.append({
                "type": ctype,
                "name": safe_label,
                "auto_id": auto_id,
                "cx": cx,
                "cy": cy,
                "rect": (rect.left, rect.top, rect.right, rect.bottom),
                "is_chrome": is_chrome,
                "_ctrl": ctrl,
            })
            if ctype in ("Text", "Edit", "Document") and not is_chrome:
                text_chunks.append(safe_label)
        except Exception:
            continue

    # Drop chrome buttons only when we have plenty of real app controls.
    non_chrome = [x for x in raw_items if not x["is_chrome"]]
    chosen = non_chrome if len(non_chrome) >= 4 else raw_items

    # Visual reading order: top-to-bottom (row bucket 16px), then left-to-right.
    chosen.sort(key=lambda e: (e["rect"][1] // 16, e["rect"][0]))
    chosen = chosen[:max_items]
    for idx, item in enumerate(chosen, start=1):
        item["id"] = idx
        item.pop("is_chrome", None)

    # Deduplicate readable text preserving order.
    dedup_text: list[str] = []
    seen_t: set[str] = set()
    for t in text_chunks:
        tl = t.lower()
        if tl not in seen_t:
            seen_t.add(tl)
            dedup_text.append(t)

    return chosen, "\n".join(dedup_text[:25])


def _format_elements(elements: list[dict[str, Any]]) -> str:
    if not elements:
        return "(no accessible UIA controls found — use screenshot coordinates)"
    lines = []
    for e in elements:
        tag = f" id={e['auto_id']}" if e.get("auto_id") and e["auto_id"] != e["name"] else ""
        lines.append(f"#{e['id']} [{e['type']}] \"{e['name']}\"{tag}")
    return "\n".join(lines)


def _state_diff(before_title: str, before_text: str, after_title: str, after_text: str) -> str:
    """Summarize observable UI change between two snapshots."""
    changes: list[str] = []
    if (before_title or "") != (after_title or ""):
        changes.append(f'window: "{before_title}" -> "{after_title}"')
    b_lines = {ln.strip() for ln in (before_text or "").splitlines() if ln.strip()}
    a_lines = [ln.strip() for ln in (after_text or "").splitlines() if ln.strip()]
    added = [ln for ln in a_lines if ln not in b_lines]
    if added:
        changes.append("new_text: " + " | ".join(added[:4]))
    if changes:
        return "CHANGED (" + "; ".join(changes) + ")"
    return "NO_VISIBLE_CHANGE"


def _capture_pil_and_size():
    from actions.screen_processor import _capture_screen
    from PIL import Image

    raw = _capture_screen()
    if raw is None:
        return None, 0, 0
    if isinstance(raw, tuple):
        raw = raw[0]
    if isinstance(raw, (bytes, bytearray)):
        img = Image.open(io.BytesIO(raw)).convert("RGB")
    else:
        img = raw.convert("RGB")
    # Downscale large captures to max 1024px wide for 2-3x faster vision planning
    # while keeping UI labels crisp and readable (click coords come from UIA!).
    if img.width > 1024:
        new_h = int(round(img.height * (1024.0 / img.width)))
        img = img.resize((1024, max(1, new_h)), Image.Resampling.BILINEAR)
    sw, sh = aura_pointer._screen_size()
    return img, sw, sh


def _to_px(val, extent: int) -> int:
    try:
        n = float(val)
    except Exception:
        return extent // 2
    n = max(0.0, min(1000.0, n))
    return int(round((n / 1000.0) * extent))


def _is_sensitive_label(text: str) -> bool:
    return pilot_rules.is_risky_action(text) or pilot_rules.is_secret_field(text)


def _resolve_control_by_name(name: str, elements: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Resolve a control by exact/case-insensitive name, automation_id, '#id', or 6-tier matcher."""
    raw = str(name or "").strip()
    if not raw:
        return None
    # Allow "#5" or "5"
    num_match = re.fullmatch(r"#?(\d+)", raw)
    if num_match:
        eid = int(num_match.group(1))
        for e in elements:
            if e.get("id") == eid:
                return e
    # Try our 6-tier app-update-proof deterministic matcher first (unique match only).
    try:
        from core import control_matcher
        el, _tier, reason = control_matcher.find_control(elements, label=raw, auto_id=raw)
        if el is not None and reason == "unique":
            return el
    except Exception:
        pass
    low = raw.lower()
    # Exact name match first
    for e in elements:
        if e["name"].lower() == low:
            return e
    # Exact automation_id match
    for e in elements:
        if (e.get("auto_id") or "").lower() == low:
            return e
    # Prefer Button exact-word/symbol match (helps Calculator '5' -> 'Five', '+' -> 'Plus')
    _calc_map = {
        "0": "zero", "1": "one", "2": "two", "3": "three", "4": "four",
        "5": "five", "6": "six", "7": "seven", "8": "eight", "9": "nine",
        "+": "plus", "-": "minus", "*": "multiply by", "x": "multiply by",
        "/": "divide by", "=": "equals", "enter": "equals", "c": "clear",
        ".": "decimal separator",
    }
    mapped = _calc_map.get(low)
    if mapped:
        for e in elements:
            if e["name"].lower() == mapped or mapped in e["name"].lower():
                return e
    # Substring match as last resort
    for e in elements:
        if low in e["name"].lower():
            return e
    return None
def _click_element(elem: dict[str, Any], button: str, duration: float, player=None) -> bool:
    label = str(elem.get("name") or "control")[:42]
    return bool(aura_pointer.click(elem["cx"], elem["cy"], button=button, label=label, duration=duration, player=player))


def _invoke_element_fallback(elem: dict[str, Any]) -> bool:
    """Fallback when a coordinate click had no effect on a UIA control."""
    ctrl = elem.get("_ctrl")
    if ctrl is None:
        return False
    try:
        ctrl.invoke()
        return True
    except Exception:
        try:
            ctrl.set_focus()
            ctrl.click_input()
            return True
        except Exception:
            return False


def _launch_or_focus_app(app_name: str, player=None) -> tuple[int, str]:
    hwnd, title = _find_window(app_name)
    if not hwnd:
        from actions.open_app import open_app as _open_app
        _open_app({"app_name": app_name}, player=player)
        for _ in range(14):
            time.sleep(0.25)
            hwnd, title = _find_window(app_name)
            if hwnd:
                break
    if hwnd:
        _focus_window(hwnd)
    return hwnd, title


def _run_goal(goal: str, max_steps: int, player=None) -> None:
    _ensure_dpi_aware()
    aura_pointer.reset_abort()
    history: list[str] = []
    used_controls: list[str] = []
    observed_all: list[str] = []
    last_sig = ""
    repeat_count = 0
    last_pointer_pos: tuple[int, int] | None = None
    target_hwnd = 0
    target_title = ""
    cached_scan: tuple[int, list[dict[str, Any]], str] | None = None
    taskbar_apps = windows_sense.list_taskbar_apps()
    taskbar_block = ", ".join(taskbar_apps) if taskbar_apps else "(unavailable)"

    with _STOP_LOCK:
        _ACTIVE["running"] = True
        _ACTIVE["goal"] = goal

    try:
        if player:
            player.write_log(f"Aura Operator started: {goal}")
        aura_pointer.label(f"Planning: {goal[:32]}", player=player)

        # Smart local pre-launch: saves an entire LLM round-trip when goal names the app.
        lead_app = _extract_leading_app(goal)
        if lead_app and not pilot_rules.is_blocked_app(lead_app):
            hwnd, title = _launch_or_focus_app(lead_app, player=player)
            if hwnd:
                target_hwnd, target_title = hwnd, title
                history.append(f"[0] pre-launch focused '{title}'")
                if player:
                    player.write_log(f"Aura Operator: focused {title}")

        for step in range(1, max_steps + 1):
            if aura_pointer.is_aborted():
                if player:
                    player.write_log("Aura Operator aborted by user (Escape/Stop).")
                break
            if _user_moved_mouse(last_pointer_pos):
                if player:
                    player.write_log("Aura Operator paused: you moved the mouse (human takeover).")
                break

            open_wins = _list_open_windows()
            open_wins_block = (
                "\n".join(f'- "{t}"' for _, t in open_wins)
                if open_wins else "(none detected)"
            )

            fg_hwnd, fg_title, fg_pid = _foreground_info()
            if target_hwnd and not _is_valid_window(target_hwnd):
                target_hwnd, target_title = 0, ""
            if not target_hwnd:
                if fg_hwnd and not _is_own_window(fg_title, fg_pid):
                    target_hwnd, target_title = fg_hwnd, fg_title
            elif fg_hwnd != target_hwnd:
                _focus_window(target_hwnd)

            if target_title and pilot_rules.is_blocked_app(target_title):
                if player:
                    player.write_log(f"Aura Operator blocked inside protected app: {target_title}")
                break

            if cached_scan is not None and cached_scan[0] == target_hwnd:
                elements, screen_text = cached_scan[1], cached_scan[2]
                cached_scan = None
            else:
                elements, screen_text = _scan_uia_elements(target_hwnd) if target_hwnd else ([], "")
            by_id = {e["id"]: e for e in elements}
            if screen_text:
                observed_all.append(screen_text)

            img, sw, sh = _capture_pil_and_size()
            if img is None:
                if player:
                    player.write_log("Aura Operator: screen capture failed.")
                break

            elem_block = _format_elements(elements)
            hist_block = "\n".join(history[-8:]) if history else "(none yet)"
            win_desc = f'"{target_title}"' if target_title else "(no target app focused yet — call open_app first!)"
            display_block = screen_text if screen_text else "(none readable)"
            stuck_note = (
                "\nWARNING: The last action repeated with NO VISIBLE CHANGE. "
                "Do NOT repeat it — choose a DIFFERENT control, use `hotkey`, or scroll.\n"
                if repeat_count >= 2 else ""
            )

            focus_status = "ALREADY FOCUSED — ACT IMMEDIATELY!" if (target_hwnd and _foreground_info()[0] == target_hwnd) else "NOT FOCUSED YET"
            context_playbook = windows_sense.build_context_playbook(
                goal,
                target_title,
                [t for _, t in open_wins],
            )
            muscle_hint = ""
            try:
                from core import pilot_memory
                muscle_hint = pilot_memory.hint_for(target_title or lead_app or "", goal)
            except Exception:
                muscle_hint = ""
            prompt = (
                "You are Aura, a fast, intelligent Skydive-style Windows desktop autopilot.\n"
                f"GOAL: {goal}\n"
                f"STEP: {step}/{max_steps}\n"
                f"OPEN WINDOWS RIGHT NOW:\n{open_wins_block}\n"
                f"TASKBAR APPS: {taskbar_block}\n\n"
                f"ACTIVE TARGET WINDOW: {win_desc} [{focus_status}]\n"
                f"DISPLAY / READABLE TEXT:\n{display_block}\n\n"
                f"REAL UI ELEMENTS (exact bounding boxes known, sorted top-to-bottom):\n{elem_block}\n\n"
                f"RECENT ACTIONS & VERIFIED DIFFS:\n{hist_block}\n"
                f"{stuck_note}\n"
                f"{context_playbook}\n"
                + (f"\n{muscle_hint}\n" if muscle_hint else "")
                + "\n"
                "Return ONLY ONE JSON object:\n"
                '{"thought":"...","action":"switch_window","app_name":"Notepad","label":"Switch to Notepad"}\n'
                '{"thought":"...","action":"open_app","app_name":"Calculator","label":"Open Calculator"}\n'
                '{"thought":"...","action":"click_names","names":["One","Two","Plus","Five","Equals"],"label":"Calculate 12+5"}\n'
                '{"thought":"...","action":"click","name":"Equals","button":"left","label":"Click Equals"}\n'
                '{"thought":"...","action":"type","name":"Text Editor","text":"Thank you note...","press_enter":false,"label":"Write note"}\n'
                '{"thought":"...","action":"hotkey","keys":["ctrl","n"],"label":"New tab/file"}\n'
                '{"thought":"...","action":"scroll","clicks":-5,"label":"Scroll down"}\n'
                '{"thought":"...","action":"wait","seconds":0.6,"label":"Waiting"}\n'
                '{"thought":"...","action":"done","summary":"Exact verified result observed on screen"}\n'
            )

            # Adaptive routing: FAST model for crisp UIA-grounded steps (~3x faster),
            # auto-escalate to SMART when stuck or no UIA controls are available.
            plan_tier = gemini.FAST if (elements and repeat_count == 0) else gemini.SMART
            plan = gemini.as_json([img, prompt], tier=plan_tier)
            if aura_pointer.is_aborted():
                if player:
                    player.write_log("Aura Operator aborted by user.")
                break
            if not isinstance(plan, dict):
                if player:
                    player.write_log(f"Aura Operator [{step}]: no valid plan returned.")
                break

            act = str(plan.get("action") or "").strip().lower()
            lbl = str(plan.get("label") or act).strip()[:48]
            thought = str(plan.get("thought") or "").strip()[:140]
            reason = str(plan.get("reason") or "").strip()

            # Track repetition to detect stuck loops (include app_name/name/names!).
            sig = (
                f"{act}:{plan.get('app_name')}:{plan.get('name')}:"
                f"{plan.get('id')}:{plan.get('ids')}:{plan.get('names')}:"
                f"{plan.get('text')}:{plan.get('keys')}"
            )
            if sig == last_sig:
                repeat_count += 1
            else:
                last_sig = sig
                repeat_count = 0

            if _is_sensitive_label(f"{lbl} {reason}"):
                if player:
                    player.write_log(f"Aura Operator paused before sensitive action: {lbl}")
                history.append(f"[{step}] PAUSED before sensitive step: {lbl}")
                break

            if act == "done":
                summary = str(plan.get("summary") or "Goal completed.")
                combined_obs = "\n".join(observed_all) + "\n" + screen_text
                missing = pilot_rules.unproved_numbers(summary, combined_obs)
                if missing and step < max_steps and elements:
                    history.append(
                        f"[{step}] REJECTED premature done: numbers {missing} not observed in live UI text yet."
                    )
                    if player:
                        player.write_log(f"Aura Operator [{step}/{max_steps}]: verifying {missing} on screen...")
                    continue
                aura_pointer.label("Done!", player=player)
                try:
                    from core import pilot_memory
                    pilot_memory.record_win(target_title or lead_app or "desktop", goal, used_controls, step)
                except Exception:
                    pass
                time.sleep(0.35)
                if player:
                    player.write_log(f"Aura Operator finished: {summary}")
                break

            if act in ("click", "click_names", "hotkey", "switch_window", "open_app"):
                step_tag = f"{act}:{plan.get('name') or plan.get('app_name') or plan.get('names') or plan.get('keys') or lbl}"
                if len(used_controls) < 12:
                    used_controls.append(step_tag[:96])

            before_title, before_text = target_title, screen_text

            if act == "open_app":
                app_name = str(plan.get("app_name") or "").strip()
                if not app_name:
                    history.append(f"[{step}] open_app missing app_name")
                    continue
                if pilot_rules.is_blocked_app(app_name):
                    if player:
                        player.write_log(f"Aura Operator blocked protected app: {app_name}")
                    break
                hwnd, title = _launch_or_focus_app(app_name, player=player)
                if hwnd:
                    target_hwnd, target_title = hwnd, title
                    history.append(f"[{step}] open_app '{app_name}' -> focused '{title}'")
                else:
                    history.append(f"[{step}] open_app '{app_name}' -> window not found yet")
                if player:
                    player.write_log(f"Aura Operator [{step}/{max_steps}]: {lbl}")
                time.sleep(0.3)

            elif act in ("focus_app", "switch_window"):
                app_name = str(plan.get("app_name") or "").strip()
                hwnd, title = _find_window(app_name)
                if hwnd and _focus_window(hwnd):
                    target_hwnd, target_title = hwnd, title
                    history.append(f"[{step}] switch_window FOCUSED: '{title}'")
                    if player:
                        player.write_log(f"Aura Operator [{step}/{max_steps}]: {lbl} | FOCUSED: {title}")
                else:
                    _, cur_title, _ = _foreground_info()
                    repeat_count += 1
                    reason_msg = (
                        f"window '{app_name}' not found (try open_app)"
                        if not hwnd
                        else f"failed to steal focus for '{title}' (still on '{cur_title}')"
                    )
                    history.append(f"[{step}] switch_window FOCUS_FAILED: {reason_msg}")
                    if player:
                        player.write_log(f"Aura Operator [{step}/{max_steps}]: {lbl} | FOCUS_FAILED: {reason_msg}")
                time.sleep(0.22)

            elif act in ("click_ids", "click_names"):
                raw_targets = plan.get("names") if act == "click_names" else (plan.get("ids") or plan.get("names") or [])
                if target_hwnd:
                    ok_f, cur_t = _ensure_target_focused(target_hwnd, target_title)
                    if not ok_f:
                        repeat_count += 1
                        msg = f"REFUSED: expected '{target_title}' but '{cur_t}' has focus"
                        history.append(f"[{step}] {act} {msg}")
                        if player:
                            player.write_log(f"Aura Operator [{step}/{max_steps}]: {lbl} | {msg}")
                        continue
                clicked = []
                missed = []
                for raw_t in (raw_targets or []):
                    if aura_pointer.is_aborted():
                        break
                    elem = _resolve_control_by_name(str(raw_t), elements)
                    if not elem:
                        missed.append(str(raw_t))
                        continue
                    if _is_sensitive_label(elem["name"]):
                        if player:
                            player.write_log(f"Aura Operator paused before sensitive control: {elem['name']}")
                        break
                    _click_element(elem, "left", 0.10, player=player)
                    clicked.append(elem["name"])
                    time.sleep(0.06)
                if not clicked:
                    repeat_count += 2
                    err = (
                        f"FAILED: 0 controls matched for {list(raw_targets or [])} (missed={missed}). "
                        "Use click_names with exact button labels OR use `type`/`hotkey`!"
                    )
                    history.append(f"[{step}] {act} -> {err}")
                    if player:
                        player.write_log(f"Aura Operator [{step}/{max_steps}]: {lbl} | {err}")
                    continue
                time.sleep(0.18)
                last_pointer_pos = _get_cursor_pos()
                _, after_title, _ = _foreground_info()
                after_elems, after_text = _scan_uia_elements(target_hwnd) if target_hwnd else ([], "")
                cached_scan = (target_hwnd, after_elems, after_text)
                diff = _state_diff(before_title, before_text, after_title, after_text)
                history.append(f"[{step}] {act} {clicked} (missed={missed}) -> {diff}")
                if player:
                    player.write_log(f"Aura Operator [{step}/{max_steps}]: {lbl} ({len(clicked)} clicks) | {diff}")

            elif act in ("click", "double_click", "right_click"):
                btn = str(plan.get("button") or ("double" if act == "double_click" else "right" if act == "right_click" else "left"))
                clicked_elem = None
                if plan.get("id") is not None and int(plan.get("id") or 0) in by_id:
                    clicked_elem = by_id[int(plan["id"])]
                elif plan.get("name"):
                    clicked_elem = _resolve_control_by_name(str(plan.get("name")), elements)
                if clicked_elem is not None:
                    if _is_sensitive_label(clicked_elem["name"]):
                        if player:
                            player.write_log(f"Aura Operator paused before sensitive control: {clicked_elem['name']}")
                        break
                    if target_hwnd:
                        _focus_window(target_hwnd)
                    _click_element(clicked_elem, btn, 0.25, player=player)
                else:
                    px, py = _to_px(plan.get("x"), sw), _to_px(plan.get("y"), sh)
                    aura_pointer.click(px, py, button=btn, label=lbl, duration=0.30, player=player)
                last_pointer_pos = _get_cursor_pos()

                time.sleep(0.30)
                _, after_title, _ = _foreground_info()
                _, after_text = _scan_uia_elements(target_hwnd) if target_hwnd else ([], "")
                diff = _state_diff(before_title, before_text, after_title, after_text)

                # Smart fallback: if clicking a real UIA control produced zero change, invoke() it directly.
                if diff == "NO_VISIBLE_CHANGE" and clicked_elem is not None and btn == "left":
                    if _invoke_element_fallback(clicked_elem):
                        time.sleep(0.28)
                        _, after_title, _ = _foreground_info()
                        _, after_text = _scan_uia_elements(target_hwnd) if target_hwnd else ([], "")
                        diff = _state_diff(before_title, before_text, after_title, after_text) + " (via UIA invoke)"

                label_log = f"#{clicked_elem['id']} '{clicked_elem['name']}'" if clicked_elem else f"'{lbl}'"
                history.append(f"[{step}] {act} {label_log} -> {diff}")
                if player:
                    player.write_log(f"Aura Operator [{step}/{max_steps}]: {lbl} | {diff}")

            elif act == "type":
                text = str(plan.get("text") or "")
                press_enter = bool(plan.get("press_enter", False))
                ok_f, cur_t = _ensure_target_focused(target_hwnd, target_title)
                if not ok_f:
                    repeat_count += 1
                    _, _, cur_p = _foreground_info()
                    if _is_own_window(cur_t, cur_p):
                        history.append(f"[{step}] type REFUSED: AuraOS window has focus (prevented chat leak)")
                        if player:
                            player.write_log("Aura Operator refused to type into AuraOS's own window.")
                    else:
                        msg = f"REFUSED: expected '{target_title}' but '{cur_t}' has focus"
                        history.append(f"[{step}] type {msg}")
                        if player:
                            player.write_log(f"Aura Operator [{step}/{max_steps}]: {lbl} | {msg}")
                    continue
                elem = None
                if plan.get("id") is not None and int(plan.get("id") or 0) in by_id:
                    elem = by_id[int(plan["id"])]
                elif plan.get("name"):
                    elem = _resolve_control_by_name(str(plan.get("name")), elements)
                if elem:
                    if pilot_rules.is_secret_field(elem["name"]):
                        if player:
                            player.write_log(f"Aura Operator refused to type into secret field: {elem['name']}")
                        break
                    _click_element(elem, "left", 0.22, player=player)
                    time.sleep(0.12)
                aura_pointer.type_text(text, label=lbl, interval=0.02, press_enter=press_enter, player=player)
                last_pointer_pos = _get_cursor_pos()
                time.sleep(0.32)
                _, after_title, _ = _foreground_info()
                _, after_text = _scan_uia_elements(target_hwnd) if target_hwnd else ([], "")
                diff = _state_diff(before_title, before_text, after_title, after_text)
                safe_typed = pilot_rules.sanitize_step_for_log(text[:30])
                history.append(f"[{step}] type '{safe_typed}' enter={press_enter} -> {diff}")
                if player:
                    player.write_log(f"Aura Operator [{step}/{max_steps}]: {lbl} | {diff}")

            elif act == "hotkey":
                ok_f, cur_t = _ensure_target_focused(target_hwnd, target_title)
                if not ok_f:
                    repeat_count += 1
                    _, _, cur_p = _foreground_info()
                    if _is_own_window(cur_t, cur_p):
                        history.append(f"[{step}] hotkey REFUSED: AuraOS window has focus")
                    else:
                        msg = f"REFUSED: expected '{target_title}' but '{cur_t}' has focus"
                        history.append(f"[{step}] hotkey {msg}")
                        if player:
                            player.write_log(f"Aura Operator [{step}/{max_steps}]: {lbl} | {msg}")
                    continue
                keys = [str(k).lower() for k in (plan.get("keys") or []) if k]
                if keys:
                    aura_pointer.hotkey(*keys, label=lbl, player=player)
                    time.sleep(0.32)
                    _, after_title, _ = _foreground_info()
                    _, after_text = _scan_uia_elements(target_hwnd) if target_hwnd else ([], "")
                    diff = _state_diff(before_title, before_text, after_title, after_text)
                    history.append(f"[{step}] hotkey {keys} -> {diff}")
                    if player:
                        player.write_log(f"Aura Operator [{step}/{max_steps}]: {lbl} | {diff}")

            elif act == "scroll":
                clicks = int(plan.get("clicks") or -4)
                px = _to_px(plan["x"], sw) if plan.get("x") is not None else None
                py = _to_px(plan["y"], sh) if plan.get("y") is not None else None
                aura_pointer.scroll(clicks, x=px, y=py, label=lbl, player=player)
                history.append(f"[{step}] scroll {clicks}")
                time.sleep(0.3)

            elif act == "wait":
                secs = max(0.2, min(4.0, float(plan.get("seconds") or 0.8)))
                aura_pointer.label(lbl or f"Waiting {secs:.1f}s", player=player)
                time.sleep(secs)
                history.append(f"[{step}] wait {secs:.1f}s")
            else:
                history.append(f"[{step}] unknown action: {act} ({thought})")
                break
        else:
            if player:
                player.write_log(f"Aura Operator reached max steps ({max_steps}) for: {goal}")
    except Exception as e:
        if player:
            try:
                player.write_log(f"Aura Operator error: {e}")
            except Exception:
                pass
    finally:
        aura_pointer.hide(player=player)
        with _STOP_LOCK:
            _ACTIVE["running"] = False
            _ACTIVE["goal"] = ""


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "run").strip().lower()
        if action in ("stop", "cancel", "abort"):
            aura_pointer.abort()
            return outcome.done("screen_agent", status="aborted")

        goal = str(params.get("goal") or "").strip()
        if not goal:
            return outcome.ask("screen_agent", "what you want Aura's pointer to do on screen")
        if pilot_rules.is_blocked_app(goal):
            return outcome.failed(
                "screen_agent",
                "Autonomous control is blocked for banking, payment, crypto, password manager, and authenticator apps.",
            )

        max_steps = max(1, min(20, int(params.get("max_steps") or 16)))
        with _STOP_LOCK:
            if _ACTIVE["running"]:
                busy_goal = str(_ACTIVE["goal"] or "")
                return outcome.done(
                    "screen_agent",
                    status="already_running",
                    current_goal=busy_goal,
                    message=(
                        f"Aura Operator is already running a task ('{busy_goal[:80]}'). "
                        "Wait for it to finish or call action='stop' first."
                    ),
                )
            _ACTIVE["running"] = True
            _ACTIVE["goal"] = goal

        try:
            threading.Thread(
                target=_run_goal,
                args=(goal, max_steps, player),
                daemon=True,
                name="aura-screen-operator",
            ).start()
        except Exception as spawn_err:
            with _STOP_LOCK:
                _ACTIVE["running"] = False
                _ACTIVE["goal"] = ""
            raise spawn_err
        return outcome.started("screen_agent", goal=goal, max_steps=max_steps, mode="uia_verified", pointer=True)
    except Exception as e:
        return outcome.failed("screen_agent", str(e))
