"""
core/voice_id.py — Acoustic Speaker Biometrics, Multi-Person Voice Memory &
Owner-Priority Arbitration Engine for AuraOS / JARVIS.

Built strictly on existing dependencies (NumPy + sounddevice + stdlib):
- Extracts a 55-D L2-normalized acoustic voiceprint per utterance:
  * 13 MFCC mean + 13 MFCC std (26-band log-Mel filterbank + DCT-II)
  * 13 delta-MFCC mean (vocal cadence & articulation dynamics)
  * 4 F0 pitch stats (median, IQR, min, max via autocorrelation)
  * 8 spectral shape stats (centroid, rolloff, bandwidth, ZCR — mean & std)
  * 4 formant band energy ratios (low/mid-low/mid-high/high vocal tract resonance)
- Multi-sample enrollment for Owner + roommates/friends/family/guests
- Strict anti-confusion matching (centroid + top-K + pitch check + impostor margin)
- Owner-Priority Arbitration when multiple speakers talk together
- Ownership permission policy (sensitive actions restricted to Owner)
- Fused Face + Voice ownership check combining core.face_memory + core.voice_id
"""
from __future__ import annotations

import json
import math
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Optional

import numpy as np

_BASE_DIR = Path(__file__).resolve().parent.parent
REGISTRY_FILE = _BASE_DIR / "memory" / "voice_registry.json"
EVENTS_FILE = _BASE_DIR / "memory" / "voice_events.jsonl"

_LOCK = threading.RLock()
ENROLLING = threading.Event()
PLAYBACK = threading.Event()
_MAX_EVENTS = 300

SAMPLE_RATE = 16_000
OWNER_DEFAULT_SAMPLES = 6
PERSON_DEFAULT_SAMPLES = 4

# Matching thresholds for 55-D normalized acoustic voiceprints
OWNER_COS_THRESHOLD = 0.80
KNOWN_COS_THRESHOLD = 0.78
IMPOSTOR_MARGIN = 0.04
MAX_PITCH_RATIO_DIFF = 0.38   # Reject obvious pitch mismatch (e.g. deep vs very high)

ROLE_PRIORITY = {
    "owner": 100,
    "family": 70,
    "roommate": 65,
    "trusted": 65,
    "friend": 60,
    "colleague": 55,
    "guest": 40,
    "unknown": 20,
}

PRIVILEGED_ACTION_KEYWORDS = (
    "lock", "lockdown", "unlock", "clear", "delete", "remove", "forget",
    "shell", "exec", "shutdown", "restart", "pin", "passphrase", "duress",
    "send_message", "email", "transfer", "password", "secret", "admin",
)


def _norm(vec: Any) -> np.ndarray:
    a = np.asarray(vec, dtype=np.float32).ravel()
    n = float(np.linalg.norm(a))
    return (a / n) if n > 1e-8 else a


def _cos(a: Any, b: Any) -> float:
    return float(np.clip(np.dot(_norm(a), _norm(b)), -1.0, 1.0))


# ── Pure-NumPy Mel Filterbank & DCT-II ───────────────────────────────────────

def _hz_to_mel(hz: float) -> float:
    return 2595.0 * math.log10(1.0 + hz / 700.0)


def _mel_to_hz(mel: float) -> float:
    return 700.0 * (10.0 ** (mel / 2595.0) - 1.0)


def _mel_filterbank(n_fft: int, sr: int, n_mels: int = 26, fmin: float = 65.0, fmax: float = 7600.0) -> np.ndarray:
    low_mel = _hz_to_mel(fmin)
    high_mel = _hz_to_mel(min(fmax, sr * 0.48))
    mels = np.linspace(low_mel, high_mel, n_mels + 2)
    hzs = np.array([_mel_to_hz(float(m)) for m in mels], dtype=np.float32)
    bins = np.floor((n_fft + 1) * hzs / sr).astype(int)
    n_bins = n_fft // 2 + 1
    fb = np.zeros((n_mels, n_bins), dtype=np.float32)
    for m in range(1, n_mels + 1):
        left, center, right = bins[m - 1], bins[m], bins[m + 1]
        if center > left:
            fb[m - 1, left:center] = (np.arange(left, center) - left) / float(center - left)
        if right > center:
            fb[m - 1, center:right] = (right - np.arange(center, right)) / float(right - center)
    return fb


def _dct_matrix(n_mfcc: int, n_mels: int) -> np.ndarray:
    n = np.arange(n_mels, dtype=np.float32)
    k = np.arange(n_mfcc, dtype=np.float32)[:, None]
    mat = np.cos(math.pi * k * (2.0 * n + 1.0) / (2.0 * n_mels)).astype(np.float32)
    mat[0] *= math.sqrt(1.0 / n_mels)
    mat[1:] *= math.sqrt(2.0 / n_mels)
    return mat


# ── Signal Framing, VAD & Feature Extraction ─────────────────────────────────

def _estimate_f0_hz(frame: np.ndarray, sr: int) -> float:
    """Autocorrelation pitch estimator in typical human speech range (65–380 Hz)."""
    x = frame - float(np.mean(frame))
    energy = float(np.dot(x, x))
    if energy < 1e-6:
        return 0.0
    corr = np.correlate(x, x, mode="full")[len(x) - 1:]
    min_lag = max(1, int(sr / 380.0))
    max_lag = min(len(corr) - 1, int(sr / 65.0))
    if max_lag <= min_lag:
        return 0.0
    seg = corr[min_lag:max_lag + 1]
    peak_idx = int(np.argmax(seg))
    peak_val = float(seg[peak_idx])
    if peak_val < 0.25 * float(corr[0]):
        return 0.0
    lag = min_lag + peak_idx
    return float(sr / lag)


def extract_voiceprint(audio: np.ndarray, sr: int = SAMPLE_RATE, *, neural=False) -> Optional[dict[str, Any]]:
    """Extract a 55-D normalized acoustic voiceprint + pitch metadata from float32 mono PCM.
    Returns None if the clip has insufficient active speech.
    """
    x = np.asarray(audio, dtype=np.float32).ravel()
    if x.size < int(sr * 0.35) or not np.isfinite(x).all():
        return None
    if neural:
        from core import speaker_model
        info = speaker_model.analyze(x)
        if "vector" not in info:
            return None
        acoustic = extract_voiceprint(x, sr=sr, neural=False)
        out = {"speaker_vector": info["vector"], "speech_ms": info["speech_ms"]}
        if acoustic:
            out["embedding"] = acoustic["embedding"]
            out["pitch_hz"] = acoustic.get("pitch_hz", 0.0)
        return out
    x = x - float(np.mean(x))
    peak = float(np.max(np.abs(x)))
    if peak < .006 or np.mean(x*x) < .002 ** 2:
        return None
    x = x / peak

    # Light pre-emphasis boosts vocal formants
    x = np.append(x[0], x[1:] - 0.97 * x[:-1]).astype(np.float32)

    frame_len = int(sr * 0.025)  # 25 ms
    hop = int(sr * 0.010)        # 10 ms
    n_fft = 512
    win = np.hanning(frame_len).astype(np.float32)

    # Slice frames & apply energy VAD
    frames = []
    energies = []
    for start in range(0, x.size - frame_len, hop):
        fr = x[start:start + frame_len]
        rms = float(np.sqrt(np.mean(fr * fr) + 1e-12))
        frames.append(fr)
        energies.append(rms)
    if not frames:
        return None

    e_arr = np.asarray(energies, dtype=np.float32)
    thr = max(0.03, float(np.percentile(e_arr, 35)) * 0.85)
    active = [f for f, e in zip(frames, e_arr) if e >= thr]
    if len(active) < 8:
        return None

    mat = np.vstack(active)
    windowed = mat * win[None, :]
    spec = np.abs(np.fft.rfft(windowed, n=n_fft, axis=1)) ** 2
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / sr).astype(np.float32)

    # Mel & MFCC
    fb = _mel_filterbank(n_fft, sr, n_mels=26)
    mel_spec = np.log(np.maximum(spec @ fb.T, 1e-8))
    dct = _dct_matrix(13, 26)
    mfcc = mel_spec @ dct.T
    mfcc_mean = np.mean(mfcc, axis=0)
    mfcc_std = np.std(mfcc, axis=0)

    # Delta MFCC (articulation dynamics)
    if mfcc.shape[0] >= 3:
        delta = np.diff(mfcc, axis=0)
        delta_mean = np.mean(delta, axis=0)
    else:
        delta_mean = np.zeros(13, dtype=np.float32)

    # F0 pitch statistics
    pitches = []
    for fr in active[::2]:  # sample every other frame for speed
        f0 = _estimate_f0_hz(fr, sr)
        if 65.0 <= f0 <= 380.0:
            pitches.append(f0)
    if pitches:
        p_arr = np.asarray(pitches, dtype=np.float32)
        p_med = float(np.median(p_arr))
        p_iqr = float(np.percentile(p_arr, 75) - np.percentile(p_arr, 25))
        p_min = float(np.percentile(p_arr, 10))
        p_max = float(np.percentile(p_arr, 90))
    else:
        p_med, p_iqr, p_min, p_max = 150.0, 20.0, 120.0, 180.0
    pitch_vec = np.array([p_med / 300.0, p_iqr / 150.0, p_min / 300.0, p_max / 300.0], dtype=np.float32)

    # Spectral shape stats
    mag = np.sqrt(np.maximum(spec, 1e-10))
    mag_sum = np.maximum(np.sum(mag, axis=1), 1e-8)
    centroid = (mag @ freqs) / mag_sum
    bw = np.sqrt(np.maximum(np.sum(mag * ((freqs[None, :] - centroid[:, None]) ** 2), axis=1) / mag_sum, 0.0))
    cum_e = np.cumsum(spec, axis=1)
    tot_e = np.maximum(cum_e[:, -1:], 1e-8)
    rolloff_idx = np.argmax(cum_e >= 0.85 * tot_e, axis=1)
    rolloff = freqs[rolloff_idx]
    zcr = np.mean(np.abs(np.diff(np.sign(mat), axis=1)) > 0, axis=1).astype(np.float32)
    nyq = sr * 0.5
    shape_vec = np.array([
        float(np.mean(centroid)) / nyq, float(np.std(centroid)) / nyq,
        float(np.mean(rolloff)) / nyq, float(np.std(rolloff)) / nyq,
        float(np.mean(bw)) / nyq, float(np.std(bw)) / nyq,
        float(np.mean(zcr)), float(np.std(zcr)),
    ], dtype=np.float32)

    # Formant band energy ratios
    total_spec = float(np.sum(spec)) + 1e-8
    b1 = float(np.sum(spec[:, (freqs >= 80) & (freqs < 400)])) / total_spec
    b2 = float(np.sum(spec[:, (freqs >= 400) & (freqs < 1200)])) / total_spec
    b3 = float(np.sum(spec[:, (freqs >= 1200) & (freqs < 3000)])) / total_spec
    b4 = float(np.sum(spec[:, (freqs >= 3000) & (freqs <= 7500)])) / total_spec
    band_vec = np.array([b1, b2, b3, b4], dtype=np.float32)

    # Weight voice-identity cues strongly (MFCC + pitch + formant ratios)
    raw_vec = np.concatenate([
        mfcc_mean * 0.35,
        mfcc_std * 0.25,
        delta_mean * 0.40,
        pitch_vec * 2.2,
        shape_vec * 1.4,
        band_vec * 1.8,
    ]).astype(np.float32)

    quality = round(min(100.0, (len(active) / 60.0) * 60.0 + (1.0 if pitches else 0.0) * 40.0), 1)
    return {
        "embedding": _norm(raw_vec),
        "pitch_hz": round(p_med, 1),
        "pitch_iqr": round(p_iqr, 1),
        "active_frames": len(active),
        "quality": quality,
    }


def record_utterance(duration_s: float = 3.2, sr: int = SAMPLE_RATE) -> Optional[np.ndarray]:
    """Use the microphone chosen for live commands when enrolling or identifying."""
    try:
        import sounddevice as sd
        from core import audio_devices
        from memory.config_manager import get_input_device
        device = audio_devices.resolve(get_input_device(), "input")
        n_samp = int(max(1.0, min(8.0, duration_s)) * sr)
        with sd.InputStream(device=device, samplerate=sr, channels=1, dtype="float32") as stream:
            rec, overflowed = stream.read(n_samp)
        return None if overflowed else rec.ravel()
    except Exception:
        return None


# ── Registry Persistence ─────────────────────────────────────────────────────

def _load_registry_unlocked() -> dict[str, Any]:
    if REGISTRY_FILE.is_file():
        try:
            data = json.loads(REGISTRY_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("speakers"), list):
                return data
        except Exception:
            pass
    return {"version": 1, "speakers": []}


def _save_registry_unlocked(reg: dict[str, Any]) -> None:
    if not registry_healthy():
        raise ValueError("The existing voice registry is unreadable. Check it before saving.")
    REGISTRY_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = REGISTRY_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(reg, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    tmp.replace(REGISTRY_FILE)


def _log_event(entry: dict[str, Any]) -> None:
    try:
        EVENTS_FILE.parent.mkdir(parents=True, exist_ok=True)
        lines = EVENTS_FILE.read_text(encoding="utf-8").splitlines() if EVENTS_FILE.is_file() else []
        lines.append(json.dumps(entry, ensure_ascii=False))
        if len(lines) > _MAX_EVENTS:
            lines = lines[-_MAX_EVENTS:]
        EVENTS_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except Exception:
        pass


def recent_events(limit: int = 15) -> list[dict[str, Any]]:
    if not EVENTS_FILE.is_file():
        return []
    try:
        lines = EVENTS_FILE.read_text(encoding="utf-8").splitlines()
        out = []
        for raw in reversed(lines[-max(1, limit):]):
            try:
                out.append(json.loads(raw))
            except Exception:
                continue
        return out
    except Exception:
        return []


def save_speaker_profile(
    name: str,
    role: str,
    voiceprints: list[dict[str, Any]],
    notes: str = "",
) -> dict[str, Any]:
    clean_name = str(name or "").strip() or ("Owner" if role == "owner" else "Speaker")
    clean_role = str(role or "friend").strip().lower()
    if clean_role not in ROLE_PRIORITY:
        clean_role = "friend"

    embs = [_norm(vp["embedding"]) for vp in voiceprints]
    if not embs or any(not _valid_embedding(e) for e in embs):
        raise ValueError("No usable voice samples. Record a clear owner or speaker sample first.")
    centroid = _norm(np.mean(np.vstack(embs), axis=0))
    if not _valid_embedding(centroid):
        raise ValueError("Inconsistent voice samples. Please retry in a quieter room.")
    pitches = [float(vp.get("pitch_hz", 150.0)) for vp in voiceprints]
    qualities = [float(vp.get("quality", 70.0)) for vp in voiceprints]
    sims = [_cos(e, centroid) for e in embs]
    intra_mean = float(np.mean(sims))
    depth = round(min(100.0, min(1.0, len(embs) / OWNER_DEFAULT_SAMPLES) * 50.0 + (sum(qualities) / len(qualities)) * 0.5), 1)
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")

    with _LOCK:
        reg = _load_registry_unlocked()
        idx_hit = None
        for idx, sp in enumerate(reg["speakers"]):
            if clean_role == "owner" and (sp.get("role") == "owner" or sp.get("id") == "owner"):
                idx_hit = idx
                break
            if clean_role != "owner" and str(sp.get("name", "")).lower() == clean_name.lower() and sp.get("role") != "owner":
                idx_hit = idx
                break

        pid = "owner" if clean_role == "owner" else (reg["speakers"][idx_hit]["id"] if idx_hit is not None else f"v_{uuid.uuid4().hex[:8]}")
        profile = {
            "id": pid,
            "name": clean_name,
            "role": clean_role,
            "priority": ROLE_PRIORITY[clean_role],
            "notes": str(notes or "").strip(),
            "embedding": centroid.tolist(),
            "samples": [e.tolist() for e in embs],
            "sample_count": len(embs),
            "pitch_hz": round(float(np.median(pitches)), 1),
            "intra_mean_cos": round(intra_mean, 4),
            "depth_score": depth,
            "updated_at": now_str,
            "last_heard": "",
            "heard_count": int(reg["speakers"][idx_hit].get("heard_count", 0)) if idx_hit is not None else 0,
        }
        if any("speaker_vector" in v for v in voiceprints):
            vectors = [v.get("speaker_vector") for v in voiceprints]
            if len(vectors) < 3 or not all(_valid_embedding(v, 512) for v in vectors):
                raise ValueError("Need at least three clear speaker samples")
            profile["campplus_v1"] = _norm(np.mean(vectors, axis=0)).tolist()
            if not _valid_embedding(profile["campplus_v1"], 512):
                raise ValueError("Inconsistent speaker samples")
            if clean_role == "owner":
                reg["owner_filter"] = True
        if idx_hit is not None:
            reg["speakers"][idx_hit] = profile
        else:
            reg["speakers"].append(profile)
        _save_registry_unlocked(reg)
    return profile


def _valid_embedding(data, size=55):
    arr = np.asarray(data, dtype=float)
    return arr.shape == (size,) and np.isfinite(arr).all() and np.linalg.norm(arr) > 1e-8


def registry_healthy() -> bool:
    """Differentiate a first run from an unreadable file or invalid voice data."""
    with _LOCK:
        if not REGISTRY_FILE.exists():
            return True
        try:
            speakers = json.loads(REGISTRY_FILE.read_text(encoding="utf-8"))["speakers"]
            return isinstance(speakers, list) and all(
                isinstance(s, dict) and bool(s.get("id")) and _valid_embedding(s.get("embedding"))
                and ("campplus_v1" not in s or _valid_embedding(s["campplus_v1"], 512))
                and all(_valid_embedding(sample) for sample in s.get("samples", []))
                for s in speakers
            )
        except (OSError, TypeError, ValueError, KeyError):
            return False


def filter_mode():
    """Old summary features cannot be converted back into speech for the new model."""
    with _LOCK:
        if not registry_healthy():
            return "manual"
        reg = _load_registry_unlocked()
        owner = next((s for s in reg["speakers"] if s.get("role") == "owner"), None)
        if reg.get("owner_filter") is False:
            return "off"
        if owner is None:
            return "manual" if reg.get("owner_filter") else "off"
        return "neural" if owner.get("campplus_v1") else "manual"


def save_filter(enabled):
    with _LOCK:
        reg = _load_registry_unlocked()
        if enabled and not any(s.get("role") == "owner" and s.get("campplus_v1")
                               for s in reg["speakers"]):
            raise ValueError("Re-enroll your voice with the new speaker model first.")
        if reg["speakers"] or "owner_filter" in reg:
            reg["owner_filter"] = bool(enabled)
            _save_registry_unlocked(reg)


def list_speakers() -> list[dict[str, Any]]:
    with _LOCK:
        reg = _load_registry_unlocked()
        return [
            {
                "id": s.get("id"),
                "name": s.get("name"),
                "role": s.get("role"),
                "priority": s.get("priority", ROLE_PRIORITY.get(s.get("role", "guest"), 40)),
                "sample_count": s.get("sample_count", 0),
                "pitch_hz": s.get("pitch_hz", 0.0),
                "depth_score": s.get("depth_score", 0.0),
                "heard_count": s.get("heard_count", 0),
                "last_heard": s.get("last_heard", ""),
                "notes": s.get("notes", ""),
            }
            for s in reg["speakers"]
        ]


def delete_speaker(identifier: str) -> Optional[str]:
    q = str(identifier or "").strip().lower()
    with _LOCK:
        reg = _load_registry_unlocked()
        for idx, s in enumerate(reg["speakers"]):
            if str(s.get("id", "")).lower() == q or str(s.get("name", "")).lower() == q:
                rem = reg["speakers"].pop(idx)
                _save_registry_unlocked(reg)
                return rem.get("name", identifier)
    return None


def _record_heard(speaker_id: str, conf: float) -> None:
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")
    with _LOCK:
        reg = _load_registry_unlocked()
        for s in reg["speakers"]:
            if s.get("id") == speaker_id:
                s["heard_count"] = int(s.get("heard_count", 0)) + 1
                s["last_heard"] = now_str
                _save_registry_unlocked(reg)
                _log_event({"ts": now_str, "event": "heard", "id": speaker_id, "name": s.get("name"), "role": s.get("role"), "conf": round(conf, 3)})
                return


# ── Speaker Identification, Owner-Priority & Policy ──────────────────────────

def identify_speaker(voiceprint: dict[str, Any], log_match: bool = True) -> dict[str, Any]:
    with _LOCK:
        speakers = [s for s in _load_registry_unlocked()["speakers"] if s.get("embedding")]
    if "speaker_vector" in voiceprint:
        vector = voiceprint["speaker_vector"]
        q_pitch = float(voiceprint.get("pitch_hz", 0.0))
        if not _valid_embedding(vector, 512):
            return {
                "status": "unknown", "id": None, "name": "Unknown", "role": "unknown",
                "priority": ROLE_PRIORITY["unknown"], "score": 0.0, "confidence_pct": 0.0,
                "margin": 0.0, "pitch_hz": q_pitch, "reason": "invalid sample",
            }
        ranked = sorted(((_cos(vector, s["campplus_v1"]), s) for s in speakers
                         if s.get("campplus_v1")), key=lambda item: item[0], reverse=True)
        if not ranked:
            return {
                "status": "unknown", "id": None, "name": "Unknown", "role": "unknown",
                "priority": ROLE_PRIORITY["unknown"], "score": 0.0, "confidence_pct": 0.0,
                "margin": 0.0, "pitch_hz": q_pitch, "reason": "new enrollment required",
            }
        score, best = ranked[0]
        margin = (score - ranked[1][0]) if len(ranked) > 1 else 1.0
        conf_pct = round(max(0.0, min(100.0, ((score - 0.35) / 0.55) * 100.0)), 1)
        if not np.isfinite(score) or score < .45:
            if log_match:
                _log_event({
                    "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "event": "unknown_voice",
                    "score": round(float(score) if np.isfinite(score) else 0.0, 3),
                    "pitch_hz": q_pitch,
                    "mode": "neural",
                })
            return {
                "status": "unknown", "id": None, "name": "Unknown", "role": "unknown",
                "priority": ROLE_PRIORITY["unknown"], "score": round(float(score) if np.isfinite(score) else 0.0, 4),
                "confidence_pct": conf_pct, "margin": round(margin, 4),
                "pitch_hz": q_pitch, "reason": "weak speaker match",
            }
        if len(ranked) > 1 and margin < .12:
            return {
                "status": "ambiguous", "id": None, "name": "Ambiguous", "role": "unknown",
                "priority": ROLE_PRIORITY["unknown"], "score": round(score, 4),
                "confidence_pct": conf_pct, "margin": round(margin, 4),
                "pitch_hz": q_pitch, "reason": "similar speaker scores",
            }
        if log_match:
            _record_heard(best["id"], score)
        is_owner = (best.get("role") == "owner" or best.get("id") == "owner")
        return {
            "status": "owner" if is_owner else "known",
            "id": best["id"],
            "name": best["name"],
            "role": best["role"],
            "priority": ROLE_PRIORITY.get(best.get("role", "guest"), 40),
            "score": round(score, 4),
            "confidence_pct": conf_pct,
            "margin": round(margin, 4),
            "pitch_hz": q_pitch,
            "reason": "verified neural speaker",
        }
    if not speakers:
        return {
            "status": "unknown", "id": None, "name": "Unknown", "role": "unknown",
            "priority": ROLE_PRIORITY["unknown"], "score": 0.0, "confidence_pct": 0.0,
            "margin": 0.0, "pitch_hz": voiceprint.get("pitch_hz", 0.0), "reason": "no voices enrolled",
        }

    q_emb = _norm(voiceprint["embedding"])
    q_pitch = float(voiceprint.get("pitch_hz", 150.0))

    scored = []
    for sp in speakers:
        c_cos = _cos(q_emb, sp["embedding"])
        samples = sp.get("samples") or []
        if samples:
            sims = sorted((_cos(q_emb, s) for s in samples), reverse=True)
            k = min(3, len(sims))
            topk = sum(sims[:k]) / k
        else:
            topk = c_cos
        p_ref = float(sp.get("pitch_hz", q_pitch))
        pitch_ratio = abs(q_pitch - p_ref) / max(p_ref, 80.0)
        pitch_ok = pitch_ratio <= MAX_PITCH_RATIO_DIFF
        comb = (0.55 * c_cos + 0.45 * topk) * (1.0 if pitch_ok else 0.78)
        scored.append((sp, comb, c_cos, topk, pitch_ok))

    scored.sort(key=lambda t: t[1], reverse=True)
    best_sp, best_comb, best_c, best_topk, pitch_ok = scored[0]
    margin = (best_comb - scored[1][1]) if len(scored) > 1 else 1.0
    is_owner = (best_sp.get("role") == "owner" or best_sp.get("id") == "owner")
    thr = OWNER_COS_THRESHOLD if is_owner else KNOWN_COS_THRESHOLD

    conf_pct = round(max(0.0, min(100.0, ((best_comb - 0.50) / 0.48) * 100.0)), 1)

    if not np.isfinite(best_comb) or best_comb < thr or not pitch_ok:
        res = {
            "status": "unknown", "id": None, "name": "Unknown", "role": "unknown",
            "priority": ROLE_PRIORITY["unknown"], "score": round(best_comb, 4),
            "confidence_pct": conf_pct, "margin": round(margin, 4),
            "pitch_hz": q_pitch, "reason": "voice does not match any enrolled speaker",
        }
        if log_match:
            _log_event({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "event": "unknown_voice", "score": round(best_comb, 3), "pitch_hz": q_pitch})
        return res

    if len(scored) > 1 and margin < IMPOSTOR_MARGIN:
        return {
            "status": "ambiguous", "id": None, "name": "Ambiguous", "role": "unknown",
            "priority": ROLE_PRIORITY["unknown"], "score": round(best_comb, 4),
            "confidence_pct": conf_pct, "margin": round(margin, 4),
            "pitch_hz": q_pitch, "reason": f"too close to {scored[1][0].get('name', 'another speaker')}",
        }

    if log_match:
        _record_heard(best_sp["id"], best_comb)
    return {
        "status": "owner" if is_owner else "known",
        "id": best_sp["id"],
        "name": best_sp.get("name", "Unknown"),
        "role": best_sp.get("role", "guest"),
        "priority": ROLE_PRIORITY.get(best_sp.get("role", "guest"), 40),
        "score": round(best_comb, 4),
        "centroid_cos": round(best_c, 4),
        "topk_cos": round(best_topk, 4),
        "confidence_pct": conf_pct,
        "margin": round(margin, 4),
        "pitch_hz": q_pitch,
        "reason": "verified",
    }


def arbitrate_speakers(detections: list[dict[str, Any]]) -> dict[str, Any]:
    """Owner-Priority Arbitration: if multiple voices are heard together (e.g. roommate
    + owner), the Owner ALWAYS gets primary control priority."""
    if not detections:
        return {"primary": None, "secondary": [], "owner_override": False}
    ranked = sorted(
        detections,
        key=lambda d: (int(d.get("priority", 20)), float(d.get("score", 0.0))),
        reverse=True,
    )
    primary = ranked[0]
    secondary = ranked[1:]
    owner_override = (primary.get("status") == "owner" and len(secondary) > 0)
    return {"primary": primary, "secondary": secondary, "owner_override": owner_override}


def is_action_allowed_for_speaker(command_text: str, speaker_status: str, speaker_role: str = "unknown") -> tuple[bool, str]:
    """Ownership permission guard: sensitive commands require the verified Owner."""
    if speaker_status == "owner":
        return True, "owner_authorized"
    low = str(command_text or "").lower()
    if any(kw in low for kw in PRIVILEGED_ACTION_KEYWORDS):
        return False, "Owner voice verification required for this sensitive command."
    if speaker_status == "known" and str(speaker_role).lower() in ("family", "roommate", "trusted", "friend", "colleague"):
        return True, f"guest_safe_allowed ({speaker_role})"
    return True, "public_safe_only"


def ownership_verdict(face_status: str = "none", voice_status: str = "none") -> dict[str, Any]:
    """Fuse Face + Voice biometric results into one clear ownership verdict."""
    f_ok = (face_status == "owner")
    v_ok = (voice_status == "owner")
    if f_ok and v_ok:
        return {"level": "VERIFIED_OWNER_DUAL", "trust_score": 100, "owner": True}
    if f_ok:
        return {"level": "OWNER_FACE", "trust_score": 85, "owner": True}
    if v_ok:
        return {"level": "OWNER_VOICE", "trust_score": 80, "owner": True}
    if face_status == "known" or voice_status == "known":
        return {"level": "KNOWN_GUEST", "trust_score": 45, "owner": False}
    return {"level": "STRANGER", "trust_score": 10, "owner": False}
