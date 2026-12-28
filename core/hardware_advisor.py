"""
core/hardware_advisor.py — Windows-aware hardware detection & local model sizer.

Detects RAM and NVIDIA GPU VRAM (via `nvidia-smi` when available) and
recommends the best local Ollama coding/chat model + engine for this PC.
"""
from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass

import psutil


@dataclass(frozen=True)
class ModelRecommendation:
    model: str
    engine: str
    reason: str
    min_vram_gb: float


_CATALOG: tuple[ModelRecommendation, ...] = (
    ModelRecommendation("qwen2.5:14b", "ollama", "16GB+ VRAM — strong local reasoning & coding", 10.0),
    ModelRecommendation("qwen2.5:7b", "ollama", "8GB+ VRAM — balanced speed & quality", 5.5),
    ModelRecommendation("qwen2.5:3b", "ollama", "4-6GB VRAM — fast smooth local assistant", 2.5),
    ModelRecommendation("qwen2.5:1.5b", "ollama", "CPU / low VRAM — ultra-light offline fallback", 0.0),
)


def detect_nvidia_vram_gb() -> float:
    smi = shutil.which("nvidia-smi")
    if not smi:
        return 0.0
    try:
        res = subprocess.run(
            [smi, "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        line = (res.stdout or "").strip().splitlines()[0].strip()
        return round(float(line) / 1024.0, 2)
    except Exception:
        return 0.0


def recommend_model(vram_gb: float | None = None, ram_gb: float | None = None) -> dict:
    vram = detect_nvidia_vram_gb() if vram_gb is None else float(vram_gb)
    ram = round(psutil.virtual_memory().total / (1024 ** 3), 1) if ram_gb is None else float(ram_gb)
    effective = vram if vram > 0 else max(0.0, ram * 0.25)
    pick = _CATALOG[-1]
    for rec in _CATALOG:
        if effective >= rec.min_vram_gb:
            pick = rec
            break
    return {
        "vram_gb": vram,
        "ram_gb": ram,
        "recommended_model": pick.model,
        "engine": pick.engine,
        "reason": pick.reason,
    }
