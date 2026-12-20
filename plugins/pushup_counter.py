"""
plugins/pushup_counter.py — Webcam Push-up Counter using MediaPipe Pose + OpenCV.

Counts push-up reps in real time on a background thread and reports progress
to the HUD activity log and content panel.
"""
from __future__ import annotations

import math
import threading
import time

from core import cameras, outcome

PLUGIN = {
    "name": "pushup_counter",
    "description": (
        "Start or stop a webcam push-up counter session that tracks reps in real time."
    ),
    "tier": "extra",
    "brief": "Count push-ups with the webcam.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: start, stop, status",
            },
        },
        "required": ["action"],
    },
}

_STOP = threading.Event()
_THREAD: threading.Thread | None = None
_REPS = 0


def _angle(a, b, c) -> float:
    ang = math.degrees(math.atan2(c[1] - b[1], c[0] - b[0]) - math.atan2(a[1] - b[1], a[0] - b[0]))
    ang = abs(ang)
    return 360 - ang if ang > 180 else ang


def _worker(player=None) -> None:
    global _REPS
    try:
        import cv2
        import mediapipe as mp

        pose = mp.solutions.pose.Pose(min_detection_confidence=0.6, min_tracking_confidence=0.6)
        cam_idx = cameras.chosen() if hasattr(cameras, "chosen") else 0
        cap = cv2.VideoCapture(cam_idx if isinstance(cam_idx, int) else 0)
        if not cap.isOpened():
            if player:
                player.write_log("Push-up Counter: Could not open webcam.")
            return
        stage = "up"
        try:
            while not _STOP.is_set():
                ok, frame = cap.read()
                if not ok or frame is None:
                    time.sleep(0.05)
                    continue
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                res = pose.process(rgb)
                if res.pose_landmarks:
                    lm = res.pose_landmarks.landmark
                    sh = (lm[11].x, lm[11].y)
                    el = (lm[13].x, lm[13].y)
                    wr = (lm[15].x, lm[15].y)
                    ang = _angle(sh, el, wr)
                    if ang < 95 and stage == "up":
                        stage = "down"
                    elif ang > 155 and stage == "down":
                        stage = "up"
                        _REPS += 1
                        if player:
                            player.write_log(f"Push-up Counter: {_REPS} reps")
                time.sleep(0.05)
        finally:
            cap.release()
            pose.close()
    except Exception as e:
        if player:
            try:
                player.write_log(f"Push-up Counter stopped: {e}")
            except Exception:
                pass


def run(parameters: dict, player=None, session_memory=None) -> str:
    global _THREAD, _REPS
    try:
        action = str((parameters or {}).get("action") or "status").strip().lower()
        running = _THREAD is not None and _THREAD.is_alive()

        if action == "status":
            return outcome.done("pushup_counter", running=running, reps=_REPS)

        if action == "stop":
            _STOP.set()
            if player:
                try:
                    player.show_content("PUSH-UP COUNTER", f"Session finished: {_REPS} reps.")
                except Exception:
                    pass
            return outcome.done("pushup_counter", action="stop", reps=_REPS)

        if action == "start":
            if running:
                return outcome.done("pushup_counter", action="start", already_running=True, reps=_REPS)
            try:
                import cv2  # noqa: F401
                import mediapipe  # noqa: F401
            except ImportError as exc:
                pkg = "mediapipe" if "mediapipe" in str(exc) else "opencv-python"
                return outcome.failed("pushup_counter", f"requires {pkg}: pip install {pkg}")
            _REPS = 0
            _STOP.clear()
            _THREAD = threading.Thread(target=_worker, args=(player,), daemon=True, name="pushup-counter")
            _THREAD.start()
            return outcome.started("pushup_counter", action="start")

        return outcome.failed("pushup_counter", f"unknown action '{action}'")
    except Exception as e:
        return outcome.failed("pushup_counter", f"Push-up Counter error: {e}")
