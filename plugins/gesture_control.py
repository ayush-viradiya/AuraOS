"""
plugins/gesture_control.py — Full-Desktop 21-Keypoint Hand & Gesture Control for JARVIS.

Supports 3 modes (switchable via `mode` parameter or voice):
1. `desktop` (default — all-in-one PC control):
   - Open Palm (5)      -> Play / Pause media
   - Fist (0)           -> Toggle Mute
   - Peace (2)          -> Next Track
   - Three Fingers (3)  -> Previous Track
   - Four Fingers (4)   -> Switch App (Alt+Tab)
   - Thumbs Up / Down   -> Volume +6 / -6
   - Shaka (Thumb+Pinky)-> Screenshot
   - Pinch + Move Up/Dn -> Scroll Up / Down
   - Point + Swipe L/R  -> Previous / Next Tab
2. `air_mouse` (hands-free cursor & clicking):
   - Index Finger       -> Move PC mouse cursor smoothly across screen
   - Thumb+Index Pinch  -> Left Click
   - Thumb+Middle Pinch -> Right Click
   - Two Fingers Up/Dn  -> Smooth Scroll
   - Fist               -> Hold / Pause cursor
3. `window` (window & workspace management):
   - Point Swipe L / R  -> Snap Window Left / Right
   - Open Palm          -> Maximize Window
   - Fist               -> Minimize Window
   - Peace / Three      -> Next / Prev Tab
   - Four Fingers       -> Switch App (Alt+Tab)
   - Thumbs Up / Down   -> Brightness +10 / -10
"""
from __future__ import annotations

import collections
import math
import threading
import time
from pathlib import Path

import numpy as np

from core import cameras, outcome

PLUGIN = {
    "name": "gesture_control",
    "description": (
        "Start, stop, switch mode ('desktop', 'air_mouse', 'window'), or check "
        "live 21-keypoint webcam hand-gesture control for your whole PC."
    ),
    "tier": "extra",
    "brief": "Control your PC, air mouse, windows, media, and tabs by hand gestures.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: start, stop, set_mode, status",
            },
            "mode": {
                "type": "STRING",
                "description": "Control mode: desktop, air_mouse, or window",
            },
        },
        "required": ["action"],
    },
}

_BASE_DIR = Path(__file__).resolve().parent.parent
_PALM_MODEL = _BASE_DIR / "models" / "hands" / "palm_detection_mediapipe_2023feb.onnx"
_HAND_MODEL = _BASE_DIR / "models" / "hands" / "handpose_estimation_mediapipe_2023feb.onnx"
_STOP_EVENT = threading.Event()
_WORKER: threading.Thread | None = None
_LOCK = threading.Lock()
_MODE = "desktop"
_VALID_MODES = ("desktop", "air_mouse", "window")
_LAST_GESTURE = "none"
_TRIGGER_COUNT = 0

_HAND_CONNECTIONS = (
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (0, 9), (9, 10), (10, 11), (11, 12),
    (0, 13), (13, 14), (14, 15), (15, 16),
    (0, 17), (17, 18), (18, 19), (19, 20),
    (5, 9), (9, 13), (13, 17),
)
_TIPS = {4, 8, 12, 16, 20}


def _build_palm_anchors() -> np.ndarray:
    anchors = []
    for grid, count in ((24, 2), (12, 6)):
        for y in range(grid):
            for x in range(grid):
                cx = (x + 0.5) / grid
                cy = (y + 0.5) / grid
                for _ in range(count):
                    anchors.append((cx, cy))
    return np.array(anchors, dtype=np.float32)


_ANCHORS = _build_palm_anchors()


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(x, -30.0, 30.0)))


def _letterbox(img_rgb: np.ndarray, size: int = 192) -> tuple[np.ndarray, float, int, int]:
    import cv2

    h, w = img_rgb.shape[:2]
    scale = min(size / w, size / h)
    nw, nh = int(round(w * scale)), int(round(h * scale))
    resized = cv2.resize(img_rgb, (nw, nh), interpolation=cv2.INTER_LINEAR)
    canvas = np.zeros((size, size, 3), dtype=np.uint8)
    dx = (size - nw) // 2
    dy = (size - nh) // 2
    canvas[dy:dy + nh, dx:dx + nw] = resized
    return canvas, scale, dx, dy


def _detect_palm_roi(palm_net, frame_rgb: np.ndarray) -> dict | None:
    lb, scale, pad_x, pad_y = _letterbox(frame_rgb, 192)
    inp = (lb.astype(np.float32) / 255.0)[None, ...]
    palm_net.setInput(inp)
    outs = palm_net.forward(palm_net.getUnconnectedOutLayersNames())

    boxes, scores = None, None
    for o in outs:
        if o.ndim == 3 and o.shape[-1] == 18:
            boxes = o[0]
        elif o.ndim == 3 and o.shape[-1] == 1:
            scores = o[0, :, 0]
    if boxes is None or scores is None:
        return None

    probs = _sigmoid(scores)
    best_idx = int(np.argmax(probs))
    conf = float(probs[best_idx])
    if conf < 0.52:
        return None

    ax, ay = _ANCHORS[best_idx]
    row = boxes[best_idx]
    cx_192 = ax * 192.0 + float(row[0])
    cy_192 = ay * 192.0 + float(row[1])
    bw_192 = float(row[2])
    bh_192 = float(row[3])
    kp0_192 = (ax * 192.0 + float(row[4]), ay * 192.0 + float(row[5]))
    kp2_192 = (ax * 192.0 + float(row[8]), ay * 192.0 + float(row[9]))

    cx = (cx_192 - pad_x) / scale
    cy = (cy_192 - pad_y) / scale
    size = max(bw_192, bh_192) / scale * 2.6
    if size < 48:
        return None

    kp0 = ((kp0_192[0] - pad_x) / scale, (kp0_192[1] - pad_y) / scale)
    kp2 = ((kp2_192[0] - pad_x) / scale, (kp2_192[1] - pad_y) / scale)
    vx, vy = kp2[0] - kp0[0], kp2[1] - kp0[1]
    angle_deg = math.degrees(math.atan2(vy, vx)) + 90.0
    rad = math.radians(angle_deg - 90.0)
    cx += math.cos(rad) * (size * 0.14)
    cy += math.sin(rad) * (size * 0.14)

    return {"cx": cx, "cy": cy, "size": size, "angle": angle_deg, "conf": conf}


def _extract_landmarks(hand_net, frame_rgb: np.ndarray, roi: dict) -> tuple[np.ndarray, np.ndarray, float] | None:
    import cv2

    cx, cy, size, angle = roi["cx"], roi["cy"], roi["size"], roi["angle"]
    M = cv2.getRotationMatrix2D((cx, cy), angle, 224.0 / size)
    M[0, 2] += 112.0 - cx
    M[1, 2] += 112.0 - cy

    crop = cv2.warpAffine(frame_rgb, M, (224, 224), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
    inp = (crop.astype(np.float32) / 255.0)[None, ...]
    hand_net.setInput(inp)
    outs = hand_net.forward(hand_net.getUnconnectedOutLayersNames())

    pts = None
    conf = 1.0
    for o in outs:
        if o.shape == (1, 63) and pts is None:
            pts = o[0].reshape(21, 3).copy()
        elif o.shape == (1, 1):
            val = float(o[0, 0])
            if 0.0 <= val <= 1.0:
                conf = val
    if pts is None or conf < 0.45:
        return None

    inv_M = cv2.invertAffineTransform(M)
    ones = np.ones((21, 1), dtype=np.float32)
    pts_frame = np.hstack([pts[:, :2], ones]) @ inv_M.T
    return pts, pts_frame, conf


def _classify_gesture(pts_224: np.ndarray, pts_frame: np.ndarray) -> str:
    """Palm-scale-normalized finger & pinch classifier."""
    wrist = pts_224[0, :2]

    def _d(a: int, b: int) -> float:
        return float(math.hypot(pts_224[a, 0] - pts_224[b, 0], pts_224[a, 1] - pts_224[b, 1]))

    palm_scale = max(12.0, _d(0, 9))
    if _d(4, 8) / palm_scale < 0.36:
        return "pinch_index"
    if _d(4, 12) / palm_scale < 0.36:
        return "pinch_middle"

    thumb_up = _d(4, 17) > _d(3, 17) * 1.12
    index_up = _d(8, 0) > _d(6, 0) * 1.12
    middle_up = _d(12, 0) > _d(10, 0) * 1.12
    ring_up = _d(16, 0) > _d(14, 0) * 1.12
    pinky_up = _d(20, 0) > _d(18, 0) * 1.12

    up_4 = sum(1 for f in (index_up, middle_up, ring_up, pinky_up) if f)

    if thumb_up and up_4 == 4:
        return "open_palm"
    if not thumb_up and up_4 == 4:
        return "four_fingers"
    if not thumb_up and up_4 == 0:
        return "fist"
    if thumb_up and pinky_up and not index_up and not middle_up and not ring_up:
        return "shaka"
    if index_up and middle_up and not ring_up and not pinky_up:
        return "peace"
    if index_up and middle_up and ring_up and not pinky_up:
        return "three_fingers"
    if thumb_up and up_4 == 0:
        return "thumbs_up" if pts_frame[4, 1] < pts_frame[0, 1] - 14 else "thumbs_down"
    if index_up and up_4 == 1 and not thumb_up:
        return "point"
    return "unknown"


def _run_pc_command(cmd: str, player=None) -> str:
    """Execute a desktop/media/window/mouse command safely."""
    global _LAST_GESTURE, _TRIGGER_COUNT
    from actions.computer_settings import computer_settings

    label = cmd.replace("_", " ").upper()
    if cmd == "alt_tab":
        computer_settings({"action": "press_key", "key": "alt+tab"})
        label = "SWITCH APP"
    elif cmd == "snap_left":
        from actions.window_control import window_control
        window_control({"action": "snap_left"})
    elif cmd == "snap_right":
        from actions.window_control import window_control
        window_control({"action": "snap_right"})
    elif cmd == "win_maximize":
        from actions.window_control import window_control
        window_control({"action": "maximize"})
        label = "MAXIMIZE"
    elif cmd == "win_minimize":
        from actions.window_control import window_control
        window_control({"action": "minimize"})
        label = "MINIMIZE"
    elif cmd == "volume_up":
        computer_settings({"action": "volume_up", "value": 6})
        label = "VOLUME +6"
    elif cmd == "volume_down":
        computer_settings({"action": "volume_down", "value": 6})
        label = "VOLUME -6"
    elif cmd == "brightness_up":
        computer_settings({"action": "brightness_up", "value": 10})
        label = "BRIGHTNESS +10"
    elif cmd == "brightness_down":
        computer_settings({"action": "brightness_down", "value": 10})
        label = "BRIGHTNESS -10"
    elif cmd == "scroll_up":
        import pyautogui
        pyautogui.scroll(240)
        label = "SCROLL UP"
    elif cmd == "scroll_down":
        import pyautogui
        pyautogui.scroll(-240)
        label = "SCROLL DOWN"
    elif cmd == "left_click":
        import pyautogui
        pyautogui.click(button="left")
        label = "LEFT CLICK"
    elif cmd == "right_click":
        import pyautogui
        pyautogui.click(button="right")
        label = "RIGHT CLICK"
    else:
        computer_settings({"action": cmd})

    _LAST_GESTURE = cmd
    _TRIGGER_COUNT += 1
    if player and cmd not in ("scroll_up", "scroll_down"):
        try:
            player.write_log(f"Gesture [{_MODE}]: {label}")
        except Exception:
            pass
    return label


_MODE_LEGENDS = {
    "desktop": "5:Play | 0:Mute | 2:Next | 3:Prev | 4:AltTab | Thumb:Vol | Shaka:Shot | Pinch:Scroll",
    "air_mouse": "Index:Move Cursor | Pinch:LeftClick | MidPinch:RightClick | 2-Finger:Scroll | Fist:Pause",
    "window": "Swipe:Snap L/R | 5:Maximize | 0:Minimize | 2/3:Tab | 4:AltTab | Thumb:Bright",
}


def _draw_hud_overlay(
    frame_bgr: np.ndarray,
    pts_frame: np.ndarray | None,
    roi: dict | None,
    gesture: str,
    hold_ratio: float,
    flash_label: str,
    flash_until: float,
    trail: collections.deque,
    phase: float,
    mode: str,
) -> np.ndarray:
    import cv2

    vis = frame_bgr.copy()
    h, w = vis.shape[:2]
    now = time.monotonic()
    flashing = now < flash_until

    col_pri = (0, 255, 136) if flashing else (255, 212, 0)
    col_acc = (0, 200, 255)

    pts_trail = list(trail)
    for i in range(1, len(pts_trail)):
        alpha = i / len(pts_trail)
        c = (int(col_pri[0] * alpha), int(col_pri[1] * alpha), int(col_pri[2] * alpha))
        cv2.line(vis, pts_trail[i - 1], pts_trail[i], c, max(1, int(4 * alpha)), cv2.LINE_AA)

    if roi is not None:
        cx, cy, s = int(roi["cx"]), int(roi["cy"]), int(roi["size"] * 0.48)
        x0, y0, x1, y1 = max(4, cx - s), max(4, cy - s), min(w - 4, cx + s), min(h - 4, cy + s)
        bl = max(12, s // 4)
        for bx, by, dx, dy in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
            cv2.line(vis, (bx, by), (bx + dx * bl, by), col_pri, 2, cv2.LINE_AA)
            cv2.line(vis, (bx, by), (bx, by + dy * bl), col_pri, 2, cv2.LINE_AA)

    if pts_frame is not None:
        for a, b in _HAND_CONNECTIONS:
            pa = (int(pts_frame[a, 0]), int(pts_frame[a, 1]))
            pb = (int(pts_frame[b, 0]), int(pts_frame[b, 1]))
            cv2.line(vis, pa, pb, col_pri, 2, cv2.LINE_AA)
        for idx in range(21):
            pt = (int(pts_frame[idx, 0]), int(pts_frame[idx, 1]))
            r = 6 if idx in _TIPS else 3
            c = col_acc if idx in _TIPS else (255, 255, 255)
            cv2.circle(vis, pt, r, c, -1, cv2.LINE_AA)
            if idx in _TIPS:
                cv2.circle(vis, pt, r + 4, col_pri, 1, cv2.LINE_AA)
        if mode == "air_mouse":
            ix = (int(pts_frame[8, 0]), int(pts_frame[8, 1]))
            cv2.circle(vis, ix, 14, col_acc, 1, cv2.LINE_AA)

    status_text = flash_label if flashing else (
        f"[{mode.upper()}] {gesture.replace('_', ' ').upper()}"
        if gesture not in ("", "unknown") else f"[{mode.upper()}] TRACKING ACTIVE"
    )
    cv2.rectangle(vis, (12, 12), (350, 50), (10, 18, 28), -1)
    cv2.rectangle(vis, (12, 12), (350, 50), col_pri, 1)
    cv2.putText(vis, status_text, (22, 37), cv2.FONT_HERSHEY_SIMPLEX, 0.52, col_pri, 2, cv2.LINE_AA)

    ring_c = (w - 40, 38)
    cv2.circle(vis, ring_c, 19, (40, 60, 80), 2, cv2.LINE_AA)
    if flashing:
        cv2.circle(vis, ring_c, 21, (0, 255, 136), 3, cv2.LINE_AA)
    elif hold_ratio > 0:
        cv2.ellipse(vis, ring_c, (19, 19), -90, 0, int(360 * min(1.0, hold_ratio)), col_acc, 3, cv2.LINE_AA)
    else:
        cv2.ellipse(vis, ring_c, (19, 19), int((phase * 120) % 360), 0, 90, col_pri, 2, cv2.LINE_AA)

    # Bottom gesture legend
    cv2.rectangle(vis, (0, h - 28), (w, h), (8, 14, 22), -1)
    cv2.putText(vis, _MODE_LEGENDS.get(mode, ""), (10, h - 9),
                cv2.FONT_HERSHEY_SIMPLEX, 0.39, (180, 220, 235), 1, cv2.LINE_AA)
    return vis


def _gesture_loop(player=None) -> None:
    try:
        import cv2
        import pyautogui

        pyautogui.FAILSAFE = False
        screen_w, screen_h = pyautogui.size()

        if not _PALM_MODEL.is_file() or not _HAND_MODEL.is_file():
            if player:
                player.write_log("Gesture Control: Hand ONNX models missing in models/hands/.")
            return

        palm_net = cv2.dnn.readNetFromONNX(str(_PALM_MODEL))
        hand_net = cv2.dnn.readNetFromONNX(str(_HAND_MODEL))

        cam_idx = cameras.chosen() if hasattr(cameras, "chosen") else 0
        cap = cv2.VideoCapture(cam_idx if isinstance(cam_idx, int) else 0)
        if not cap.isOpened():
            if player:
                player.write_log("Gesture Control: Could not open webcam.")
            return

        if player and hasattr(player, "set_camera_stream"):
            player.set_camera_stream(True)

        last_trigger = 0.0
        streak_gesture = ""
        streak_count = 0
        prev_point_x = None
        prev_pinch_y = None
        smooth_pts: np.ndarray | None = None
        smooth_cursor: tuple[float, float] | None = None
        trail: collections.deque = collections.deque(maxlen=14)
        flash_label = ""
        flash_until = 0.0
        t0 = time.monotonic()

        try:
            while not _STOP_EVENT.is_set():
                ok, frame = cap.read()
                if not ok or frame is None:
                    time.sleep(0.03)
                    continue

                flipped = cv2.flip(frame, 1)
                fh, fw = flipped.shape[:2]
                rgb = cv2.cvtColor(flipped, cv2.COLOR_BGR2RGB)
                roi = _detect_palm_roi(palm_net, rgb)
                gesture = ""
                pts_frame = None
                mode = _MODE

                if roi is not None:
                    res = _extract_landmarks(hand_net, rgb, roi)
                    if res is not None:
                        pts_224, raw_frame_pts, _conf = res
                        smooth_pts = raw_frame_pts.copy() if smooth_pts is None else (0.55 * raw_frame_pts + 0.45 * smooth_pts)
                        pts_frame = smooth_pts
                        trail.append((int(pts_frame[8, 0]), int(pts_frame[8, 1])))
                        gesture = _classify_gesture(pts_224, pts_frame)
                        now = time.monotonic()

                        if mode == "air_mouse":
                            if gesture != "fist":
                                # Active tracking box [15%..85%] of camera -> full monitor
                                nx = min(1.0, max(0.0, (float(pts_frame[8, 0]) / fw - 0.15) / 0.70))
                                ny = min(1.0, max(0.0, (float(pts_frame[8, 1]) / fh - 0.15) / 0.70))
                                tx, ty = nx * (screen_w - 1), ny * (screen_h - 1)
                                if smooth_cursor is None:
                                    smooth_cursor = (tx, ty)
                                else:
                                    smooth_cursor = (0.45 * tx + 0.55 * smooth_cursor[0], 0.45 * ty + 0.55 * smooth_cursor[1])
                                pyautogui.moveTo(int(smooth_cursor[0]), int(smooth_cursor[1]), _pause=False)

                            if gesture == "pinch_index" and now - last_trigger > 0.65:
                                flash_label, flash_until = _run_pc_command("left_click", player), now + 0.6
                                last_trigger = now
                            elif gesture == "pinch_middle" and now - last_trigger > 0.75:
                                flash_label, flash_until = _run_pc_command("right_click", player), now + 0.6
                                last_trigger = now
                            elif gesture == "peace":
                                cy = float(pts_frame[8, 1]) / fh
                                if prev_pinch_y is not None and abs(cy - prev_pinch_y) > 0.03 and now - last_trigger > 0.2:
                                    cmd = "scroll_up" if cy < prev_pinch_y else "scroll_down"
                                    flash_label, flash_until = _run_pc_command(cmd, player), now + 0.4
                                    last_trigger = now
                                prev_pinch_y = cy
                            else:
                                prev_pinch_y = None
                        else:
                            # `desktop` or `window` mode
                            if gesture == "point":
                                cur_x = float(roi["cx"]) / max(1, fw)
                                if prev_point_x is not None and now - last_trigger > 1.1:
                                    dx = cur_x - prev_point_x
                                    if abs(dx) > 0.13:
                                        if mode == "window":
                                            cmd = "snap_right" if dx > 0 else "snap_left"
                                        else:
                                            cmd = "next_tab" if dx > 0 else "prev_tab"
                                        flash_label, flash_until = _run_pc_command(cmd, player), now + 0.9
                                        last_trigger = now
                                        prev_point_x = None
                                else:
                                    prev_point_x = cur_x
                            else:
                                prev_point_x = None

                            if gesture == "pinch_index":
                                cy = float(pts_frame[8, 1]) / fh
                                if prev_pinch_y is not None and abs(cy - prev_pinch_y) > 0.035 and now - last_trigger > 0.22:
                                    cmd = "scroll_up" if cy < prev_pinch_y else "scroll_down"
                                    flash_label, flash_until = _run_pc_command(cmd, player), now + 0.4
                                    last_trigger = now
                                prev_pinch_y = cy
                            else:
                                prev_pinch_y = None

                            table = {
                                "desktop": {
                                    "open_palm": "play_pause",
                                    "fist": "toggle_mute",
                                    "peace": "next_track",
                                    "three_fingers": "prev_track",
                                    "four_fingers": "alt_tab",
                                    "thumbs_up": "volume_up",
                                    "thumbs_down": "volume_down",
                                    "shaka": "screenshot",
                                },
                                "window": {
                                    "open_palm": "win_maximize",
                                    "fist": "win_minimize",
                                    "peace": "next_tab",
                                    "three_fingers": "prev_tab",
                                    "four_fingers": "alt_tab",
                                    "thumbs_up": "brightness_up",
                                    "thumbs_down": "brightness_down",
                                },
                            }[mode]

                            if gesture in table:
                                if gesture == streak_gesture:
                                    streak_count += 1
                                else:
                                    streak_gesture = gesture
                                    streak_count = 1
                                if streak_count >= 3 and now - last_trigger > 1.25:
                                    flash_label, flash_until = _run_pc_command(table[gesture], player), now + 0.95
                                    last_trigger = now
                                    streak_count = 0
                            else:
                                streak_gesture = ""
                                streak_count = 0
                else:
                    smooth_pts = None
                    smooth_cursor = None
                    streak_gesture = ""
                    streak_count = 0
                    prev_point_x = None
                    prev_pinch_y = None
                    trail.clear()

                if player and hasattr(player, "push_camera_frame"):
                    vis = _draw_hud_overlay(
                        flipped, pts_frame, roi, gesture,
                        streak_count / 3.0, flash_label, flash_until,
                        trail, time.monotonic() - t0, mode,
                    )
                    ok_enc, buf = cv2.imencode(".jpg", vis, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
                    if ok_enc:
                        player.push_camera_frame(buf.tobytes())

                time.sleep(0.03)
        finally:
            cap.release()
            if player and hasattr(player, "set_camera_stream"):
                player.set_camera_stream(False)
    except Exception as e:
        if player:
            try:
                player.write_log(f"Gesture Control stopped: {e}")
            except Exception:
                pass


def run(parameters: dict, player=None, session_memory=None) -> str:
    global _WORKER, _MODE
    try:
        action = str((parameters or {}).get("action") or "status").strip().lower()
        req_mode = str((parameters or {}).get("mode") or "").strip().lower()
        if req_mode in _VALID_MODES:
            _MODE = req_mode

        with _LOCK:
            running = _WORKER is not None and _WORKER.is_alive()

            if action == "set_mode":
                if req_mode not in _VALID_MODES:
                    return outcome.failed("gesture_control", f"mode must be one of: {', '.join(_VALID_MODES)}")
                _MODE = req_mode
                if player:
                    try:
                        player.write_log(f"Gesture Control: Switched to '{_MODE}' mode.")
                    except Exception:
                        pass
                return outcome.done("gesture_control", action="set_mode", mode=_MODE)

            if action == "status":
                return outcome.done(
                    "gesture_control",
                    running=running,
                    mode=_MODE,
                    models_ready=_PALM_MODEL.is_file() and _HAND_MODEL.is_file(),
                    last_gesture=_LAST_GESTURE,
                    triggers=_TRIGGER_COUNT,
                )

            if action == "stop":
                _STOP_EVENT.set()
                return outcome.done("gesture_control", action="stop", stopped=True)

            if action == "start":
                if running:
                    return outcome.done("gesture_control", action="start", already_running=True, mode=_MODE)
                try:
                    import cv2  # noqa: F401
                except ImportError:
                    return outcome.failed("gesture_control", "requires opencv-python: pip install opencv-python")
                _STOP_EVENT.clear()
                _WORKER = threading.Thread(target=_gesture_loop, args=(player,), daemon=True, name="gesture-ctrl")
                _WORKER.start()
                if player:
                    try:
                        player.write_log(f"Gesture Control: Live HUD tracking started in '{_MODE}' mode.")
                    except Exception:
                        pass
                return outcome.started("gesture_control", action="start", mode=_MODE)

        return outcome.failed("gesture_control", f"unknown action '{action}'")
    except Exception as e:
        return outcome.failed("gesture_control", f"Gesture Control error: {e}")
