"""
core/live_location.py — High-Accuracy Live Location, Reverse Geocoding,
Hyper-Local Weather & Air Quality Service for AuraOS.

Precision Cascade (strictly honest — never fakes accuracy):
  1. Windows Hardware / Wi-Fi / GPS Geolocation (WinRT Geolocator)
     - Typically 5m–150m accuracy when Windows Location Services are enabled.
  2. User-Pinned Exact Coordinates (config key `pinned_location` via config_manager)
     - Used when Windows hardware location is unavailable/coarse or mode='pinned'.
  3. Multi-Provider HTTPS IP Geolocation Fallback (ipwho.is -> ipapi.co)
     - City-level (~1–20 km), transparently labeled source='ip_fallback'.

Weather & Atmosphere (zero API key required):
  - Open-Meteo Forecast API (temp, feels-like, humidity, wind, rain %, UV, sunrise/sunset)
  - Open-Meteo Air Quality API (US/EU AQI, PM2.5, PM10)
  - BigDataCloud + OpenStreetMap Nominatim reverse geocoding (cached by ~110m cell)

Thread-safe: all network/WinRT I/O runs cleanly off the Qt thread.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

_BASE_DIR = Path(__file__).resolve().parent.parent
_CACHE_FILE = _BASE_DIR / "memory" / "live_location.json"
_HISTORY_FILE = _BASE_DIR / "memory" / "location_history.json"
_GEOCODE_CACHE_FILE = _BASE_DIR / "memory" / "reverse_geocode_cache.json"

_LOCK = threading.RLock()
_REFRESH_LOCK = threading.Lock()
_SUBSCRIBERS: list[Callable[[dict[str, Any]], None]] = []
_BG_STOP = threading.Event()
_BG_THREAD: threading.Thread | None = None
_MEM_SNAPSHOT: dict[str, Any] = {}

_USER_AGENT = "AuraOS-JARVIS/1.0 (desktop personal assistant)"
_REFRESH_INTERVAL_S = 180.0
_MAX_HISTORY = 24
_MOVE_THRESHOLD_KM = 0.20

_WIN_HIDE = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}

_WMO_MAP: dict[int, tuple[str, str]] = {
    0: ("Clear Sky", "clear"),
    1: ("Mainly Clear", "clear"),
    2: ("Partly Cloudy", "partly_cloudy"),
    3: ("Overcast", "cloudy"),
    45: ("Fog", "fog"),
    48: ("Rime Fog", "fog"),
    51: ("Light Drizzle", "rain"),
    53: ("Drizzle", "rain"),
    55: ("Heavy Drizzle", "rain"),
    56: ("Freezing Drizzle", "rain"),
    57: ("Heavy Freezing Drizzle", "rain"),
    61: ("Light Rain", "rain"),
    63: ("Rain", "rain"),
    65: ("Heavy Rain", "rain"),
    66: ("Freezing Rain", "rain"),
    67: ("Heavy Freezing Rain", "rain"),
    71: ("Light Snow", "snow"),
    73: ("Snow", "snow"),
    75: ("Heavy Snow", "snow"),
    77: ("Snow Grains", "snow"),
    80: ("Light Showers", "rain"),
    81: ("Showers", "rain"),
    82: ("Heavy Showers", "rain"),
    85: ("Snow Showers", "snow"),
    86: ("Heavy Snow Showers", "snow"),
    95: ("Thunderstorm", "storm"),
    96: ("Storm & Hail", "storm"),
    99: ("Severe Storm", "storm"),
}


# ── Helpers ──────────────────────────────────────────────────────────────────

def _http_json(url: str, timeout: float = 8.0) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _compass(deg: float | None) -> str:
    if deg is None:
        return ""
    dirs = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
    idx = int(((float(deg) % 360.0) + 22.5) // 45.0) % 8
    return dirs[idx]


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return r * 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def format_coords(lat: float | None, lon: float | None, decimals: int = 4) -> str:
    if lat is None or lon is None:
        return "--"
    ns = "N" if lat >= 0 else "S"
    ew = "E" if lon >= 0 else "W"
    return f"{abs(lat):.{decimals}f}°{ns}  {abs(lon):.{decimals}f}°{ew}"


def _aqi_label(aqi: int | None) -> tuple[str, str]:
    """Return (label, tone) where tone is one of GREEN|AMB|ACC|RED."""
    if aqi is None:
        return "--", "TEXT_DIM"
    if aqi <= 50:
        return "GOOD", "GREEN"
    if aqi <= 100:
        return "MODERATE", "AMB"
    if aqi <= 150:
        return "SENSITIVE", "ACC"
    return "POOR", "RED"


def _fmt_hhmm(iso_str: str) -> str:
    if not iso_str:
        return "--:--"
    if "T" in iso_str:
        return iso_str.split("T", 1)[1][:5]
    return iso_str[:5]


def _source_badge(source: str, accuracy_m: float | None) -> str:
    acc = ""
    if accuracy_m is not None and accuracy_m > 0:
        acc = f" ±{int(round(accuracy_m))}M" if accuracy_m < 1000 else f" ±{accuracy_m/1000:.1f}KM"
    src_map = {
        "windows_gps": "GPS",
        "windows_wifi": "WIFI",
        "windows_cellular": "CELL",
        "windows_ip": "WIN-IP",
        "pinned": "PIN",
        "ip_fallback": "IP",
    }
    return f"{src_map.get(source, 'LOC')}{acc}"


# ── Pinned Coordinates (via config_manager) ──────────────────────────────────

def get_pinned_location() -> dict[str, Any]:
    try:
        from memory.config_manager import load_api_keys
        p = load_api_keys().get("pinned_location")
        if isinstance(p, dict) and p.get("lat") is not None and p.get("lon") is not None:
            return {
                "lat": float(p["lat"]),
                "lon": float(p["lon"]),
                "label": str(p.get("label") or "").strip(),
            }
    except Exception:
        pass
    return {}


def set_pinned_location(lat: float, lon: float, label: str = "") -> dict[str, Any]:
    from memory.config_manager import update_config
    data = {"lat": round(float(lat), 6), "lon": round(float(lon), 6), "label": str(label or "").strip()[:120]}
    update_config(pinned_location=data)
    return data


def clear_pinned_location() -> None:
    from memory.config_manager import update_config
    update_config(pinned_location={})


# ── Tier 1: Windows Native WinRT Geolocation ─────────────────────────────────

def _fetch_windows_geolocation(timeout_s: float = 10.0) -> dict[str, Any] | None:
    if sys.platform != "win32":
        return None
    ps_script = (
        "$ErrorActionPreference='Stop';"
        "Add-Type -AssemblyName System.Runtime.WindowsRuntime;"
        "$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | "
        "Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and "
        "$_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0];"
        "function Await($t,$r){ $m=$asTaskGeneric.MakeGenericMethod($r);"
        "$nt=$m.Invoke($null,@($t)); $nt.Wait(7500) | Out-Null; $nt.Result };"
        "[Windows.Devices.Geolocation.Geolocator,Windows.Devices.Geolocation,ContentType=WindowsRuntime] | Out-Null;"
        "$g=[Windows.Devices.Geolocation.Geolocator]::new();"
        "$g.DesiredAccuracy=[Windows.Devices.Geolocation.PositionAccuracy]::High;"
        "$pos=Await ($g.GetGeopositionAsync()) ([Windows.Devices.Geolocation.Geoposition]);"
        "$c=$pos.Coordinate;"
        "$alt=$c.Point.Position.Altitude;"
        "$obj=[ordered]@{lat=$c.Point.Position.Latitude;lon=$c.Point.Position.Longitude;"
        "accuracy_m=$c.Accuracy;source_detail=[string]$c.PositionSource;altitude=$alt};"
        "$obj | ConvertTo-Json -Compress"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            **_WIN_HIDE,
        )
        raw = (proc.stdout or "").strip()
        if proc.returncode != 0 or not raw:
            return None
        # Find last JSON line in case PowerShell emitted anything before it
        json_line = next((ln.strip() for ln in reversed(raw.splitlines()) if ln.strip().startswith("{")), "")
        if not json_line:
            return None
        data = json.loads(json_line)
        lat = float(data["lat"])
        lon = float(data["lon"])
        acc = float(data.get("accuracy_m") or 0.0)
        detail = str(data.get("source_detail") or "").lower()
        if "satellite" in detail or "gps" in detail:
            src = "windows_gps"
        elif "wifi" in detail:
            src = "windows_wifi"
        elif "cellular" in detail:
            src = "windows_cellular"
        else:
            src = "windows_ip"
        alt = data.get("altitude")
        return {
            "lat": round(lat, 6),
            "lon": round(lon, 6),
            "accuracy_m": round(acc, 1) if acc > 0 else None,
            "altitude_m": round(float(alt), 1) if alt is not None else None,
            "source": src,
            "source_detail": str(data.get("source_detail") or "Windows"),
        }
    except Exception:
        return None


# ── Tier 3: Multi-Provider IP Fallback ───────────────────────────────────────

def _fetch_ip_location() -> dict[str, Any] | None:
    try:
        d = _http_json("https://ipwho.is/", timeout=6.0)
        if d.get("success", True) and d.get("latitude") is not None and d.get("longitude") is not None:
            return {
                "lat": round(float(d["latitude"]), 5),
                "lon": round(float(d["longitude"]), 5),
                "accuracy_m": 8000.0,
                "altitude_m": None,
                "source": "ip_fallback",
                "source_detail": "IP Geolocation (ipwho.is)",
                "city": str(d.get("city") or ""),
                "state": str(d.get("region") or ""),
                "country": str(d.get("country") or ""),
                "postal": str(d.get("postal") or ""),
                "timezone": str((d.get("timezone") or {}).get("id") or ""),
            }
    except Exception:
        pass
    try:
        d = _http_json("https://ipapi.co/json/", timeout=6.0)
        if d.get("latitude") is not None and d.get("longitude") is not None:
            return {
                "lat": round(float(d["latitude"]), 5),
                "lon": round(float(d["longitude"]), 5),
                "accuracy_m": 10000.0,
                "altitude_m": None,
                "source": "ip_fallback",
                "source_detail": "IP Geolocation (ipapi.co)",
                "city": str(d.get("city") or ""),
                "state": str(d.get("region") or ""),
                "country": str(d.get("country_name") or ""),
                "postal": str(d.get("postal") or ""),
                "timezone": str(d.get("timezone") or ""),
            }
    except Exception:
        pass
    return None


# ── Reverse Geocoding (cached by ~110m cell) ─────────────────────────────────

def _load_geocode_cache() -> dict[str, Any]:
    try:
        if _GEOCODE_CACHE_FILE.is_file():
            data = json.loads(_GEOCODE_CACHE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def _save_geocode_cache(cache: dict[str, Any]) -> None:
    try:
        if len(cache) > 80:
            keys = list(cache.keys())[-60:]
            cache = {k: cache[k] for k in keys}
        _GEOCODE_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        _GEOCODE_CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def reverse_geocode(lat: float, lon: float) -> dict[str, str]:
    cell_key = f"{lat:.3f},{lon:.3f}"
    cache = _load_geocode_cache()
    if cell_key in cache and isinstance(cache[cell_key], dict):
        return dict(cache[cell_key])

    info = {
        "area": "",
        "city": "",
        "district": "",
        "state": "",
        "country": "",
        "postcode": "",
        "address": "",
    }
    # Primary: OpenStreetMap Nominatim (rich street / neighbourhood / postcode)
    try:
        url = (
            "https://nominatim.openstreetmap.org/reverse?format=jsonv2"
            f"&lat={lat:.6f}&lon={lon:.6f}&zoom=17&addressdetails=1"
        )
        d = _http_json(url, timeout=7.0)
        addr = d.get("address") or {}
        info["area"] = str(
            addr.get("neighbourhood")
            or addr.get("suburb")
            or addr.get("quarter")
            or addr.get("residential")
            or addr.get("city_district")
            or addr.get("village")
            or addr.get("town")
            or addr.get("road")
            or addr.get("county")
            or ""
        ).strip()
        info["city"] = str(
            addr.get("city")
            or addr.get("town")
            or addr.get("state_district")
            or addr.get("county")
            or addr.get("village")
            or ""
        ).strip()
        info["district"] = str(addr.get("state_district") or addr.get("county") or "").strip()
        info["state"] = str(addr.get("state") or "").strip()
        info["country"] = str(addr.get("country") or "").strip()
        info["postcode"] = str(addr.get("postcode") or "").strip()
        info["address"] = str(d.get("display_name") or "").strip()
    except Exception:
        pass

    # Secondary fallback: BigDataCloud (if Nominatim timed out or missed city)
    if not info["city"]:
        try:
            url = (
                "https://api.bigdatacloud.net/data/reverse-geocode-client"
                f"?latitude={lat:.6f}&longitude={lon:.6f}&localityLanguage=en"
            )
            d = _http_json(url, timeout=6.0)
            info["area"] = info["area"] or str(d.get("locality") or "").strip()
            info["city"] = info["city"] or str(d.get("city") or d.get("locality") or "").strip()
            info["state"] = info["state"] or str(d.get("principalSubdivision") or "").strip()
            info["country"] = info["country"] or str(d.get("countryName") or "").strip()
            info["postcode"] = info["postcode"] or str(d.get("postcode") or "").strip()
            if not info["address"]:
                parts = [p for p in (info["area"], info["city"], info["state"], info["country"]) if p]
                info["address"] = ", ".join(parts)
        except Exception:
            pass

    if info["city"] or info["address"]:
        cache[cell_key] = info
        _save_geocode_cache(cache)
    return info


def forward_geocode(place: str) -> dict[str, Any] | None:
    q = str(place or "").strip()
    if not q:
        return None
    try:
        url = (
            "https://nominatim.openstreetmap.org/search?format=jsonv2&limit=1&q="
            + urllib.parse.quote(q)
        )
        req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=7.0) as resp:
            arr = json.loads(resp.read().decode("utf-8", errors="replace"))
        if isinstance(arr, list) and arr:
            item = arr[0]
            return {
                "lat": float(item["lat"]),
                "lon": float(item["lon"]),
                "name": str(item.get("display_name") or q),
            }
    except Exception:
        pass
    return None


# ── Hyper-Local Weather & Air Quality (Open-Meteo) ───────────────────────────

def fetch_weather_and_aqi(lat: float, lon: float) -> dict[str, Any]:
    out: dict[str, Any] = {}
    try:
        params = urllib.parse.urlencode({
            "latitude": f"{lat:.5f}",
            "longitude": f"{lon:.5f}",
            "timezone": "auto",
            "forecast_days": 1,
            "current": (
                "temperature_2m,relative_humidity_2m,apparent_temperature,is_day,"
                "precipitation,weather_code,cloud_cover,surface_pressure,"
                "wind_speed_10m,wind_direction_10m"
            ),
            "daily": (
                "weather_code,temperature_2m_max,temperature_2m_min,"
                "precipitation_probability_max,sunrise,sunset,uv_index_max"
            ),
        })
        fc = _http_json(f"https://api.open-meteo.com/v1/forecast?{params}", timeout=8.0)
        cur = fc.get("current") or {}
        daily = fc.get("daily") or {}

        def _first(key: str, default: Any = None) -> Any:
            arr = daily.get(key)
            return arr[0] if isinstance(arr, list) and arr else default

        code = int(cur.get("weather_code", 0) or 0)
        cond_text, icon_key = _WMO_MAP.get(code, ("Clear", "clear"))
        is_day = bool(cur.get("is_day", 1))
        if icon_key == "clear" and not is_day:
            icon_key = "night"
        if icon_key == "partly_cloudy" and not is_day:
            icon_key = "night_cloudy"

        out = {
            "timezone": str(fc.get("timezone") or ""),
            "utc_offset_s": int(fc.get("utc_offset_seconds") or 0),
            "temp_c": round(float(cur.get("temperature_2m", 0.0)), 1) if cur.get("temperature_2m") is not None else None,
            "feels_c": round(float(cur.get("apparent_temperature", 0.0)), 1) if cur.get("apparent_temperature") is not None else None,
            "humidity_pct": int(round(float(cur["relative_humidity_2m"]))) if cur.get("relative_humidity_2m") is not None else None,
            "precip_mm": round(float(cur.get("precipitation") or 0.0), 1),
            "cloud_pct": int(round(float(cur["cloud_cover"]))) if cur.get("cloud_cover") is not None else None,
            "pressure_hpa": int(round(float(cur["surface_pressure"]))) if cur.get("surface_pressure") is not None else None,
            "wind_kmh": round(float(cur.get("wind_speed_10m") or 0.0), 1),
            "wind_dir": _compass(cur.get("wind_direction_10m")),
            "weather_code": code,
            "condition": cond_text,
            "icon": icon_key,
            "is_day": is_day,
            "max_c": round(float(_first("temperature_2m_max")), 1) if _first("temperature_2m_max") is not None else None,
            "min_c": round(float(_first("temperature_2m_min")), 1) if _first("temperature_2m_min") is not None else None,
            "rain_pct": int(round(float(_first("precipitation_probability_max")))) if _first("precipitation_probability_max") is not None else 0,
            "uv_max": round(float(_first("uv_index_max")), 1) if _first("uv_index_max") is not None else None,
            "sunrise": _fmt_hhmm(str(_first("sunrise") or "")),
            "sunset": _fmt_hhmm(str(_first("sunset") or "")),
        }
    except Exception:
        pass

    # Air Quality (best-effort)
    try:
        aq_params = urllib.parse.urlencode({
            "latitude": f"{lat:.5f}",
            "longitude": f"{lon:.5f}",
            "current": "us_aqi,pm2_5,pm10",
        })
        aq = _http_json(f"https://air-quality-api.open-meteo.com/v1/air-quality?{aq_params}", timeout=6.0)
        ac = aq.get("current") or {}
        aqi_val = int(round(float(ac["us_aqi"]))) if ac.get("us_aqi") is not None else None
        lbl, tone = _aqi_label(aqi_val)
        out["aqi"] = aqi_val
        out["aqi_label"] = lbl
        out["aqi_tone"] = tone
        out["pm25"] = round(float(ac["pm2_5"]), 1) if ac.get("pm2_5") is not None else None
        out["pm10"] = round(float(ac["pm10"]), 1) if ac.get("pm10") is not None else None
    except Exception:
        out.setdefault("aqi", None)
        out.setdefault("aqi_label", "--")
        out.setdefault("aqi_tone", "TEXT_DIM")
        out.setdefault("pm25", None)
        out.setdefault("pm10", None)

    return out


# ── Smart Advisory Generator ─────────────────────────────────────────────────

def build_advisory(snap: dict[str, Any]) -> str:
    w = snap.get("weather") or {}
    if not w:
        return ""
    rain = int(w.get("rain_pct") or 0)
    precip = float(w.get("precip_mm") or 0.0)
    temp = w.get("temp_c")
    uv = w.get("uv_max")
    aqi = w.get("aqi")
    if precip > 0.2:
        return "Raining right now — keep an umbrella handy."
    if rain >= 60:
        return f"High rain chance ({rain}%) today — carry an umbrella."
    if aqi is not None and aqi >= 150:
        return f"Poor air quality (AQI {aqi}) — limit outdoor exposure."
    if temp is not None and temp >= 38:
        return f"Extreme heat ({temp:.0f}°C) — stay hydrated indoors."
    if uv is not None and uv >= 8 and w.get("is_day"):
        return f"Very high UV ({uv:.0f}) — sun protection advised."
    if aqi is not None and aqi >= 101:
        return f"Moderate-high AQI ({aqi}) — sensitive folks take care."
    return ""


# ── Persistence, History & Subscribers ───────────────────────────────────────

def _load_cached_snapshot() -> dict[str, Any]:
    global _MEM_SNAPSHOT
    with _LOCK:
        if _MEM_SNAPSHOT:
            return dict(_MEM_SNAPSHOT)
    try:
        if _CACHE_FILE.is_file():
            data = json.loads(_CACHE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                with _LOCK:
                    _MEM_SNAPSHOT = data
                return dict(data)
    except Exception:
        pass
    return {}


def _save_snapshot(snap: dict[str, Any]) -> None:
    global _MEM_SNAPSHOT
    with _LOCK:
        _MEM_SNAPSHOT = dict(snap)
        cbs = list(_SUBSCRIBERS)
    try:
        _CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        _CACHE_FILE.write_text(json.dumps(snap, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass
    _record_history(snap)
    for cb in cbs:
        try:
            cb(dict(snap))
        except Exception:
            pass


def _record_history(snap: dict[str, Any]) -> None:
    lat = snap.get("lat")
    lon = snap.get("lon")
    if lat is None or lon is None:
        return
    try:
        hist = get_history()
        if hist:
            last = hist[-1]
            if (last.get("lat") is not None and last.get("lon") is not None
                    and haversine_km(float(last["lat"]), float(last["lon"]), float(lat), float(lon)) < _MOVE_THRESHOLD_KM):
                return
        hist.append({
            "ts": snap.get("updated_at") or time.strftime("%Y-%m-%d %H:%M:%S"),
            "lat": lat,
            "lon": lon,
            "label": snap.get("short_place") or snap.get("city") or "",
            "source": snap.get("source") or "",
            "accuracy_m": snap.get("accuracy_m"),
        })
        if len(hist) > _MAX_HISTORY:
            hist = hist[-_MAX_HISTORY:]
        _HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
        _HISTORY_FILE.write_text(json.dumps(hist, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def get_history(limit: int = 12) -> list[dict[str, Any]]:
    try:
        if _HISTORY_FILE.is_file():
            arr = json.loads(_HISTORY_FILE.read_text(encoding="utf-8"))
            if isinstance(arr, list):
                return arr[-max(1, limit):]
    except Exception:
        pass
    return []


def subscribe(cb: Callable[[dict[str, Any]], None]) -> None:
    with _LOCK:
        if cb not in _SUBSCRIBERS:
            _SUBSCRIBERS.append(cb)


def unsubscribe(cb: Callable[[dict[str, Any]], None]) -> None:
    with _LOCK:
        if cb in _SUBSCRIBERS:
            _SUBSCRIBERS.remove(cb)


# ── Core Resolution & Refresh API ────────────────────────────────────────────

def resolve_live_snapshot(use_windows: bool = True, include_weather: bool = True) -> dict[str, Any]:
    """Perform a full live precision-cascade resolve + reverse geocode + weather + AQI."""
    loc: dict[str, Any] | None = None
    pinned = get_pinned_location()

    if use_windows:
        win_loc = _fetch_windows_geolocation(timeout_s=9.5)
        if win_loc is not None:
            # Prefer Windows GPS/WiFi/Cell when reasonably accurate (<= 2 km)
            if win_loc["source"] in ("windows_gps", "windows_wifi", "windows_cellular") and (
                win_loc.get("accuracy_m") is None or float(win_loc["accuracy_m"]) <= 2000.0
            ):
                loc = win_loc
            elif not pinned:
                loc = win_loc

    if loc is None and pinned:
        loc = {
            "lat": pinned["lat"],
            "lon": pinned["lon"],
            "accuracy_m": 10.0,
            "altitude_m": None,
            "source": "pinned",
            "source_detail": "User-Pinned Exact Coordinates",
            "pinned_label": pinned.get("label") or "",
        }

    if loc is None:
        loc = _fetch_ip_location()

    if loc is None:
        cached = _load_cached_snapshot()
        if cached:
            cached["stale"] = True
            return cached
        return {
            "ok": False,
            "error": "Unable to determine location (Windows Location & IP unavailable).",
            "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "updated_hm": time.strftime("%H:%M"),
        }

    lat, lon = float(loc["lat"]), float(loc["lon"])
    geo = reverse_geocode(lat, lon)

    area = geo.get("area") or loc.get("pinned_label") or ""
    city = geo.get("city") or loc.get("city") or ""
    state = geo.get("state") or loc.get("state") or ""
    country = geo.get("country") or loc.get("country") or ""
    postcode = geo.get("postcode") or loc.get("postal") or ""
    address = geo.get("address") or ", ".join(p for p in (area, city, state, country) if p)

    if area and city and area.lower() != city.lower():
        short_place = f"{area}, {city}"
    else:
        short_place = city or area or state or country or format_coords(lat, lon, 3)

    weather = fetch_weather_and_aqi(lat, lon) if include_weather else {}
    now_ts = time.time()
    snap: dict[str, Any] = {
        "ok": True,
        "stale": False,
        "lat": round(lat, 6),
        "lon": round(lon, 6),
        "coords_text": format_coords(lat, lon, 4),
        "accuracy_m": loc.get("accuracy_m"),
        "altitude_m": loc.get("altitude_m"),
        "source": loc["source"],
        "source_detail": loc.get("source_detail") or loc["source"],
        "source_badge": _source_badge(loc["source"], loc.get("accuracy_m")),
        "area": area,
        "city": city,
        "district": geo.get("district") or "",
        "state": state,
        "country": country,
        "postcode": postcode,
        "address": address,
        "short_place": short_place,
        "region_line": ", ".join(p for p in (state, country) if p),
        "timezone": weather.get("timezone") or loc.get("timezone") or "",
        "weather": weather,
        "updated_ts": now_ts,
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "updated_hm": time.strftime("%H:%M"),
    }
    snap["advisory"] = build_advisory(snap)
    _save_snapshot(snap)
    return snap


def get_snapshot(refresh: bool = False, max_age_s: float = 300.0) -> dict[str, Any]:
    cached = _load_cached_snapshot()
    age = time.time() - float(cached.get("updated_ts") or 0.0) if cached else 1e9
    if refresh or not cached or not cached.get("ok") or age > max_age_s:
        if _REFRESH_LOCK.acquire(blocking=False):
            try:
                return resolve_live_snapshot()
            finally:
                _REFRESH_LOCK.release()
        # Another refresh is already running — return cached if available
        if cached:
            return cached
        with _REFRESH_LOCK:
            return _load_cached_snapshot() or resolve_live_snapshot()
    return cached


def refresh_async(on_done: Callable[[dict[str, Any]], None] | None = None) -> None:
    def _worker() -> None:
        if not _REFRESH_LOCK.acquire(blocking=False):
            return
        try:
            snap = resolve_live_snapshot()
        finally:
            _REFRESH_LOCK.release()
        if on_done is not None:
            try:
                on_done(snap)
            except Exception:
                pass

    threading.Thread(target=_worker, daemon=True, name="live-location-refresh").start()


def start_background_updates(interval_s: float = _REFRESH_INTERVAL_S) -> None:
    """Start periodic live location + weather updates (safe to call multiple times)."""
    global _BG_THREAD
    with _LOCK:
        if _BG_THREAD is not None and _BG_THREAD.is_alive():
            return
        _BG_STOP.clear()

        def _loop() -> None:
            # First run immediately so HUD populates right after launch
            try:
                if _REFRESH_LOCK.acquire(blocking=False):
                    try:
                        resolve_live_snapshot()
                    finally:
                        _REFRESH_LOCK.release()
            except Exception:
                pass
            while not _BG_STOP.wait(max(30.0, float(interval_s))):
                try:
                    if _REFRESH_LOCK.acquire(blocking=False):
                        try:
                            resolve_live_snapshot()
                        finally:
                            _REFRESH_LOCK.release()
                except Exception:
                    pass

        _BG_THREAD = threading.Thread(target=_loop, daemon=True, name="live-location-daemon")
        _BG_THREAD.start()


def stop_background_updates() -> None:
    _BG_STOP.set()


# ── Smart Context Helpers for Other Modules ──────────────────────────────────

def current_city() -> str:
    snap = _load_cached_snapshot()
    return str(snap.get("city") or snap.get("short_place") or "").strip()


def prompt_summary() -> str:
    """Compact live context line injected into core/owner_presence.py."""
    snap = _load_cached_snapshot()
    if not snap or not snap.get("ok"):
        return ""
    place = snap.get("short_place") or snap.get("city") or "Unknown"
    acc = snap.get("source_badge") or ""
    w = snap.get("weather") or {}
    parts = [f"Location: {place} ({acc})"]
    if w.get("temp_c") is not None:
        parts.append(
            f"Weather: {w['temp_c']:.0f}°C (feels {w.get('feels_c', w['temp_c']):.0f}°C), "
            f"{w.get('condition', '')}, humidity {w.get('humidity_pct', '--')}%, "
            f"wind {w.get('wind_kmh', '--')} km/h {w.get('wind_dir', '')}, rain {w.get('rain_pct', 0)}%"
        )
    if w.get("aqi") is not None:
        parts.append(f"AQI {w['aqi']} ({w.get('aqi_label', '')})")
    if w.get("sunrise") and w.get("sunset"):
        parts.append(f"Sun {w['sunrise']}-{w['sunset']}")
    if snap.get("advisory"):
        parts.append(f"Advisory: {snap['advisory']}")
    parts.append(f"Local time: {time.strftime('%H:%M')}")
    return " | ".join(parts)


def format_detail_report(snap: dict[str, Any] | None = None) -> str:
    s = snap if snap is not None else _load_cached_snapshot()
    if not s or not s.get("ok"):
        return "Live location unavailable right now. Check Windows Location permissions or pin your coordinates."
    w = s.get("weather") or {}
    lines = [
        f"Place: {s.get('short_place', '--')}",
        f"Region: {s.get('region_line', '--')}" + (f"  ({s['postcode']})" if s.get("postcode") else ""),
        f"Address: {s.get('address', '--')}",
        f"Coordinates: {s.get('coords_text', '--')}  [{s.get('lat')}, {s.get('lon')}]",
        f"Source: {s.get('source_detail', s.get('source', '--'))} ({s.get('source_badge', '--')})",
    ]
    if s.get("altitude_m") is not None:
        lines.append(f"Altitude: {s['altitude_m']} m")
    if s.get("timezone"):
        lines.append(f"Timezone: {s['timezone']}")
    lines.append(f"Updated: {s.get('updated_at', '--')}")
    if w:
        lines += [
            "",
            "LIVE WEATHER & AIR QUALITY",
            f"Condition: {w.get('condition', '--')}  |  Now: {w.get('temp_c', '--')}°C (Feels {w.get('feels_c', '--')}°C)",
            f"Today Range: {w.get('min_c', '--')}°C .. {w.get('max_c', '--')}°C  |  Rain Chance: {w.get('rain_pct', 0)}% ({w.get('precip_mm', 0)} mm now)",
            f"Humidity: {w.get('humidity_pct', '--')}%  |  Cloud Cover: {w.get('cloud_pct', '--')}%  |  Pressure: {w.get('pressure_hpa', '--')} hPa",
            f"Wind: {w.get('wind_kmh', '--')} km/h {w.get('wind_dir', '')}  |  UV Max: {w.get('uv_max', '--')}",
            f"Sunrise: {w.get('sunrise', '--')}  |  Sunset: {w.get('sunset', '--')}",
            f"Air Quality: AQI {w.get('aqi', '--')} ({w.get('aqi_label', '--')})  |  PM2.5: {w.get('pm25', '--')}  |  PM10: {w.get('pm10', '--')}",
        ]
    if s.get("advisory"):
        lines += ["", f"Advisory: {s['advisory']}"]
    return "\n".join(lines)
