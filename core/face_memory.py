"""
core/face_memory.py — Ultra-Deep Face Intelligence, Multi-View TTA Biometrics,
Sub-Centroid Anti-Confusion Verification & Multi-Person Face Memory Engine.

Built strictly on existing dependencies (OpenCV YuNet + SFace ONNX + NumPy):
1. Multi-View Test-Time Augmentation (TTA) Embedding Extraction:
   Original + Horizontal Flip + LAB-CLAHE lighting-normalized crop fused in
   unit-sphere embedding space for dramatically sharper discrimination and
   stronger dim/side-light invariance.
2. Outlier Pruning & Sub-Centroid Clustering:
   Automatically prunes noisy enrollment outliers and builds up to 3 cosine
   k-means++ sub-centroids per person (captures glasses/expression/lighting
   sub-clusters alongside the global centroid and pose-bucket centroids).
3. 6-Signal Strict Anti-Confusion Verification:
   - Global centroid cosine
   - Closest sub-centroid cosine
   - Pose-matched angle centroid cosine
   - Top-3 raw sample consensus cosine
   - Normalized L2 distance
   - 5-landmark facial proportion geometry similarity
   Plus adaptive intra-class thresholds AND Hard-Negative Pair Margin guarding
   whenever another enrolled person looks similar (twins/siblings/lookalikes).
4. Safe Progressive Adaptive Learning:
   Stores up to 8 rolling adaptive templates separately from the golden core
   enrollment — ONLY updated when quality, confidence, margin, liveness and
   novelty gates ALL pass, so the core profile can never drift or be poisoned.
5. Multi-Face Identity Tracker (FaceTracker):
   Zero-flicker tracking across frames with smoothed rolling embeddings and
   per-track identity consensus.
6. Enhanced Anti-Spoofing / Liveness Engine:
   Micro-motion, eye-region blink/intensity variance, YCrCb skin-vs-screen
   chromaticity, specular glare, and texture frequency checks.
7. Cross-Identity Confusion Matrix & Biometric Security Audit:
   Pairwise similarity diagnostics, lookalike alerts, and health score (0-100).
8. Optional AI Scene Descriptor (via core.gemini, graceful offline fallback).
"""
from __future__ import annotations

import json
import math
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np

from core import cameras

_BASE_DIR = Path(__file__).resolve().parent.parent
DET_MODEL = _BASE_DIR / "models" / "face" / "face_detection_yunet_2023mar.onnx"
REC_MODEL = _BASE_DIR / "models" / "face" / "face_recognition_sface_2021dec_int8.onnx"
REGISTRY_FILE = _BASE_DIR / "memory" / "face_registry.json"
LEGACY_OWNER_FILE = _BASE_DIR / "memory" / "face_owner.json"
OBSERVATIONS_FILE = _BASE_DIR / "memory" / "face_observations.jsonl"
UNKNOWN_VISITORS_FILE = _BASE_DIR / "memory" / "unknown_visitors.json"

_REGISTRY_LOCK = threading.RLock()
_CAMERA_OPEN_LOCK = threading.Lock()
_MAX_OBSERVATION_LINES = 500
_MAX_UNKNOWN_VISITORS = 10
_VISITOR_MATCH_COS = 0.50

# ── Enrollment & Quality Constants ───────────────────────────────────────────

OWNER_TARGET_SAMPLES = 20
PERSON_TARGET_SAMPLES = 12
MIN_ENROLL_SAMPLES = 5

POSE_BUCKETS = ("front", "left", "right", "up", "down")

OWNER_POSE_TARGETS = {
    "front": 6,
    "left": 4,
    "right": 4,
    "up": 3,
    "down": 3,
}

PERSON_POSE_TARGETS = {
    "front": 4,
    "left": 2,
    "right": 2,
    "up": 2,
    "down": 2,
}

# Quality gates
ENROLL_MIN_FACE_PX = 84
MATCH_MIN_FACE_PX = 64
ENROLL_MIN_DET_SCORE = 0.88
MATCH_MIN_DET_SCORE = 0.78
ENROLL_MIN_SHARPNESS = 45.0
MATCH_MIN_SHARPNESS = 22.0
MIN_BRIGHTNESS = 36.0
MAX_BRIGHTNESS = 228.0
MIN_CONTRAST = 18.0
ENROLL_MAX_ROLL_DEG = 22.0
ENROLL_MAX_DUPLICATE_COS = 0.968
ENROLL_MIN_CONSISTENCY_COS = 0.48

# ── Strict Anti-Confusion Verification Thresholds ────────────────────────────
# SFace int8 default cosine threshold is ~0.363 (way too loose for similar faces).

STRICT_CENTROID_COS = 0.56
STRICT_SUB_COS = 0.55
STRICT_TOPK_COS = 0.54
STRICT_COMBINED_COS = 0.56
STRICT_L2_MAX = 0.90
STRICT_OWNER_MARGIN = 0.10
STRICT_LOOKALIKE_MARGIN = 0.14      # Tighter margin when a similar person is enrolled
STRICT_STREAK_FRAMES = 3
STRICT_GEO_MIN = 0.68               # Structural proportion sanity floor

IDENTIFY_CENTROID_COS = 0.46
IDENTIFY_SUB_COS = 0.45
IDENTIFY_TOPK_COS = 0.45
IDENTIFY_COMBINED_COS = 0.48
IDENTIFY_L2_MAX = 1.02
IDENTIFY_MARGIN = 0.06

SIMILARITY_WARN_COS = 0.42

# ── Safe Adaptive Learning Constants ─────────────────────────────────────────

MAX_ADAPTIVE_TEMPLATES = 8
ADAPT_MIN_QUALITY = 76.0
ADAPT_MIN_COMBINED = 0.72
ADAPT_MIN_MARGIN = 0.16
ADAPT_MAX_DUPLICATE_COS = 0.94


def normalize_vec(vec: Any) -> np.ndarray:
    arr = np.asarray(vec, dtype=np.float32).reshape(1, -1)
    norm = float(np.linalg.norm(arr))
    return (arr / norm) if norm > 1e-8 else arr


def cosine_sim(a: np.ndarray, b: np.ndarray) -> float:
    va = normalize_vec(a).ravel()
    vb = normalize_vec(b).ravel()
    return float(np.clip(np.dot(va, vb), -1.0, 1.0))


def l2_dist(a: np.ndarray, b: np.ndarray) -> float:
    va = normalize_vec(a).ravel()
    vb = normalize_vec(b).ravel()
    return float(np.linalg.norm(va - vb))


def geometry_similarity(g1: list[float], g2: list[float]) -> float:
    """Normalized structural similarity (0..1) between two 4-ratio facial descriptors."""
    if not g1 or not g2 or len(g1) != 4 or len(g2) != 4:
        return 1.0  # Neutral when unavailable
    a = np.asarray(g1, dtype=np.float32)
    b = np.asarray(g2, dtype=np.float32)
    # Ratios are scale-invariant; weight nose & eye/mouth proportions
    weights = np.array([1.2, 1.0, 1.3, 0.8], dtype=np.float32)
    diff = np.abs(a - b) * weights
    dist = float(np.sum(diff))
    return round(float(math.exp(-dist * 1.45)), 4)


def models_ready() -> bool:
    return DET_MODEL.is_file() and REC_MODEL.is_file()


def load_models(score_threshold: float = 0.78):
    import cv2

    if not models_ready():
        raise FileNotFoundError("Face ONNX models are missing in models/face/")
    det = cv2.FaceDetectorYN.create(str(DET_MODEL), "", (320, 320), score_threshold, 0.3, 5000)
    rec = cv2.FaceRecognizerSF.create(str(REC_MODEL), "")
    return cv2, det, rec


# ── Multi-View Test-Time Augmentation (TTA) ──────────────────────────────────

def _apply_clahe_bgr(cv2, bgr: np.ndarray) -> np.ndarray:
    """Normalize local lighting in LAB space without distorting skin hue."""
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(4, 4))
    l_eq = clahe.apply(l_ch)
    return cv2.cvtColor(cv2.merge((l_eq, a_ch, b_ch)), cv2.COLOR_LAB2BGR)


def _apply_gamma_bgr(cv2, bgr: np.ndarray, gamma: float) -> np.ndarray:
    """Fast LUT gamma correction to recover facial detail in dim or harsh backlit frames."""
    inv = 1.0 / max(0.2, float(gamma))
    lut = np.array([min(255, int(((i / 255.0) ** inv) * 255.0)) for i in range(256)], dtype=np.uint8)
    return cv2.LUT(bgr, lut)


def extract_tta_embedding(cv2, rec, aligned_crop: np.ndarray, use_tta: bool = True) -> np.ndarray:
    """Extract an adaptive multi-view fused SFace embedding:
    1) original aligned crop
    2) horizontally flipped aligned crop — cancels side-light asymmetry
    3) LAB-CLAHE lighting-normalized crop — boosts dim/backlit stability
    4) conditional gamma-corrected crop — automatically activates in dark/overexposed lighting
    """
    f_orig = normalize_vec(rec.feature(aligned_crop))
    if not use_tta:
        return f_orig
    try:
        flipped = cv2.flip(aligned_crop, 1)
        f_flip = normalize_vec(rec.feature(flipped))
        lit = _apply_clahe_bgr(cv2, aligned_crop)
        f_lit = normalize_vec(rec.feature(lit))

        mean_luma = float(aligned_crop.mean())
        if mean_luma < 85.0:
            gam = _apply_gamma_bgr(cv2, aligned_crop, 1.45)
            f_gam = normalize_vec(rec.feature(gam))
            fused = (0.36 * f_orig) + (0.28 * f_flip) + (0.20 * f_lit) + (0.16 * f_gam)
        elif mean_luma > 185.0:
            gam = _apply_gamma_bgr(cv2, aligned_crop, 0.72)
            f_gam = normalize_vec(rec.feature(gam))
            fused = (0.38 * f_orig) + (0.28 * f_flip) + (0.18 * f_lit) + (0.16 * f_gam)
        else:
            fused = (0.45 * f_orig) + (0.35 * f_flip) + (0.20 * f_lit)
        return normalize_vec(fused)
    except Exception:
        return f_orig


# ── Landmark Pose & Geometry Analysis ────────────────────────────────────────

@dataclass
class FaceQuality:
    ok: bool
    reason: str
    det_score: float
    width: float
    height: float
    sharpness: float
    brightness: float
    contrast: float
    yaw: float
    pitch: float
    roll: float
    pose_bucket: str
    quality_score: float  # 0..100
    geometry: list[float] = field(default_factory=list)


@dataclass
class DetectedFace:
    bbox: tuple[int, int, int, int]
    landmarks: list[tuple[float, float]]
    embedding: np.ndarray
    quality: FaceQuality
    raw: Any = None


def estimate_pose_and_geometry(face_row: Any) -> tuple[float, float, float, str, list[float]]:
    """Estimate yaw, pitch, roll (degrees) and structural ratios from YuNet 5 landmarks."""
    rx, ry = float(face_row[4]), float(face_row[5])
    lx, ly = float(face_row[6]), float(face_row[7])
    nx, ny = float(face_row[8]), float(face_row[9])
    rmx, rmy = float(face_row[10]), float(face_row[11])
    lmx, lmy = float(face_row[12]), float(face_row[13])

    eye_dx = lx - rx
    eye_dy = ly - ry
    eye_dist = math.hypot(eye_dx, eye_dy)
    if eye_dist < 1e-4:
        return 0.0, 0.0, 0.0, "front", []

    roll = math.degrees(math.atan2(eye_dy, eye_dx))
    eye_cx = (rx + lx) * 0.5
    eye_cy = (ry + ly) * 0.5
    mouth_cx = (rmx + lmx) * 0.5
    mouth_cy = (rmy + lmy) * 0.5
    mouth_w = math.hypot(lmx - rmx, lmy - rmy)
    face_h = math.hypot(mouth_cx - eye_cx, mouth_cy - eye_cy)
    if face_h < 1e-4:
        face_h = eye_dist

    yaw = ((nx - eye_cx) / (eye_dist * 0.5)) * 45.0
    nose_ratio = (ny - eye_cy) / face_h
    pitch = (nose_ratio - 0.55) * 65.0

    if abs(yaw) > 13.0:
        bucket = "right" if yaw > 0 else "left"
    elif abs(pitch) > 9.0:
        bucket = "down" if pitch > 0 else "up"
    else:
        bucket = "front"

    geometry = [
        round(face_h / eye_dist, 4),
        round(mouth_w / eye_dist, 4),
        round(nose_ratio, 4),
        round((nx - eye_cx) / eye_dist, 4),
    ]
    return round(yaw, 2), round(pitch, 2), round(roll, 2), bucket, geometry


def analyze_face_quality(cv2, aligned_crop: np.ndarray, face_row: Any, for_enroll: bool = False) -> FaceQuality:
    w = float(face_row[2])
    h = float(face_row[3])
    det_score = float(face_row[-1])
    yaw, pitch, roll, bucket, geometry = estimate_pose_and_geometry(face_row)

    gray = cv2.cvtColor(aligned_crop, cv2.COLOR_BGR2GRAY) if aligned_crop.ndim == 3 else aligned_crop
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    brightness = float(gray.mean())
    contrast = float(gray.std())

    min_px = ENROLL_MIN_FACE_PX if for_enroll else MATCH_MIN_FACE_PX
    min_det = ENROLL_MIN_DET_SCORE if for_enroll else MATCH_MIN_DET_SCORE
    min_sharp = ENROLL_MIN_SHARPNESS if for_enroll else MATCH_MIN_SHARPNESS

    reason = ""
    if min(w, h) < min_px:
        reason = "Move closer to the camera."
    elif det_score < min_det:
        reason = "Face partially obscured or unclear."
    elif brightness < MIN_BRIGHTNESS:
        reason = "Lighting too dark — add front light."
    elif brightness > MAX_BRIGHTNESS:
        reason = "Lighting too bright or overexposed."
    elif contrast < MIN_CONTRAST:
        reason = "Low contrast — avoid heavy backlighting."
    elif sharpness < min_sharp:
        reason = "Hold still — image is blurry."
    elif for_enroll and abs(roll) > ENROLL_MAX_ROLL_DEG:
        reason = "Keep your head upright (less tilt)."

    s_sharp = min(1.0, sharpness / 140.0) * 35.0
    s_size = min(1.0, min(w, h) / 180.0) * 20.0
    s_det = min(1.0, max(0.0, (det_score - 0.5) / 0.48)) * 20.0
    b_dist = abs(brightness - 130.0) / 100.0
    s_light = max(0.0, 1.0 - b_dist) * 15.0
    s_contrast = min(1.0, contrast / 55.0) * 10.0
    q_score = round(min(100.0, s_sharp + s_size + s_det + s_light + s_contrast), 1)

    return FaceQuality(
        ok=(reason == ""),
        reason=reason,
        det_score=round(det_score, 4),
        width=round(w, 1),
        height=round(h, 1),
        sharpness=round(sharpness, 1),
        brightness=round(brightness, 1),
        contrast=round(contrast, 1),
        yaw=yaw,
        pitch=pitch,
        roll=roll,
        pose_bucket=bucket,
        quality_score=q_score,
        geometry=geometry,
    )


def detect_and_extract_all(cv2, det, rec, frame: np.ndarray, for_enroll: bool = False,
                           use_tta: bool = True) -> list[DetectedFace]:
    """Detect every face in `frame`, extract TTA-fused SFace embeddings and quality metadata."""
    if frame is None or frame.size == 0:
        return []
    h, w = frame.shape[:2]
    det.setInputSize((w, h))
    _ok, faces = det.detect(frame)
    if faces is None or len(faces) == 0:
        return []
    results: list[DetectedFace] = []
    for f in faces:
        fx, fy, fw, fh = int(f[0]), int(f[1]), int(f[2]), int(f[3])
        if fw < 32 or fh < 32:
            continue
        aligned = rec.alignCrop(frame, f)
        quality = analyze_face_quality(cv2, aligned, f, for_enroll=for_enroll)
        emb = extract_tta_embedding(cv2, rec, aligned, use_tta=use_tta)
        lms = [(float(f[4 + i * 2]), float(f[5 + i * 2])) for i in range(5)]
        results.append(DetectedFace(
            bbox=(fx, fy, fw, fh),
            landmarks=lms,
            embedding=emb,
            quality=quality,
            raw=f,
        ))
    results.sort(key=lambda d: d.bbox[2] * d.bbox[3], reverse=True)
    return results


def extract_primary_face(cv2, det, rec, frame: np.ndarray, for_enroll: bool = False,
                         use_tta: bool = True) -> Optional[DetectedFace]:
    faces = detect_and_extract_all(cv2, det, rec, frame, for_enroll=for_enroll, use_tta=use_tta)
    return faces[0] if faces else None


# ── Multi-Face Real-Time Identity Tracker ────────────────────────────────────

def _bbox_iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ax1, ay1, aw, ah = a
    bx1, by1, bw, bh = b
    ax2, ay2 = ax1 + aw, ay1 + ah
    bx2, by2 = bx1 + bw, by1 + bh
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    union = aw * ah + bw * bh - inter
    return (inter / union) if union > 0 else 0.0


@dataclass
class FaceTrack:
    track_id: int
    bbox: tuple[int, int, int, int]
    smoothed_emb: np.ndarray
    last_seen_ts: float
    first_seen_ts: float
    frames_seen: int = 1
    person_id: Optional[str] = None
    name: str = "Unknown"
    role: str = "unknown"
    status: str = "unknown"
    confidence_ema: float = 0.0
    pose_bucket: str = "front"
    quality_score: float = 0.0


class FaceTracker:
    """Zero-flicker multi-face tracker combining bbox IoU and embedding affinity."""

    def __init__(self, max_age_s: float = 3.0, ema_alpha: float = 0.35):
        self._next_id = 1
        self._max_age_s = max_age_s
        self._ema_alpha = ema_alpha
        self.tracks: list[FaceTrack] = []

    def update(self, faces: list[DetectedFace], people: Optional[list[dict[str, Any]]] = None,
               strict: bool = False) -> list[FaceTrack]:
        now = time.monotonic()
        self.tracks = [t for t in self.tracks if (now - t.last_seen_ts) <= self._max_age_s]
        used_tracks: set[int] = set()
        active: list[FaceTrack] = []

        for face in faces:
            best_t: Optional[FaceTrack] = None
            best_aff = 0.0
            for t in self.tracks:
                if t.track_id in used_tracks:
                    continue
                iou = _bbox_iou(t.bbox, face.bbox)
                emb_sim = cosine_sim(t.smoothed_emb, face.embedding)
                aff = 0.45 * iou + 0.55 * max(0.0, emb_sim)
                if (iou >= 0.20 or emb_sim >= 0.62) and aff > best_aff:
                    best_aff = aff
                    best_t = t

            if best_t is None:
                res = match_face(
                    face.embedding,
                    pose_bucket=face.quality.pose_bucket,
                    strict=strict,
                    query_geometry=face.quality.geometry,
                    people=people,
                )
                track = FaceTrack(
                    track_id=self._next_id,
                    bbox=face.bbox,
                    smoothed_emb=normalize_vec(face.embedding),
                    last_seen_ts=now,
                    first_seen_ts=now,
                    frames_seen=1,
                    person_id=res.person_id,
                    name=res.name,
                    role=res.role,
                    status=res.status,
                    confidence_ema=res.combined_score,
                    pose_bucket=face.quality.pose_bucket,
                    quality_score=face.quality.quality_score,
                )
                self._next_id += 1
                self.tracks.append(track)
                used_tracks.add(track.track_id)
                active.append(track)
            else:
                a = self._ema_alpha
                best_t.smoothed_emb = normalize_vec((1.0 - a) * best_t.smoothed_emb + a * normalize_vec(face.embedding))
                best_t.bbox = face.bbox
                best_t.last_seen_ts = now
                best_t.frames_seen += 1
                best_t.pose_bucket = face.quality.pose_bucket
                best_t.quality_score = face.quality.quality_score
                res = match_face(
                    best_t.smoothed_emb,
                    pose_bucket=face.quality.pose_bucket,
                    strict=strict,
                    query_geometry=face.quality.geometry,
                    people=people,
                )
                best_t.person_id = res.person_id
                best_t.name = res.name
                best_t.role = res.role
                best_t.status = res.status
                best_t.confidence_ema = round((1.0 - a) * best_t.confidence_ema + a * res.combined_score, 4)
                used_tracks.add(best_t.track_id)
                active.append(best_t)

        return active


# ── Enhanced Anti-Spoofing / Liveness Engine ─────────────────────────────────

class LivenessChecker:
    """Multi-cue anti-spoofing over a short sliding window:
    - natural frame-to-frame micro-motion
    - upper-face (eye band) brightness/blink delta variance
    - YCrCb skin-tone vs blue-shifted LCD/OLED screen chromaticity check
    - specular glare & flat low-texture print rejection
    """

    def __init__(self, window: int = 8):
        self._window = max(4, window)
        self._crops: list[np.ndarray] = []
        self._eye_means: list[float] = []
        self._centers: list[tuple[float, float]] = []

    def reset(self) -> None:
        self._crops.clear()
        self._eye_means.clear()
        self._centers.clear()

    def update(self, cv2, frame: np.ndarray, face: DetectedFace) -> tuple[bool, float, str]:
        """Returns (is_live, confidence_0_to_1, note)."""
        x, y, w, h = face.bbox
        fh, fw = frame.shape[:2]
        x1, y1 = max(0, x), max(0, y)
        x2, y2 = min(fw, x + w), min(fh, y + h)
        if x2 - x1 < 24 or y2 - y1 < 24:
            return False, 0.0, "Face crop too small."

        bgr_crop = cv2.resize(frame[y1:y2, x1:x2], (64, 64))
        gray = cv2.cvtColor(bgr_crop, cv2.COLOR_BGR2GRAY).astype(np.float32)

        # Eye band variance proxy (rows 16..34)
        eye_band = gray[16:34, 10:54]
        self._eye_means.append(float(eye_band.mean()))
        self._crops.append(gray)
        self._centers.append((x + w * 0.5, y + h * 0.5))

        if len(self._crops) > self._window:
            self._crops.pop(0)
            self._eye_means.pop(0)
            self._centers.pop(0)

        if len(self._crops) < 2:
            return True, 0.5, "warming_up"

        # 1) Micro-motion score
        diffs = [float(np.abs(self._crops[i] - self._crops[i - 1]).mean()) for i in range(1, len(self._crops))]
        mean_diff = sum(diffs) / len(diffs)

        # 2) Texture depth (Laplacian variance)
        lap_var = float(cv2.Laplacian(gray.astype(np.uint8), cv2.CV_64F).var())

        # 3) Specular screen glare check
        over_bright_ratio = float((gray > 248).mean())

        # 4) YCrCb skin-tone chromaticity check (catches harsh blue phone replays)
        ycrcb = cv2.cvtColor(bgr_crop, cv2.COLOR_BGR2YCrCb)
        cr = ycrcb[:, :, 1]
        cb = ycrcb[:, :, 2]
        skin_mask = (cr >= 128) & (cr <= 178) & (cb >= 72) & (cb <= 132)
        skin_ratio = float(skin_mask.mean())

        # 5) Eye-region dynamic variance
        eye_std = float(np.std(self._eye_means)) if len(self._eye_means) >= 3 else 0.5

        if over_bright_ratio > 0.32:
            return False, 0.14, "Strong screen glare detected."
        if len(self._crops) >= 4 and mean_diff < 0.35:
            return False, 0.10, "Static image detected — move slightly."
        if lap_var < 12.0:
            return False, 0.18, "Low texture depth detected."
        if skin_ratio < 0.18 and over_bright_ratio > 0.06:
            return False, 0.20, "Screen replay color pattern detected."

        motion_score = min(1.0, mean_diff / 4.2)
        tex_score = min(1.0, lap_var / 115.0)
        skin_score = min(1.0, skin_ratio / 0.55)
        eye_score = min(1.0, eye_std / 1.8)
        glare_penalty = max(0.0, 1.0 - over_bright_ratio * 2.5)
        score = round(
            min(1.0, (0.34 * motion_score + 0.30 * tex_score + 0.20 * skin_score + 0.16 * eye_score) * glare_penalty),
            3,
        )
        return score >= 0.30, score, "live" if score >= 0.30 else "Hold still & face the light."


# ── Outlier Pruning & Cosine K-Means++ Sub-Centroids ─────────────────────────

def prune_outliers(
    samples: list[np.ndarray],
    poses: list[str],
    qualities: list[float],
    geometries: list[list[float]],
) -> tuple[list[np.ndarray], list[str], list[float], list[list[float]]]:
    """Remove worst noisy outlier samples using robust MAD distance to centroid."""
    if len(samples) < 7:
        return samples, poses, qualities, geometries
    mat = np.vstack([normalize_vec(s).ravel() for s in samples])
    centroid = normalize_vec(np.mean(mat, axis=0)).ravel()
    sims = np.array([float(np.clip(np.dot(v, centroid), -1.0, 1.0)) for v in mat], dtype=np.float32)
    med = float(np.median(sims))
    mad = float(np.median(np.abs(sims - med)))
    floor = max(0.45, med - max(0.14, 2.8 * mad))
    keep = [i for i, s in enumerate(sims) if s >= floor]
    if len(keep) < MIN_ENROLL_SAMPLES:
        return samples, poses, qualities, geometries
    return (
        [samples[i] for i in keep],
        [poses[i] for i in keep],
        [qualities[i] for i in keep],
        [geometries[i] if i < len(geometries) else [] for i in keep],
    )


def compute_sub_centroids(normed: list[np.ndarray], max_k: int = 3) -> list[list[float]]:
    """Deterministic cosine k-means clustering for multi-appearance sub-centroids."""
    n = len(normed)
    if n < 6:
        return []
    k = min(max_k, 2 if n < 12 else 3)
    mat = np.vstack(normed).astype(np.float32)

    # Farthest-first seeding (deterministic, spreads clusters across expressions/lighting)
    centers = [mat[0].copy()]
    for _ in range(1, k):
        sims = np.max(mat @ np.vstack(centers).T, axis=1)
        idx = int(np.argmin(sims))
        centers.append(mat[idx].copy())
    centers_arr = np.vstack(centers)

    for _ in range(8):
        sims = mat @ centers_arr.T
        labels = np.argmax(sims, axis=1)
        new_centers = []
        for cid in range(k):
            pts = mat[labels == cid]
            if len(pts) == 0:
                new_centers.append(centers_arr[cid])
            else:
                new_centers.append(normalize_vec(np.mean(pts, axis=0)).ravel())
        centers_arr = np.vstack(new_centers)

    return [c.tolist() for c in centers_arr]


# ── Profile Construction & Persistence ───────────────────────────────────────

def calibrated_confidence_pct(combined: float, margin: float, strict: bool = False) -> float:
    """Map raw multi-signal cosine score + impostor margin to a human-readable 0..100% confidence."""
    floor = STRICT_COMBINED_COS if strict else IDENTIFY_COMBINED_COS
    span = max(0.08, 0.90 - floor)
    base = max(0.0, min(1.0, (combined - (floor - 0.12)) / (span + 0.12)))
    margin_bonus = max(-0.18, min(0.12, (margin - 0.08) * 0.9))
    pct = max(0.0, min(100.0, (base + margin_bonus) * 100.0))
    return round(pct, 1)


def select_diverse_exemplars(
    samples: list[np.ndarray],
    poses: list[str],
    qualities: list[float],
    geometries: list[list[float]],
    max_keep: int = 24,
) -> tuple[list[np.ndarray], list[str], list[float], list[list[float]]]:
    """Keep the highest-quality, pose-diverse, non-redundant exemplars when a pool exceeds max_keep."""
    n = len(samples)
    if n <= max_keep:
        return samples, poses, qualities, geometries
    order = sorted(range(n), key=lambda i: float(qualities[i]) if i < len(qualities) else 0.0, reverse=True)
    chosen: list[int] = []
    chosen_vecs: list[np.ndarray] = []
    for idx in order:
        if len(chosen) >= max_keep:
            break
        v = normalize_vec(samples[idx]).ravel()
        if chosen_vecs and max(float(np.dot(v, cv)) for cv in chosen_vecs) > 0.975:
            continue
        chosen.append(idx)
        chosen_vecs.append(v)
    if len(chosen) < MIN_ENROLL_SAMPLES:
        chosen = order[:max_keep]
    return (
        [samples[i] for i in chosen],
        [poses[i] for i in chosen],
        [qualities[i] for i in chosen],
        [geometries[i] if i < len(geometries) else [] for i in chosen],
    )


def build_profile_stats(samples: list[np.ndarray], poses: list[str], qualities: list[float],
                        geometries: list[list[float]]) -> dict[str, Any]:
    raw_count = len(samples)
    samples, poses, qualities, geometries = prune_outliers(samples, poses, qualities, geometries)
    samples, poses, qualities, geometries = select_diverse_exemplars(samples, poses, qualities, geometries, max_keep=24)
    pruned = max(0, raw_count - len(samples))

    normed = [normalize_vec(s).ravel() for s in samples]
    mat = np.vstack(normed)
    centroid = normalize_vec(np.mean(mat, axis=0)).ravel()

    sims = [float(np.clip(np.dot(v, centroid), -1.0, 1.0)) for v in normed]
    mean_sim = float(np.mean(sims))
    std_sim = float(np.std(sims))
    min_sim = float(np.min(sims))

    pose_centroids: dict[str, list[float]] = {}
    pose_counts: dict[str, int] = {}
    for bucket in POSE_BUCKETS:
        b_vecs = [v for v, p in zip(normed, poses) if p == bucket]
        if b_vecs:
            pose_counts[bucket] = len(b_vecs)
            pose_centroids[bucket] = normalize_vec(np.mean(np.vstack(b_vecs), axis=0)).ravel().tolist()

    sub_centroids = compute_sub_centroids(normed, max_k=3)

    mean_geom: list[float] = []
    valid_g = [g for g in geometries if g and len(g) == 4]
    if valid_g:
        mean_geom = [round(float(x), 4) for x in np.mean(np.array(valid_g, dtype=np.float32), axis=0)]

    count_score = min(1.0, len(normed) / OWNER_TARGET_SAMPLES) * 35.0
    pose_score = min(1.0, len(pose_counts) / 5.0) * 30.0
    avg_q = float(np.mean(qualities)) if qualities else 50.0
    q_score = min(1.0, avg_q / 85.0) * 20.0
    consistency_score = min(1.0, max(0.0, (mean_sim - 0.55) / 0.35)) * 15.0
    depth_score = round(min(100.0, count_score + pose_score + q_score + consistency_score), 1)

    return {
        "embedding": centroid.tolist(),
        "samples": [v.tolist() for v in normed],
        "adaptive_samples": [],
        "sub_centroids": sub_centroids,
        "poses": list(poses),
        "pose_centroids": pose_centroids,
        "pose_counts": pose_counts,
        "sample_count": len(normed),
        "outliers_pruned": pruned,
        "intra_mean_cos": round(mean_sim, 4),
        "intra_std_cos": round(std_sim, 4),
        "intra_min_cos": round(min_sim, 4),
        "avg_quality": round(avg_q, 1),
        "depth_score": depth_score,
        "geometry": mean_geom,
        "enrollment_mode": "deep_v3",
    }


def _sync_legacy_owner(profile: Optional[dict[str, Any]]) -> None:
    if profile is None:
        if LEGACY_OWNER_FILE.is_file():
            try:
                LEGACY_OWNER_FILE.unlink()
            except OSError:
                pass
        return
    LEGACY_OWNER_FILE.parent.mkdir(parents=True, exist_ok=True)
    LEGACY_OWNER_FILE.write_text(
        json.dumps({
            "name": profile.get("name", "Owner"),
            "embedding": profile["embedding"],
            "samples": profile["samples"],
            "pose_counts": profile.get("pose_counts", {}),
            "depth_score": profile.get("depth_score", 0.0),
            "enrollment_mode": profile.get("enrollment_mode", "deep_v3"),
            "updated_at": profile.get("updated_at", ""),
        }),
        encoding="utf-8",
    )


def _load_registry_unlocked() -> dict[str, Any]:
    if REGISTRY_FILE.is_file():
        try:
            data = json.loads(REGISTRY_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("people"), list):
                return data
        except Exception:
            pass

    reg: dict[str, Any] = {"version": 3, "people": []}

    if LEGACY_OWNER_FILE.is_file():
        try:
            old = json.loads(LEGACY_OWNER_FILE.read_text(encoding="utf-8"))
            emb = old.get("embedding")
            samples = old.get("samples") or ([emb] if emb else [])
            if samples:
                arrs = [normalize_vec(s) for s in samples]
                stats = build_profile_stats(arrs, ["front"] * len(arrs), [55.0] * len(arrs), [])
                stats["enrollment_mode"] = "legacy_shallow"
                stats["depth_score"] = min(stats["depth_score"], 35.0)
                now_str = time.strftime("%Y-%m-%d %H:%M:%S")
                reg["people"].append({
                    "id": "owner",
                    "name": old.get("name") or "Owner",
                    "role": "owner",
                    "notes": "Migrated from legacy quick enrollment — run deep enroll for maximum accuracy.",
                    "enrolled_at": now_str,
                    "updated_at": now_str,
                    "last_seen": "",
                    "last_confidence": 0.0,
                    "seen_count": 0,
                    **stats,
                })
                _save_registry_unlocked(reg)
        except Exception:
            pass
    return reg


def _save_registry_unlocked(reg: dict[str, Any]) -> None:
    REGISTRY_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = REGISTRY_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(reg, ensure_ascii=False), encoding="utf-8")
    tmp.replace(REGISTRY_FILE)


def load_registry() -> dict[str, Any]:
    with _REGISTRY_LOCK:
        return _load_registry_unlocked()


def list_people() -> list[dict[str, Any]]:
    with _REGISTRY_LOCK:
        reg = _load_registry_unlocked()
        out = []
        for p in reg["people"]:
            out.append({
                "id": p.get("id", ""),
                "name": p.get("name", "Unknown"),
                "role": p.get("role", "guest"),
                "permission_level": p.get("permission_level") or default_permission_for_role(p.get("role", "guest")),
                "privacy_hide_sensitive": bool(p.get("privacy_hide_sensitive", p.get("role") != "owner")),
                "notes": p.get("notes", ""),
                "sample_count": p.get("sample_count", len(p.get("samples") or [])),
                "adaptive_count": len(p.get("adaptive_samples") or []),
                "sub_clusters": len(p.get("sub_centroids") or []),
                "pose_counts": p.get("pose_counts", {}),
                "depth_score": p.get("depth_score", 0.0),
                "avg_quality": p.get("avg_quality", 0.0),
                "intra_mean_cos": p.get("intra_mean_cos", 0.0),
                "enrollment_mode": p.get("enrollment_mode", "legacy_shallow"),
                "enrolled_at": p.get("enrolled_at", ""),
                "updated_at": p.get("updated_at", ""),
                "last_seen": p.get("last_seen", ""),
                "last_confidence": p.get("last_confidence", 0.0),
                "seen_count": p.get("seen_count", 0),
            })
        return out


def get_owner() -> Optional[dict[str, Any]]:
    with _REGISTRY_LOCK:
        reg = _load_registry_unlocked()
        for p in reg["people"]:
            if p.get("role") == "owner" or p.get("id") == "owner":
                return dict(p)
        return None


def find_person(identifier: str) -> Optional[dict[str, Any]]:
    q = str(identifier or "").strip().lower()
    if not q:
        return None
    with _REGISTRY_LOCK:
        reg = _load_registry_unlocked()
        for p in reg["people"]:
            if str(p.get("id", "")).lower() == q or str(p.get("name", "")).lower() == q:
                return dict(p)
        return None


def save_person_profile(
    name: str,
    role: str,
    samples: list[np.ndarray],
    poses: list[str],
    qualities: list[float],
    geometries: list[list[float]],
    notes: str = "",
) -> dict[str, Any]:
    clean_name = str(name or "").strip() or ("Owner" if role == "owner" else "Person")
    clean_role = str(role or "guest").strip().lower()
    if clean_role not in ("owner", "family", "friend", "colleague", "trusted", "guest"):
        clean_role = "guest"

    stats = build_profile_stats(samples, poses, qualities, geometries)
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")

    with _REGISTRY_LOCK:
        reg = _load_registry_unlocked()
        existing_idx = None
        for idx, p in enumerate(reg["people"]):
            if clean_role == "owner" and (p.get("role") == "owner" or p.get("id") == "owner"):
                existing_idx = idx
                break
            if clean_role != "owner" and str(p.get("name", "")).lower() == clean_name.lower() and p.get("role") != "owner":
                existing_idx = idx
                break

        if existing_idx is not None:
            old = reg["people"][existing_idx]
            pid = old["id"]
            enrolled_at = old.get("enrolled_at") or now_str
            seen_count = int(old.get("seen_count", 0))
            last_seen = old.get("last_seen", "")
            last_conf = float(old.get("last_confidence", 0.0))
            if not notes:
                notes = old.get("notes", "")
        else:
            pid = "owner" if clean_role == "owner" else f"p_{uuid.uuid4().hex[:8]}"
            enrolled_at = now_str
            seen_count = 0
            last_seen = ""
            last_conf = 0.0

        profile = {
            "id": pid,
            "name": clean_name,
            "role": clean_role,
            "permission_level": default_permission_for_role(clean_role),
            "privacy_hide_sensitive": clean_role != "owner",
            "notes": str(notes or "").strip(),
            "enrolled_at": enrolled_at,
            "updated_at": now_str,
            "last_seen": last_seen,
            "last_confidence": last_conf,
            "seen_count": seen_count,
            **stats,
        }

        if existing_idx is not None:
            reg["people"][existing_idx] = profile
        else:
            reg["people"].append(profile)

        _save_registry_unlocked(reg)
        if clean_role == "owner":
            _sync_legacy_owner(profile)
        return profile


def maybe_adapt_profile(
    person_id: str,
    embedding: np.ndarray,
    quality_score: float,
    combined_score: float,
    margin: float,
    is_live: bool = True,
) -> bool:
    """Safely evolve a person's rolling adaptive templates without ever modifying
    their golden core enrolled samples."""
    if (
        not is_live
        or quality_score < ADAPT_MIN_QUALITY
        or combined_score < ADAPT_MIN_COMBINED
        or margin < ADAPT_MIN_MARGIN
    ):
        return False

    vec = normalize_vec(embedding).ravel()
    with _REGISTRY_LOCK:
        reg = _load_registry_unlocked()
        for p in reg["people"]:
            if p.get("id") != person_id:
                continue
            pool = (p.get("samples") or []) + (p.get("adaptive_samples") or [])
            if pool and max(cosine_sim(vec, s) for s in pool) >= ADAPT_MAX_DUPLICATE_COS:
                return False
            adaptive = list(p.get("adaptive_samples") or [])
            adaptive.append(vec.tolist())
            if len(adaptive) > MAX_ADAPTIVE_TEMPLATES:
                adaptive = adaptive[-MAX_ADAPTIVE_TEMPLATES:]
            p["adaptive_samples"] = adaptive
            p["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            _save_registry_unlocked(reg)
            return True
    return False


def update_person_meta(identifier: str, name: Optional[str] = None, role: Optional[str] = None,
                       notes: Optional[str] = None) -> Optional[dict[str, Any]]:
    q = str(identifier or "").strip().lower()
    if not q:
        return None
    with _REGISTRY_LOCK:
        reg = _load_registry_unlocked()
        for p in reg["people"]:
            if str(p.get("id", "")).lower() == q or str(p.get("name", "")).lower() == q:
                if name is not None and str(name).strip():
                    p["name"] = str(name).strip()
                if role is not None and str(role).strip().lower() in (
                    "owner", "family", "friend", "colleague", "trusted", "guest"
                ):
                    new_role = str(role).strip().lower()
                    p["role"] = new_role
                    p["permission_level"] = default_permission_for_role(new_role)
                    p["privacy_hide_sensitive"] = (new_role != "owner")
                if notes is not None:
                    p["notes"] = str(notes).strip()
                p["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
                _save_registry_unlocked(reg)
                if p.get("role") == "owner":
                    _sync_legacy_owner(p)
                return dict(p)
        return None


def delete_person(identifier: str) -> Optional[str]:
    q = str(identifier or "").strip().lower()
    with _REGISTRY_LOCK:
        reg = _load_registry_unlocked()
        for idx, p in enumerate(reg["people"]):
            if str(p.get("id", "")).lower() == q or str(p.get("name", "")).lower() == q:
                removed = reg["people"].pop(idx)
                _save_registry_unlocked(reg)
                if removed.get("role") == "owner" or removed.get("id") == "owner":
                    _sync_legacy_owner(None)
                return removed.get("name", identifier)
        return None


def clear_owner(clear_all: bool = False) -> None:
    with _REGISTRY_LOCK:
        if clear_all:
            _save_registry_unlocked({"version": 3, "people": []})
            _sync_legacy_owner(None)
            return
        reg = _load_registry_unlocked()
        reg["people"] = [p for p in reg["people"] if p.get("role") != "owner" and p.get("id") != "owner"]
        _save_registry_unlocked(reg)
        _sync_legacy_owner(None)


def default_permission_for_role(role: str) -> str:
    r = str(role or "guest").strip().lower()
    if r == "owner":
        return "full"
    if r in ("family", "friend", "trusted", "colleague"):
        return "limited"
    return "restricted"


def welcome_greeting(person: dict[str, Any], hour: int | None = None) -> str:
    """Generate a natural, time-aware greeting for a recognized person."""
    h = time.localtime().tm_hour if hour is None else (int(hour) % 24)
    if 5 <= h < 12:
        sal = "Good morning"
    elif 12 <= h < 17:
        sal = "Good afternoon"
    elif 17 <= h < 22:
        sal = "Good evening"
    else:
        sal = "Hey, late night"
    name = person.get("name") or "there"
    role = str(person.get("role") or "guest").lower()
    if role == "owner":
        return f"{sal}, {name}. Welcome back."
    return f"{sal}, {name}."


def record_seen(person_id: str, confidence: float, pose: str = "front", quality: float = 0.0,
                event: str = "scan") -> dict[str, Any]:
    """Update seen count, last seen, and rolling match-score history for drift detection."""
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")
    name = "Unknown"
    role = "unknown"
    drift_info: dict[str, Any] = {"refresh_recommended": False, "recent_avg": 0.0, "baseline": 0.0}
    with _REGISTRY_LOCK:
        reg = _load_registry_unlocked()
        for p in reg["people"]:
            if p.get("id") == person_id:
                p["seen_count"] = int(p.get("seen_count", 0)) + 1
                p["last_seen"] = now_str
                p["last_confidence"] = round(float(confidence), 3)
                recent = list(p.get("recent_scores") or [])
                recent.append(round(float(confidence), 4))
                if len(recent) > 8:
                    recent = recent[-8:]
                p["recent_scores"] = recent
                baseline = float(p.get("intra_mean_cos", 0.0))
                if len(recent) >= 5 and baseline >= 0.65:
                    avg_r = sum(recent) / len(recent)
                    drift_info = {
                        "refresh_recommended": (baseline - avg_r) >= 0.14,
                        "recent_avg": round(avg_r, 3),
                        "baseline": round(baseline, 3),
                    }
                name = p.get("name", "Unknown")
                role = p.get("role", "guest")
                _save_registry_unlocked(reg)
                break
    append_observation({
        "ts": now_str,
        "event": event,
        "person_id": person_id,
        "name": name,
        "role": role,
        "confidence": round(float(confidence), 3),
        "pose": pose,
        "quality": round(float(quality), 1),
    })
    return drift_info


def check_profile_drift(identifier: str = "owner") -> dict[str, Any]:
    """Check whether a person's live match confidence has drifted below baseline."""
    p = get_owner() if (not identifier or identifier.lower() == "owner") else find_person(identifier)
    if not p:
        return {"found": False, "refresh_recommended": False}
    recent = list(p.get("recent_scores") or [])
    baseline = float(p.get("intra_mean_cos", 0.0))
    if len(recent) < 5 or baseline < 0.65:
        return {
            "found": True,
            "name": p.get("name"),
            "samples_tracked": len(recent),
            "baseline": round(baseline, 3),
            "recent_avg": round(sum(recent) / len(recent), 3) if recent else 0.0,
            "refresh_recommended": False,
        }
    avg_r = sum(recent) / len(recent)
    drop = baseline - avg_r
    return {
        "found": True,
        "name": p.get("name"),
        "samples_tracked": len(recent),
        "baseline": round(baseline, 3),
        "recent_avg": round(avg_r, 3),
        "drop": round(drop, 3),
        "refresh_recommended": drop >= 0.14,
    }


def append_observation(entry: dict[str, Any]) -> None:
    try:
        OBSERVATIONS_FILE.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(entry, ensure_ascii=False)
        existing: list[str] = []
        if OBSERVATIONS_FILE.is_file():
            existing = OBSERVATIONS_FILE.read_text(encoding="utf-8").splitlines()
        existing.append(line)
        if len(existing) > _MAX_OBSERVATION_LINES:
            existing = existing[-_MAX_OBSERVATION_LINES:]
        OBSERVATIONS_FILE.write_text("\n".join(existing) + "\n", encoding="utf-8")
    except Exception:
        pass


def recent_observations(limit: int = 20) -> list[dict[str, Any]]:
    if not OBSERVATIONS_FILE.is_file():
        return []
    try:
        lines = OBSERVATIONS_FILE.read_text(encoding="utf-8").splitlines()
        out = []
        for raw in reversed(lines[-max(1, limit):]):
            try:
                out.append(json.loads(raw))
            except Exception:
                continue
        return out
    except Exception:
        return []


def face_context_summary() -> str:
    """Short awareness line summarizing enrolled faces & the most recent sighting."""
    people = list_people()
    if not people:
        return "No faces memorized yet."
    obs = recent_observations(1)
    latest = f"Last seen: {obs[0].get('name')} ({obs[0].get('ts')})." if obs else "No sightings logged yet."
    return f"{len(people)} face(s) memorized. {latest}"


# ── Cross-Identity Diagnostics & Biometric Security Audit ────────────────────

def compare_people(identifier_a: str, identifier_b: str) -> Optional[dict[str, Any]]:
    """Deep pairwise biometric comparison between two enrolled profiles."""
    pa = get_owner() if identifier_a.strip().lower() == "owner" else find_person(identifier_a)
    pb = get_owner() if identifier_b.strip().lower() == "owner" else find_person(identifier_b)
    if not pa or not pb:
        return None
    emb_sim = cosine_sim(pa["embedding"], pb["embedding"])
    dist = l2_dist(pa["embedding"], pb["embedding"])
    geo_sim = geometry_similarity(pa.get("geometry") or [], pb.get("geometry") or [])

    subs_a = pa.get("sub_centroids") or [pa["embedding"]]
    subs_b = pb.get("sub_centroids") or [pb["embedding"]]
    max_sub_overlap = max(cosine_sim(sa, sb) for sa in subs_a for sb in subs_b)

    if emb_sim >= 0.52 or max_sub_overlap >= 0.56:
        risk = "HIGH_RISK_LOOKALIKE"
    elif emb_sim >= SIMILARITY_WARN_COS:
        risk = "MODERATE_SIMILARITY"
    else:
        risk = "DISTINCT"

    return {
        "person_a": pa.get("name"),
        "person_b": pb.get("name"),
        "centroid_similarity": round(emb_sim, 4),
        "l2_distance": round(dist, 4),
        "max_sub_cluster_overlap": round(max_sub_overlap, 4),
        "geometry_similarity": round(geo_sim, 4),
        "risk": risk,
        "recommended_margin": STRICT_LOOKALIKE_MARGIN if emb_sim >= SIMILARITY_WARN_COS else STRICT_OWNER_MARGIN,
    }


def record_unknown_visitor(embedding: np.ndarray, pose: str = "front", quality: float = 0.0) -> dict[str, Any]:
    """Cluster recurring unknown faces locally as Visitor #1, #2, ... so the owner
    can later promote them straight into a named profile with zero re-scanning."""
    vec = normalize_vec(embedding).ravel()
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")
    visitors: list[dict[str, Any]] = []
    with _REGISTRY_LOCK:
        if UNKNOWN_VISITORS_FILE.is_file():
            try:
                loaded = json.loads(UNKNOWN_VISITORS_FILE.read_text(encoding="utf-8"))
                if isinstance(loaded, list):
                    visitors = loaded
            except Exception:
                visitors = []

        best_idx = -1
        best_sim = -1.0
        for idx, v in enumerate(visitors):
            emb = v.get("embedding")
            if not emb:
                continue
            sim = cosine_sim(vec, emb)
            if sim > best_sim:
                best_sim = sim
                best_idx = idx

        if best_idx >= 0 and best_sim >= _VISITOR_MATCH_COS:
            v = visitors[best_idx]
            samples = list(v.get("samples") or [])
            if len(samples) < 12 and (not samples or max(cosine_sim(vec, s) for s in samples) < 0.96):
                samples.append(vec.tolist())
            v["samples"] = samples
            v["embedding"] = normalize_vec(np.mean(np.vstack(samples), axis=0)).ravel().tolist()
            v["seen_count"] = int(v.get("seen_count", 1)) + 1
            v["last_seen"] = now_str
            poses = list(v.get("poses") or [])
            if len(poses) < len(samples):
                poses.append(pose)
            v["poses"] = poses
            info = {"id": v["id"], "label": v["label"], "seen_count": v["seen_count"], "samples": len(samples), "is_returning": True}
        else:
            next_num = max((int(v.get("num", 0)) for v in visitors), default=0) + 1
            vid = f"visitor_{next_num}"
            label = f"Visitor #{next_num}"
            visitors.append({
                "id": vid,
                "num": next_num,
                "label": label,
                "first_seen": now_str,
                "last_seen": now_str,
                "seen_count": 1,
                "embedding": vec.tolist(),
                "samples": [vec.tolist()],
                "poses": [pose],
                "qualities": [round(float(quality), 1)],
            })
            if len(visitors) > _MAX_UNKNOWN_VISITORS:
                visitors = visitors[-_MAX_UNKNOWN_VISITORS:]
            info = {"id": vid, "label": label, "seen_count": 1, "samples": 1, "is_returning": False}

        UNKNOWN_VISITORS_FILE.parent.mkdir(parents=True, exist_ok=True)
        UNKNOWN_VISITORS_FILE.write_text(json.dumps(visitors, ensure_ascii=False), encoding="utf-8")
    return info


def list_unknown_visitors() -> list[dict[str, Any]]:
    with _REGISTRY_LOCK:
        if not UNKNOWN_VISITORS_FILE.is_file():
            return []
        try:
            loaded = json.loads(UNKNOWN_VISITORS_FILE.read_text(encoding="utf-8"))
            if not isinstance(loaded, list):
                return []
            return [
                {
                    "id": v.get("id"),
                    "label": v.get("label"),
                    "seen_count": v.get("seen_count", 1),
                    "samples": len(v.get("samples") or []),
                    "first_seen": v.get("first_seen", ""),
                    "last_seen": v.get("last_seen", ""),
                }
                for v in loaded
            ]
        except Exception:
            return []


def promote_unknown_visitor(visitor_id: str, name: str, role: str = "friend", notes: str = "") -> Optional[dict[str, Any]]:
    """Promote a clustered unknown visitor straight into a named memorized person."""
    q = str(visitor_id or "").strip().lower()
    target = None
    remaining = []
    with _REGISTRY_LOCK:
        if not UNKNOWN_VISITORS_FILE.is_file():
            return None
        try:
            visitors = json.loads(UNKNOWN_VISITORS_FILE.read_text(encoding="utf-8"))
        except Exception:
            return None
        for v in visitors:
            if str(v.get("id", "")).lower() == q or str(v.get("label", "")).lower() == q:
                target = v
            else:
                remaining.append(v)
        if target is None:
            return None
        UNKNOWN_VISITORS_FILE.write_text(json.dumps(remaining, ensure_ascii=False), encoding="utf-8")

    raw_samples = [normalize_vec(s) for s in (target.get("samples") or [target["embedding"]])]
    poses = list(target.get("poses") or ["front"] * len(raw_samples))
    while len(poses) < len(raw_samples):
        poses.append("front")
    quals = list(target.get("qualities") or [68.0] * len(raw_samples))
    while len(quals) < len(raw_samples):
        quals.append(68.0)
    return save_person_profile(
        name=name,
        role=role,
        samples=raw_samples,
        poses=poses,
        qualities=quals,
        geometries=[],
        notes=notes or f"Promoted from {target.get('label', visitor_id)}",
    )


def find_similar_people(target_id: str, people: Optional[list[dict[str, Any]]] = None) -> list[dict[str, Any]]:
    if people is None:
        people = load_registry()["people"]
    target = next((p for p in people if p.get("id") == target_id), None)
    if target is None or not target.get("embedding"):
        return []
    t_emb = normalize_vec(target["embedding"])
    warnings = []
    for p in people:
        if p.get("id") == target_id or not p.get("embedding"):
            continue
        sim = cosine_sim(t_emb, p["embedding"])
        if sim >= SIMILARITY_WARN_COS:
            warnings.append({
                "id": p.get("id"),
                "name": p.get("name"),
                "role": p.get("role"),
                "similarity": round(sim, 3),
            })
    warnings.sort(key=lambda x: x["similarity"], reverse=True)
    return warnings


def biometric_audit() -> dict[str, Any]:
    """Full pairwise confusion matrix & security health report across all enrolled faces."""
    people = load_registry()["people"]
    enrolled = [p for p in people if p.get("embedding")]
    if not enrolled:
        return {
            "health_score": 0,
            "total_people": 0,
            "owner_ready": False,
            "close_pairs": [],
            "weak_profiles": [],
            "recommendations": ["Enroll the owner face deeply with multi-pose scanning first."],
        }

    close_pairs = []
    for i in range(len(enrolled)):
        for j in range(i + 1, len(enrolled)):
            p1, p2 = enrolled[i], enrolled[j]
            sim = cosine_sim(p1["embedding"], p2["embedding"])
            if sim >= SIMILARITY_WARN_COS:
                close_pairs.append({
                    "pair": f"{p1['name']} <-> {p2['name']}",
                    "similarity": round(sim, 3),
                    "risk": "HIGH" if sim >= 0.52 else "MEDIUM",
                })
    close_pairs.sort(key=lambda x: x["similarity"], reverse=True)

    weak_profiles = []
    owner_ready = False
    for p in enrolled:
        depth = float(p.get("depth_score", 0.0))
        mode = p.get("enrollment_mode", "legacy_shallow")
        if p.get("role") == "owner" or p.get("id") == "owner":
            owner_ready = (depth >= 70.0 and mode != "legacy_shallow")
        if depth < 65.0 or mode == "legacy_shallow":
            weak_profiles.append({
                "name": p["name"],
                "role": p["role"],
                "depth_score": depth,
                "mode": mode,
            })

    score = 100.0
    if not owner_ready:
        score -= 30.0
    score -= min(30.0, len(weak_profiles) * 10.0)
    score -= min(30.0, sum(12.0 if cp["risk"] == "HIGH" else 6.0 for cp in close_pairs))
    score = round(max(0.0, score), 1)

    recs = []
    if not owner_ready:
        recs.append("Re-enroll the owner face with deep multi-pose scanning (20 samples).")
    for wp in weak_profiles:
        recs.append(f"Deepen '{wp['name']}' profile (currently {wp['depth_score']:.0f}/100, {wp['mode']}).")
    for cp in close_pairs:
        recs.append(f"Lookalike pair {cp['pair']} (sim {cp['similarity']:.2f}) — Hard-Negative Margin Guard is active.")
    if not recs:
        recs.append("All biometric profiles are deep, well-separated, and secure.")

    return {
        "health_score": score,
        "total_people": len(enrolled),
        "owner_ready": owner_ready,
        "close_pairs": close_pairs,
        "weak_profiles": weak_profiles,
        "recommendations": recs,
    }


# ── 6-Signal Deep Anti-Confusion Face Matching ───────────────────────────────

@dataclass
class MatchResult:
    status: str                  # "owner" | "known" | "ambiguous" | "unknown"
    person_id: Optional[str]
    name: str
    role: str
    combined_score: float
    centroid_cos: float
    sub_centroid_cos: float
    pose_cos: float
    topk_cos: float
    l2: float
    geo_sim: float
    margin: float
    reason: str
    runner_up_name: str = ""
    runner_up_score: float = 0.0


def score_profile(
    feat: np.ndarray,
    profile: dict[str, Any],
    pose_bucket: str = "front",
    query_geometry: Optional[list[float]] = None,
) -> dict[str, float]:
    q = normalize_vec(feat)
    centroid = normalize_vec(profile["embedding"])
    c_cos = cosine_sim(q, centroid)
    l2 = l2_dist(q, centroid)

    pose_centroids = profile.get("pose_centroids") or {}
    p_cos = cosine_sim(q, pose_centroids[pose_bucket]) if pose_bucket in pose_centroids else c_cos

    sub_centroids = profile.get("sub_centroids") or []
    s_cos = max((cosine_sim(q, sc) for sc in sub_centroids), default=c_cos)

    all_samples = list(profile.get("samples") or []) + list(profile.get("adaptive_samples") or [])
    if all_samples:
        sample_sims = sorted((cosine_sim(q, s) for s in all_samples), reverse=True)
        k = min(3, len(sample_sims))
        topk_cos = sum(sample_sims[:k]) / k
    else:
        topk_cos = c_cos

    geo_sim = geometry_similarity(query_geometry or [], profile.get("geometry") or [])

    # 5-embedding weighted fusion + gentle structural boost/penalty
    emb_combined = 0.28 * c_cos + 0.22 * s_cos + 0.20 * p_cos + 0.30 * topk_cos
    combined = emb_combined * (0.94 + 0.06 * geo_sim)
    return {
        "combined": float(combined),
        "centroid_cos": float(c_cos),
        "sub_centroid_cos": float(s_cos),
        "pose_cos": float(p_cos),
        "topk_cos": float(topk_cos),
        "l2": float(l2),
        "geo_sim": float(geo_sim),
    }


def match_face(
    feat: np.ndarray,
    pose_bucket: str = "front",
    strict: bool = False,
    owner_only: bool = False,
    query_geometry: Optional[list[float]] = None,
    people: Optional[list[dict[str, Any]]] = None,
) -> MatchResult:
    """Ultra-strict 6-signal anti-confusion face matching against all enrolled profiles."""
    if people is None:
        people = load_registry()["people"]
    enrolled = [p for p in people if p.get("embedding")]
    if not enrolled:
        return MatchResult(
            status="unknown", person_id=None, name="Unknown", role="unknown",
            combined_score=0.0, centroid_cos=0.0, sub_centroid_cos=0.0,
            pose_cos=0.0, topk_cos=0.0, l2=99.0, geo_sim=0.0, margin=0.0,
            reason="no enrolled faces",
        )

    scored: list[tuple[dict[str, Any], dict[str, float]]] = []
    for p in enrolled:
        scored.append((p, score_profile(feat, p, pose_bucket=pose_bucket, query_geometry=query_geometry)))
    scored.sort(key=lambda item: item[1]["combined"], reverse=True)

    best_p, best_s = scored[0]
    if len(scored) > 1:
        second_p, second_s = scored[1]
        margin = best_s["combined"] - second_s["combined"]
        ru_name = second_p.get("name", "")
        ru_score = second_s["combined"]
        pair_sim = cosine_sim(best_p["embedding"], second_p["embedding"])
    else:
        margin = 1.0
        ru_name = ""
        ru_score = 0.0
        pair_sim = 0.0

    is_owner_candidate = best_p.get("role") == "owner" or best_p.get("id") == "owner"
    if owner_only and not is_owner_candidate:
        return MatchResult(
            status="unknown", person_id=None, name="Unknown", role="unknown",
            combined_score=round(best_s["combined"], 4),
            centroid_cos=round(best_s["centroid_cos"], 4),
            sub_centroid_cos=round(best_s["sub_centroid_cos"], 4),
            pose_cos=round(best_s["pose_cos"], 4),
            topk_cos=round(best_s["topk_cos"], 4),
            l2=round(best_s["l2"], 4),
            geo_sim=round(best_s["geo_sim"], 4),
            margin=round(margin, 4),
            reason=f"closest match is {best_p.get('name', 'another person')}, not owner",
            runner_up_name=ru_name,
            runner_up_score=round(ru_score, 4),
        )

    min_comb = STRICT_COMBINED_COS if strict else IDENTIFY_COMBINED_COS
    min_cent = STRICT_CENTROID_COS if strict else IDENTIFY_CENTROID_COS
    min_sub = STRICT_SUB_COS if strict else IDENTIFY_SUB_COS
    min_topk = STRICT_TOPK_COS if strict else IDENTIFY_TOPK_COS
    max_l2 = STRICT_L2_MAX if strict else IDENTIFY_L2_MAX

    # Hard-Negative Pair Margin: tighten when top-2 profiles are known lookalikes (0.42..0.87).
    # Note: pair_sim >= 0.88 is physically the same human face enrolled twice (duplicate),
    # NOT a different person — avoid permanently locking the genuine owner out of their own PC!
    is_self_duplicate = (len(scored) > 1 and is_owner_candidate and pair_sim >= 0.88)
    if strict and pair_sim >= SIMILARITY_WARN_COS:
        min_margin = STRICT_LOOKALIKE_MARGIN
    else:
        min_margin = STRICT_OWNER_MARGIN if strict else IDENTIFY_MARGIN

    intra_mean = float(best_p.get("intra_mean_cos", 0.0))
    intra_std = float(best_p.get("intra_std_cos", 0.08))
    if strict and str(best_p.get("enrollment_mode", "")).startswith("deep") and intra_mean >= 0.72:
        # Cap adaptive floor at 0.58 so clean enrollment never locks out the owner in new lighting.
        adaptive_floor = max(STRICT_CENTROID_COS, intra_mean - max(0.24, 3.2 * intra_std))
        min_cent = max(min_cent, min(0.58, adaptive_floor))

    # Smart webcam-tilt tolerance: keep strict geometry floor for borderline scores,
    # relax cleanly when SFace neural identity is already strongly confirmed!
    geo_floor = STRICT_GEO_MIN
    if strict and best_s["combined"] >= 0.68 and best_s["centroid_cos"] >= 0.65:
        geo_floor = 0.44
    elif strict and best_s["combined"] >= 0.60 and best_s["centroid_cos"] >= 0.58:
        geo_floor = 0.55

    # Practical real-world strict gate: strong combined+centroid+L2 passes cleanly even if
    # one single sub-cluster angle wasn't enrolled yet (e.g. slight chin tilt).
    strong_owner_pass = (
        strict
        and best_s["combined"] >= 0.62
        and best_s["centroid_cos"] >= 0.58
        and best_s["topk_cos"] >= 0.56
        and best_s["l2"] <= 0.96
        and best_s["geo_sim"] >= geo_floor
    )

    passed_metrics = strong_owner_pass or (
        best_s["combined"] >= min_comb
        and best_s["centroid_cos"] >= min_cent
        and best_s["sub_centroid_cos"] >= min_sub
        and best_s["topk_cos"] >= min_topk
        and best_s["l2"] <= max_l2
        and (not strict or best_s["geo_sim"] >= geo_floor)
    )

    if not passed_metrics:
        return MatchResult(
            status="unknown", person_id=None, name="Unknown", role="unknown",
            combined_score=round(best_s["combined"], 4),
            centroid_cos=round(best_s["centroid_cos"], 4),
            sub_centroid_cos=round(best_s["sub_centroid_cos"], 4),
            pose_cos=round(best_s["pose_cos"], 4),
            topk_cos=round(best_s["topk_cos"], 4),
            l2=round(best_s["l2"], 4),
            geo_sim=round(best_s["geo_sim"], 4),
            margin=round(margin, 4),
            reason="below strict biometric threshold" if strict else "not recognized",
            runner_up_name=ru_name,
            runner_up_score=round(ru_score, 4),
        )

    if len(scored) > 1 and margin < min_margin and not is_self_duplicate:
        return MatchResult(
            status="ambiguous",
            person_id=None,
            name="Ambiguous",
            role="unknown",
            combined_score=round(best_s["combined"], 4),
            centroid_cos=round(best_s["centroid_cos"], 4),
            sub_centroid_cos=round(best_s["sub_centroid_cos"], 4),
            pose_cos=round(best_s["pose_cos"], 4),
            topk_cos=round(best_s["topk_cos"], 4),
            l2=round(best_s["l2"], 4),
            geo_sim=round(best_s["geo_sim"], 4),
            margin=round(margin, 4),
            reason=f"too similar to {ru_name} (margin {margin:.2f} < {min_margin:.2f})",
            runner_up_name=ru_name,
            runner_up_score=round(ru_score, 4),
        )

    return MatchResult(
        status="owner" if is_owner_candidate else "known",
        person_id=best_p.get("id"),
        name=best_p.get("name", "Unknown"),
        role=best_p.get("role", "guest"),
        combined_score=round(best_s["combined"], 4),
        centroid_cos=round(best_s["centroid_cos"], 4),
        sub_centroid_cos=round(best_s["sub_centroid_cos"], 4),
        pose_cos=round(best_s["pose_cos"], 4),
        topk_cos=round(best_s["topk_cos"], 4),
        l2=round(best_s["l2"], 4),
        geo_sim=round(best_s["geo_sim"], 4),
        margin=round(margin, 4),
        reason="verified",
        runner_up_name=ru_name,
        runner_up_score=round(ru_score, 4),
    )


# ── Optional AI Deep Visual Scene Descriptor (via core.gemini) ───────────────

def describe_face_scene_with_ai(cv2, frame: np.ndarray, known_summary: str) -> Optional[dict[str, Any]]:
    """Ask the configured Gemini model for descriptive face/scene observations
    (expression, glasses, lighting, attention). Strictly optional; never blocks security."""
    try:
        from google.genai import types
        from core import gemini

        ok, jpg = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
        if not ok:
            return None
        prompt = (
            "Analyze the person(s) visible in this webcam frame concisely. "
            f"Local biometric match context: {known_summary}. "
            "Return ONLY a JSON object with keys: "
            '{"summary": str, "expression": str, "accessories": str, "lighting": str, "attention": str, "notes": str}. '
            "Be objective and concise; do not guess legal identity or sensitive traits."
        )
        part = types.Part.from_bytes(data=jpg.tobytes(), mime_type="image/jpeg")
        data = gemini.as_json([prompt, part], tier=gemini.SMART)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


# ── Deep Multi-Pose Guided Enrollment Session ────────────────────────────────

_POSE_PROMPTS = {
    "front": "Look STRAIGHT at the camera.",
    "left": "Turn your head slightly LEFT.",
    "right": "Turn your head slightly RIGHT.",
    "up": "Tilt your head slightly UP.",
    "down": "Tilt your head slightly DOWN.",
}


def next_needed_pose(pose_counts: dict[str, int], targets: dict[str, int]) -> str:
    for bucket in POSE_BUCKETS:
        if pose_counts.get(bucket, 0) < targets.get(bucket, 0):
            return bucket
    return "front"


def open_camera():
    """Thread-safe camera opener — serializes DirectShow/MSMF opens on Windows
    to prevent native access-violation crashes when multiple threads access the webcam."""
    with _CAMERA_OPEN_LOCK:
        cam_idx = cameras.chosen() if hasattr(cameras, "chosen") else None
        cam = cameras.Camera(cam_idx)
        if cam.open():
            return cam, True
        import cv2
        cap = cv2.VideoCapture(cam_idx if isinstance(cam_idx, int) else 0)
        if cap.isOpened():
            return cap, False
        cap.release()
        return None, False


def grab_frame(source, is_camera_obj: bool):
    if is_camera_obj:
        return source.read()
    ok, frame = source.read()
    return frame if ok and frame is not None else None


def run_deep_enrollment(
    name: str,
    role: str = "owner",
    notes: str = "",
    target_samples: Optional[int] = None,
    timeout_seconds: float = 65.0,
    on_progress: Optional[Callable[[str, dict[str, Any]], None]] = None,
) -> tuple[bool, dict[str, Any]]:
    """Capture a deeply analyzed, TTA-enhanced, multi-pose face profile."""
    cv2, det, rec = load_models(score_threshold=0.82)
    is_owner = (str(role or "").strip().lower() == "owner")
    targets = dict(OWNER_POSE_TARGETS if is_owner else PERSON_POSE_TARGETS)
    goal = int(target_samples) if target_samples else (OWNER_TARGET_SAMPLES if is_owner else PERSON_TARGET_SAMPLES)
    goal = max(MIN_ENROLL_SAMPLES, min(32, goal))

    source, is_cam_obj = open_camera()
    if source is None:
        return False, {"error": "Could not open webcam for deep face enrollment."}

    samples: list[np.ndarray] = []
    poses: list[str] = []
    qualities: list[float] = []
    geometries: list[list[float]] = []
    pose_counts: dict[str, int] = {b: 0 for b in POSE_BUCKETS}

    last_prompt = ""
    last_log_ts = 0.0
    deadline = time.monotonic() + timeout_seconds

    def _emit(msg: str, force: bool = False) -> None:
        nonlocal last_prompt, last_log_ts
        now = time.monotonic()
        if on_progress and (force or msg != last_prompt or (now - last_log_ts) > 3.5):
            last_prompt = msg
            last_log_ts = now
            on_progress(msg, {
                "captured": len(samples),
                "goal": goal,
                "pose_counts": dict(pose_counts),
                "target_pose": next_needed_pose(pose_counts, targets),
            })

    try:
        _emit(
            f"Deep TTA scan started for {name} ({goal} multi-view samples). {_POSE_PROMPTS['front']}",
            force=True,
        )
        while len(samples) < goal and time.monotonic() < deadline:
            frame = grab_frame(source, is_cam_obj)
            if frame is None:
                time.sleep(0.12)
                continue

            faces = detect_and_extract_all(cv2, det, rec, frame, for_enroll=True, use_tta=True)
            if not faces:
                _emit("No face detected — center your face in front of the camera.")
                time.sleep(0.15)
                continue

            if len(faces) > 1:
                a0 = faces[0].bbox[2] * faces[0].bbox[3]
                a1 = faces[1].bbox[2] * faces[1].bbox[3]
                if a1 > a0 * 0.45:
                    _emit("Multiple faces detected — make sure only one person is in frame.")
                    time.sleep(0.20)
                    continue

            face = faces[0]
            q = face.quality
            if not q.ok:
                _emit(f"Frame skipped: {q.reason}")
                time.sleep(0.12)
                continue

            if samples:
                running_centroid = normalize_vec(np.mean(np.vstack(samples), axis=0))
                # Up/down tilts naturally shift SFace embeddings slightly more than front views
                cons_floor = 0.42 if q.pose_bucket in ("up", "down") else ENROLL_MIN_CONSISTENCY_COS
                if cosine_sim(face.embedding, running_centroid) < cons_floor:
                    _emit("Face mismatch during scan — keep the same person in front of the camera.")
                    time.sleep(0.18)
                    continue
                if any(cosine_sim(face.embedding, prev) > ENROLL_MAX_DUPLICATE_COS for prev in samples[-3:]):
                    needed = next_needed_pose(pose_counts, targets)
                    _emit(f"({len(samples)}/{goal}) Move slightly — {_POSE_PROMPTS[needed]}")
                    time.sleep(0.12)
                    continue

            bucket = q.pose_bucket
            remaining_time = deadline - time.monotonic()
            # Keep pose strictness initially, then relax cleanly if one extreme angle lags > 12s
            pose_stalled = (time.monotonic() - last_capture_ts) > 12.0 if "last_capture_ts" in locals() else False
            if pose_counts.get(bucket, 0) >= targets.get(bucket, 0) and remaining_time > 14.0 and not pose_stalled:
                needed = next_needed_pose(pose_counts, targets)
                _emit(f"({len(samples)}/{goal}) Got enough '{bucket}'. Now: {_POSE_PROMPTS[needed]}")
                time.sleep(0.12)
                continue

            samples.append(face.embedding)
            poses.append(bucket)
            qualities.append(q.quality_score)
            geometries.append(q.geometry)
            pose_counts[bucket] = pose_counts.get(bucket, 0) + 1
            last_capture_ts = time.monotonic()

            needed = next_needed_pose(pose_counts, targets)
            _emit(
                f"Captured {len(samples)}/{goal} [{bucket}, Q:{q.quality_score:.0f}/100]. "
                + (f"Next: {_POSE_PROMPTS[needed]}" if len(samples) < goal else "Clustering & pruning outliers..."),
                force=True,
            )
            time.sleep(0.18)

        if len(samples) < MIN_ENROLL_SAMPLES:
            return False, {
                "error": f"Only captured {len(samples)} clear samples (need at least {MIN_ENROLL_SAMPLES}).",
                "captured": len(samples),
            }

        profile = save_person_profile(
            name=name,
            role=role,
            samples=samples,
            poses=poses,
            qualities=qualities,
            geometries=geometries,
            notes=notes,
        )
        similar = find_similar_people(profile["id"])
        summary = {
            "id": profile["id"],
            "name": profile["name"],
            "role": profile["role"],
            "sample_count": profile["sample_count"],
            "outliers_pruned": profile.get("outliers_pruned", 0),
            "sub_clusters": len(profile.get("sub_centroids") or []),
            "pose_counts": profile["pose_counts"],
            "depth_score": profile["depth_score"],
            "avg_quality": profile["avg_quality"],
            "intra_mean_cos": profile["intra_mean_cos"],
            "similar_warnings": similar,
        }
        return True, summary
    finally:
        source.release()
