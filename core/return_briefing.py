"""
core/return_briefing.py — Contextual human return briefing when Owner unlocks.
"""
from __future__ import annotations

import time
from typing import Optional

from core import power_sense


def build_return_briefing(
    owner_name: str = "Owner",
    blocked_attempts: int = 0,
    threat_level: str = "LOW",
    guests: Optional[list[str]] = None,
    hour: Optional[int] = None,
    include_live_context: bool = True,
) -> str:
    """Build a crisp, natural spoken greeting with security, weather, AQI & twin context."""
    h = time.localtime().tm_hour if hour is None else (int(hour) % 24)
    if 5 <= h < 12:
        sal = "Good morning"
    elif 12 <= h < 17:
        sal = "Good afternoon"
    elif 17 <= h < 22:
        sal = "Good evening"
    else:
        sal = "Hey"

    parts = [f"{sal}, {owner_name} — welcome back."]

    if blocked_attempts > 0:
        parts.append(
            f"Heads up: {blocked_attempts} unauthorized attempt(s) were blocked while locked (threat {threat_level})."
        )
    if guests:
        uniq = list(dict.fromkeys(g for g in guests if g))
        if uniq:
            parts.append(f"Known visitor(s): {', '.join(uniq)}.")

    if include_live_context:
        try:
            from core import lock_seal
            st = lock_seal.status_summary()
            if st.get("tampered"):
                parts.append("Warning: lock tamper was detected while away — check Security Center.")
        except Exception:
            pass

        try:
            from core import live_location as ll
            snap = ll._load_cached_snapshot()
            w = (snap.get("weather") or {}) if snap.get("ok") else {}
            if w.get("temp_c") is not None:
                cond = str(w.get("condition") or "").lower()
                aqi = w.get("aqi")
                w_line = f"Outside: {w['temp_c']:.0f}°C"
                if cond:
                    w_line += f", {cond}"
                if aqi is not None and aqi >= 101:
                    w_line += f", AQI {aqi} ({w.get('aqi_label', '')})"
                parts.append(w_line + ".")
                if snap.get("advisory") and (aqi is None or aqi < 101):
                    parts.append(snap["advisory"])
        except Exception:
            pass

        try:
            from core import dream_engine as de
            preds = de.predict_next("desktop", limit=1)
            if preds and preds[0].get("confidence", 0) >= 0.55:
                parts.append(f"Ready to jump into {preds[0]['next']}?")
        except Exception:
            pass

        try:
            from core import autonomous_academy as acad
            learned = acad.consume_sleep_learning_count()
            if learned > 0:
                parts.append(f"While you were away, I learned {learned} new skill lesson(s) in Autonomous Academy — say 'kya sikha' for the report.")
        except Exception:
            pass

    ps = power_sense.power_state()
    if not ps["plugged"] and ps["percent"] is not None and ps["percent"] <= 25:
        parts.append(f"Also, battery is low at {int(ps['percent'])}%.")

    return " ".join(parts)
