"""
core/android_bridge.py — State-aware, zero-root Android control bridge via ADB.

Built for reliability on real Android 13-16 devices:
- Always checks live screen state (awake / locked / foreground package).
- Uses real Android UI XML (`uiautomator dump`) to tap exact buttons/inputs
  instead of guessing pixel coordinates.
- Distinguishes WhatsApp (`com.whatsapp`) vs WhatsApp Business (`com.whatsapp.w4b`).
- Reliable focus-verified typing (no dropped first words), real field clearing,
  real `am force-stop`, real `Clear all` recents, and real Send button tapping.
"""
from __future__ import annotations

import glob
import io
import os
import re
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Optional, Tuple

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_KEYCODES = {
    "home": 3,
    "back": 4,
    "call": 5,
    "endcall": 6,
    "volume_up": 24,
    "vol_up": 24,
    "volume_down": 25,
    "vol_down": 25,
    "power": 26,
    "camera": 27,
    "clear": 28,
    "a": 29,
    "enter": 66,
    "del": 67,
    "backspace": 67,
    "tab": 61,
    "space": 62,
    "menu": 82,
    "search": 84,
    "play_pause": 85,
    "move_end": 123,
    "mute": 164,
    "recents": 187,
    "app_switch": 187,
    "sleep": 223,
    "wake": 224,
}

# Longer/specific phrases must be checked before shorter aliases.
_APP_ALIASES = {
    "whatsapp business": "com.whatsapp.w4b",
    "wa business": "com.whatsapp.w4b",
    "whatsapp biz": "com.whatsapp.w4b",
    "w4b": "com.whatsapp.w4b",
    "wb": "com.whatsapp.w4b",
    "whatsapp": "com.whatsapp",
    "wa": "com.whatsapp",
    "instagram": "com.instagram.android",
    "ig": "com.instagram.android",
    "youtube": "com.google.android.youtube",
    "yt": "com.google.android.youtube",
    "chrome": "com.android.chrome",
    "browser": "com.android.chrome",
    "gmail": "com.google.android.gm",
    "maps": "com.google.android.apps.maps",
    "google maps": "com.google.android.apps.maps",
    "camera": "camera",
    "settings": "com.android.settings",
    "spotify": "com.spotify.music",
    "telegram": "org.telegram.messenger",
    "snapchat": "com.snapchat.android",
    "twitter": "com.twitter.android",
    "x": "com.twitter.android",
    "play store": "com.android.vending",
    "playstore": "com.android.vending",
    "photos": "com.google.android.apps.photos",
    "clock": "deskclock",
    "calculator": "calculator",
    "calendar": "calendar",
    "contacts": "contacts",
    "messages": "messaging",
    "phone": "dialer",
    "files": "documentsui",
}

_FRIENDLY_PKG = {
    "com.whatsapp": "WhatsApp",
    "com.whatsapp.w4b": "WhatsApp Business",
    "com.google.android.youtube": "YouTube",
    "com.instagram.android": "Instagram",
    "org.telegram.messenger": "Telegram",
    "com.android.chrome": "Chrome",
    "com.google.android.gm": "Gmail",
    "com.spotify.music": "Spotify",
}


def find_adb() -> Optional[str]:
    found = shutil.which("adb")
    if found:
        return found
    local = os.environ.get("LOCALAPPDATA", "")
    home = str(Path.home())
    candidates = [
        os.path.join(local, "Android", "Sdk", "platform-tools", "adb.exe"),
        os.path.join(local, "Microsoft", "WinGet", "Links", "adb.exe"),
        os.path.join(home, "platform-tools", "adb.exe"),
        r"C:\platform-tools\adb.exe",
        r"D:\platform-tools\adb.exe",
    ]
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    if local:
        for hit in glob.glob(
            os.path.join(local, "Microsoft", "WinGet", "Packages", "Google.PlatformTools*", "**", "adb.exe"),
            recursive=True,
        ):
            if os.path.isfile(hit):
                return hit
    return None


def _run(args: list[str], serial: Optional[str] = None, timeout: float = 15.0, binary: bool = False):
    adb = find_adb()
    if not adb:
        raise FileNotFoundError("ADB is not installed. Run: winget install Google.PlatformTools")
    cmd = [adb]
    if serial:
        cmd += ["-s", serial]
    cmd += args
    proc = subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=_NO_WINDOW)
    if binary:
        return proc.returncode, proc.stdout, proc.stderr.decode("utf-8", "replace")
    return proc.returncode, proc.stdout.decode("utf-8", "replace"), proc.stderr.decode("utf-8", "replace")


def list_devices() -> list[dict]:
    rc, out, _ = _run(["devices", "-l"], timeout=10.0)
    if rc != 0:
        return []
    devices = []
    for line in out.splitlines()[1:]:
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) >= 2:
            devices.append({"serial": parts[0], "state": parts[1], "detail": " ".join(parts[2:])})
    return devices


def pick_device(serial: Optional[str] = None) -> Optional[str]:
    devs = list_devices()
    if serial:
        for d in devs:
            if d["serial"] == serial and d["state"] == "device":
                return serial
        return None
    for d in devs:
        if d["state"] == "device":
            return d["serial"]
    return None


def connect_wireless(address: str) -> str:
    addr = str(address or "").strip()
    if not addr:
        return "Provide IP:PORT from Wireless debugging settings."
    rc, out, err = _run(["connect", addr], timeout=12.0)
    return (out or err).strip() or f"connect exited {rc}"


def screen_size(serial: Optional[str] = None) -> Tuple[int, int]:
    rc, out, _ = _run(["shell", "wm", "size"], serial=serial, timeout=8.0)
    if rc == 0:
        m = re.search(r"Override size:\s*(\d+)x(\d+)", out) or re.search(r"Physical size:\s*(\d+)x(\d+)", out)
        if m:
            return int(m.group(1)), int(m.group(2))
    return 1080, 2400


def is_screen_awake(serial: Optional[str] = None) -> bool:
    dev = pick_device(serial)
    if not dev:
        return False
    _, pwr, _ = _run(["shell", "dumpsys", "power"], serial=dev, timeout=6.0)
    return ("mWakefulness=Awake" in pwr) or ("Display Power: state=ON" in pwr)


def is_locked(serial: Optional[str] = None) -> bool:
    dev = pick_device(serial)
    if not dev:
        return False
    _, win, _ = _run(["shell", "dumpsys", "window"], serial=dev, timeout=8.0)
    for line in win.splitlines():
        if "mDreamingLockscreen=true" in line or "isStatusBarKeyguard=true" in line:
            return True
        if "mShowingLockscreen=true" in line:
            return True
    _, pol, _ = _run(["shell", "dumpsys", "activity", "activities"], serial=dev, timeout=8.0)
    if "isKeyguardShowing=true" in pol or "KeyguardController" in pol and "keyguardShowing=true" in pol:
        return True
    return False


def get_foreground_package(serial: Optional[str] = None) -> str:
    dev = pick_device(serial)
    if not dev:
        return ""
    _, out, _ = _run(["shell", "dumpsys", "window"], serial=dev, timeout=8.0)
    for line in out.splitlines():
        if "mCurrentFocus=" in line or "mFocusedApp=" in line:
            m = re.search(r"([a-zA-Z0-9_]+(?:\.[a-zA-Z0-9_]+)+)/", line)
            if m:
                return m.group(1)
    return ""


def get_status(serial: Optional[str] = None) -> dict:
    dev = pick_device(serial)
    if not dev:
        devs = list_devices()
        if devs and devs[0]["state"] == "unauthorized":
            return {
                "connected": False,
                "reason": "unauthorized",
                "message": "Approve the USB debugging prompt on your phone screen.",
            }
        return {
            "connected": False,
            "reason": "no_device",
            "message": "No Android phone detected. Connect via USB debugging or Wi-Fi.",
        }

    _, model, _ = _run(["shell", "getprop", "ro.product.model"], serial=dev, timeout=6.0)
    _, ver, _ = _run(["shell", "getprop", "ro.build.version.release"], serial=dev, timeout=6.0)
    _, bat_raw, _ = _run(["shell", "dumpsys", "battery"], serial=dev, timeout=8.0)
    level = None
    charging = False
    for line in bat_raw.splitlines():
        ls = line.strip()
        if ls.startswith("level:"):
            try:
                level = int(ls.split(":", 1)[1].strip())
            except Exception:
                pass
        if ls.startswith(("AC powered: true", "USB powered: true", "Wireless powered: true")):
            charging = True

    awake = is_screen_awake(dev)
    locked = is_locked(dev)
    fg_pkg = get_foreground_package(dev)
    w, h = screen_size(dev)
    return {
        "connected": True,
        "serial": dev,
        "model": model.strip(),
        "android": ver.strip(),
        "battery": level,
        "charging": charging,
        "screen_awake": awake,
        "locked": locked,
        "foreground_package": fg_pkg,
        "foreground_app": _FRIENDLY_PKG.get(fg_pkg, fg_pkg),
        "resolution": f"{w}x{h}",
    }


def ensure_awake_and_unlocked(pin: str = "", serial: Optional[str] = None) -> Tuple[bool, str]:
    """Check real screen & lock state first; wake, swipe up, and enter PIN if needed."""
    dev = pick_device(serial)
    if not dev:
        return False, "No authorized Android device connected."

    if not is_screen_awake(dev):
        press_key("wake", serial=dev)
        time.sleep(0.55)

    if not is_locked(dev):
        return True, "Phone screen is already awake and unlocked."

    w, h = screen_size(dev)
    # Swipe up cleanly to reveal the PIN pad.
    swipe(w // 2, int(h * 0.82), w // 2, int(h * 0.24), duration_ms=300, serial=dev)
    time.sleep(0.60)

    if not is_locked(dev):
        return True, "Phone unlocked with swipe."

    clean_pin = re.sub(r"\D", "", str(pin or ""))
    if not clean_pin:
        return False, "Phone is locked and requires a PIN/password to unlock."

    # Enter digits reliably one by one so Android 16 never drops characters.
    for ch in clean_pin:
        _run(["shell", "input", "keyevent", str(7 + int(ch))], serial=dev, timeout=5.0)
        time.sleep(0.08)
    time.sleep(0.15)
    press_key("enter", serial=dev)
    time.sleep(0.85)

    if not is_locked(dev):
        return True, "Phone woken, swiped up, PIN entered, and confirmed unlocked."
    return False, "Entered PIN, but phone still appears locked. Check the PIN or swipe pattern."


def screenshot_bytes(serial: Optional[str] = None) -> bytes:
    dev = pick_device(serial)
    if not dev:
        raise RuntimeError("No authorized Android device connected.")
    rc, raw, err = _run(["exec-out", "screencap", "-p"], serial=dev, timeout=15.0, binary=True)
    if rc != 0 or not raw:
        raise RuntimeError(f"screencap failed: {err}")
    return raw


def screenshot_pil(serial: Optional[str] = None):
    from PIL import Image

    return Image.open(io.BytesIO(screenshot_bytes(serial))).convert("RGB")


def ui_elements(serial: Optional[str] = None, max_items: int = 120) -> list[dict]:
    """Dump and parse Android UI hierarchy into rich actionable elements."""
    dev = pick_device(serial)
    if not dev:
        return []
    _run(["shell", "uiautomator", "dump", "/sdcard/aura_ui.xml"], serial=dev, timeout=12.0)
    rc, xml_text, _ = _run(["shell", "cat", "/sdcard/aura_ui.xml"], serial=dev, timeout=10.0)
    if rc != 0 or "<hierarchy" not in xml_text:
        return []
    items: list[dict] = []
    try:
        root = ET.fromstring(xml_text[xml_text.index("<hierarchy") :])
        for node in root.iter("node"):
            text = (node.attrib.get("text") or "").strip()
            desc = (node.attrib.get("content-desc") or "").strip()
            res_id = (node.attrib.get("resource-id") or "").strip()
            clickable = node.attrib.get("clickable") == "true"
            focused = node.attrib.get("focused") == "true"
            cls_short = (node.attrib.get("class") or "").split(".")[-1]
            bounds = node.attrib.get("bounds") or ""
            if not (text or desc or clickable or "EditText" in cls_short or focused):
                continue
            m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", bounds)
            if not m:
                continue
            x1, y1, x2, y2 = map(int, m.groups())
            if x2 <= x1 or y2 <= y1:
                continue
            items.append(
                {
                    "text": text[:120],
                    "desc": desc[:100],
                    "res_id": res_id.split("/")[-1][:60] if res_id else "",
                    "clickable": clickable,
                    "focused": focused,
                    "x": (x1 + x2) // 2,
                    "y": (y1 + y2) // 2,
                    "bounds": [x1, y1, x2, y2],
                    "cls": cls_short,
                }
            )
            if len(items) >= max_items:
                break
    except Exception:
        pass
    return items


def find_element(
    query: str,
    elements: Optional[list[dict]] = None,
    serial: Optional[str] = None,
    clickable_only: bool = False,
    prefer_cls: str = "",
) -> Optional[dict]:
    """Find the best matching UI element by text, content-desc, or resource-id."""
    q = (query or "").strip().lower()
    if not q:
        return None
    els = elements if elements is not None else ui_elements(serial=serial)
    best_score = 0
    best_el: Optional[dict] = None
    for el in els:
        if clickable_only and not el.get("clickable"):
            continue
        t = (el.get("text") or "").lower()
        d = (el.get("desc") or "").lower()
        r = (el.get("res_id") or "").lower()
        cls = (el.get("cls") or "").lower()
        score = 0
        if t == q or d == q:
            score = 100
        elif r == q:
            score = 92
        elif (t and q in t) or (d and q in d):
            score = 78
        elif r and q in r:
            score = 70
        if score == 0:
            continue
        if prefer_cls and prefer_cls.lower() in cls:
            score += 12
        if el.get("clickable"):
            score += 5
        if score > best_score:
            best_score = score
            best_el = el
    return best_el


def tap(x: int, y: int, serial: Optional[str] = None) -> bool:
    dev = pick_device(serial)
    if not dev:
        return False
    rc, _, _ = _run(["shell", "input", "tap", str(int(x)), str(int(y))], serial=dev, timeout=8.0)
    return rc == 0


def tap_element(query: str, serial: Optional[str] = None, clickable_only: bool = False, prefer_cls: str = "", vision_fallback: bool = True) -> Tuple[bool, str]:
    el = find_element(query, serial=serial, clickable_only=clickable_only, prefer_cls=prefer_cls)
    if el:
        ok = tap(el["x"], el["y"], serial=serial)
        label = el.get("text") or el.get("desc") or el.get("res_id") or query
        return ok, f"Tapped '{label}' at ({el['x']}, {el['y']})." if ok else f"Failed to tap '{label}'."

    # Visual fallback: finds text/objects drawn inside thumbnails, images, or custom views.
    if not vision_fallback:
        return False, f"Element '{query}' not found on the current screen."
    try:
        from core import gemini

        w, h = screen_size(serial)
        img = screenshot_pil(serial)
        prompt = (
            f"Locate the UI element, video thumbnail, icon, or text matching: {query!r}.\n"
            "Return JSON ONLY with normalized coordinates 0-1000 for its CENTER:\n"
            '{"found": true, "nx": 500, "ny": 500, "label": "short name"}\n'
            'or {"found": false}'
        )
        res = gemini.as_json([img, prompt], tier=gemini.SMART)
        if isinstance(res, dict) and res.get("found") and res.get("nx") is not None and res.get("ny") is not None:
            px = int(round(max(0.0, min(1000.0, float(res["nx"]))) / 1000.0 * w))
            py = int(round(max(0.0, min(1000.0, float(res["ny"]))) / 1000.0 * h))
            ok = tap(px, py, serial=serial)
            lbl = str(res.get("label") or query)
            return ok, f"Visually located and tapped '{lbl}' at ({px}, {py})." if ok else f"Failed to tap '{lbl}'."
    except Exception:
        pass
    return False, f"Element '{query}' not found on screen (checked UI tree and vision)."


def _get_volume_index(stream_id: int, serial: Optional[str] = None) -> Tuple[Optional[int], int]:
    """Read exact (current_index, max_index) via `cmd media_session volume --get`."""
    dev = pick_device(serial)
    if not dev:
        return None, 15
    rc, out, _ = _run(
        ["shell", "cmd", "media_session", "volume", "--stream", str(stream_id), "--get"],
        serial=dev,
        timeout=8.0,
    )
    if rc == 0:
        m = re.search(r"volume is\s+(\d+)\s+in range\s+\[0\.\.(\d+)\]", out)
        if m:
            return int(m.group(1)), max(1, int(m.group(2)))
    return None, 15


def set_volume(percent: int, stream: str = "music", serial: Optional[str] = None) -> Tuple[bool, str]:
    """Set exact Android stream volume percentage (0-100) and VERIFY it actually changed.

    Works on both AOSP/Pixel (`cmd media_session --set`) AND ColorOS/OnePlus/OPPO
    Android 16 devices that silently ignore `--set` (uses single-call hardware
    keyevent steps calculated from the real `--get` readout).
    """
    dev = pick_device(serial)
    if not dev:
        return False, "No authorized Android device connected."
    pct = max(0, min(100, int(percent)))
    stream_map = {"voice": 0, "system": 1, "ring": 2, "music": 3, "media": 3, "alarm": 4, "notification": 5}
    sid = stream_map.get(str(stream or "music").strip().lower(), 3)

    cur, max_vol = _get_volume_index(sid, serial=dev)
    target = int(round((pct / 100.0) * max_vol))

    # 1. Try direct --set first (works on Pixel/Samsung/AOSP).
    _run(["shell", "cmd", "media_session", "volume", "--stream", str(sid), "--set", str(target)], serial=dev, timeout=8.0)
    after, max_vol = _get_volume_index(sid, serial=dev)
    if after is not None and abs(after - target) <= max(1, max_vol // 20):
        real_pct = int(round((after / max_vol) * 100))
        return True, f"Set and verified phone {stream} volume to {real_pct}% ({after}/{max_vol})."

    # 2. Fallback for ColorOS / OnePlus / OPPO: send exact hardware volume key steps in ONE shell call.
    if cur is None:
        return False, f"Could not verify volume change on this device."
    step_size = 10 if max_vol >= 100 else 1
    diff = target - cur
    n_steps = abs(int(round(diff / step_size)))
    if n_steps > 0:
        keycode = "24" if diff > 0 else "25"  # 24 = VOLUME_UP, 25 = VOLUME_DOWN
        # Execute all presses in a single remote shell command so it finishes in ~300ms.
        seq = "; ".join([f"input keyevent {keycode}"] * min(20, n_steps))
        _run(["shell", seq], serial=dev, timeout=12.0)

    final, max_vol = _get_volume_index(sid, serial=dev)
    if final is not None:
        real_pct = int(round((final / max_vol) * 100))
        changed = (cur is None) or (final != cur) or (n_steps == 0)
        if changed:
            return True, f"Set and verified phone {stream} volume to {real_pct}% ({final}/{max_vol})."
        return False, f"Volume stayed at {real_pct}% ({final}/{max_vol}). Device may require manual change."
    return False, "Could not read back phone volume after adjustment."


def long_press(x: int, y: int, duration_ms: int = 700, serial: Optional[str] = None) -> bool:
    dev = pick_device(serial)
    if not dev:
        return False
    ix, iy = int(x), int(y)
    rc, _, _ = _run(
        ["shell", "input", "swipe", str(ix), str(iy), str(ix), str(iy), str(int(duration_ms))],
        serial=dev,
        timeout=8.0,
    )
    return rc == 0


def swipe(x1: int, y1: int, x2: int, y2: int, duration_ms: int = 320, serial: Optional[str] = None) -> bool:
    dev = pick_device(serial)
    if not dev:
        return False
    rc, _, _ = _run(
        ["shell", "input", "swipe", str(int(x1)), str(int(y1)), str(int(x2)), str(int(y2)), str(int(duration_ms))],
        serial=dev,
        timeout=8.0,
    )
    return rc == 0


def scroll(direction: str = "down", serial: Optional[str] = None) -> bool:
    w, h = screen_size(serial)
    cx = w // 2
    d = (direction or "down").strip().lower()
    if d == "up":
        return swipe(cx, int(h * 0.30), cx, int(h * 0.78), 320, serial)
    if d == "left":
        return swipe(int(w * 0.80), h // 2, int(w * 0.20), h // 2, 280, serial)
    if d == "right":
        return swipe(int(w * 0.20), h // 2, int(w * 0.80), h // 2, 280, serial)
    return swipe(cx, int(h * 0.76), cx, int(h * 0.26), 320, serial)


def _escape_adb_text(chunk: str) -> str:
    return (
        chunk.replace("\\", "\\\\")
        .replace(" ", "%s")
        .replace("&", "\\&")
        .replace("|", "\\|")
        .replace(";", "\\;")
        .replace("(", "\\(")
        .replace(")", "\\)")
        .replace("<", "\\<")
        .replace(">", "\\>")
        .replace("'", "\\'")
        .replace('"', '\\"')
    )


def clear_focused_field(serial: Optional[str] = None, max_chars: int = 60) -> bool:
    """Clear the currently focused EditText reliably (Ctrl+A + DEL, with backspace fallback)."""
    dev = pick_device(serial)
    if not dev:
        return False
    _run(["shell", "input", "keyevent", "123"], serial=dev, timeout=5.0)  # MOVE_END
    _run(["shell", "input", "keycombination", "113", "29"], serial=dev, timeout=5.0)  # CTRL_LEFT + A
    _run(["shell", "input", "keyevent", "67"], serial=dev, timeout=5.0)  # DEL
    time.sleep(0.15)
    # Check if EditText still holds text; if so, delete backwards directly.
    els = ui_elements(serial=dev, max_items=60)
    edit = next((e for e in els if e.get("focused") and "EditText" in (e.get("cls") or "")), None)
    if edit and edit.get("text"):
        count = min(max_chars, len(edit["text"]) + 4)
        _run(["shell", "input", "keyevent", "123"], serial=dev, timeout=5.0)
        _run(["shell", "input", "keyevent", *(["67"] * count)], serial=dev, timeout=10.0)
    return True


def type_text(text: str, press_enter: bool = False, clear_first: bool = False, serial: Optional[str] = None) -> bool:
    """Reliable ADB typing: splits words cleanly so Android 16 IMEs never swallow characters."""
    dev = pick_device(serial)
    if not dev:
        return False
    if clear_first:
        clear_focused_field(serial=dev)
        time.sleep(0.12)
    raw = str(text or "")
    # Chunking prevents Android IME buffer drops on long strings / spaces.
    words = raw.split(" ")
    for idx, word in enumerate(words):
        if word:
            rc, _, _ = _run(["shell", "input", "text", _escape_adb_text(word)], serial=dev, timeout=10.0)
            if rc != 0:
                return False
            time.sleep(0.06)
        if idx < len(words) - 1:
            _run(["shell", "input", "keyevent", "62"], serial=dev, timeout=5.0)  # KEYCODE_SPACE
            time.sleep(0.04)
    if press_enter:
        time.sleep(0.15)
        press_key("enter", serial=dev)
    return True


def press_key(key: str, serial: Optional[str] = None) -> bool:
    dev = pick_device(serial)
    if not dev:
        return False
    k = str(key or "").strip().lower()
    code = _KEYCODES.get(k)
    if code is None:
        if k.isdigit():
            code = int(k)
        else:
            return False
    rc, _, _ = _run(["shell", "input", "keyevent", str(code)], serial=dev, timeout=8.0)
    return rc == 0


def list_packages(serial: Optional[str] = None, third_party_only: bool = False) -> list[str]:
    dev = pick_device(serial)
    if not dev:
        return []
    args = ["shell", "pm", "list", "packages"]
    if third_party_only:
        args.append("-3")
    rc, out, _ = _run(args, serial=dev, timeout=12.0)
    if rc != 0:
        return []
    return sorted(line.replace("package:", "").strip() for line in out.splitlines() if line.startswith("package:"))


def resolve_package(name: str, serial: Optional[str] = None) -> Optional[str]:
    raw = str(name or "").strip().lower()
    if not raw:
        return None
    pkgs = list_packages(serial)
    if not pkgs:
        return None
    if raw in pkgs:
        return raw
    # Check exact alias first (handles "whatsapp business" before "whatsapp").
    if raw in _APP_ALIASES:
        alias = _APP_ALIASES[raw]
        if alias in pkgs:
            return alias
        for p in pkgs:
            if alias in p.lower():
                return p
    compact = re.sub(r"[^a-z0-9]", "", raw)
    scored = []
    for p in pkgs:
        pl = p.lower()
        pc = re.sub(r"[^a-z0-9]", "", pl)
        if compact and compact in pc:
            tail = pl.split(".")[-1]
            score = 100 if tail == compact else 80 if compact in tail else 60
            scored.append((score, -len(p), p))
    if scored:
        scored.sort(reverse=True)
        return scored[0][2]
    return None


def open_app(name_or_package: str, serial: Optional[str] = None, pin: str = "") -> Tuple[bool, str]:
    dev = pick_device(serial)
    if not dev:
        return False, "No authorized Android device connected."
    awake_ok, awake_msg = ensure_awake_and_unlocked(pin=pin, serial=dev)
    if not awake_ok:
        return False, awake_msg
    pkg = resolve_package(name_or_package, serial=dev)
    if pkg:
        if get_foreground_package(dev) == pkg:
            return True, f"{_FRIENDLY_PKG.get(pkg, pkg)} is already open on your phone."
        rc, out, _ = _run(
            ["shell", "monkey", "-p", pkg, "-c", "android.intent.category.LAUNCHER", "1"],
            serial=dev,
            timeout=10.0,
        )
        if rc == 0 and "No activities found" not in out:
            time.sleep(0.9)
            fg = get_foreground_package(dev)
            friendly = _FRIENDLY_PKG.get(pkg, pkg)
            if fg == pkg:
                return True, f"Opened {friendly} and verified it is on screen."
            return True, f"Launched {friendly} (foreground is now {_FRIENDLY_PKG.get(fg, fg)})."
    import urllib.parse

    url = "https://www.google.com/search?q=" + urllib.parse.quote_plus(name_or_package.strip())
    rc, _, _ = _run(["shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", url], serial=dev, timeout=10.0)
    if rc == 0:
        return True, f"'{name_or_package}' isn't installed on the phone, so I opened it in Chrome."
    return False, f"Could not open '{name_or_package}' on the phone."


def close_app(name_or_package: str, serial: Optional[str] = None) -> Tuple[bool, str]:
    """Force-stop an Android app cleanly (really closes it instead of pressing Home)."""
    dev = pick_device(serial)
    if not dev:
        return False, "No authorized Android device connected."
    pkg = resolve_package(name_or_package, serial=dev)
    if not pkg:
        return False, f"App '{name_or_package}' not found on the phone."
    rc, _, err = _run(["shell", "am", "force-stop", pkg], serial=dev, timeout=8.0)
    friendly = _FRIENDLY_PKG.get(pkg, pkg)
    return (rc == 0, f"Force-closed {friendly}." if rc == 0 else f"Failed to close {friendly}: {err}")


def close_all_recents(serial: Optional[str] = None) -> Tuple[bool, str]:
    """Open Recents and tap the real Clear/Close All button via UI XML (no blind swipes)."""
    dev = pick_device(serial)
    if not dev:
        return False, "No authorized Android device connected."
    press_key("recents", serial=dev)
    time.sleep(0.85)
    els = ui_elements(serial=dev, max_items=80)
    for label in ("clear all", "close all", "dismiss all", "clear", "close"):
        el = find_element(label, elements=els, clickable_only=True)
        if el:
            tap(el["x"], el["y"], serial=dev)
            time.sleep(0.5)
            return True, f"Tapped '{el.get('text') or el.get('desc') or label}' to clear all recent apps."
    press_key("home", serial=dev)
    return False, "Opened Recents, but could not find a 'Clear all' / 'Close all' button."


def _find_search_trigger(els: list[dict]) -> Optional[dict]:
    """Find an app's real search box or search icon without hitting Camera."""
    candidates = []
    for el in els:
        t = (el.get("text") or "").lower()
        d = (el.get("desc") or "").lower()
        r = (el.get("res_id") or "").lower()
        blob = f"{t} {d} {r}"
        if "camera" in blob or "meta" in blob or "ask meta" in blob:
            continue
        if "search" in blob or "menuitem_search" in r or "search_src_text" in r:
            score = 100 if "search_src_text" in r or "edittext" in (el.get("cls") or "").lower() else 85
            if el.get("clickable"):
                score += 10
            candidates.append((score, el))
    if not candidates:
        return None
    candidates.sort(key=lambda x: x[0], reverse=True)
    return candidates[0][1]


def search_in_app(app_name: str, query: str, pin: str = "", serial: Optional[str] = None) -> Tuple[bool, str]:
    """State-aware workflow: wake/unlock -> ensure app open -> tap real Search -> verify EditText -> type."""
    dev = pick_device(serial)
    if not dev:
        return False, "No authorized Android device connected."
    ok, msg = open_app(app_name, serial=dev, pin=pin)
    if not ok:
        return False, msg
    time.sleep(0.8)

    els = ui_elements(serial=dev, max_items=100)
    trigger = _find_search_trigger(els)
    if not trigger:
        return False, f"Opened {app_name}, but could not find its search bar/icon on screen."

    tap(trigger["x"], trigger["y"], serial=dev)
    time.sleep(0.55)

    # Confirm an input field is now active and tap it directly before typing.
    els2 = ui_elements(serial=dev, max_items=100)
    edit = next((e for e in els2 if "EditText" in (e.get("cls") or "")), None)
    if edit:
        tap(edit["x"], edit["y"], serial=dev)
        time.sleep(0.25)

    typed = type_text(query, press_enter=True, clear_first=True, serial=dev)
    if not typed:
        return False, f"Tapped search in {app_name}, but typing '{query}' failed."
    time.sleep(0.6)
    return True, f"Opened {app_name}, tapped its search bar, and searched for '{query}'."


def find_chat_input(els: list[dict]) -> Optional[dict]:
    for el in els:
        r = (el.get("res_id") or "").lower()
        t = (el.get("text") or "").lower()
        cls = (el.get("cls") or "")
        if "entry" in r or "compose" in r or "input" in r:
            return el
        if "EditText" in cls and ("message" in t or "search" not in r):
            return el
    return next((e for e in els if "EditText" in (e.get("cls") or "")), None)


def clear_chat_box(serial: Optional[str] = None) -> Tuple[bool, str]:
    """Find the active message input box, tap it, and clear every character cleanly."""
    dev = pick_device(serial)
    if not dev:
        return False, "No authorized Android device connected."
    els = ui_elements(serial=dev, max_items=100)
    box = find_chat_input(els)
    if not box:
        return False, "No message input box found on the current screen."
    tap(box["x"], box["y"], serial=dev)
    time.sleep(0.25)
    clear_focused_field(serial=dev)
    time.sleep(0.2)
    els_after = ui_elements(serial=dev, max_items=100)
    box_after = find_chat_input(els_after)
    remaining = (box_after.get("text") or "").strip() if box_after else ""
    if remaining and remaining.lower() not in ("message", "type a message"):
        return False, f"Tried clearing the box, but text still remains: '{remaining[:30]}'."
    return True, "Message box cleared and verified empty."


def send_chat_message(text: str, serial: Optional[str] = None) -> Tuple[bool, str]:
    """Type into the active chat input box and tap the REAL Send button (never Enter)."""
    dev = pick_device(serial)
    if not dev:
        return False, "No authorized Android device connected."
    els = ui_elements(serial=dev, max_items=100)
    box = find_chat_input(els)
    if not box:
        return False, "No chat message box found on screen. Open a chat first."

    tap(box["x"], box["y"], serial=dev)
    time.sleep(0.25)
    if not type_text(text, press_enter=False, clear_first=True, serial=dev):
        return False, "Failed to type the message."
    time.sleep(0.35)

    els2 = ui_elements(serial=dev, max_items=100)
    send_btn = None
    for el in els2:
        d = (el.get("desc") or "").lower()
        r = (el.get("res_id") or "").lower()
        if d == "send" or "send" in r and "voice" not in r and "audio" not in r:
            send_btn = el
            break
    if not send_btn:
        return False, "Typed message, but could not find the Send button on screen (did NOT press Enter)."
    tap(send_btn["x"], send_btn["y"], serial=dev)
    time.sleep(0.5)

    # Verify box emptied after tapping Send.
    els3 = ui_elements(serial=dev, max_items=100)
    box_after = find_chat_input(els3)
    rem = (box_after.get("text") or "").strip().lower() if box_after else ""
    if not rem or rem in ("message", "type a message"):
        return True, f"Message sent and verified: '{text[:60]}'."
    return False, "Tapped Send, but text is still in the message box — verify manually."


def get_notifications(serial: Optional[str] = None, limit: int = 15) -> list[dict]:
    """Read active notifications including which app package sent each one."""
    dev = pick_device(serial)
    if not dev:
        return []
    rc, out, _ = _run(["shell", "dumpsys", "notification", "--noredact"], serial=dev, timeout=12.0)
    if rc != 0:
        return []
    found: list[dict] = []
    cur_pkg = ""
    cur_title = ""
    for line in out.splitlines():
        s = line.strip()
        if "NotificationRecord(" in s:
            m = re.search(r"pkg=([a-zA-Z0-9_.]+)", s)
            cur_pkg = m.group(1) if m else ""
            cur_title = ""
        elif "android.title=" in s:
            m = re.search(r"android\.title=(?:String|SpannableString)?\s*\(?([^)\n]+)\)?", s)
            if m:
                cur_title = m.group(1).strip()
        elif "android.text=" in s and cur_title:
            m = re.search(r"android\.text=(?:String|SpannableString)?\s*\(?([^)\n]+)\)?", s)
            txt = m.group(1).strip() if m else ""
            if txt and txt.lower() != "null":
                rec = {
                    "package": cur_pkg,
                    "app": _FRIENDLY_PKG.get(cur_pkg, cur_pkg),
                    "title": cur_title[:80],
                    "text": txt[:140],
                }
                if rec not in found:
                    found.append(rec)
                cur_title = ""
                if len(found) >= limit:
                    break
    return found


def push_file(local_path: str, remote_path: str = "/sdcard/Download/", serial: Optional[str] = None) -> Tuple[bool, str]:
    dev = pick_device(serial)
    if not dev:
        return False, "No authorized Android device connected."
    rc, out, err = _run(["push", local_path, remote_path], serial=dev, timeout=60.0)
    return rc == 0, (out or err).strip()


def pull_file(remote_path: str, local_path: str, serial: Optional[str] = None) -> Tuple[bool, str]:
    dev = pick_device(serial)
    if not dev:
        return False, "No authorized Android device connected."
    rc, out, err = _run(["pull", remote_path, local_path], serial=dev, timeout=60.0)
    return rc == 0, (out or err).strip()


_SCRCPY_PROC: Optional[subprocess.Popen] = None


def find_scrcpy() -> Optional[str]:
    found = shutil.which("scrcpy")
    if found:
        return found
    local = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        os.path.join(local, "Microsoft", "WinGet", "Links", "scrcpy.exe"),
        r"C:\scrcpy\scrcpy.exe",
        r"D:\scrcpy\scrcpy.exe",
    ]
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    if local:
        for hit in glob.glob(
            os.path.join(local, "Microsoft", "WinGet", "Packages", "Genymobile.scrcpy*", "**", "scrcpy.exe"),
            recursive=True,
        ):
            if os.path.isfile(hit):
                return hit
    return None


def start_scrcpy(serial: Optional[str] = None) -> Tuple[bool, str]:
    """Launch true 60fps low-latency hardware-accelerated Android mirror via scrcpy."""
    global _SCRCPY_PROC
    if _SCRCPY_PROC is not None and _SCRCPY_PROC.poll() is None:
        return True, "60fps Phone Mirror (scrcpy) is already running."
    scrcpy = find_scrcpy()
    if not scrcpy:
        return False, "scrcpy is not installed."
    dev = pick_device(serial)
    if not dev:
        return False, "No authorized Android device connected."
    cmd = [
        scrcpy,
        "-s", dev,
        "--window-title", "Aura OS • Phone Mirror (60 FPS)",
        "--always-on-top",
        "--max-fps", "60",
        "--video-bit-rate", "8M",
        "--stay-awake",
    ]
    env = os.environ.copy()
    adb = find_adb()
    if adb:
        env["ADB"] = adb
    _SCRCPY_PROC = subprocess.Popen(cmd, env=env, creationflags=_NO_WINDOW)
    time.sleep(0.4)
    if _SCRCPY_PROC.poll() is not None:
        return False, f"scrcpy exited early (code {_SCRCPY_PROC.returncode})."
    return True, "Launched 60fps low-latency Phone Mirror (scrcpy)."


def stop_scrcpy() -> Tuple[bool, str]:
    global _SCRCPY_PROC
    if _SCRCPY_PROC is not None and _SCRCPY_PROC.poll() is None:
        _SCRCPY_PROC.terminate()
        _SCRCPY_PROC = None
        return True, "Closed 60fps Phone Mirror."
    _SCRCPY_PROC = None
    return False, "scrcpy mirror was not running."


def get_wifi_ip(serial: Optional[str] = None) -> Optional[str]:
    """Return the Android phone's local Wi-Fi IPv4 address if connected to Wi-Fi."""
    dev = pick_device(serial)
    if not dev:
        return None
    rc, out, _ = _run(["shell", "ip", "-f", "inet", "addr", "show", "wlan0"], serial=dev, timeout=6.0)
    if rc == 0:
        m = re.search(r"inet\s+(\d+\.\d+\.\d+\.\d+)", out)
        if m:
            return m.group(1)
    rc2, out2, _ = _run(["shell", "ip", "route"], serial=dev, timeout=6.0)
    if rc2 == 0:
        m = re.search(r"src\s+(\d+\.\d+\.\d+\.\d+)", out2)
        if m:
            return m.group(1)
    return None


def enable_wireless(port: int = 5555, serial: Optional[str] = None) -> Tuple[bool, str]:
    """Switch a USB-connected phone to Wireless ADB so the cable can be unplugged."""
    dev = pick_device(serial)
    if not dev:
        return False, "Connect your Android phone via USB debugging first."
    ip = get_wifi_ip(dev)
    if not ip:
        return False, "Could not detect the phone's Wi-Fi IP. Connect phone and laptop to the same Wi-Fi."
    rc, out, err = _run(["tcpip", str(int(port))], serial=dev, timeout=10.0)
    if rc != 0:
        return False, f"tcpip failed: {(err or out).strip()}"
    time.sleep(0.8)
    addr = f"{ip}:{int(port)}"
    msg = connect_wireless(addr)
    ok = "connected to" in msg.lower() or "already connected" in msg.lower()
    return ok, (f"Wireless ADB active at {addr}. You can unplug the USB cable now!" if ok else msg)
