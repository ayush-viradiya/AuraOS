"""
core/behavior_guard.py — Silent Privacy-Respecting Behavioral Anomaly Monitor.

Does NOT log keystrokes or read user content. Instead monitors lightweight
system signals (app-switch burst rate, sensitive admin/shell process spikes,
and late-night unusual activity) to compute a live anomaly score (0-100).
"""
from __future__ import annotations

import threading
import time
from typing import Any

SENSITIVE_PROCS = (
    "powershell.exe", "pwsh.exe", "cmd.exe", "regedit.exe",
    "taskmgr.exe", "mmc.exe", "ssh.exe", "scp.exe", "wt.exe",
)


class BehaviorGuard:
    def __init__(self):
        self._lock = threading.RLock()
        self._window_switches: list[float] = []
        self._last_title = ""
        self._last_sample = None
        self._last_score = 0
        self._last_reasons: list[str] = []

    def record_window_title(self, title: str, ts: float | None = None) -> None:
        now = time.monotonic() if ts is None else float(ts)
        clean = str(title or "").strip()
        if not clean:
            return
        with self._lock:
            if (self._last_title and clean != self._last_title and self._last_sample is not None
                    and 0 <= now - self._last_sample <= 60):
                self._window_switches.append(now)
            self._last_title = clean
            self._last_sample = now
            cutoff = now - 60.0
            self._window_switches = [t for t in self._window_switches if t >= cutoff]

    def evaluate(self, process_names: list[str] | None = None, hour: int | None = None) -> dict[str, Any]:
        """Compute live anomaly score (0-100) and level ('NORMAL'|'WATCH'|'ANOMALY')."""
        now = time.monotonic()
        with self._lock:
            cutoff = now - 60.0
            self._window_switches = [t for t in self._window_switches if t >= cutoff]
            switches_per_min = len(self._window_switches)

        if process_names is None:
            process_names = []
            try:
                import psutil
                for p in psutil.process_iter(["name"]):
                    n = p.info.get("name")
                    if n:
                        process_names.append(str(n).lower())
            except Exception:
                pass
        else:
            process_names = [str(n).lower() for n in process_names]

        score = 0
        reasons: list[str] = []

        if switches_per_min >= 22:
            score += 35
            reasons.append(f"Rapid window switching ({switches_per_min}/min)")
        elif switches_per_min >= 12:
            score += 18
            reasons.append(f"Elevated window switching ({switches_per_min}/min)")

        found_sensitive = sorted({n for n in process_names if n in SENSITIVE_PROCS})
        if len(found_sensitive) >= 3:
            score += 30
            reasons.append(f"Multiple admin/shell tools active: {', '.join(found_sensitive[:4])}")
        elif found_sensitive:
            score += 10
            reasons.append(f"Admin/shell tool active: {', '.join(found_sensitive[:3])}")

        h = time.localtime().tm_hour if hour is None else (int(hour) % 24)
        if (h >= 1 and h < 5) and score >= 18:
            score += 18
            reasons.append("Unusual late-night activity window (01:00-05:00)")

        score = min(100, score)
        level = "ANOMALY" if score >= 55 else ("WATCH" if score >= 25 else "NORMAL")

        with self._lock:
            self._last_score = score
            self._last_reasons = reasons

        return {
            "score": score,
            "level": level,
            "switches_per_min": switches_per_min,
            "sensitive_tools": found_sensitive,
            "reasons": reasons or ["Normal baseline behavior."],
        }


_GUARD = BehaviorGuard()


def guard() -> BehaviorGuard:
    return _GUARD
