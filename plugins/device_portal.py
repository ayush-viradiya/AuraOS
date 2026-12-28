"""
plugins/device_portal.py — Aura Shadow Sync: Phone <-> Laptop Continuity Portal.

Gives Aura OS Apple-Continuity-style magic between your Windows laptop and
connected Android phone (over USB or Wireless ADB):
- handoff_to_phone  : send laptop clipboard URL/text (or a given URL) and open it live on phone
- latest_photo      : grab the newest photo/screenshot from your phone -> Desktop/JARVIS_Outputs/
- pull_latest_file  : grab the newest file from /sdcard/Download/ -> Desktop/JARVIS_Outputs/
- send_to_phone     : push any laptop file straight into phone Downloads
- ring_phone        : wake phone, raise volume, and trigger an alert to help find it
- bridge_status     : show live side-by-side Laptop + Android Phone status in the HUD
"""
from __future__ import annotations

import re
import urllib.parse
from pathlib import Path

from core import android_bridge, outcome

PLUGIN = {
    "name": "device_portal",
    "description": (
        "Seamless Phone <-> Laptop continuity portal ('Aura Shadow Sync'). "
        "Actions: bridge_status, handoff_to_phone, latest_photo, pull_latest_file, "
        "send_to_phone, ring_phone."
    ),
    "tier": "core",
    "brief": "Laptop <-> Android continuity portal (handoff URL/text, pull latest photo/file, ring phone).",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": (
                    "One of: bridge_status, handoff_to_phone, latest_photo, "
                    "pull_latest_file, send_to_phone, ring_phone"
                ),
            },
            "url_or_text": {
                "type": "STRING",
                "description": "URL or text to hand off to the phone (defaults to laptop clipboard).",
            },
            "file_path": {
                "type": "STRING",
                "description": "Laptop file path for send_to_phone.",
            },
            "source": {
                "type": "STRING",
                "description": "For latest_photo: 'camera' (default), 'screenshots', or 'any'.",
            },
        },
        "required": ["action"],
    },
}

_OUT_DIR = Path.home() / "Desktop" / "JARVIS_Outputs"


def _latest_remote_file(folders: list[str], exts: tuple[str, ...] = ()) -> str | None:
    for folder in folders:
        rc, out, _ = android_bridge._run(
            ["shell", f"ls -1t '{folder}' 2>/dev/null | head -n 20"],
            timeout=10.0,
        )
        if rc != 0 or not out.strip():
            continue
        for line in out.splitlines():
            name = line.strip()
            if not name or name.startswith("."):
                continue
            if exts and not name.lower().endswith(exts):
                continue
            return f"{folder.rstrip('/')}/{name}"
    return None


def _get_laptop_clipboard() -> str:
    try:
        import pyperclip
        return str(pyperclip.paste() or "").strip()
    except Exception:
        return ""


def _bridge_status(player=None) -> str:
    import psutil

    bat_pc = psutil.sensors_battery()
    pc_bat = f"{int(bat_pc.percent)}% ({'charging' if bat_pc.power_plugged else 'battery'})" if bat_pc else "AC"
    ram = psutil.virtual_memory()
    cpu = psutil.cpu_percent(interval=0.1)
    phone = android_bridge.get_status()

    lines = [
        "=== AURA SHADOW SYNC BRIDGE ===",
        "",
        "LAPTOP",
        f"  CPU: {cpu:.0f}% | RAM: {ram.percent:.0f}% | Power: {pc_bat}",
        "",
        "ANDROID PHONE",
    ]
    if phone.get("connected"):
        lines.extend(
            [
                f"  Device: {phone.get('model')} (Android {phone.get('android')})",
                f"  Battery: {phone.get('battery')}% ({'charging' if phone.get('charging') else 'battery'})",
                f"  Screen: {'ON' if phone.get('screen_awake') else 'OFF'} | Locked: {'YES' if phone.get('locked') else 'NO'}",
                f"  Active App: {phone.get('foreground_app') or 'none'}",
                f"  Resolution: {phone.get('resolution')}",
            ]
        )
    else:
        lines.append(f"  Status: Disconnected ({phone.get('message', 'no device')})")

    panel_text = "\n".join(lines)
    if player and hasattr(player, "show_content"):
        try:
            player.show_content("Aura Shadow Sync", panel_text)
        except Exception:
            pass
    return outcome.done(
        "device_portal",
        pc_cpu=cpu,
        pc_ram=ram.percent,
        phone_connected=bool(phone.get("connected")),
        phone_model=phone.get("model") or "",
        phone_battery=phone.get("battery"),
        phone_app=phone.get("foreground_app") or "",
    )


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "bridge_status").strip().lower()

        if action == "bridge_status":
            return _bridge_status(player=player)

        if action == "handoff_to_phone":
            payload = str(params.get("url_or_text") or "").strip() or _get_laptop_clipboard()
            if not payload:
                return outcome.ask("device_portal", "what URL or text to send to your phone")
            dev = android_bridge.pick_device()
            if not dev:
                return outcome.failed("device_portal", "No authorized Android phone connected.")
            android_bridge.press_key("wake", serial=dev)
            if re.match(r"^https?://", payload, re.I):
                rc, _, err = android_bridge._run(
                    ["shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", payload],
                    serial=dev,
                    timeout=10.0,
                )
                return (
                    outcome.done("device_portal", handed_off=payload, mode="url")
                    if rc == 0
                    else outcome.failed("device_portal", f"Failed to open URL on phone: {err}")
                )
            # Non-URL text -> open Google search on phone so it's immediately usable even on locked IMEs.
            q_url = "https://www.google.com/search?q=" + urllib.parse.quote_plus(payload[:200])
            rc, _, err = android_bridge._run(
                ["shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", q_url],
                serial=dev,
                timeout=10.0,
            )
            return (
                outcome.done("device_portal", handed_off=payload[:80], mode="text_search")
                if rc == 0
                else outcome.failed("device_portal", f"Failed to hand off text: {err}")
            )

        if action in ("latest_photo", "pull_latest_file"):
            dev = android_bridge.pick_device()
            if not dev:
                return outcome.failed("device_portal", "No authorized Android phone connected.")
            src = str(params.get("source") or "").strip().lower()
            img_exts: tuple[str, ...] = ()
            if src == "screenshots":
                folders = ["/sdcard/Pictures/Screenshots", "/sdcard/DCIM/Screenshots"]
                img_exts = (".png", ".jpg", ".jpeg", ".webp")
            elif src == "camera":
                folders = ["/sdcard/DCIM/Camera"]
                img_exts = (".jpg", ".jpeg", ".png", ".webp")
            elif action == "pull_latest_file" and src in ("", "download", "downloads"):
                folders = ["/sdcard/Download"]
            else:
                folders = ["/sdcard/Pictures/Screenshots", "/sdcard/DCIM/Camera", "/sdcard/DCIM/Screenshots"]
                img_exts = (".png", ".jpg", ".jpeg", ".webp")

            remote = _latest_remote_file(folders, exts=img_exts)
            if not remote:
                return outcome.failed("device_portal", f"No matching files found in {', '.join(folders)}.")
            _OUT_DIR.mkdir(parents=True, exist_ok=True)
            local = _OUT_DIR / Path(remote).name
            ok, msg = android_bridge.pull_file(remote, str(local), serial=dev)
            if ok and local.is_file():
                if player:
                    try:
                        player.write_log(f"Shadow Sync pulled: {local.name}")
                    except Exception:
                        pass
                return outcome.done("device_portal", remote=remote, local_path=str(local))
            return outcome.failed("device_portal", msg or "Pull failed.")

        if action == "send_to_phone":
            raw_fp = str(params.get("file_path") or "").strip()
            url_or_txt = str(params.get("url_or_text") or "").strip()
            # If the model passed a URL/text (or no file_path), hand it off directly to phone!
            if url_or_txt or not raw_fp or re.match(r"^https?://", raw_fp, re.I):
                handoff_payload = url_or_txt or raw_fp or _get_laptop_clipboard()
                if not handoff_payload:
                    return outcome.ask("device_portal", "what link, text, or file to send to your phone")
                return run({"action": "handoff_to_phone", "url_or_text": handoff_payload}, player=player, session_memory=session_memory)
            fp = Path(raw_fp)
            if not fp.is_file():
                return outcome.failed("device_portal", f"Laptop file not found: {fp}")
            remote = f"/sdcard/Download/{fp.name}"
            ok, msg = android_bridge.push_file(str(fp), remote)
            return (
                outcome.done("device_portal", local_path=str(fp), remote=remote)
                if ok
                else outcome.failed("device_portal", msg)
            )

        if action == "ring_phone":
            import math
            import struct
            import tempfile
            import time as _t
            import wave

            dev = android_bridge.pick_device()
            if not dev:
                return outcome.failed("device_portal", "No authorized Android phone connected.")
            android_bridge.press_key("wake", serial=dev)
            android_bridge.set_volume(95, stream="ring", serial=dev)
            android_bridge.set_volume(95, stream="music", serial=dev)
            android_bridge.set_volume(95, stream="alarm", serial=dev)

            # Generate a crisp, unmistakable 3-second chime WAV locally (zero deps/internet).
            wav_local = Path(tempfile.gettempdir()) / "aura_ring.wav"
            if not wav_local.is_file():
                sr = 22050
                dur = 3.0
                n = int(sr * dur)
                with wave.open(str(wav_local), "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(sr)
                    frames = bytearray()
                    for i in range(n):
                        t = i / sr
                        # Alternating bright chime frequencies (880Hz / 1175Hz)
                        freq = 880.0 if int(t * 4) % 2 == 0 else 1174.66
                        env = 0.85 * (1.0 - (t % 0.25) / 0.25)
                        sample = int(32767.0 * env * math.sin(2.0 * math.pi * freq * t))
                        frames.extend(struct.pack("<h", max(-32767, min(32767, sample))))
                    wf.writeframes(bytes(frames))

            remote_wav = "/sdcard/Download/aura_ring.wav"
            android_bridge.push_file(str(wav_local), remote_wav, serial=dev)

            # Trigger playback with Android's media viewer + strong vibration pulses.
            android_bridge._run(
                [
                    "shell", "am", "start",
                    "-a", "android.intent.action.VIEW",
                    "-d", f"file://{remote_wav}",
                    "-t", "audio/wav",
                ],
                serial=dev,
                timeout=8.0,
            )
            for _ in range(3):
                android_bridge._run(
                    ["shell", "cmd", "vibrator_manager", "synced", "oneshot", "650"],
                    serial=dev,
                    timeout=5.0,
                )
                _t.sleep(0.35)
            return outcome.done(
                "device_portal",
                message="Woke phone, raised volume to 95%, played Aura ring chime, and vibrated 3 times.",
            )

        return outcome.failed("device_portal", f"Unknown action: {action}")
    except Exception as e:
        return outcome.failed("device_portal", str(e))
