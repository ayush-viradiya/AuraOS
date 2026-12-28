"""
core/vision_guard.py — Vision model circuit breaker & visual-deixis intent gate.

Adopted from OpenUltron's `vision_mode.py`:
- `needs_vision(text)` skips expensive webcam/screen vision calls for plain
  non-visual commands unless the user uses visual deixis ("this", "look",
  "screen", "camera", "holding", "dekh", "dikhao", etc.).
- `VisionCircuitBreaker` puts failing vision models on a 120s cooldown so a
  down endpoint never wastes 15s on every subsequent question.
"""
from __future__ import annotations

import re
import threading
import time

_VISUAL_DEIXIS_RE = re.compile(
    r"(?i)\b(?:"
    r"this|these|that|screen|camera|webcam|photo|picture|image|screenshot|"
    r"look|see|showing|holding|wearing|read\s+this|what\s+is\s+this|"
    r"my\s+(?:face|hand|desk|room)|dekh|dekho|dikhao|tasveer|yeh\s+kya"
    r")\b"
)

_PURE_CMD_RE = re.compile(
    r"(?i)^\s*(?:open|launch|close|mute|unmute|lock|pause|play|resume|set\s+volume|set\s+brightness)\b"
)


def needs_vision(text: str) -> bool:
    """Return True if the request likely requires camera/screen vision context."""
    s = str(text or "").strip()
    if not s:
        return False
    if _VISUAL_DEIXIS_RE.search(s):
        return True
    if _PURE_CMD_RE.match(s):
        return False
    return False


class VisionCircuitBreaker:
    """Per-model failure cooldown tracker (default 120s)."""

    def __init__(self, cooldown_s: float = 120.0):
        self.cooldown_s = float(cooldown_s)
        self._lock = threading.Lock()
        self._down_until: dict[str, float] = {}

    def is_available(self, model: str, now: float | None = None) -> bool:
        t = time.monotonic() if now is None else now
        with self._lock:
            return self._down_until.get(model, 0.0) <= t

    def mark_down(self, model: str, *, now: float | None = None) -> None:
        t = time.monotonic() if now is None else now
        with self._lock:
            self._down_until[model] = t + self.cooldown_s

    def mark_ok(self, model: str) -> None:
        with self._lock:
            self._down_until.pop(model, None)

    def pick_available(self, models: list[str], now: float | None = None) -> list[str]:
        t = time.monotonic() if now is None else now
        with self._lock:
            live = [m for m in models if self._down_until.get(m, 0.0) <= t]
        return live if live else list(models)
