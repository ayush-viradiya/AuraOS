"""
plugins/autopilot.py — Smart Proactive Autopilot for Aura OS.

Quietly watches your Laptop AND connected Android Phone in the background and
surfaces intelligent, cooldown-gated alerts BEFORE you ask:
- Clipboard error detector  (Python tracebacks, Exceptions, WinError, etc.)
- Dual-device battery guard (Laptop + Android phone low battery <=20% or 100% charged)
- System pressure monitor   (RAM >= 90%)
- Optional Telegram forwarding for critical alerts when away from your desk.
"""
from __future__ import annotations

import re
import threading
import time

from core import android_bridge, outcome

PLUGIN = {
    "name": "autopilot",
    "description": (
        "Start/stop Aura's Smart Proactive Autopilot — quietly watches your laptop "
        "RAM/battery, clipboard errors/tracebacks, and connected Android phone battery, "
        "surfacing smart cooldown-gated alerts before you ask. "
        "Actions: start, stop, status, scan_now."
    ),
    "tier": "core",
    "brief": "Proactive background sentinel (clipboard errors, laptop+phone battery, RAM pressure).",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: start, stop, status, scan_now",
            },
            "telegram_alerts": {
                "type": "BOOLEAN",
                "description": "If true, also send critical alerts to your authorized Telegram bot.",
            },
            "interval_seconds": {
                "type": "INTEGER",
                "description": "Check interval in seconds (default 20, min 8, max 120).",
            },
        },
        "required": ["action"],
    },
}

_STOP = threading.Event()
_LOCK = threading.Lock()
_STATE = {
    "running": False,
    "telegram_alerts": False,
    "interval": 20,
    "alerts_sent": 0,
    "last_alert": "",
    "last_clip_sig": "",
}
_COOLDOWNS: dict[str, float] = {}

_ERROR_RE = re.compile(
    r"(Traceback \(most recent call last\)|"
    r"\b(?:SyntaxError|TypeError|ValueError|KeyError|AttributeError|ImportError|ModuleNotFoundError|NameError|ZeroDivisionError|PermissionError|RuntimeError)\b:|"
    r"\[WinError \d+\])",
)


def _can_alert(key: str, cooldown_s: float = 900.0) -> bool:
    now = time.monotonic()
    last = _COOLDOWNS.get(key, 0.0)
    if (now - last) < cooldown_s:
        return False
    _COOLDOWNS[key] = now
    return True


def _extract_error_headline(text: str) -> str:
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    for ln in reversed(lines):
        if _ERROR_RE.search(ln):
            return ln[:140]
    return lines[-1][:140] if lines else "Error detected in clipboard"


def _emit_alert(key: str, msg: str, player=None, speak: bool = False, critical: bool = False) -> None:
    _STATE["alerts_sent"] = int(_STATE.get("alerts_sent", 0)) + 1
    _STATE["last_alert"] = msg
    if player:
        try:
            player.write_log(f"[Autopilot] {msg}")
        except Exception:
            pass
        if speak and hasattr(player, "request_say"):
            try:
                player.request_say(f"Briefly alert the user in one sentence: {msg}")
            except Exception:
                pass
    if critical and _STATE.get("telegram_alerts"):
        try:
            from actions import send_message
            send_message._send_telegram_bot("telegram bot", f"Aura Autopilot: {msg}")
        except Exception:
            pass


def _run_checks(player=None, respect_cooldown: bool = True) -> list[str]:
    found: list[str] = []

    # 1. Laptop battery
    try:
        import psutil
        bat = psutil.sensors_battery()
        if bat is not None:
            if bat.percent <= 20 and not bat.power_plugged:
                if not respect_cooldown or _can_alert("pc_bat_low", 900.0):
                    m = f"Laptop battery is low at {int(bat.percent)}% — plug in your charger."
                    found.append(m)
                    _emit_alert("pc_bat_low", m, player=player, speak=True, critical=True)
            elif bat.percent >= 100 and bat.power_plugged:
                if not respect_cooldown or _can_alert("pc_bat_full", 1800.0):
                    m = "Laptop battery reached 100% — you can unplug to protect battery health."
                    found.append(m)
                    _emit_alert("pc_bat_full", m, player=player, speak=False, critical=False)
    except Exception:
        pass

    # 2. Laptop RAM pressure
    try:
        import psutil
        ram = psutil.virtual_memory()
        if ram.percent >= 90.0:
            if not respect_cooldown or _can_alert("pc_ram_high", 600.0):
                m = f"Laptop memory usage is high at {ram.percent:.0f}% — consider closing heavy apps."
                found.append(m)
                _emit_alert("pc_ram_high", m, player=player, speak=True, critical=False)
    except Exception:
        pass

    # 3. Clipboard error / traceback detector
    try:
        import pyperclip
        clip = str(pyperclip.paste() or "").strip()
        if clip and len(clip) <= 20000 and _ERROR_RE.search(clip):
            sig = f"{len(clip)}:{clip[:64]}:{clip[-64:]}"
            if not respect_cooldown or sig != _STATE.get("last_clip_sig"):
                _STATE["last_clip_sig"] = sig
                headline = _extract_error_headline(clip)
                m = f"Detected error in clipboard: {headline}"
                found.append(m)
                _emit_alert("clip_err", m, player=player, speak=False, critical=False)
    except Exception:
        pass

    # 4. Connected Android phone battery
    try:
        if android_bridge.pick_device():
            st = android_bridge.get_status()
            pbat = st.get("battery")
            if isinstance(pbat, int):
                if pbat <= 20 and not st.get("charging"):
                    if not respect_cooldown or _can_alert("phone_bat_low", 900.0):
                        m = f"Android phone ({st.get('model', 'Phone')}) battery is low at {pbat}%."
                        found.append(m)
                        _emit_alert("phone_bat_low", m, player=player, speak=True, critical=True)
                elif pbat >= 100 and st.get("charging"):
                    if not respect_cooldown or _can_alert("phone_bat_full", 1800.0):
                        m = f"Android phone ({st.get('model', 'Phone')}) is fully charged (100%)."
                        found.append(m)
                        _emit_alert("phone_bat_full", m, player=player, speak=False, critical=False)
    except Exception:
        pass

    return found


def _loop(interval: int, player=None) -> None:
    try:
        while not _STOP.is_set():
            _run_checks(player=player, respect_cooldown=True)
            _STOP.wait(timeout=max(8, min(120, int(interval))))
    finally:
        with _LOCK:
            _STATE["running"] = False


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "status").strip().lower()

        if action == "status":
            return outcome.done("autopilot", **_STATE)

        if action == "scan_now":
            findings = _run_checks(player=player, respect_cooldown=False)
            return outcome.done(
                "autopilot",
                issues=len(findings),
                findings=findings or ["All systems look healthy — no alerts."],
            )

        if action == "stop":
            _STOP.set()
            with _LOCK:
                _STATE["running"] = False
            return outcome.done("autopilot", running=False, message="Smart Proactive Autopilot stopped.")

        if action == "start":
            interval = max(8, min(120, int(params.get("interval_seconds") or 20)))
            tg = bool(params.get("telegram_alerts", False))
            with _LOCK:
                _STATE["telegram_alerts"] = tg
                _STATE["interval"] = interval
                if _STATE["running"]:
                    return outcome.done("autopilot", running=True, already_running=True, interval=interval)
                _STATE["running"] = True
                _STOP.clear()
            threading.Thread(
                target=_loop,
                args=(interval, player),
                daemon=True,
                name="aura-autopilot",
            ).start()
            return outcome.done(
                "autopilot",
                running=True,
                interval=interval,
                telegram_alerts=tg,
                message="Smart Proactive Autopilot armed.",
            )

        return outcome.failed("autopilot", f"Unknown action: {action}")
    except Exception as e:
        return outcome.failed("autopilot", str(e))
