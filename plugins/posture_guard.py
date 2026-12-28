"""
plugins/posture_guard.py — Smart Real-Time Posture, Attention & Wellness Guard.

Uses OpenCV YuNet face + 5-landmark detection with median multi-frame calibration:
1. 5-Landmark Posture & Neck Guard: slouching, too close, neck tilt, head drop
2. Shoulder-Surfing Shield: alerts when 2+ faces appear & optionally minimizes sensitive apps
3. Auto-Pause / Resume Media: pauses playback if you walk/look away, resumes on return
4. Drowsiness & Phone-Distraction Detector: separates nodding-off from sustained phone-gaze
5. Hands-Free Head Gestures: nod (advance Co-Pilot), shake (clear overlay)
6. True Ambient Auto-Brightness: background-only room luma + time-of-day curve via WMI/OS
7. Live Ergonomics & Focus Report on HUD (`action='report'`)
"""
from __future__ import annotations

import json
import math
import os
import statistics
import sys
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

from core import cameras, outcome

_BASE_DIR = Path(__file__).resolve().parent.parent
_DET_MODEL = _BASE_DIR / "models" / "face" / "face_detection_yunet_2023mar.onnx"
_CALIB_FILE = _BASE_DIR / "memory" / "posture_baseline.json"

_SENSITIVE_APPS = ("WhatsApp", "Telegram", "Discord")

PLUGIN = {
    "name": "posture_guard",
    "description": (
        "Smart Posture & Wellness Guard: 5-landmark posture & neck-tilt checks, "
        "Shoulder-Surfing Shield (2+ faces + optional privacy minimize), Auto-Pause "
        "Media on walk/look away, Drowsiness & Phone-Distraction detector, Head-Gesture "
        "shortcuts, Ambient Room-Light Auto-Brightness, and Focus Reports. "
        "Actions: calibrate, start, stop, status, score, report, set_options."
    ),
    "tier": "core",
    "brief": "Smart posture, privacy shield, auto-pause media, drowsiness & auto-brightness guard.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: calibrate, start, stop, status, score, report, set_options",
            },
            "shoulder_shield": {
                "type": "BOOLEAN",
                "description": "Alert when 2+ faces are detected behind you (default true).",
            },
            "privacy_minimize": {
                "type": "BOOLEAN",
                "description": "Auto-minimize sensitive apps like WhatsApp/Telegram when shoulder-surfing is detected (default false).",
            },
            "auto_pause_media": {
                "type": "BOOLEAN",
                "description": "Auto-pause media when you walk or look away, and resume on return (default false).",
            },
            "drowsiness_guard": {
                "type": "BOOLEAN",
                "description": "Detect repeated head-nods / drowsiness (default true).",
            },
            "auto_brightness": {
                "type": "BOOLEAN",
                "description": "Adjust screen brightness based on background room light + time of day (default false).",
            },
            "head_gestures": {
                "type": "BOOLEAN",
                "description": "Enable hands-free nod/shake shortcuts (default false).",
            },
            "voice_nudges": {
                "type": "BOOLEAN",
                "description": "Speak gentle reminders aloud (default false).",
            },
            "hud_feedback": {
                "type": "BOOLEAN",
                "description": "Shift Living HUD color on alerts (default true).",
            },
        },
        "required": ["action"],
    },
}

_LOCK = threading.RLock()
_STATE: dict = {
    "running": False,
    "stop_event": None,
    "thread": None,
    "alerts": 0,
    "good_checks": 0,
    "bad_checks": 0,
    "slouch_count": 0,
    "tilt_count": 0,
    "shield_count": 0,
    "brightness_changes": 0,
    "active_focus_s": 0.0,
    "away_s": 0.0,
    "last_issue": "",
    "last_luma": 0.0,
    "present": False,
    "options": {
        "shoulder_shield": True,
        "privacy_minimize": False,
        "auto_pause_media": True,
        "drowsiness_guard": True,
        "auto_brightness": True,
        "head_gestures": False,
        "voice_nudges": False,
        "hud_feedback": True,
    },
}


def _grab_frames(cv2, cam_idx: int, count: int = 1) -> list:
    cap = cv2.VideoCapture(cam_idx)
    if not cap.isOpened():
        cap.release()
        cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        cap.release()
        return []
    frames = []
    try:
        for _ in range(2):
            cap.read()
        for _ in range(max(1, count)):
            ok, f = cap.read()
            if ok and f is not None:
                frames.append(f)
            if count > 1:
                time.sleep(0.08)
        return frames
    finally:
        cap.release()


def _background_luma(frame, face_box: tuple[float, float, float, float] | None) -> float:
    """Measure room brightness outside the face box so screen-glare on the face
    does not skew the ambient light estimate."""
    import numpy as np
    if frame is None:
        return 128.0
    gray = frame.mean(axis=2) if frame.ndim == 3 else frame
    if face_box is None:
        return float(np.mean(gray))
    h, w = gray.shape[:2]
    fx, fy, fw, fh = face_box
    x0 = max(0, int(fx - fw * 0.2))
    y0 = max(0, int(fy - fh * 0.2))
    x1 = min(w, int(fx + fw * 1.2))
    y1 = min(h, int(fy + fh * 1.2))
    mask = np.ones((h, w), dtype=bool)
    mask[y0:y1, x0:x1] = False
    bg = gray[mask]
    return float(np.mean(bg)) if bg.size > 0 else float(np.mean(gray))


def _enhance_low_light(cv2, frame):
    """Apply gamma lift + LAB CLAHE on dim frames so face detection works with table lights off."""
    import numpy as np
    if frame is None:
        return frame
    mean_v = float(np.mean(frame))
    if mean_v >= 95.0:
        return frame
    # Gamma lift (<1.0 brightens shadows) scaled to darkness
    gamma = 0.42 if mean_v < 55.0 else 0.60
    lut = np.array([min(255, int(((i / 255.0) ** gamma) * 255.0)) for i in range(256)], dtype=np.uint8)
    bright = cv2.LUT(frame, lut)
    lab = cv2.cvtColor(bright, cv2.COLOR_BGR2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=3.5, tileGridSize=(8, 8))
    l_eq = clahe.apply(l_ch)
    return cv2.cvtColor(cv2.merge((l_eq, a_ch, b_ch)), cv2.COLOR_LAB2BGR)


def _haar_presence(cv2, frame) -> tuple[float, float, float, float] | None:
    """Fallback frontal face check for very dim scenes when YuNet misses."""
    try:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray = cv2.equalizeHist(gray)
        for fname in ("haarcascade_frontalface_default.xml", "haarcascade_frontalface_alt2.xml"):
            xml = os.path.join(cv2.data.haarcascades, fname)
            if not os.path.isfile(xml):
                continue
            cascade = cv2.CascadeClassifier(xml)
            rects = cascade.detectMultiScale(gray, scaleFactor=1.12, minNeighbors=4, minSize=(44, 44))
            if rects is None or len(rects) == 0:
                continue
            valid_rects = [r for r in rects if 0.7 <= (float(r[2]) / max(1.0, float(r[3]))) <= 1.3]
            if valid_rects:
                best = max(valid_rects, key=lambda r: int(r[2]) * int(r[3]))
                return float(best[0]), float(best[1]), float(best[2]), float(best[3])
        return None
    except Exception:
        return None


def _analyze_frame(cv2, det, frame) -> tuple[int, dict | None, float]:
    """Return (face_count, primary_landmarks, raw_background_room_luma)."""
    raw_luma = _background_luma(frame, None)
    work_frame = _enhance_low_light(cv2, frame)
    h, w = work_frame.shape[:2]
    det.setInputSize((w, h))
    _ok, faces = det.detect(work_frame)
    valid = (
        [f for f in faces if float(f[-1]) >= 0.35 and float(f[2]) >= 28 and float(f[3]) >= 28]
        if faces is not None and len(faces) > 0 else []
    )
    if not valid:
        haar_box = _haar_presence(cv2, work_frame)
        if haar_box is None:
            return 0, None, round(raw_luma, 1)
        fx, fy, fw, fh = haar_box
        luma = _background_luma(frame, (fx, fy, fw, fh))
        return 1, {
            "cy": round((fy + fh / 2.0) / float(max(1, h)), 4),
            "fh": round(fh / float(max(1, h)), 4),
            "roll_deg": 0.0,
            "pitch": 0.25,
            "yaw": 0.0,
            "yaw_signed": 0.0,
        }, round(luma, 1)

    best = max(valid, key=lambda f: float(f[2]) * float(f[3]))
    fx, fy, fw, fh = float(best[0]), float(best[1]), float(best[2]), float(best[3])
    rx, ry = float(best[4]), float(best[5])
    lx, ly = float(best[6]), float(best[7])
    nx, ny = float(best[8]), float(best[9])

    eye_dx = lx - rx
    eye_dy = ly - ry
    roll_deg = math.degrees(math.atan2(eye_dy, eye_dx)) if abs(eye_dx) > 1e-3 else 0.0
    eye_mid_y = (ry + ly) / 2.0
    pitch_ratio = (ny - eye_mid_y) / fh
    eye_mid_x = (rx + lx) / 2.0
    eye_span = max(10.0, math.hypot(eye_dx, eye_dy))
    yaw_signed = (nx - eye_mid_x) / eye_span

    luma = _background_luma(frame, (fx, fy, fw, fh))
    lm = {
        "cy": round((fy + fh / 2.0) / float(max(1, h)), 4),
        "fh": round(fh / float(max(1, h)), 4),
        "roll_deg": round(roll_deg, 2),
        "pitch": round(pitch_ratio, 4),
        "yaw": round(abs(yaw_signed), 4),
        "yaw_signed": round(yaw_signed, 4),
    }
    return len(valid), lm, round(luma, 1)


def _save_baseline(base: dict) -> None:
    _CALIB_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = _CALIB_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(base, indent=2), encoding="utf-8")
    os.replace(tmp, _CALIB_FILE)


def _load_baseline() -> dict:
    if _CALIB_FILE.is_file():
        try:
            d = json.loads(_CALIB_FILE.read_text(encoding="utf-8"))
            if isinstance(d, dict) and "cy" in d and "fh" in d:
                return {
                    "cy": float(d["cy"]),
                    "fh": float(d["fh"]),
                    "roll_deg": float(d.get("roll_deg", 0.0)),
                    "pitch": float(d.get("pitch", 0.25)),
                }
        except Exception:
            pass
    return {"cy": 0.45, "fh": 0.24, "roll_deg": 0.0, "pitch": 0.25}


def _evaluate_posture(cur: dict, base: dict) -> tuple[str, str]:
    """Return (category, human_message) or ('', '')."""
    if cur["fh"] > base["fh"] * 1.42:
        return "distance", "You are leaning very close to the screen—sit back a little."
    if cur["cy"] > base["cy"] + 0.11:
        return "slouch", "Posture check: looks like you're slouching—straighten your back."
    if abs(cur["roll_deg"] - base.get("roll_deg", 0.0)) > 15.0:
        return "tilt", "Neck check: your head is tilted sideways—relax and level your shoulders."
    if cur["pitch"] > base.get("pitch", 0.25) + 0.14:
        return "pitch", "Head-drop check: you're craning forward/down—lift your chin slightly."
    return "", ""


def _detect_drowsiness(pitch_hist: list[float], base_pitch: float) -> bool:
    """True on nodding-off oscillations (deep chin-drop spikes mixed with recovery)."""
    if len(pitch_hist) < 4:
        return False
    recent = pitch_hist[-5:]
    deep = sum(1 for p in recent if p > base_pitch + 0.19)
    normal = sum(1 for p in recent if p <= base_pitch + 0.10)
    return deep >= 2 and normal >= 1


def _detect_head_gesture(yaw_hist: list[float], pitch_hist: list[float]) -> str:
    if len(yaw_hist) >= 3 and (max(yaw_hist[-3:]) - min(yaw_hist[-3:])) >= 0.42:
        return "shake"
    if len(pitch_hist) >= 3 and (max(pitch_hist[-3:]) - min(pitch_hist[-3:])) >= 0.26:
        return "nod"
    return ""


def _target_brightness_for_luma(luma: float, hour: int | None = None) -> int:
    """Compute comfortable target brightness (25-90%) from background room luma,
    real local sunrise/sunset & cloud cover % (via live_location when available)."""
    h = datetime.now().hour if hour is None else int(hour)
    is_night = (h >= 22 or h <= 6)
    cloud_dim = 0
    if hour is None:
        try:
            from core import live_location as _ll
            snap = _ll._load_cached_snapshot()
            w = (snap.get("weather") or {}) if snap.get("ok") else {}
            if "is_day" in w:
                is_night = not bool(w["is_day"])
            if not is_night and w.get("cloud_pct") is not None and int(w["cloud_pct"]) >= 75:
                cloud_dim = -6
        except Exception:
            pass
    norm = max(0.0, min(1.0, (float(luma) - 25.0) / 165.0))
    base = int(round(30 + norm * 55)) + cloud_dim
    if is_night:
        base = min(base, 58)
    return max(25, min(90, base))


def _is_known_guest_face(embedding) -> str:
    """Return 'Name (role)' if a second face belongs to an enrolled family/friend, else ''."""
    try:
        from core import face_memory as fm
        res = fm.match_face(embedding, strict=False, owner_only=False)
        if res.status == "known" and res.role in ("family", "friend", "trusted", "colleague"):
            return f"{res.name} ({res.role})"
    except Exception:
        pass
    return ""


def _media_play_pause() -> None:
    if sys.platform == "win32":
        try:
            import ctypes
            user32 = ctypes.WinDLL("user32")
            VK_MEDIA_PLAY_PAUSE = 0xB3
            user32.keybd_event(VK_MEDIA_PLAY_PAUSE, 0, 0, 0)
            user32.keybd_event(VK_MEDIA_PLAY_PAUSE, 0, 0x0002, 0)
            return
        except Exception:
            pass
    try:
        from actions.computer_settings import media_play_pause
        media_play_pause()
    except Exception:
        pass


def _apply_brightness(pct: int) -> tuple[bool, int | None]:
    """Use computer_settings.brightness_get/set directly for reliable WMI/OS control."""
    try:
        from actions.computer_settings import brightness_get, brightness_set
        cur = brightness_get()
        if cur is not None and abs(int(pct) - int(cur)) < 5:
            return False, cur
        brightness_set(int(pct))
        return True, cur
    except Exception:
        return False, None


def _minimize_sensitive_apps(player) -> list[str]:
    minimized: list[str] = []
    try:
        from actions.window_control import window_control
        for app in _SENSITIVE_APPS:
            res = window_control({"action": "minimize", "app": app}, player=player)
            if "status=done" in str(res):
                minimized.append(app)
    except Exception:
        pass
    return minimized


def _posture_score() -> int:
    with _LOCK:
        g = _STATE["good_checks"]
        b = _STATE["bad_checks"]
    total = g + b
    return 100 if total == 0 else max(0, min(100, round((g / total) * 100)))


def _build_report_markdown() -> str:
    with _LOCK:
        sc = _posture_score()
        focus_m = round(_STATE["active_focus_s"] / 60.0, 1)
        away_m = round(_STATE["away_s"] / 60.0, 1)
        slouch = _STATE["slouch_count"]
        tilt = _STATE["tilt_count"]
        shield = _STATE["shield_count"]
        bright = _STATE["brightness_changes"]
        luma = _STATE["last_luma"]
    return (
        f"# Posture & Wellness Report\n\n"
        f"- **Posture Score:** {sc}%\n"
        f"- **Active Focus Time:** {focus_m} min (Away: {away_m} min)\n"
        f"- **Slouch / Distance Alerts:** {slouch}\n"
        f"- **Neck Tilt Alerts:** {tilt}\n"
        f"- **Privacy Shield Triggers:** {shield}\n"
        f"- **Ambient Brightness Adjustments:** {bright} (Last room luma: {luma})\n"
    )


def _notify(msg: str, player, voice: bool = False) -> None:
    if player:
        player.write_log(msg)
    if voice:
        try:
            from core import intercom
            intercom.speak_aloud(msg, prefer_speakers=False)
        except Exception:
            pass


def _guard_loop(player, stop_event: threading.Event) -> None:
    try:
        import cv2
        if not _DET_MODEL.is_file():
            if player:
                player.write_log("POSTURE: Face detection model missing in models/face/.")
            return
        det = cv2.FaceDetectorYN.create(str(_DET_MODEL), "", (320, 320), 0.35, 0.3, 5000)
        cam_idx = cameras.selected_index() if hasattr(cameras, "selected_index") else 0
        base = _load_baseline()

        bad_streak = 0
        away_streak = 0
        look_away_streak = 0
        media_paused_by_guard = False
        last_nudge_at = 0.0
        last_shield_at = 0.0
        last_drowsy_at = 0.0
        last_bright_at = 0.0
        last_gesture_at = 0.0
        last_tick = time.monotonic()
        active_focus_s = 0.0
        away_s = 0.0
        last_break_nudge_s = 0.0
        hud_shifted = False

        pitch_hist: deque[float] = deque(maxlen=6)
        yaw_hist: deque[float] = deque(maxlen=6)

        while not stop_event.is_set():
            with _LOCK:
                opts = dict(_STATE["options"])

            poll_s = 2.0 if opts.get("head_gestures") else 4.0
            frames = _grab_frames(cv2, cam_idx, count=1)
            now = time.monotonic()
            dt = min(30.0, max(1.0, now - last_tick))
            last_tick = now

            if frames:
                face_count, m, luma = _analyze_frame(cv2, det, frames[0])
            else:
                face_count, m, luma = 0, None, 128.0

            with _LOCK:
                _STATE["last_luma"] = luma

            # 1. Shoulder-Surfing Shield
            if opts.get("shoulder_shield") and face_count >= 2 and (now - last_shield_at) >= 45.0:
                last_shield_at = now
                with _LOCK:
                    _STATE["alerts"] += 1
                    _STATE["shield_count"] += 1
                extra = ""
                if opts.get("privacy_minimize"):
                    hid = _minimize_sensitive_apps(player)
                    if hid:
                        extra = f" Minimized: {', '.join(hid)}."
                _notify(
                    f"PRIVACY SHIELD: {face_count} faces detected in front of your screen!{extra}",
                    player,
                    voice=bool(opts.get("voice_nudges")),
                )
                if opts.get("hud_feedback") and player and hasattr(player, "set_hud_mood_color"):
                    player.set_hud_mood_color("#ff3355")
                    hud_shifted = True

            # 2. Presence & Auto-Pause / Resume Media
            if m is None:
                away_streak += 1
                away_s += dt
                with _LOCK:
                    _STATE["present"] = False
                    _STATE["away_s"] = away_s
                if opts.get("auto_pause_media") and not media_paused_by_guard and away_streak >= 2 and (away_streak * poll_s) >= 8.0:
                    _media_play_pause()
                    media_paused_by_guard = True
                    if player:
                        player.write_log("FOCUS: Paused media (you stepped away).")
                if (away_streak * poll_s) >= 180.0:
                    active_focus_s = 0.0
                    last_break_nudge_s = 0.0
            else:
                away_streak = 0
                active_focus_s += dt
                with _LOCK:
                    _STATE["present"] = True
                    _STATE["active_focus_s"] = active_focus_s

                looking_away = m["yaw"] > 0.34
                look_away_streak = (look_away_streak + 1) if looking_away else 0

                if opts.get("auto_pause_media"):
                    if not media_paused_by_guard and looking_away and (look_away_streak * poll_s) >= 6.0:
                        _media_play_pause()
                        media_paused_by_guard = True
                        if player:
                            player.write_log("FOCUS: Paused media (you looked away).")
                    elif media_paused_by_guard and not looking_away:
                        _media_play_pause()
                        media_paused_by_guard = False
                        if player:
                            player.write_log("FOCUS: Resumed media (welcome back).")

                pitch_hist.append(m["pitch"])
                yaw_hist.append(m["yaw_signed"])

                # 3. Hands-Free Head Gestures
                if opts.get("head_gestures") and (now - last_gesture_at) >= 5.0:
                    gest = _detect_head_gesture(list(yaw_hist), list(pitch_hist))
                    if gest == "nod":
                        last_gesture_at = now
                        try:
                            from plugins import screen_copilot
                            if getattr(screen_copilot, "_STATE", {}).get("active"):
                                screen_copilot.run({"action": "next"}, player=player)
                                if player:
                                    player.write_log("GESTURE: Head-nod → advanced Screen Co-Pilot.")
                        except Exception:
                            pass
                    elif gest == "shake":
                        last_gesture_at = now
                        if player:
                            player.clear_screen_highlights()
                            player.write_log("GESTURE: Head-shake → cleared screen overlay.")

                # 4. Drowsiness Detector
                if opts.get("drowsiness_guard") and (now - last_drowsy_at) >= 180.0:
                    if _detect_drowsiness(list(pitch_hist), base.get("pitch", 0.25)):
                        last_drowsy_at = now
                        with _LOCK:
                            _STATE["alerts"] += 1
                        _notify(
                            "DROWSINESS ALERT: Looks like you're nodding off—want to save and run Night Shift?",
                            player,
                            voice=True,
                        )

                # 5. Posture & Neck Check
                cat, issue = _evaluate_posture(m, base)
                if issue:
                    bad_streak += 1
                    with _LOCK:
                        _STATE["bad_checks"] += 1
                        if cat in ("slouch", "distance", "pitch"):
                            _STATE["slouch_count"] += 1
                        elif cat == "tilt":
                            _STATE["tilt_count"] += 1
                    if bad_streak >= 2 and (now - last_nudge_at) >= 300.0:
                        last_nudge_at = now
                        bad_streak = 0
                        with _LOCK:
                            _STATE["alerts"] += 1
                            _STATE["last_issue"] = issue
                        _notify(f"POSTURE: {issue}", player, voice=bool(opts.get("voice_nudges")))
                        if opts.get("hud_feedback") and player and hasattr(player, "set_hud_mood_color"):
                            player.set_hud_mood_color("#ffb020")
                            hud_shifted = True
                else:
                    bad_streak = 0
                    with _LOCK:
                        _STATE["good_checks"] += 1
                    if hud_shifted and player and hasattr(player, "set_hud_mood_color"):
                        try:
                            from plugins import living_hud
                            player.set_hud_mood_color(living_hud._saved_default_color())
                        except Exception:
                            pass
                        hud_shifted = False

                # 6. Ambient Room-Light Auto-Brightness (direct WMI/OS brightness_set)
                if opts.get("auto_brightness") and (last_bright_at == 0.0 or (now - last_bright_at) >= 10.0):
                    target_b = _target_brightness_for_luma(luma)
                    changed, prev_b = _apply_brightness(target_b)
                    last_bright_at = now
                    if changed:
                        with _LOCK:
                            _STATE["brightness_changes"] += 1
                        if player:
                            player.write_log(
                                f"LIGHT: Room luma {luma:.0f} → brightness {prev_b}% → {target_b}%."
                            )

                # 7. 45-Minute Eye Break Reminder
                if (active_focus_s - last_break_nudge_s) >= 2700.0:
                    last_break_nudge_s = active_focus_s
                    mins = int(active_focus_s // 60)
                    _notify(
                        f"FOCUS: You've been actively at your screen for {mins} minutes—take a 2-minute eye break.",
                        player,
                        voice=bool(opts.get("voice_nudges")),
                    )

            if stop_event.wait(poll_s):
                break
    except Exception as e:
        if player:
            player.write_log(f"POSTURE error: {e}")
    finally:
        with _LOCK:
            if _STATE.get("stop_event") is stop_event:
                _STATE["running"] = False
                _STATE["stop_event"] = None
                _STATE["thread"] = None


def _update_options(params: dict) -> dict:
    with _LOCK:
        for k in list(_STATE["options"]):
            if k in params and params[k] is not None:
                _STATE["options"][k] = bool(params[k])
        return dict(_STATE["options"])


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "status").strip().lower()

        if action == "set_options":
            opts = _update_options(params)
            enabled = [k for k, v in opts.items() if v]
            return outcome.done("Updated Posture Guard options. Active: " + (", ".join(enabled) or "none"))

        if action == "report":
            rep = _build_report_markdown()
            if player:
                player.show_content("Posture & Wellness Report", rep)
            return outcome.done(rep)

        if action in ("status", "score"):
            with _LOCK:
                running = _STATE["running"]
                alerts = _STATE["alerts"]
                mins = round(_STATE["active_focus_s"] / 60.0, 1)
                last_issue = _STATE["last_issue"]
                enabled = [k for k, v in _STATE["options"].items() if v]
            sc = _posture_score()
            return (
                f"Posture & Wellness Guard is {'active' if running else 'idle'}. "
                f"Posture Score: {sc}% | Active focus: {mins} min | Alerts: {alerts} | "
                f"Features: {', '.join(enabled)}"
                + (f" | Last check: {last_issue}" if last_issue else ".")
            )

        if action == "stop":
            with _LOCK:
                ev = _STATE.get("stop_event")
                _STATE["running"] = False
                _STATE["stop_event"] = None
            if ev is not None:
                ev.set()
            return outcome.done(f"Posture & Wellness Guard stopped. Session Posture Score: {_posture_score()}%.")

        if action == "calibrate":
            import cv2
            if not _DET_MODEL.is_file():
                return outcome.failed("posture_guard", "face detection model is missing")
            det = cv2.FaceDetectorYN.create(str(_DET_MODEL), "", (320, 320), 0.35, 0.3, 5000)
            cam_idx = cameras.selected_index() if hasattr(cameras, "selected_index") else 0
            frames = _grab_frames(cv2, cam_idx, count=5)
            samples = []
            for f in frames:
                _cnt, m, _luma = _analyze_frame(cv2, det, f)
                if m is not None:
                    samples.append(m)
            if not samples:
                return outcome.failed("posture_guard", "no face detected—sit upright facing the camera and try again")
            avg = {
                k: round(statistics.median(s[k] for s in samples), 4)
                for k in ("cy", "fh", "roll_deg", "pitch")
            }
            _save_baseline(avg)
            return outcome.done(
                f"Calibrated upright posture (median of {len(samples)} frames): "
                f"height={avg['cy']}, distance={avg['fh']}, tilt={avg['roll_deg']}°."
            )

        if action == "start":
            opts = _update_options(params)
            with _LOCK:
                old = _STATE.get("stop_event")
                if old is not None:
                    old.set()
                ev = threading.Event()
                t = threading.Thread(
                    target=_guard_loop,
                    args=(player, ev),
                    daemon=True,
                    name="posture-guard",
                )
                _STATE.update({
                    "running": True,
                    "stop_event": ev,
                    "thread": t,
                    "alerts": 0,
                    "good_checks": 0,
                    "bad_checks": 0,
                    "slouch_count": 0,
                    "tilt_count": 0,
                    "shield_count": 0,
                    "brightness_changes": 0,
                    "active_focus_s": 0.0,
                    "away_s": 0.0,
                    "last_issue": "",
                })
            t.start()
            enabled = [k for k, v in opts.items() if v]
            return outcome.started(
                "Smart Posture & Wellness Guard started (" + ", ".join(enabled) + ")."
            )

        return outcome.failed("posture_guard", f"unknown action '{action}'")
    except Exception as e:
        return outcome.failed("posture_guard", f"{type(e).__name__}: {e}")
