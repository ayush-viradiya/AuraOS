"""
core/voice_fx.py — Optional pure-numpy DSP Voice FX profiles for Aura OS.

Inspired by OpenUltron's metallic voice DSP (`comb filter + 21ms doubling +
ring modulation`), built purely on `numpy` (already a core dependency) so it
works with any TTS backend without extra libraries.

Profiles:
    0 / "natural"    passthrough (unchanged)
    1 / "tactical"   subtle comb resonance + crisp presence
    2 / "cinematic"  full metallic doubling + subtle 46Hz ring modulation
"""
from __future__ import annotations

import numpy as np

MODES = {
    "0": 0, "natural": 0, "clean": 0, "off": 0,
    "1": 1, "tactical": 1, "crisp": 1, "light": 1,
    "2": 2, "cinematic": 2, "metallic": 2, "heavy": 2,
}


def resolve_mode(mode: str | int) -> int:
    key = str(mode if mode is not None else "natural").strip().lower()
    return MODES.get(key, 0)


def apply_fx(samples: np.ndarray, sample_rate: int = 24000, mode: str | int = "natural") -> np.ndarray:
    """Apply optional DSP effect to a 1D float32 PCM waveform, normalized <= 0.92."""
    level = resolve_mode(mode)
    arr = np.asarray(samples, dtype=np.float32)
    if level == 0 or arr.size < 64 or sample_rate <= 0:
        return arr

    # Comb filter (~118 Hz metallic resonance).
    delay_comb = max(1, int(round(sample_rate * 0.0085)))
    comb_gain = 0.16 if level == 1 else 0.28
    out = arr.copy()
    if delay_comb < arr.size:
        out[delay_comb:] += comb_gain * arr[:-delay_comb]

    if level >= 2:
        # 21ms doubling ("synthetic presence") + subtle 46Hz ring modulation.
        delay_dbl = max(1, int(round(sample_rate * 0.021)))
        if delay_dbl < arr.size:
            out[delay_dbl:] += 0.22 * arr[:-delay_dbl]
        t = np.arange(arr.size, dtype=np.float32) / float(sample_rate)
        ring = 0.88 + 0.12 * np.sin(2.0 * np.pi * 46.0 * t)
        out *= ring

    peak = float(np.max(np.abs(out))) if out.size else 0.0
    if peak > 0.92:
        out *= (0.92 / peak)
    return out.astype(np.float32, copy=False)
