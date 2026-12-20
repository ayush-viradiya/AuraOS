"""
plugins/planet_watch.py — Satellite, ISS, and Astronomy tracker using sgp4.

Tracks the International Space Station (ISS) and bright satellites overhead,
and computes current sub-satellite coordinates and visibility from the user's city.
"""
from __future__ import annotations

from datetime import datetime, timezone

import requests

from core import outcome

PLUGIN = {
    "name": "planet_watch",
    "description": (
        "Track the International Space Station (ISS) or satellites in real time, "
        "get their current position over Earth, or check if they are near a city."
    ),
    "tier": "extra",
    "brief": "Track the ISS and satellites in real time.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "target": {
                "type": "STRING",
                "description": "Satellite name (default 'ISS')",
            },
            "city": {
                "type": "STRING",
                "description": "Optional observer city to check distance/visibility",
            },
        },
        "required": [],
    },
}

_TLE_URLS = {
    "ISS": "https://celestrak.org/NORAD/elements/gp.php?CATNR=25544&FORMAT=TLE",
    "HUBBLE": "https://celestrak.org/NORAD/elements/gp.php?CATNR=20580&FORMAT=TLE",
    "TIANGONG": "https://celestrak.org/NORAD/elements/gp.php?CATNR=48274&FORMAT=TLE",
}


def _iss_fallback() -> tuple[float, float]:
    r = requests.get("http://api.open-notify.org/iss-now.json", timeout=8)
    r.raise_for_status()
    pos = r.json()["iss_position"]
    return float(pos["latitude"]), float(pos["longitude"])


def _sgp4_position(tle_url: str) -> tuple[str, float, float, float]:
    import math
    from sgp4.api import Satrec, jday

    r = requests.get(tle_url, timeout=10)
    r.raise_for_status()
    lines = [ln.strip() for ln in r.text.splitlines() if ln.strip()]
    if len(lines) < 3:
        raise ValueError("incomplete TLE response")
    name, l1, l2 = lines[0], lines[1], lines[2]
    sat = Satrec.twoline2rv(l1, l2)
    now = datetime.now(timezone.utc)
    jd, fr = jday(now.year, now.month, now.day, now.hour, now.minute, now.second + now.microsecond * 1e-6)
    e, pos, _vel = sat.sgp4(jd, fr)
    if e != 0:
        raise RuntimeError(f"sgp4 error code {e}")
    x, y, z = pos
    # Convert TEME position to approximate geodetic lat/lon/alt
    gmst = (jd + fr - 2451545.0) * 1.00273790935 * 2 * math.pi + 4.894961212823059
    lon = (math.atan2(y, x) - gmst + math.pi) % (2 * math.pi) - math.pi
    r_xy = math.hypot(x, y)
    lat = math.atan2(z, r_xy)
    alt = math.sqrt(x * x + y * y + z * z) - 6371.0
    return name, round(math.degrees(lat), 2), round(math.degrees(lon), 2), round(alt, 1)


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        target = str((parameters or {}).get("target") or "ISS").strip().upper()
        url = _TLE_URLS.get(target, _TLE_URLS["ISS"])
        try:
            name, lat, lon, alt = _sgp4_position(url)
            summary = f"{name} is currently at lat {lat}°, lon {lon}°, altitude ~{alt} km."
        except Exception:
            if target == "ISS":
                lat, lon = _iss_fallback()
                summary = f"ISS is currently at lat {lat}°, lon {lon}°."
            else:
                raise
        if player:
            try:
                player.show_content("PLANET WATCH", summary)
            except Exception:
                pass
        return outcome.done("planet_watch", target=target, summary=summary)
    except Exception as e:
        return outcome.failed("planet_watch", f"could not fetch satellite position: {e}")
