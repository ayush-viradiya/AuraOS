"""
core/owner_voice_guard.py — Professional-grade owner-voice filtering,
overlapping-speaker owner priority, and draft-bound spoken-confirmation leases.

Combines the best of OpenUltron's `voice_id.py` + `ultron_brain._unverified_spoken_reply`
with AuraOS's isolated neural speaker embedding stack:

1. `speech_seconds(audio, sr)`: measures ACTUAL voiced 20ms frames (>15% peak
   RMS) so trailing silence never penalizes the owner's similarity score.
2. `evaluate_owner_priority(audio, embed_fn, owner_vec, ...)`:
   Splits longer clips into overlapping sub-windows so that when someone else
   talks AT THE SAME TIME as the owner, AuraOS detects the owner's presence
   (`owner_peak` + `owner_window_ratio`) and prioritizes the owner over pure
   background/other-speaker audio.
3. `OwnerMatchLease`: one-use, 15-second freshness token bound to a specific
   pending draft ID so a bystander cannot hijack a spoken "yes".

Honesty invariant: acoustic speaker matching is a strong UX/priority filter,
NOT cryptographic authentication against recordings or spoofed audio.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Callable

import numpy as np

SR_DEFAULT = 16000
DEFAULT_OWNER_THRESHOLD = 0.38
DEFAULT_OVERLAP_PEAK_THRESHOLD = 0.36
DEFAULT_OVERLAP_RATIO = 0.35
DEFAULT_MIN_SPEECH_S = 0.45
DEFAULT_LEASE_TTL_S = 15.0


def speech_seconds(audio: np.ndarray, sr: int = SR_DEFAULT) -> float:
    """Actual seconds of voiced audio (20ms frames above 15% of peak RMS)."""
    x = np.asarray(audio, dtype=np.float32).ravel()
    frame = max(1, int(round(sr * 0.02)))
    n_frames = x.size // frame
    if n_frames == 0:
        return 0.0
    frames = x[: n_frames * frame].reshape(n_frames, frame)
    rms = np.sqrt(np.mean(frames.astype(np.float64) ** 2, axis=1))
    peak = float(rms.max()) if rms.size else 0.0
    if peak <= 1e-6:
        return 0.0
    return float(np.sum(rms > 0.15 * peak) * 0.02)


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    va = np.asarray(a, dtype=np.float32).ravel()
    vb = np.asarray(b, dtype=np.float32).ravel()
    na = float(np.linalg.norm(va))
    nb = float(np.linalg.norm(vb))
    if na <= 1e-8 or nb <= 1e-8 or va.shape != vb.shape:
        return 0.0
    return float(np.dot(va, vb) / (na * nb))


@dataclass(frozen=True)
class VoiceDecision:
    allow: bool
    status: str          # owner_clear | owner_priority_overlap | reject_other | too_short | unavailable
    overall_score: float
    owner_peak: float
    owner_ratio: float
    overlap: bool
    speech_s: float
    privileged_ok: bool = False


def evaluate_owner_priority(
    audio: np.ndarray,
    embed_fn: Callable[[np.ndarray], np.ndarray | None],
    owner_vec: np.ndarray | None,
    *,
    sr: int = SR_DEFAULT,
    threshold: float = DEFAULT_OWNER_THRESHOLD,
    overlap_peak_threshold: float = DEFAULT_OVERLAP_PEAK_THRESHOLD,
    overlap_ratio: float = DEFAULT_OVERLAP_RATIO,
    min_speech_s: float = DEFAULT_MIN_SPEECH_S,
    win_s: float = 0.6,
    hop_s: float = 0.2,
) -> VoiceDecision:
    """Evaluate audio with active-speech guarding + overlapping-speaker owner priority."""
    if owner_vec is None:
        return VoiceDecision(False, "unavailable", 0.0, 0.0, 0.0, False, 0.0)

    x = np.asarray(audio, dtype=np.float32).ravel()
    if x.size == 0 or not np.isfinite(x).all():
        return VoiceDecision(False, "too_short", 0.0, 0.0, 0.0, False, 0.0)

    voiced_s = speech_seconds(x, sr=sr)
    if voiced_s < min_speech_s:
        return VoiceDecision(False, "too_short", 0.0, 0.0, 0.0, False, voiced_s)

    try:
        full_emb = embed_fn(x)
    except Exception:
        return VoiceDecision(False, "unavailable", 0.0, 0.0, 0.0, False, voiced_s)
    if full_emb is None:
        return VoiceDecision(False, "unavailable", 0.0, 0.0, 0.0, False, voiced_s)

    overall = _cosine(full_emb, owner_vec)

    # Sliding sub-window scoring detects owner presence even during simultaneous speech.
    win_n = max(1, int(round(sr * win_s)))
    hop_n = max(1, int(round(sr * hop_s)))
    sub_scores: list[float] = []
    if x.size >= win_n + hop_n:
        for start in range(0, x.size - win_n + 1, hop_n):
            seg = x[start : start + win_n]
            if speech_seconds(seg, sr=sr) < 0.16:
                continue
            try:
                se = embed_fn(seg)
                if se is not None:
                    sub_scores.append(_cosine(se, owner_vec))
            except Exception:
                continue

    if not sub_scores:
        sub_scores = [overall]

    peak = max(sub_scores)
    hits = sum(1 for s in sub_scores if s >= overlap_peak_threshold)
    ratio = hits / float(len(sub_scores))
    # Clear owner: overall passes threshold and most windows agree.
    if overall >= threshold:
        has_overlap = len(sub_scores) >= 2 and min(sub_scores) < (threshold - 0.15)
        return VoiceDecision(
            allow=True,
            status="owner_priority_overlap" if has_overlap else "owner_clear",
            overall_score=round(overall, 4),
            owner_peak=round(peak, 4),
            owner_ratio=round(ratio, 4),
            overlap=has_overlap,
            speech_s=round(voiced_s, 3),
        )

    # Overlapping-speaker priority: full clip diluted by another voice,
    # BUT owner is clearly present across sub-windows.
    if peak >= overlap_peak_threshold and ratio >= overlap_ratio:
        return VoiceDecision(
            allow=True,
            status="owner_priority_overlap",
            overall_score=round(overall, 4),
            owner_peak=round(peak, 4),
            owner_ratio=round(ratio, 4),
            overlap=True,
            speech_s=round(voiced_s, 3),
        )

    return VoiceDecision(
        allow=False,
        status="reject_other",
        overall_score=round(overall, 4),
        owner_peak=round(peak, 4),
        owner_ratio=round(ratio, 4),
        overlap=False,
        speech_s=round(voiced_s, 3),
    )


class OwnerMatchLease:
    """One-use, TTL-limited owner-match token bound to a specific pending draft ID."""

    def __init__(self, ttl_s: float = DEFAULT_LEASE_TTL_S):
        self.ttl_s = float(ttl_s)
        self._lock = threading.Lock()
        self._draft_id = ""
        self._expires_at = 0.0

    def record(self, draft_id: str, *, now: float | None = None) -> None:
        t = time.monotonic() if now is None else now
        with self._lock:
            self._draft_id = str(draft_id or "")
            self._expires_at = t + self.ttl_s

    def consume(self, draft_id: str, *, now: float | None = None) -> bool:
        """Consume the lease once iff it matches `draft_id` and has not expired."""
        t = time.monotonic() if now is None else now
        with self._lock:
            ok = bool(self._draft_id) and self._draft_id == str(draft_id or "") and t <= self._expires_at
            self._draft_id = ""
            self._expires_at = 0.0
            return ok
