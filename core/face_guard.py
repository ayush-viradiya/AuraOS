"""
core/face_guard.py — Smart Face Recognition Quality Gate, Anti-Replay Moiré
Detector, Multi-Frame Temporal Consensus Voter & Adaptive Threat Policy.

Designed to work cleanly alongside core/face_memory.py with zero new
dependencies (pure NumPy + optional OpenCV when present).
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any, Optional

import numpy as np


def _unit_vec(vec: Any) -> np.ndarray:
    arr = np.asarray(vec, dtype=np.float32).ravel()
    norm = float(np.linalg.norm(arr))
    return (arr / norm) if norm > 1e-8 else arr


def _cos(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.clip(np.dot(_unit_vec(a), _unit_vec(b)), -1.0, 1.0))


def _crop_gray(frame: np.ndarray, bbox: Optional[tuple[int, int, int, int]] = None) -> np.ndarray:
    """Extract float32 grayscale crop from BGR/RGB/gray frame."""
    if frame is None or frame.size == 0:
        return np.zeros((0, 0), dtype=np.float32)
    h, w = frame.shape[:2]
    if bbox is not None:
        x, y, bw, bh = bbox
        x1, y1 = max(0, int(x)), max(0, int(y))
        x2, y2 = min(w, int(x + bw)), min(h, int(y + bh))
        if x2 - x1 >= 12 and y2 - y1 >= 12:
            frame = frame[y1:y2, x1:x2]
    if frame.ndim == 3 and frame.shape[2] >= 3:
        # Standard luminance weighting (handles BGR/RGB identically for brightness/sharpness)
        gray = (
            0.114 * frame[:, :, 0].astype(np.float32)
            + 0.587 * frame[:, :, 1].astype(np.float32)
            + 0.299 * frame[:, :, 2].astype(np.float32)
        )
    else:
        gray = frame.astype(np.float32)
    return gray


def _sharpness_score(gray: np.ndarray) -> float:
    """Focus/sharpness via 2D discrete Laplacian variance (pure NumPy, matches OpenCV)."""
    if gray.shape[0] < 4 or gray.shape[1] < 4:
        return 0.0
    lap = (
        -4.0 * gray[1:-1, 1:-1]
        + gray[:-2, 1:-1]
        + gray[2:, 1:-1]
        + gray[1:-1, :-2]
        + gray[1:-1, 2:]
    )
    return float(np.var(lap))


# ── 1. Frame Quality Gate ────────────────────────────────────────────────────

@dataclass
class QualityReport:
    ok: bool
    reason: str
    quality_score: float
    brightness: float
    contrast: float
    sharpness: float
    clipped_dark_ratio: float
    clipped_bright_ratio: float


def assess_frame_quality(
    frame: np.ndarray,
    bbox: Optional[tuple[int, int, int, int]] = None,
    *,
    min_brightness: float = 34.0,
    max_brightness: float = 228.0,
    min_contrast: float = 16.0,
    min_sharpness: float = 22.0,
) -> QualityReport:
    """Reject pitch-dark, blown-out, flat/covered, or blurry frames before matching."""
    gray = _crop_gray(frame, bbox=bbox)
    if gray.size == 0:
        return QualityReport(
            ok=False, reason="Empty camera frame.", quality_score=0.0,
            brightness=0.0, contrast=0.0, sharpness=0.0,
            clipped_dark_ratio=1.0, clipped_bright_ratio=0.0,
        )

    brightness = float(gray.mean())
    contrast = float(gray.std())
    sharpness = _sharpness_score(gray)
    dark_ratio = float((gray <= 6.0).mean())
    bright_ratio = float((gray >= 249.0).mean())

    reason = ""
    if brightness < min_brightness or dark_ratio > 0.72:
        reason = "Frame too dark — add front light."
    elif brightness > max_brightness or bright_ratio > 0.45:
        reason = "Frame overexposed — reduce glare."
    elif contrast < min_contrast:
        reason = "Low contrast — camera obstructed or backlit."
    elif sharpness < min_sharpness:
        reason = "Motion blur detected — hold still."

    s_light = max(0.0, 1.0 - abs(brightness - 128.0) / 110.0) * 28.0
    s_sharp = min(1.0, sharpness / 140.0) * 40.0
    s_contrast = min(1.0, contrast / 55.0) * 22.0
    s_clip = max(0.0, 1.0 - (dark_ratio + bright_ratio) * 1.6) * 10.0
    score = round(min(100.0, s_light + s_sharp + s_contrast + s_clip), 1)

    return QualityReport(
        ok=(reason == ""),
        reason=reason,
        quality_score=score,
        brightness=round(brightness, 1),
        contrast=round(contrast, 1),
        sharpness=round(sharpness, 1),
        clipped_dark_ratio=round(dark_ratio, 3),
        clipped_bright_ratio=round(bright_ratio, 3),
    )


# ── 2. Screen Moiré / Replay Artifact Detector ───────────────────────────────

@dataclass
class ReplayCheckResult:
    safe: bool
    confidence: float
    moire_ratio: float
    edge_density: float
    glare_ratio: float
    reason: str


def detect_screen_moire_and_replay(
    frame: np.ndarray,
    bbox: Optional[tuple[int, int, int, int]] = None,
) -> ReplayCheckResult:
    """Detect periodic LCD/OLED pixel-grid moiré peaks, glare & flat print replays."""
    gray = _crop_gray(frame, bbox=bbox)
    if gray.shape[0] < 32 or gray.shape[1] < 32:
        return ReplayCheckResult(
            safe=True, confidence=0.5, moire_ratio=0.0,
            edge_density=0.0, glare_ratio=0.0, reason="crop_too_small",
        )

    # Downsample to consistent 64x64 grid via stride sampling (zero extra deps)
    ih = np.linspace(0, gray.shape[0] - 1, 64).astype(int)
    iw = np.linspace(0, gray.shape[1] - 1, 64).astype(int)
    patch = gray[np.ix_(ih, iw)]
    patch_zm = patch - float(patch.mean())

    # 2D FFT radial high-frequency peakiness (screens create sharp periodic spikes)
    fft = np.abs(np.fft.fftshift(np.fft.fft2(patch_zm)))
    yy, xx = np.ogrid[:64, :64]
    rr = np.sqrt((yy - 32) ** 2 + (xx - 32) ** 2)
    mid_high = fft[(rr >= 10.0) & (rr <= 29.0)]
    med_mag = float(np.median(mid_high)) + 1e-6
    p999_mag = float(np.percentile(mid_high, 99.7)) if mid_high.size else 0.0
    moire_ratio = p999_mag / med_mag

    # Edge density (printed/out-of-focus photos lose micro-edges)
    gx = np.abs(np.diff(patch, axis=1))
    gy = np.abs(np.diff(patch, axis=0))
    edge_density = float(((gx[:-1, :] + gy[:, :-1]) > 14.0).mean())

    # Specular highlight / glare ratio
    glare_ratio = float((patch >= 248.0).mean())

    # Decision (0.32 avoids false alarms from bright room lights / glasses reflections)
    if glare_ratio > 0.32:
        return ReplayCheckResult(
            safe=False, confidence=0.18, moire_ratio=round(moire_ratio, 2),
            edge_density=round(edge_density, 3), glare_ratio=round(glare_ratio, 3),
            reason="Strong screen glare detected.",
        )
    if moire_ratio > 26.0:
        return ReplayCheckResult(
            safe=False, confidence=0.22, moire_ratio=round(moire_ratio, 2),
            edge_density=round(edge_density, 3), glare_ratio=round(glare_ratio, 3),
            reason="Digital screen moiré pattern detected.",
        )

    # Combine smoothly into [0..1] confidence
    moire_score = max(0.0, 1.0 - max(0.0, moire_ratio - 9.0) / 20.0)
    tex_score = min(1.0, edge_density / 0.22)
    glare_score = max(0.0, 1.0 - glare_ratio * 3.0)
    conf = round(min(1.0, 0.40 * moire_score + 0.35 * tex_score + 0.25 * glare_score), 3)
    return ReplayCheckResult(
        safe=(conf >= 0.28),
        confidence=conf,
        moire_ratio=round(moire_ratio, 2),
        edge_density=round(edge_density, 3),
        glare_ratio=round(glare_ratio, 3),
        reason="ok" if conf >= 0.28 else "Replay/flat surface suspected.",
    )


# ── 3. Multi-Frame Temporal Consensus Voter ──────────────────────────────────

@dataclass
class ConsensusState:
    unlocked: bool
    matched_votes: int
    required_votes: int
    window_size: int
    avg_score: float
    avg_margin: float
    consistency: float
    reason: str
    averaged_embedding: Optional[np.ndarray] = field(default=None, repr=False)


class TemporalConsensus:
    """Requires >= `required` of the last `window` frames to agree on the owner,
    with consistent embeddings, strong average score/margin, and zero spoof hits.
    """

    def __init__(
        self,
        window: int = 5,
        required: int = 3,
        min_avg_score: float = 0.56,
        min_avg_margin: float = 0.09,
        min_consistency: float = 0.65,
    ):
        self.window = max(3, int(window))
        self.required = max(2, min(self.window, int(required)))
        self.min_avg_score = float(min_avg_score)
        self.min_avg_margin = float(min_avg_margin)
        self.min_consistency = float(min_consistency)
        self._frames: deque[dict[str, Any]] = deque(maxlen=self.window)

    def configure(self, *, window: int, required: int, min_avg_score: float,
                  min_avg_margin: float = 0.09) -> None:
        new_w = max(3, int(window))
        if new_w != self.window:
            old = list(self._frames)[-new_w:]
            self._frames = deque(old, maxlen=new_w)
            self.window = new_w
        self.required = max(2, min(self.window, int(required)))
        self.min_avg_score = float(min_avg_score)
        self.min_avg_margin = float(min_avg_margin)

    def reset(self) -> None:
        self._frames.clear()

    def push(
        self,
        *,
        matched: bool,
        score: float,
        margin: float,
        embedding: Optional[np.ndarray] = None,
        spoof: bool = False,
        ambiguous: bool = False,
    ) -> ConsensusState:
        if spoof or ambiguous:
            # Immediate hard reset: a single spoof or lookalike ambiguity cancels partial trust.
            self._frames.clear()
            return ConsensusState(
                unlocked=False, matched_votes=0, required_votes=self.required,
                window_size=0, avg_score=0.0, avg_margin=0.0, consistency=0.0,
                reason="spoof_reset" if spoof else "ambiguous_reset",
            )

        self._frames.append({
            "matched": bool(matched),
            "score": float(score),
            "margin": float(margin),
            "embedding": _unit_vec(embedding) if embedding is not None else None,
        })

        hits = [f for f in self._frames if f["matched"]]
        votes = len(hits)
        if votes < self.required:
            return ConsensusState(
                unlocked=False,
                matched_votes=votes,
                required_votes=self.required,
                window_size=len(self._frames),
                avg_score=round(sum(f["score"] for f in hits) / max(1, votes), 4) if hits else 0.0,
                avg_margin=round(sum(f["margin"] for f in hits) / max(1, votes), 4) if hits else 0.0,
                consistency=0.0,
                reason="gathering_consensus",
            )

        avg_score = sum(f["score"] for f in hits) / votes
        avg_margin = sum(f["margin"] for f in hits) / votes
        embs = [f["embedding"] for f in hits if f["embedding"] is not None]

        consistency = 1.0
        avg_emb: Optional[np.ndarray] = None
        if embs:
            avg_emb = _unit_vec(np.mean(np.vstack(embs), axis=0))
            if len(embs) >= 2:
                sims = [_cos(e, avg_emb) for e in embs]
                consistency = min(sims)

        if avg_score < self.min_avg_score:
            return ConsensusState(
                unlocked=False, matched_votes=votes, required_votes=self.required,
                window_size=len(self._frames), avg_score=round(avg_score, 4),
                avg_margin=round(avg_margin, 4), consistency=round(consistency, 4),
                reason="avg_score_below_floor",
            )
        if avg_margin < self.min_avg_margin:
            return ConsensusState(
                unlocked=False, matched_votes=votes, required_votes=self.required,
                window_size=len(self._frames), avg_score=round(avg_score, 4),
                avg_margin=round(avg_margin, 4), consistency=round(consistency, 4),
                reason="avg_margin_below_floor",
            )
        if consistency < self.min_consistency:
            return ConsensusState(
                unlocked=False, matched_votes=votes, required_votes=self.required,
                window_size=len(self._frames), avg_score=round(avg_score, 4),
                avg_margin=round(avg_margin, 4), consistency=round(consistency, 4),
                reason="embedding_inconsistent",
            )

        return ConsensusState(
            unlocked=True,
            matched_votes=votes,
            required_votes=self.required,
            window_size=len(self._frames),
            avg_score=round(avg_score, 4),
            avg_margin=round(avg_margin, 4),
            consistency=round(consistency, 4),
            reason="consensus_verified",
            averaged_embedding=avg_emb,
        )


# ── 4. Adaptive Threat Policy ────────────────────────────────────────────────

def adaptive_policy(threat_level: str, base_score_floor: float = 0.56) -> dict[str, Any]:
    """Return dynamic verification parameters tuned to current threat level."""
    lvl = str(threat_level or "LOW").upper()
    if lvl == "CRITICAL":
        return {
            "window": 6,
            "required": 4,
            "score_floor": round(base_score_floor + 0.045, 3),
            "margin_floor": 0.12,
            "require_challenge": True,
        }
    if lvl == "HIGH":
        return {
            "window": 6,
            "required": 4,
            "score_floor": round(base_score_floor + 0.03, 3),
            "margin_floor": 0.11,
            "require_challenge": True,
        }
    if lvl == "ELEVATED":
        return {
            "window": 5,
            "required": 3,
            "score_floor": round(base_score_floor + 0.015, 3),
            "margin_floor": 0.10,
            "require_challenge": False,
        }
    return {
        "window": 5,
        "required": 3,
        "score_floor": round(base_score_floor, 3),
        "margin_floor": 0.09,
        "require_challenge": False,
    }


def fuse_liveness_scores(
    base_live: bool,
    base_score: float,
    replay_result: ReplayCheckResult,
) -> tuple[bool, float, str]:
    """Fuse core LivenessChecker with FFT moiré/replay detector."""
    fused = round(min(1.0, 0.65 * float(base_score) + 0.35 * float(replay_result.confidence)), 3)
    if not replay_result.safe:
        return False, min(fused, replay_result.confidence), replay_result.reason
    if not base_live:
        return False, fused, "Liveness check failed."
    return fused >= 0.30, fused, "live" if fused >= 0.30 else "Hold still & face the light."
