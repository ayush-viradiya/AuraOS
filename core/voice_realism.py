"""
core/voice_realism.py — Deep Human Voice Realism, Prosody Intelligence & Audio Mastering.

Makes speech sound genuinely warm, expressive, and human — never flat or robotic:
1. humanize_for_speech(): converts written text, paths, units, abbreviations &
   markdown into natural, ear-friendly spoken phrasing with smooth breath rhythm.
2. analyze_vocal_emotion(): classifies 8 realistic human emotions + time-of-day +
   saved tone mode into detailed prosody parameters (EdgeTTS rate/pitch/volume,
   ElevenLabs stability/similarity/style, Kokoro speed, natural pause cap).
3. master_voice_audio(): pure-NumPy vocal mastering chain (DC removal, gentle
   high-pass, analog-style soft warmth saturation, micro fade-in/out to kill
   digital pops, and broadcast-clean peak normalization).
4. live_voice_cue(): natural spoken-acting direction hint for live audio sessions.
"""
from __future__ import annotations

import re
import time
from typing import Any

import numpy as np

# Keep these hooks in core. Rediscovering a plugin replaces its module object.
reconnect_hooks = []


def live_tone_instruction() -> str:
    from memory.config_manager import load_api_keys
    mode = str(load_api_keys().get("voice_tone_mode") or "auto").strip().lower()
    if mode not in {"warm", "crisp", "calm", "lively"}:
        return ""
    cue = live_voice_cue(tone_mode=mode)
    return (f"Default delivery preference is {mode}. {cue} "
            "Adapt to context and urgency. Never read delivery instructions aloud.")

# ── Detailed 8-Emotion Vocal Profiles ────────────────────────────────────────

EMOTION_PROFILES: dict[str, dict[str, Any]] = {
    "urgent": {
        "edge_rate": "+4%", "edge_pitch": "-1Hz", "edge_volume": "+4%",
        "eleven_stability": 0.42, "eleven_similarity": 0.82, "eleven_style": 0.50,
        "kokoro_speed": 1.07, "pause_ms": 260,
        "cue": "Speak crisply, alertly, and with clear grounded urgency — no panic, real focus.",
    },
    "excited": {
        "edge_rate": "+3%", "edge_pitch": "+3Hz", "edge_volume": "+2%",
        "eleven_stability": 0.30, "eleven_similarity": 0.78, "eleven_style": 0.55,
        "kokoro_speed": 1.05, "pause_ms": 300,
        "cue": "Let genuine warmth and upbeat energy come through naturally, like sharing good news.",
    },
    "warm": {
        "edge_rate": "-1%", "edge_pitch": "+1Hz", "edge_volume": "+0%",
        "eleven_stability": 0.36, "eleven_similarity": 0.80, "eleven_style": 0.42,
        "kokoro_speed": 0.98, "pause_ms": 380,
        "cue": "Speak warmly and relaxed, like welcoming a close friend into the room.",
    },
    "empathetic": {
        "edge_rate": "-5%", "edge_pitch": "-2Hz", "edge_volume": "-3%",
        "eleven_stability": 0.34, "eleven_similarity": 0.82, "eleven_style": 0.38,
        "kokoro_speed": 0.93, "pause_ms": 440,
        "cue": "Slow down softly with real care and steady reassurance.",
    },
    "playful": {
        "edge_rate": "+2%", "edge_pitch": "+2Hz", "edge_volume": "+0%",
        "eleven_stability": 0.28, "eleven_similarity": 0.76, "eleven_style": 0.52,
        "kokoro_speed": 1.03, "pause_ms": 320,
        "cue": "Light, slightly amused conversational delivery with dry charm.",
    },
    "curious": {
        "edge_rate": "+0%", "edge_pitch": "+2Hz", "edge_volume": "+0%",
        "eleven_stability": 0.35, "eleven_similarity": 0.78, "eleven_style": 0.40,
        "kokoro_speed": 1.00, "pause_ms": 350,
        "cue": "Engaged, genuinely curious inflection — inviting real back-and-forth.",
    },
    "calm": {
        "edge_rate": "-4%", "edge_pitch": "-2Hz", "edge_volume": "-4%",
        "eleven_stability": 0.44, "eleven_similarity": 0.82, "eleven_style": 0.28,
        "kokoro_speed": 0.94, "pause_ms": 420,
        "cue": "Soft, unhurried, peaceful tone — gentle on the ears.",
    },
    "neutral": {
        "edge_rate": "+0%", "edge_pitch": "+0Hz", "edge_volume": "+0%",
        "eleven_stability": 0.38, "eleven_similarity": 0.80, "eleven_style": 0.35,
        "kokoro_speed": 1.00, "pause_ms": 360,
        "cue": "Easy, natural, grounded conversational flow — never robotic.",
    },
}

_ABBREV_MAP = [
    (re.compile(r"\be\.g\.?\b", re.I), "for example"),
    (re.compile(r"\bi\.e\.?\b", re.I), "that is"),
    (re.compile(r"\betc\.?\b", re.I), "and so on"),
    (re.compile(r"\bvs\.?\b", re.I), "versus"),
    (re.compile(r"\b24/7\b"), "twenty-four seven"),
    (re.compile(r"\b(\d+(?:\.\d+)?)\s*GB\b"), r"\1 gigabytes"),
    (re.compile(r"\b(\d+(?:\.\d+)?)\s*MB\b"), r"\1 megabytes"),
    (re.compile(r"\b(\d+(?:\.\d+)?)\s*KB\b"), r"\1 kilobytes"),
    (re.compile(r"\b(\d+)\s*°\s*C\b"), r"\1 degrees Celsius"),
    (re.compile(r"\b(\d+)\s*°\s*F\b"), r"\1 degrees Fahrenheit"),
]


def _strip_windows_path(match: re.Match) -> str:
    full = match.group(0)
    parts = re.split(r"[\\/]", full)
    return parts[-1] if parts and parts[-1] else full


def humanize_for_speech(text: str) -> str:
    """Transform written/markdown/technical text into smooth, natural spoken text."""
    s = str(text or "").strip()
    if not s:
        return ""

    # Drop code blocks & markdown styling
    s = re.sub(r"```.*?```", " ", s, flags=re.S)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
    s = re.sub(r"\*([^*]+)\*", r"\1", s)
    s = re.sub(r"^#{1,6}\s+", "", s, flags=re.M)
    s = re.sub(r"(?m)^\s*[-*•]\s+", "", s)

    # Spoken-friendly URLs & file paths (say filename instead of full path)
    s = re.sub(r"https?://\S+", "the link", s)
    s = re.sub(r"\b[A-Za-z]:\\(?:[^\s\\]+\\)+[^\s\\]+", _strip_windows_path, s)

    # Expand awkward written abbreviations & units
    for pat, repl in _ABBREV_MAP:
        s = pat.sub(repl, s)

    # Smooth punctuation into natural breath pauses
    s = s.replace("—", ", ").replace("–", ", ").replace("→", ", ").replace(";", ", ")
    s = s.replace("|", ", ")

    # Remove stray emoji / box-drawing symbols that confuse TTS engines
    s = re.sub(r"[\U0001F300-\U0001FAFF\u2500-\u257F\u2600-\u27BF]+", "", s)

    # Collapse repeated punctuation / whitespace
    s = re.sub(r",\s*,+", ", ", s)
    s = re.sub(r"\s{2,}", " ", s)
    return s.strip()


def analyze_vocal_emotion(text: str, tone_mode: str = "auto", hour: int | None = None) -> dict[str, Any]:
    """Classify the natural vocal emotion for `text` and return full prosody params."""
    low = str(text or "").lower()
    emotion = "neutral"

    if any(w in low for w in ("intruder", "tamper", "lockdown", "critical", "urgent", "breach", "denied", "unauthorized", "alert", "warning")):
        emotion = "urgent"
    elif any(w in low for w in ("awesome", "congrats", "brilliant", "amazing", "nailed it", "woohoo", "finally works", "perfect!")):
        emotion = "excited"
    elif any(w in low for w in ("welcome back", "good morning", "good afternoon", "good evening", "glad", "missed you", "nice to see")):
        emotion = "warm"
    elif any(w in low for w in ("sorry", "tough", "tired", "stressed", "exhausted", "worried", "unfortunately", "rest up")):
        emotion = "empathetic"
    elif any(w in low for w in ("haha", "lol", "funny", "kidding", "joke", "cheeky")):
        emotion = "playful"
    elif any(w in low for w in ("sleep", "good night", "relax", "quiet", "calm", "breathe")):
        emotion = "calm"
    elif low.strip().endswith("?") and len(low) <= 140:
        emotion = "curious"
    else:
        mode = str(tone_mode or "auto").strip().lower()
        if mode in ("warm", "calm"):
            emotion = mode
        elif mode == "crisp":
            emotion = "neutral"
        elif mode == "lively":
            emotion = "excited"
        else:
            h = time.localtime().tm_hour if hour is None else (int(hour) % 24)
            if 5 <= h < 11:
                emotion = "warm"
            elif 11 <= h < 18:
                emotion = "neutral"
            elif 18 <= h < 22:
                emotion = "warm"
            else:
                emotion = "calm"

    profile = dict(EMOTION_PROFILES[emotion])
    profile["emotion"] = emotion
    return profile


def live_voice_cue(text: str = "", tone_mode: str = "auto", hour: int | None = None) -> str:
    """Return a concise human-acting direction cue for the current moment."""
    info = analyze_vocal_emotion(text, tone_mode=tone_mode, hour=hour)
    return f"[{info['emotion'].upper()}] {info['cue']}"


def master_voice_audio(
    arr: np.ndarray,
    sample_rate: int = 24_000,
    target_peak: float = 0.87,
) -> np.ndarray:
    """Pure-NumPy broadcast vocal mastering chain:
    1) DC-offset removal
    2) Gentle 1-pole high-pass (~75 Hz) to clear synthetic low-end mud
    3) Subtle analog-style soft warmth saturation (tanh)
    4) Micro fade-in (8ms) and fade-out (14ms) to eliminate clicks/pops
    5) Clean peak normalization
    """
    x = np.asarray(arr, dtype=np.float32).copy()
    if x.size == 0:
        return x

    # 1) DC removal
    x -= float(np.mean(x))

    # 2) Gentle first-order high-pass (~75 Hz) using vectorized difference approximation
    if x.size > 16 and sample_rate >= 8000:
        alpha = float(np.exp(-2.0 * np.pi * 75.0 / float(sample_rate)))
        hp = np.empty_like(x)
        hp[0] = x[0]
        # Simple fast diff-weighted filter (avoid slow Python loop on long arrays)
        hp[1:] = x[1:] - alpha * x[:-1]
        x = (0.35 * hp) + (0.65 * x)

    # 3) Peak normalize prior to soft warmth
    peak = float(np.max(np.abs(x)))
    if peak > 1e-5:
        x *= (target_peak / peak) if peak > target_peak else (min(2.2, target_peak / peak) * 0.96)

    # 4) Soft-knee analog mic warmth
    drive = 1.18
    x = np.tanh(x * drive) / np.tanh(drive)

    # 5) Micro fade-in / fade-out to remove start/end pops
    fade_in = min(x.size // 4, max(1, int(sample_rate * 0.008)))
    fade_out = min(x.size // 4, max(1, int(sample_rate * 0.014)))
    if fade_in > 1:
        x[:fade_in] *= np.linspace(0.0, 1.0, fade_in, dtype=np.float32)
    if fade_out > 1:
        x[-fade_out:] *= np.linspace(1.0, 0.0, fade_out, dtype=np.float32)

    return x.astype(np.float32)
