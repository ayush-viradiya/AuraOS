"""
plugins/sentry_mode.py — Biometric Sentry Mode + Telegram Intruder Alert & Intercom.

Watches the webcam when armed:
- If the enrolled owner is seen (memory/face_owner.json), stays quiet / unlocks Sentry lock.
- If an unknown person is seen for 2 consecutive checks, snaps a webcam photo to
  Telegram with remote /say, /lock, and /alarm controls and logs a security alert.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from core import cameras, inputlock, outcome

_BASE_DIR = Path(__file__).resolve().parent.parent
_DET_MODEL = _BASE_DIR / "models" / "face" / "face_detection_yunet_2023mar.onnx"
_REC_MODEL = _BASE_DIR / "models" / "face" / "face_recognition_sface_2021dec_int8.onnx"
_OWNER_FILE = _BASE_DIR / "memory" / "face_owner.json"

_COSINE_THRESHOLD = 0.45
_MIN_FACE_PX = 40
_ALERT_COOLDOWN_S = 25.0

PLUGIN = {
    "name": "sentry_mode",
    "description": (
        "Arm or disarm Biometric Sentry Mode (watches webcam when you step away, "
        "snaps intruder photos to Telegram with remote /say, /lock, and /alarm controls). "
        "Actions: arm, disarm, status, snap, speak."
    ),
    "tier": "core",
    "brief": "Biometric Sentry Mode & Telegram intruder alerts (arm, disarm, status, snap, speak).",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: arm, disarm, status, snap, speak",
            },
            "lock_on_intruder": {
                "type": "BOOLEAN",
                "description": "Whether to lock assistant input when an unknown face is seen (default true).",
            },
            "text": {
                "type": "STRING",
                "description": "Message to speak through laptop speakers (for action='speak').",
            },
            "prefer_speakers": {
                "type": "BOOLEAN",
                "description": "Force playback on built-in laptop speakers instead of Bluetooth (default true).",
            },
        },
        "required": ["action"],
    },
}

_LOCK = threading.Lock()
_STATE: dict = {
    "armed": False,
    "stop_event": None,
    "thread": None,
    "alerts_sent": 0,
    "last_alert": "",
    "sentry_locked": False,
}


def _load_owner_embedding():
    if not _OWNER_FILE.is_file():
        return None
    try:
        import numpy as np
        data = json.loads(_OWNER_FILE.read_text(encoding="utf-8"))
        vec = data.get("embedding")
        if not isinstance(vec, list) or not vec:
            return None
        arr = np.asarray(vec, dtype=np.float32).reshape(1, -1)
        norm = float(np.linalg.norm(arr))
        return arr / norm if norm > 1e-8 else None
    except Exception:
        return None


def _grab_webcam_bytes() -> bytes:
    """Capture one JPEG frame from the default camera for Telegram /snap."""
    try:
        from actions.screen_processor import _capture_camera
        img_b, _mime = _capture_camera()
        if img_b:
            return img_b
    except Exception:
        pass
    try:
        import cv2
        from core import cameras
        cam_idx = cameras.chosen()
        frame = _grab_one_frame(cv2, 0 if cam_idx is None else int(cam_idx))
        if frame is None:
            return b""
        ok, buf = cv2.imencode(".jpg", frame)
        return bytes(buf) if ok else b""
    except Exception:
        return b""


def _sentry_alert_markup() -> dict:
    return {
        "inline_keyboard": [
            [
                {"text": "🔊 Speak Warning", "callback_data": "cb:sentry_speak"},
                {"text": "🔒 Lock PC", "callback_data": "cb:lock"},
            ],
            [
                {"text": "📷 Snap Again", "callback_data": "cb:snap"},
                {"text": "✅ Ignore", "callback_data": "cb:sentry_ignore"},
            ],
        ]
    }


def _send_telegram_alert(jpg_bytes: bytes, caption: str) -> tuple[bool, str]:
    try:
        from core import telegram
        mgr = telegram.manager()
        if mgr is None:
            return False, "Telegram remote manager is not running"
        status = mgr.status()
        chat_id = status.get("chat_id") or status.get("active_chat_id")
        if not chat_id:
            ids = mgr._authorized_chat_ids()
            if ids:
                chat_id = next(iter(ids))
        if not chat_id:
            uids = mgr._authorized_ids()
            if uids:
                chat_id = next(iter(uids))
        if not chat_id:
            return False, "no active or authorized Telegram chat ID yet"
        markup = _sentry_alert_markup()
        loop = getattr(mgr, "_loop", None)
        if loop and loop.is_running():
            import asyncio
            fut = asyncio.run_coroutine_threadsafe(
                mgr.send_photo_bytes(
                    int(chat_id),
                    jpg_bytes,
                    filename="sentry-intruder.jpg",
                    caption=caption,
                    source="sentry",
                    reply_markup=markup,
                ),
                loop,
            )
            ok = bool(fut.result(timeout=15.0))
            if ok:
                return True, "sent"
        # Direct HTTP fallback via Bot API if mgr loop is unavailable or failed
        token = str(getattr(mgr, "_token", "") or "").strip()
        if not token:
            try:
                from memory.config_manager import load_api_keys
                token = str((load_api_keys() or {}).get("telegram_bot_token") or "").strip()
            except Exception:
                token = ""
        if token and chat_id:
            import json
            import requests
            r = requests.post(
                f"https://api.telegram.org/bot{token}/sendPhoto",
                data={
                    "chat_id": str(chat_id),
                    "caption": caption[:1024],
                    "reply_markup": json.dumps(markup),
                },
                files={"photo": ("sentry-intruder.jpg", jpg_bytes, "image/jpeg")},
                timeout=12,
            )
            if r.ok:
                return True, "sent"
            return False, f"Telegram HTTP {r.status_code}"
        return False, "Telegram event loop is not running"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def _enhance_low_light(cv2, frame):
    """Apply CLAHE on luminance channel for dim-room face detection."""
    try:
        lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
        l_ch, a_ch, b_ch = cv2.split(lab)
        clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
        cl = clahe.apply(l_ch)
        return cv2.cvtColor(cv2.merge((cl, a_ch, b_ch)), cv2.COLOR_LAB2BGR)
    except Exception:
        return frame


def _detect_faces_and_match(cv2, det, rec, frame, owner_emb):
    """Returns ('none'|'owner'|'unknown', best_score)."""
    import numpy as np

    def _run_once(img):
        h, w = img.shape[:2]
        det.setInputSize((w, h))
        _ok, faces = det.detect(img)
        if faces is None or len(faces) == 0:
            return "none", 0.0
        best = max(faces, key=lambda f: float(f[2]) * float(f[3]))
        if float(best[2]) < _MIN_FACE_PX or float(best[3]) < _MIN_FACE_PX or float(best[-1]) < 0.65:
            return "none", 0.0
        if owner_emb is None:
            return "unknown", 0.0
        aligned = rec.alignCrop(img, best)
        feat = np.asarray(rec.feature(aligned), dtype=np.float32).reshape(1, -1)
        norm = float(np.linalg.norm(feat))
        if norm > 1e-8:
            feat = feat / norm
        score = float(np.dot(owner_emb, feat.T).item())
        return ("owner" if score >= _COSINE_THRESHOLD else "unknown"), score

    status, score = _run_once(frame)
    if status != "owner" and float(frame.mean()) < 95.0:
        lit = _enhance_low_light(cv2, frame)
        status2, score2 = _run_once(lit)
        if status2 == "owner" or (status == "none" and status2 != "none"):
            return status2, score2
    return status, score


def _grab_one_frame(cv2, cam_idx: int):
    """Open webcam briefly, grab a settled frame, and release immediately so
    other tools (screen_process, sentry_mode snap) never collide on Windows."""
    cap = cv2.VideoCapture(cam_idx)
    if not cap.isOpened():
        cap.release()
        cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        cap.release()
        return None
    try:
        frame = None
        for _ in range(3):
            ok, f = cap.read()
            if ok and f is not None:
                frame = f
        return frame
    finally:
        cap.release()


def _sentry_loop(player, stop_event: threading.Event, lock_on_intruder: bool) -> None:
    try:
        import cv2
        if not _DET_MODEL.is_file() or not _REC_MODEL.is_file():
            if player:
                player.write_log("SENTRY: Face ONNX models missing in models/face/.")
            return
        det = cv2.FaceDetectorYN.create(str(_DET_MODEL), "", (320, 320), 0.65, 0.3, 5000)
        rec = cv2.FaceRecognizerSF.create(str(_REC_MODEL), "")
        owner_emb = _load_owner_embedding()

        cam_idx = cameras.chosen()
        cam_idx = 0 if cam_idx is None else int(cam_idx)

        unknown_streak = 0
        last_alert_ts = 0.0

        while not stop_event.is_set():
            frame = _grab_one_frame(cv2, cam_idx)
            if frame is None:
                if stop_event.wait(2.0):
                    break
                continue

            kind, _score = _detect_faces_and_match(cv2, det, rec, frame, owner_emb)
            if kind == "owner":
                unknown_streak = 0
                with _LOCK:
                    was_locked = _STATE["sentry_locked"]
                    _STATE["sentry_locked"] = False
                if was_locked:
                    inputlock.release()
                    if player:
                        player.write_log("SENTRY: Owner verified — input unlocked.")
            elif kind == "unknown":
                unknown_streak += 1
                now = time.monotonic()
                if unknown_streak >= 2 and (now - last_alert_ts) >= _ALERT_COOLDOWN_S:
                    last_alert_ts = now
                    unknown_streak = 0
                    _, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
                    jpg_bytes = buf.tobytes()
                    caption = (
                        "SENTRY ALERT: Unknown person detected at your laptop.\n"
                        "Reply /say <message> to speak through speakers, /lock to lock, or /alarm to sound siren."
                    )
                    sent, detail = _send_telegram_alert(jpg_bytes, caption)
                    with _LOCK:
                        _STATE["alerts_sent"] += 1
                        _STATE["last_alert"] = time.strftime("%H:%M:%S")
                        if lock_on_intruder and owner_emb is not None and not inputlock.is_locked():
                            inputlock.acquire(reason="Sentry Mode: unknown person detected")
                            _STATE["sentry_locked"] = True
                    if player:
                        player.write_log(
                            "SENTRY ALERT: Unknown person detected"
                            + (" — photo sent to Telegram." if sent else f" (Telegram alert failed: {detail}).")
                        )
            else:
                unknown_streak = 0

            if stop_event.wait(2.5):
                break
    except Exception as e:
        if player:
            player.write_log(f"SENTRY error: {e}")
    finally:
        with _LOCK:
            if _STATE.get("stop_event") is stop_event:
                _STATE["armed"] = False
                _STATE["stop_event"] = None
                _STATE["thread"] = None


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "status").strip().lower()

        if action == "status":
            with _LOCK:
                if not _STATE["armed"]:
                    return (
                        f"Sentry Mode is disarmed. Alerts sent this session: {_STATE['alerts_sent']}."
                    )
                return (
                    f"Sentry Mode is ARMED. Alerts sent: {_STATE['alerts_sent']}"
                    + (f" (last at {_STATE['last_alert']})." if _STATE["last_alert"] else ".")
                )

        if action == "disarm":
            with _LOCK:
                ev = _STATE.get("stop_event")
                was_locked = _STATE["sentry_locked"]
                _STATE["armed"] = False
                _STATE["stop_event"] = None
                _STATE["sentry_locked"] = False
            if ev is not None:
                ev.set()
            if was_locked:
                inputlock.release()
            return outcome.done("Sentry Mode disarmed.")

        if action == "arm":
            lock_on_intruder = bool(params.get("lock_on_intruder", True))
            with _LOCK:
                old = _STATE.get("stop_event")
                if old is not None:
                    old.set()
                ev = threading.Event()
                t = threading.Thread(
                    target=_sentry_loop,
                    args=(player, ev, lock_on_intruder),
                    daemon=True,
                    name="sentry-mode",
                )
                _STATE.update({
                    "armed": True,
                    "stop_event": ev,
                    "thread": t,
                })
            t.start()
            has_owner = _OWNER_FILE.is_file()
            note = (
                "Owner face profile loaded."
                if has_owner
                else "No owner face enrolled yet (any face triggers an alert — use face_lock enroll to add yours)."
            )
            return outcome.started(f"Biometric Sentry Mode armed. {note}")

        if action == "snap":
            from actions.screen_processor import _capture_camera
            img_b, _mime = _capture_camera()
            sent, detail = _send_telegram_alert(img_b, "Live Sentry webcam snapshot.")
            if sent:
                return outcome.done("Webcam snapshot captured and delivered to Telegram.")
            return outcome.failed("sentry_mode", f"Webcam snapshot captured, but Telegram delivery failed: {detail}")

        if action == "speak":
            from core import intercom
            prefer_speakers = bool(params.get("prefer_speakers", True))
            ok, detail = intercom.speak_aloud(str(params.get("text") or ""), prefer_speakers=prefer_speakers)
            return outcome.done(detail) if ok else outcome.failed("sentry_mode", detail)

        return outcome.failed("sentry_mode", f"unknown action '{action}'")
    except Exception as e:
        return outcome.failed("sentry_mode", f"{type(e).__name__}: {e}")
