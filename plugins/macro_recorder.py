"""
plugins/macro_recorder.py — "JARVIS, Watch & Learn" Smart Macro Recorder & Replay.

Watches your mouse clicks, typed text, and keyboard shortcuts (e.g. Ctrl+Shift+N,
Enter, Tab) while you perform a task once, records interactive UIA button names
and fallback coordinates, and replays the exact workflow reliably.
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from pathlib import Path

from core import appidentity, outcome, screenact, screenview

_BASE_DIR = Path(__file__).resolve().parent.parent
_MACROS_DIR = _BASE_DIR / "memory" / "macros"

_INTERACTIVE_ROLES = frozenset({
    "button", "menuitem", "tabitem", "hyperlink", "treeitem",
    "checkbox", "radiobutton", "listitem",
})

# Virtual-key mappings for Windows recording
_SPECIAL_VKS: dict[int, str] = {
    0x08: "backspace",
    0x09: "tab",
    0x0D: "enter",
    0x1B: "esc",
    0x20: "space",
    0x2E: "delete",
    0x71: "f2",
}

PLUGIN = {
    "name": "macro_recorder",
    "description": (
        "Watch & Learn Semantic Macro Recorder: records mouse clicks, typed text, and "
        "keyboard shortcuts while you perform a workflow, saves it by name, and "
        "replays it later — including with variable substitutions (e.g. replace 'AYUSH' with 'SEM3'). "
        "Actions: record, stop, replay, describe, list, delete, status."
    ),
    "tier": "core",
    "brief": "Record and replay smart UI & keyboard macros by name with variable support (record, stop, replay, describe, list, delete, status).",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: record, stop, replay, describe, list, delete, status",
            },
            "name": {
                "type": "STRING",
                "description": "Macro name (e.g. 'daily export', 'create folders').",
            },
            "variables": {
                "type": "OBJECT",
                "description": "Optional key->value text replacements to apply during replay (e.g. {\"AYUSH\": \"SEM3\"}).",
            },
        },
        "required": ["action"],
    },
}

_LOCK = threading.Lock()
_STATE: dict = {
    "recording": False,
    "replaying": False,
    "name": "",
    "steps": [],
    "stop_event": None,
    "thread": None,
}


def _slug(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(name or "").strip().lower()).strip("_")
    return s[:48] or "macro"


def _macro_path(name: str) -> Path:
    return _MACROS_DIR / f"{_slug(name)}.json"


def _save_macro(name: str, steps: list[dict]) -> Path:
    _MACROS_DIR.mkdir(parents=True, exist_ok=True)
    p = _macro_path(name)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"name": name, "steps": steps}, indent=2), encoding="utf-8")
    os.replace(tmp, p)
    return p


def _load_macro(name: str) -> dict | None:
    p = _macro_path(name)
    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _element_at(view, x: int, y: int) -> tuple[str, str]:
    """Find the tightest interactive UIA element containing (x, y)."""
    best_area = 10 ** 9
    best_label = ""
    best_role = ""
    for el in getattr(view, "elements", ()) or ():
        role = str(getattr(el, "role", "") or "").strip()
        if role.lower() not in _INTERACTIVE_ROLES:
            continue
        left, top, w, h = el.rect
        if left <= x <= left + w and top <= y <= top + h:
            area = max(1, w * h)
            name = str(getattr(el, "name", "") or "").strip()
            if name and area < best_area:
                best_area = area
                best_label = name
                best_role = role
    return best_label, best_role


def _vk_char(vk: int, shift: bool) -> str:
    if 0x41 <= vk <= 0x5A:  # A-Z
        ch = chr(vk)
        return ch if shift else ch.lower()
    if 0x30 <= vk <= 0x39:  # 0-9
        shifted = ")!@#$%^&*("
        return shifted[vk - 0x30] if shift else chr(vk)
    punct = {
        0xBD: ("-", "_"),
        0xBB: ("=", "+"),
        0xBE: (".", ">"),
        0xBC: (",", "<"),
        0xBF: ("/", "?"),
        0xDC: ("\\", "|"),
        0xBA: (";", ":"),
        0xDE: ("'", '"'),
    }
    if vk in punct:
        return punct[vk][1 if shift else 0]
    if vk == 0x20:
        return " "
    return ""


def _record_loop(name: str, player, stop_event: threading.Event) -> None:
    if sys.platform != "win32":
        if player:
            player.write_log("MACRO: Recording currently requires Windows.")
        with _LOCK:
            _STATE["recording"] = False
        return

    try:
        import ctypes
        user32 = ctypes.WinDLL("user32")

        class _POINT(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

        prev_down: set[int] = set()
        text_buf: list[str] = []
        last_t = time.monotonic()

        def _flush_text() -> None:
            nonlocal last_t
            if not text_buf:
                return
            txt = "".join(text_buf)
            text_buf.clear()
            now = time.monotonic()
            delay = round(min(2.0, max(0.15, now - last_t)), 2)
            last_t = now
            with _LOCK:
                _STATE["steps"].append({"type": "text", "text": txt, "delay_s": delay})

        watch_vks = (
            [0x01, 0x02]
            + list(range(0x30, 0x3A))
            + list(range(0x41, 0x5B))
            + list(_SPECIAL_VKS.keys())
            + [0xBD, 0xBB, 0xBE, 0xBC, 0xBF, 0xDC, 0xBA, 0xDE]
        )

        own_pids = appidentity.own_pids()

        while not stop_event.is_set():
            ctrl = bool(user32.GetAsyncKeyState(0x11) & 0x8000)
            alt = bool(user32.GetAsyncKeyState(0x12) & 0x8000)
            shift = bool(user32.GetAsyncKeyState(0x10) & 0x8000)

            for vk in watch_vks:
                state = user32.GetAsyncKeyState(vk)
                is_down = bool(state & 0x8000)
                tapped = bool(state & 0x0001)
                was_down = vk in prev_down
                if (is_down and not was_down) or (tapped and not is_down):
                    if is_down:
                        prev_down.add(vk)
                    if vk in (0x01, 0x02):
                        _flush_text()
                        # Ignore clicks on JARVIS's own HUD window
                        fg_hwnd = int(user32.GetForegroundWindow() or 0)
                        fg_pid = ctypes.c_ulong(0)
                        if fg_hwnd:
                            user32.GetWindowThreadProcessId(fg_hwnd, ctypes.byref(fg_pid))
                        if int(fg_pid.value or 0) in own_pids:
                            continue
                        btn = "left" if vk == 0x01 else "right"
                        pt = _POINT()
                        user32.GetCursorPos(ctypes.byref(pt))
                        now = time.monotonic()
                        delay = round(min(2.5, max(0.3, now - last_t)), 2)
                        last_t = now
                        view = screenview.look(budget_s=0.35, allow_ocr=False)
                        app = str(getattr(view, "app", "") or "").strip()
                        label, role = _element_at(view, int(pt.x), int(pt.y))
                        step = {
                            "type": "click",
                            "button": btn,
                            "x": int(pt.x),
                            "y": int(pt.y),
                            "app": app,
                            "label": label,
                            "role": role,
                            "delay_s": delay,
                        }
                        with _LOCK:
                            _STATE["steps"].append(step)
                            n = len(_STATE["steps"])
                        if player:
                            desc = f"'{label}'" if label else f"({pt.x}, {pt.y})"
                            player.write_log(f"MACRO [{name}] #{n}: {btn} click {desc} in {app or 'desktop'}")
                    elif ctrl or alt:
                        _flush_text()
                        key_name = _SPECIAL_VKS.get(vk) or (chr(vk).lower() if 0x30 <= vk <= 0x5A else "")
                        if key_name:
                            combo = []
                            if ctrl:
                                combo.append("ctrl")
                            if alt:
                                combo.append("alt")
                            if shift:
                                combo.append("shift")
                            combo.append(key_name)
                            now = time.monotonic()
                            delay = round(min(2.0, max(0.35, now - last_t)), 2)
                            last_t = now
                            with _LOCK:
                                _STATE["steps"].append({"type": "hotkey", "keys": combo, "delay_s": delay})
                    elif vk in _SPECIAL_VKS and vk != 0x20:
                        _flush_text()
                        now = time.monotonic()
                        delay = round(min(2.0, max(0.25, now - last_t)), 2)
                        last_t = now
                        with _LOCK:
                            _STATE["steps"].append({"type": "hotkey", "keys": [_SPECIAL_VKS[vk]], "delay_s": delay})
                    else:
                        ch = _vk_char(vk, shift)
                        if ch:
                            text_buf.append(ch)
                elif not is_down and was_down:
                    prev_down.discard(vk)

            if stop_event.wait(0.02):
                break
        _flush_text()
    except Exception as e:
        if player:
            player.write_log(f"MACRO record error: {e}")
    finally:
        with _LOCK:
            steps = list(_STATE["steps"])
            _STATE["recording"] = False
            _STATE["stop_event"] = None
            _STATE["thread"] = None
        if steps:
            _save_macro(name, steps)
            if player:
                player.write_log(f"MACRO: Saved '{name}' ({len(steps)} steps).")


def _apply_variables(text: str, variables: dict | None) -> str:
    if not text or not isinstance(variables, dict):
        return text
    out = text
    for k, v in variables.items():
        ks = str(k or "")
        if ks:
            out = out.replace(ks, str(v or ""))
    return out


def _describe_macro_steps(name: str, steps: list[dict]) -> str:
    if not steps:
        return f"Macro '{name}' has 0 steps."
    lines = [f"Macro '{name}' ({len(steps)} steps):"]
    for i, s in enumerate(steps, 1):
        st = s.get("type", "click")
        app = f"[{s['app']}] " if s.get("app") else ""
        if st == "text":
            lines.append(f"{i}. {app}Type: {s.get('text', '')!r}")
        elif st == "hotkey":
            lines.append(f"{i}. {app}Hotkey: {'+'.join(s.get('keys') or [])}")
        else:
            lbl = s.get("label") or f"({s.get('x', 0)}, {s.get('y', 0)})"
            lines.append(f"{i}. {app}Click {lbl}")
    return "\n".join(lines)


def _find_uia_center(view, label: str) -> tuple[int, int] | None:
    needle = appidentity.fold(label or "").strip()
    if not needle or view is None:
        return None
    best = None
    best_score = 0
    for el in getattr(view, "elements", ()) or ():
        role = str(getattr(el, "role", "") or "").strip().lower()
        if role and role not in _INTERACTIVE_ROLES:
            continue
        name = appidentity.fold(getattr(el, "label", None) or getattr(el, "name", "") or "").strip()
        if not name:
            continue
        if name == needle:
            score = 3
        elif needle in name or name in needle:
            score = 2
        else:
            continue
        if hasattr(el, "left") and hasattr(el, "top") and hasattr(el, "width") and hasattr(el, "height"):
            left, top, w, h = int(el.left), int(el.top), int(el.width), int(el.height)
        else:
            rect = getattr(el, "rect", None)
            if not rect or len(rect) != 4:
                continue
            left, top, w, h = [int(v) for v in rect]
        if w > 2 and h > 2 and score > best_score:
            best_score = score
            best = (int(left + w / 2), int(top + h / 2))
            if score == 3:
                return best
    return best


def _replay_loop(
    name: str,
    steps: list[dict],
    player,
    stop_event: threading.Event,
    variables: dict | None = None,
) -> None:
    try:
        import pyautogui
        for idx, step in enumerate(steps, 1):
            if stop_event.is_set():
                break
            delay = min(2.0, max(0.12, float(step.get("delay_s", 0.35))))
            if stop_event.wait(delay):
                break

            stype = str(step.get("type") or "click")
            if stype == "text":
                txt = _apply_variables(str(step.get("text") or ""), variables)
                if txt:
                    pyautogui.write(txt, interval=0.02)
                continue

            if stype == "hotkey":
                keys = [str(k) for k in (step.get("keys") or []) if k]
                if keys:
                    pyautogui.hotkey(*keys)
                    time.sleep(0.35)
                continue

            app = str(step.get("app") or "").strip()
            if app:
                try:
                    matches = appidentity.running(app)
                    if matches:
                        appidentity.focus(matches[0])
                    else:
                        screenact.focus_app(app)
                    time.sleep(0.15)
                except Exception:
                    pass

            tx, ty = int(step.get("x", 0)), int(step.get("y", 0))
            label = _apply_variables(str(step.get("label") or "").strip(), variables)
            if label:
                view = screenview.look(budget_s=0.45, allow_ocr=False)
                hit = _find_uia_center(view, label)
                if hit is None:
                    view = screenview.look(budget_s=0.6, allow_ocr=True)
                    hit = _find_uia_center(view, label)
                if hit is not None:
                    tx, ty = hit

            btn = str(step.get("button") or "left")
            if stype == "double_click":
                pyautogui.doubleClick(tx, ty, button=btn)
            else:
                pyautogui.click(tx, ty, button=btn)
            if player:
                player.write_log(f"MACRO [{name}] replayed {idx}/{len(steps)}: {label or (tx, ty)}")
        if player and not stop_event.is_set():
            player.write_log(f"MACRO: Finished replaying '{name}'.")
    except Exception as e:
        if player:
            player.write_log(f"MACRO replay error: {e}")
    finally:
        with _LOCK:
            _STATE["replaying"] = False
            _STATE["stop_event"] = None
            _STATE["thread"] = None


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "status").strip().lower()
        name = str(params.get("name") or "default").strip()

        if action == "status":
            with _LOCK:
                if _STATE["recording"]:
                    return f"Recording macro '{_STATE['name']}' ({len(_STATE['steps'])} steps captured so far)."
                if _STATE["replaying"]:
                    return f"Replaying macro '{_STATE['name']}'."
            return "Macro Recorder is idle."

        if action == "list":
            if not _MACROS_DIR.is_dir():
                return outcome.done("No saved macros yet.")
            names = [p.stem for p in sorted(_MACROS_DIR.glob("*.json"))]
            return outcome.done("Saved macros: " + ", ".join(names) if names else "No saved macros yet.")

        if action == "delete":
            p = _macro_path(name)
            if p.is_file():
                p.unlink()
                return outcome.done(f"Deleted macro '{name}'.")
            return outcome.failed("macro_recorder", f"macro '{name}' not found")

        if action == "stop":
            with _LOCK:
                ev = _STATE.get("stop_event")
                was_rec = _STATE["recording"]
                rec_name = _STATE["name"]
                n = len(_STATE["steps"])
            if ev is not None:
                ev.set()
            if was_rec:
                return outcome.done(f"Stopped recording '{rec_name}' ({n} steps).")
            return outcome.done("Macro Recorder stopped.")

        if action == "record":
            with _LOCK:
                old = _STATE.get("stop_event")
                if old is not None:
                    old.set()
                ev = threading.Event()
                t = threading.Thread(
                    target=_record_loop, args=(name, player, ev),
                    daemon=True, name="macro-record",
                )
                _STATE.update({
                    "recording": True,
                    "replaying": False,
                    "name": name,
                    "steps": [],
                    "stop_event": ev,
                    "thread": t,
                })
            t.start()
            return outcome.started(
                f"Watching and recording '{name}' (clicks + typing + shortcuts). "
                "Perform your workflow now, and tell me 'stop recording' when finished."
            )

        if action == "describe":
            data = _load_macro(name)
            if not data or not data.get("steps"):
                return outcome.failed("macro_recorder", f"no saved macro named '{name}'")
            summary = _describe_macro_steps(name, list(data["steps"]))
            if player:
                player.show_content(f"MACRO — {name}", summary)
            return outcome.done(summary)

        if action == "replay":
            data = _load_macro(name)
            if not data or not data.get("steps"):
                return outcome.failed("macro_recorder", f"no saved macro named '{name}'")
            steps = list(data["steps"])
            variables = params.get("variables") if isinstance(params.get("variables"), dict) else None
            with _LOCK:
                old = _STATE.get("stop_event")
                if old is not None:
                    old.set()
                ev = threading.Event()
                t = threading.Thread(
                    target=_replay_loop, args=(name, steps, player, ev, variables),
                    daemon=True, name="macro-replay",
                )
                _STATE.update({
                    "recording": False,
                    "replaying": True,
                    "name": name,
                    "stop_event": ev,
                    "thread": t,
                })
            t.start()
            return outcome.started(f"Replaying macro '{name}' ({len(steps)} steps).")

        return outcome.failed("macro_recorder", f"unknown action '{action}'")
    except Exception as e:
        return outcome.failed("macro_recorder", f"{type(e).__name__}: {e}")
