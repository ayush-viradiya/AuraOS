"""
core/power_sense.py — Adaptive Battery-Aware Power Sensing for background observers.

Uses psutil (already in requirements.txt) to slow down background polling when
running on low battery so AuraOS stays smart AND energy-efficient.
"""
from __future__ import annotations

from typing import Any


def power_state() -> dict[str, Any]:
    """Return {'mode', 'multiplier', 'percent', 'plugged'}."""
    try:
        import psutil
        batt = psutil.sensors_battery()
        if batt is None:
            return {"available": True, "mode": "performance", "multiplier": 1.0, "percent": None, "plugged": True}
        pct = float(batt.percent)
        plugged = bool(batt.power_plugged)
        if plugged or pct >= 50.0:
            return {"available": True, "mode": "performance", "multiplier": 1.0, "percent": round(pct, 1), "plugged": plugged}
        if pct >= 25.0:
            return {"available": True, "mode": "balanced", "multiplier": 1.6, "percent": round(pct, 1), "plugged": plugged}
        return {"available": True, "mode": "battery_saver", "multiplier": 2.5, "percent": round(pct, 1), "plugged": plugged}
    except Exception:
        return {"available": False, "mode": "unknown", "multiplier": 1.0, "percent": None, "plugged": None}


def scaled_interval(base_seconds: float) -> float:
    """Scale a background polling interval according to current battery state."""
    mult = float(power_state()["multiplier"])
    return round(max(0.2, float(base_seconds) * mult), 2)
