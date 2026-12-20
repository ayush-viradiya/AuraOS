"""
plugins/face_lock.py — Face Lock security plugin using OpenCV YuNet + SFace ONNX models.

Integrates with core.inputlock (and gui/lock_screen.py) and core.cameras:
- enroll: capture the owner's face embedding from the selected webcam and save to memory/face_owner.json
- lock: acquire inputlock (shows the HUD lock screen) and start a background camera watcher
        that automatically unlocks as soon as the enrolled face is recognized
- status / clear: check enrollment or remove saved face data
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from core import cameras, inputlock, outcome

PLUGIN = {
    "name": "face_lock",
    "description": (
        "Lock or unlock the assistant using webcam face recognition (YuNet + SFace), "
        "enroll the owner's face, or check Face Lock status."
    ),
    "tier": "extra",
    "brief": "Lock/unlock with webcam face recognition or enroll your face.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: lock, enroll, status, clear",
            },
        },
        "required": ["action"],
    },
}

_BASE_DIR = Path(__file__).resolve().parent.parent
_DET_MODEL = _BASE_DIR / "models" / "face" / "face_detection_yunet_2023mar.onnx"
_REC_MODEL = _BASE_DIR / "models" / "face" / "face_recognition_sface_2021dec_int8.onnx"
_OWNER_FILE = _BASE_DIR / "memory" / "face_owner.json"
_WATCH_STOP = threading.Event()


_COSINE_THRESHOLD = 0.45
_L2_THRESHOLD = 1.05
_MIN_FACE_PX = 56
_ENROLL_SAMPLES = 5


def _load_cv2_models():
    import cv2  # noqa: F401
    if not _DET_MODEL.is_file() or not _REC_MODEL.is_file():
        raise FileNotFoundError("Face ONNX models are missing in models/face/")
    det = cv2.FaceDetectorYN.create(str(_DET_MODEL), "", (320, 320), 0.82, 0.3, 5000)
    rec = cv2.FaceRecognizerSF.create(str(_REC_MODEL), "")
    return cv2, det, rec


def _normalize(vec):
    import numpy as np
    arr = np.asarray(vec, dtype=np.float32).reshape(1, -1)
    norm = float(np.linalg.norm(arr))
    return arr / norm if norm > 1e-8 else arr


def _extract_feature(cv2, det, rec, frame):
    h, w = frame.shape[:2]
    det.setInputSize((w, h))
    _ok, faces = det.detect(frame)
    if faces is None or len(faces) == 0:
        return None
    # Pick the largest high-confidence face so background faces don't interfere
    best = max(faces, key=lambda f: float(f[2]) * float(f[3]))
    if float(best[2]) < _MIN_FACE_PX or float(best[3]) < _MIN_FACE_PX or float(best[-1]) < 0.82:
        return None
    aligned = rec.alignCrop(frame, best)
    return _normalize(rec.feature(aligned))


def _save_owner_features(samples: list) -> None:
    import numpy as np
    _OWNER_FILE.parent.mkdir(parents=True, exist_ok=True)
    normed = [_normalize(s) for s in samples]
    centroid = _normalize(np.mean(np.vstack(normed), axis=0))
    _OWNER_FILE.write_text(
        json.dumps({
            "embedding": centroid.flatten().tolist(),
            "samples": [s.flatten().tolist() for s in normed],
        }),
        encoding="utf-8",
    )


def _load_owner_features() -> list:
    import numpy as np
    if not _OWNER_FILE.is_file():
        return []
    data = json.loads(_OWNER_FILE.read_text(encoding="utf-8"))
    out = []
    emb = data.get("embedding")
    if emb:
        out.append(_normalize(np.array(emb, dtype=np.float32)))
    for s in data.get("samples") or []:
        out.append(_normalize(np.array(s, dtype=np.float32)))
    return out


def _match_score(rec, cv2, owner_feats: list, feat) -> tuple[bool, float]:
    best_cos = -1.0
    best_l2 = 99.0
    for ref in owner_feats:
        cos = float(rec.match(ref, feat, cv2.FaceRecognizerSF_FR_COSINE))
        l2 = float(rec.match(ref, feat, cv2.FaceRecognizerSF_FR_NORM_L2))
        if cos > best_cos:
            best_cos = cos
        if l2 < best_l2:
            best_l2 = l2
    matched = (best_cos >= _COSINE_THRESHOLD) and (best_l2 <= _L2_THRESHOLD)
    return matched, best_cos


def _unlock_watcher(player=None) -> None:
    _WATCH_STOP.clear()
    try:
        cv2, det, rec = _load_cv2_models()
        owner_feats = _load_owner_features()
        if not owner_feats:
            return
        cam_idx = cameras.chosen() if hasattr(cameras, "chosen") else 0
        cap = cv2.VideoCapture(cam_idx if isinstance(cam_idx, int) else 0)
        if not cap.isOpened():
            return
        streak = 0
        try:
            while not _WATCH_STOP.is_set() and inputlock.held():
                ok, frame = cap.read()
                if ok and frame is not None:
                    try:
                        _, jpg = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 70])
                        inputlock.frame("face_lock", jpg.tobytes())
                    except Exception:
                        pass
                    feat = _extract_feature(cv2, det, rec, frame)
                    if feat is not None:
                        matched, score = _match_score(rec, cv2, owner_feats, feat)
                        if matched:
                            streak += 1
                            if streak >= 2:
                                inputlock.show("face_lock", title="Face Lock", line="Identity verified. Welcome back.", tone="ok")
                                time.sleep(0.75)
                                inputlock.release("face_lock")
                                inputlock.speak("Biometric identity verified. Security lock disengaged — welcome back.")
                                if player:
                                    try:
                                        player.write_log(f"Face Lock: Owner recognized (score {score:.2f}) — unlocked.")
                                    except Exception:
                                        pass
                                break
                            inputlock.show("face_lock", title="Face Lock", line="Verifying face...", tone="busy")
                        else:
                            streak = 0
                            inputlock.show("face_lock", title="Face Lock", line="Face not recognized.", tone="bad")
                    else:
                        streak = 0
                time.sleep(0.18)
        finally:
            cap.release()
    except Exception as e:
        print(f"[FaceLock] watcher stopped: {e}")


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        action = str((parameters or {}).get("action") or "status").strip().lower()

        if action == "status":
            enrolled = _OWNER_FILE.is_file()
            models_ok = _DET_MODEL.is_file() and _REC_MODEL.is_file()
            pin_set = inputlock.fallback_available()
            return outcome.done(
                "face_lock",
                enrolled=enrolled,
                models_ready=models_ok,
                pin_set=pin_set,
                locked=inputlock.held(),
            )

        if action == "clear":
            _WATCH_STOP.set()
            if _OWNER_FILE.is_file():
                _OWNER_FILE.unlink()
            return outcome.done("face_lock", action="clear", cleared=True)

        if action == "enroll":
            def _do_enroll() -> None:
                try:
                    cv2, det, rec = _load_cv2_models()
                    cam_idx = cameras.chosen() if hasattr(cameras, "chosen") else 0
                    cap = cv2.VideoCapture(cam_idx if isinstance(cam_idx, int) else 0)
                    if not cap.isOpened():
                        if player:
                            player.write_log("Face Lock: Could not open webcam for enrollment.")
                        return
                    try:
                        samples = []
                        for _ in range(30):
                            ok, frame = cap.read()
                            if ok and frame is not None:
                                feat = _extract_feature(cv2, det, rec, frame)
                                if feat is not None:
                                    samples.append(feat)
                                    if len(samples) >= _ENROLL_SAMPLES:
                                        break
                            time.sleep(0.15)
                        if samples:
                            _save_owner_features(samples)
                            if player:
                                player.write_log(f"Face Lock: Owner face enrolled ({len(samples)} samples).")
                            return
                        if player:
                            player.write_log("Face Lock: No clear face detected during enrollment.")
                    finally:
                        cap.release()
                except Exception as exc:
                    if player:
                        player.write_log(f"Face Lock enroll error: {exc}")

            threading.Thread(target=_do_enroll, daemon=True, name="face-enroll").start()
            return outcome.started("face_lock", action="enroll")

        if action == "lock":
            if not _OWNER_FILE.is_file():
                return outcome.failed(
                    "face_lock",
                    "no owner face is enrolled yet — run face_lock with action='enroll' first",
                )
            if not inputlock.fallback_available():
                return outcome.failed(
                    "face_lock",
                    "set an UNLOCK PIN in SETUP first so you always have a fallback way in",
                )
            inputlock.hold(
                "face_lock",
                title="Face Lock",
                line="Scanning biometrics — present your face or enter your PIN.",
                fallback=True,
            )
            inputlock.speak("Biometric security lock engaged. Present your face or enter your PIN to resume.")
            threading.Thread(target=_unlock_watcher, args=(player,), daemon=True, name="face-watch").start()
            return outcome.done("face_lock", action="lock", locked=True)

        return outcome.failed("face_lock", f"unknown action '{action}'")
    except Exception as e:
        return outcome.failed("face_lock", f"Face Lock error: {e}")
