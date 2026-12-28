"""
core/location_sense.py — Smart Geo-Zones, Arrival/Departure Triggers,
Travel/New-City Intrusion Guard, Public Wi-Fi Hardening & Location Reminders.

Powered by `core/live_location.py` (Windows GPS/Wi-Fi hardware location).
Pure Python + stdlib (+ optional Windows netsh for Wi-Fi auth inspection).
"""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from core import live_location as ll

_BASE_DIR = Path(__file__).resolve().parent.parent
_ZONES_FILE = _BASE_DIR / "memory" / "geo_zones.json"
_REMINDERS_FILE = _BASE_DIR / "memory" / "location_reminders.json"
_STATE_FILE = _BASE_DIR / "memory" / "location_sense_state.json"

_LOCK = threading.RLock()
_ALERT_CALLBACKS: list[Callable[[dict[str, Any]], None]] = []

_TRAVEL_THRESHOLD_KM = 50.0
_TRAVEL_ALERT_COOLDOWN_S = 6 * 3600.0
_WIN_HIDE = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}


# ── JSON Helpers ─────────────────────────────────────────────────────────────

def _read_json(path: Path, default: Any) -> Any:
    try:
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return default


def _write_json(path: Path, data: Any) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


# ── Alert Listener Subscription ──────────────────────────────────────────────

def subscribe_alerts(cb: Callable[[dict[str, Any]], None]) -> None:
    with _LOCK:
        if cb not in _ALERT_CALLBACKS:
            _ALERT_CALLBACKS.append(cb)


def _emit_alert(event: dict[str, Any]) -> None:
    with _LOCK:
        cbs = list(_ALERT_CALLBACKS)
    for cb in cbs:
        try:
            cb(dict(event))
        except Exception:
            pass


# ── Geo-Zones (Home / Work / College / Safe / Custom) ────────────────────────

def list_zones() -> list[dict[str, Any]]:
    with _LOCK:
        arr = _read_json(_ZONES_FILE, [])
        return arr if isinstance(arr, list) else []


def save_zone(
    name: str,
    lat: float | None = None,
    lon: float | None = None,
    *,
    radius_m: float = 250.0,
    kind: str = "safe",
    trusted_ssid: str = "",
) -> dict[str, Any]:
    clean_name = " ".join(str(name or "").split())[:60]
    if not clean_name:
        raise ValueError("zone name is required")
    if lat is None or lon is None:
        snap = ll._load_cached_snapshot()
        if not snap.get("ok") or snap.get("lat") is None or snap.get("lon") is None:
            raise RuntimeError("live location unavailable — pass lat/lon explicitly")
        lat, lon = float(snap["lat"]), float(snap["lon"])
    lat_f, lon_f = float(lat), float(lon)
    if not (-90.0 <= lat_f <= 90.0 and -180.0 <= lon_f <= 180.0):
        raise ValueError("latitude/longitude out of range")
    rad = max(50.0, min(5000.0, float(radius_m or 250.0)))
    k = str(kind or "safe").strip().lower()
    if k not in ("home", "work", "college", "safe", "custom"):
        k = "custom"
    if not trusted_ssid:
        w_info = inspect_wifi_security()
        if w_info.get("ssid") and not w_info.get("is_open"):
            trusted_ssid = str(w_info["ssid"])

    zone = {
        "id": clean_name.lower().replace(" ", "_"),
        "name": clean_name,
        "kind": k,
        "lat": round(lat_f, 6),
        "lon": round(lon_f, 6),
        "radius_m": round(rad, 1),
        "trusted_ssid": trusted_ssid[:80],
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    with _LOCK:
        zones = [z for z in list_zones() if str(z.get("id")) != zone["id"]]
        zones.append(zone)
        _write_json(_ZONES_FILE, zones)
    return zone


def remove_zone(name: str) -> bool:
    key = str(name or "").strip().lower().replace(" ", "_")
    with _LOCK:
        zones = list_zones()
        kept = [z for z in zones if str(z.get("id")) != key and str(z.get("name", "")).lower() != str(name).strip().lower()]
        if len(kept) == len(zones):
            return False
        _write_json(_ZONES_FILE, kept)
        return True


def evaluate_position(lat: float, lon: float) -> dict[str, Any]:
    """Compare (lat, lon) against all saved zones; returns active zone & nearest info."""
    zones = list_zones()
    if not zones:
        return {"active_zone": None, "nearest_zone": None, "nearest_km": None, "home_km": None}

    ranked: list[tuple[float, dict[str, Any]]] = []
    home_km: float | None = None
    for z in zones:
        km = ll.haversine_km(lat, lon, float(z["lat"]), float(z["lon"]))
        ranked.append((km, z))
        if str(z.get("kind")) == "home" and (home_km is None or km < home_km):
            home_km = km

    ranked.sort(key=lambda item: item[0])
    nearest_km, nearest_z = ranked[0]
    inside = [
        (km, z) for km, z in ranked
        if (km * 1000.0) <= float(z.get("radius_m", 250.0))
    ]
    active = inside[0][1] if inside else None
    active_dist_m = round(inside[0][0] * 1000.0, 1) if inside else None
    if home_km is None:
        home_km = nearest_km
    return {
        "active_zone": active,
        "active_dist_m": active_dist_m,
        "nearest_zone": nearest_z,
        "nearest_km": round(nearest_km, 3),
        "home_km": round(home_km, 3),
    }


# ── Wi-Fi Security Inspection (Windows netsh) ────────────────────────────────

def inspect_wifi_security() -> dict[str, Any]:
    """Inspect active Wi-Fi SSID & authentication without extra dependencies."""
    if sys.platform != "win32":
        return {"connected": False, "ssid": "", "auth": "", "is_open": False}
    try:
        proc = subprocess.run(
            ["netsh", "wlan", "show", "interfaces"],
            capture_output=True,
            text=True,
            timeout=4.0,
            **_WIN_HIDE,
        )
        if proc.returncode != 0 or not proc.stdout:
            return {"connected": False, "ssid": "", "auth": "", "is_open": False}
        ssid = ""
        auth = ""
        state = ""
        for raw in proc.stdout.splitlines():
            line = raw.strip()
            low = line.lower()
            if low.startswith("state") and ":" in line:
                state = line.split(":", 1)[1].strip().lower()
            elif low.startswith("ssid") and not low.startswith("bssid") and ":" in line:
                ssid = line.split(":", 1)[1].strip()
            elif low.startswith("authentication") and ":" in line:
                auth = line.split(":", 1)[1].strip()
        connected = (state == "connected" and bool(ssid))
        auth_low = auth.lower()
        is_open = connected and ("open" in auth_low or "none" in auth_low or not auth_low)
        return {
            "connected": connected,
            "ssid": ssid,
            "auth": auth,
            "is_open": is_open,
        }
    except Exception:
        return {"connected": False, "ssid": "", "auth": "", "is_open": False}


# ── Location-Aware Reminders ─────────────────────────────────────────────────

def add_reminder(text: str, trigger: str = "arrive", zone: str = "home") -> dict[str, Any]:
    msg = " ".join(str(text or "").split())[:220]
    if not msg:
        raise ValueError("reminder text is required")
    trig = str(trigger or "arrive").strip().lower()
    if trig not in ("arrive", "leave"):
        raise ValueError("trigger must be 'arrive' or 'leave'")
    z_clean = str(zone or "home").strip().lower()
    item = {
        "id": uuid.uuid4().hex[:8],
        "text": msg,
        "trigger": trig,
        "zone": z_clean,
        "done": False,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "fired_at": "",
    }
    with _LOCK:
        items = _read_json(_REMINDERS_FILE, [])
        if not isinstance(items, list):
            items = []
        items.append(item)
        _write_json(_REMINDERS_FILE, items[-50:])
    return item


def list_reminders(*, include_done: bool = False) -> list[dict[str, Any]]:
    with _LOCK:
        items = _read_json(_REMINDERS_FILE, [])
        if not isinstance(items, list):
            return []
        return items if include_done else [r for r in items if not r.get("done")]


def clear_reminders() -> int:
    with _LOCK:
        items = _read_json(_REMINDERS_FILE, [])
        n = len(items) if isinstance(items, list) else 0
        _write_json(_REMINDERS_FILE, [])
        return n


def _match_and_fire_reminders(trigger: str, zone_name: str, zone_id: str) -> list[dict[str, Any]]:
    fired: list[dict[str, Any]] = []
    targets = {zone_name.strip().lower(), zone_id.strip().lower()}
    with _LOCK:
        items = _read_json(_REMINDERS_FILE, [])
        if not isinstance(items, list):
            return []
        changed = False
        now_str = time.strftime("%Y-%m-%d %H:%M:%S")
        for r in items:
            if r.get("done"):
                continue
            if str(r.get("trigger")) == trigger and str(r.get("zone", "")).strip().lower() in targets:
                r["done"] = True
                r["fired_at"] = now_str
                fired.append(dict(r))
                changed = True
        if changed:
            _write_json(_REMINDERS_FILE, items)
    return fired


# ── Unified Guard Evaluation (Called on Every Live Location Update) ──────────

def assess_guard(snap: dict[str, Any] | None = None) -> dict[str, Any]:
    s = snap if snap is not None else ll._load_cached_snapshot()
    if not s or not s.get("ok") or s.get("lat") is None or s.get("lon") is None:
        return {"ok": False, "reason": "live location unavailable"}

    pos = evaluate_position(float(s["lat"]), float(s["lon"]))
    active = pos["active_zone"]
    home_km = pos["home_km"]
    wifi = inspect_wifi_security()

    trusted_ssids = {str(z.get("trusted_ssid") or "").strip().lower() for z in list_zones() if z.get("trusted_ssid")}
    wifi_untrusted = bool(
        wifi.get("connected")
        and (wifi.get("is_open") or (active is None and wifi.get("ssid", "").lower() not in trusted_ssids))
    )
    travel_alert = bool(home_km is not None and float(home_km) >= _TRAVEL_THRESHOLD_KM)

    risk_notes: list[str] = []
    if travel_alert:
        risk_notes.append(f"Travel detected: {home_km:.1f} km from Home/primary zone.")
    if wifi.get("is_open"):
        risk_notes.append(f"Open/unencrypted Wi-Fi detected ({wifi.get('ssid')}).")
    elif wifi_untrusted:
        risk_notes.append(f"Outside saved zones on unfamiliar Wi-Fi ({wifi.get('ssid')}).")

    risk_level = "HIGH" if (travel_alert or wifi.get("is_open")) else ("ELEVATED" if wifi_untrusted else "SAFE")
    return {
        "ok": True,
        "place": s.get("short_place") or s.get("city") or "",
        "active_zone": active,
        "active_dist_m": pos.get("active_dist_m"),
        "nearest_zone": pos.get("nearest_zone"),
        "home_km": home_km,
        "wifi": wifi,
        "wifi_untrusted": wifi_untrusted,
        "travel_alert": travel_alert,
        "risk_level": risk_level,
        "risk_notes": risk_notes,
        "pending_reminders": len(list_reminders()),
    }


def on_location_update(snap: dict[str, Any]) -> list[dict[str, Any]]:
    """Evaluate zone transitions, travel guard, Wi-Fi hardening & geo-reminders."""
    if not snap or not snap.get("ok") or snap.get("lat") is None or snap.get("lon") is None:
        return []

    guard = assess_guard(snap)
    if not guard.get("ok"):
        return []

    active = guard["active_zone"]
    cur_zone_id = str(active["id"]) if active else ""
    cur_zone_name = str(active["name"]) if active else ""
    events: list[dict[str, Any]] = []

    with _LOCK:
        st = _read_json(_STATE_FILE, {})
        if not isinstance(st, dict):
            st = {}
        prev_zone_id = str(st.get("last_zone_id") or "")
        prev_zone_name = str(st.get("last_zone_name") or "")
        last_travel_ts = float(st.get("last_travel_alert_ts") or 0.0)
        initialized = bool(st.get("initialized"))

        if initialized and cur_zone_id != prev_zone_id:
            if prev_zone_id:
                rem_out = _match_and_fire_reminders("leave", prev_zone_name, prev_zone_id)
                adv = str(snap.get("advisory") or "")
                msg = f"Left {prev_zone_name}."
                if adv:
                    msg += f" {adv}"
                ev = {"type": "zone_leave", "zone": prev_zone_name, "message": msg, "reminders": rem_out}
                events.append(ev)
                for r in rem_out:
                    events.append({"type": "geo_reminder", "zone": prev_zone_name, "message": f"Reminder ({prev_zone_name}): {r['text']}"})
            if cur_zone_id:
                rem_in = _match_and_fire_reminders("arrive", cur_zone_name, cur_zone_id)
                ev = {"type": "zone_arrive", "zone": cur_zone_name, "message": f"Arrived at {cur_zone_name}.", "reminders": rem_in}
                events.append(ev)
                for r in rem_in:
                    events.append({"type": "geo_reminder", "zone": cur_zone_name, "message": f"Reminder ({cur_zone_name}): {r['text']}"})

        now_ts = time.time()
        if guard["travel_alert"] and (now_ts - last_travel_ts) >= _TRAVEL_ALERT_COOLDOWN_S:
            st["last_travel_alert_ts"] = now_ts
            events.append({
                "type": "travel_alert",
                "zone": guard["place"],
                "message": f"TRAVEL ALERT: Laptop is {guard['home_km']:.1f} km from Home ({guard['place']}).",
            })

        if guard["wifi"].get("is_open") and st.get("last_open_wifi") != guard["wifi"].get("ssid"):
            st["last_open_wifi"] = guard["wifi"].get("ssid")
            events.append({
                "type": "open_wifi_alert",
                "zone": guard["place"],
                "message": f"SECURITY: Connected to open Wi-Fi '{guard['wifi'].get('ssid')}' — avoid sensitive logins.",
            })
        elif not guard["wifi"].get("is_open"):
            st["last_open_wifi"] = ""

        st["initialized"] = True
        st["last_zone_id"] = cur_zone_id
        st["last_zone_name"] = cur_zone_name
        st["last_risk_level"] = guard["risk_level"]
        st["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        _write_json(_STATE_FILE, st)

    for ev in events:
        _emit_alert(ev)
    return events


def prompt_summary() -> str:
    """Compact one-line context summary for core/owner_presence.py."""
    zones = list_zones()
    pending = len(list_reminders())
    snap = ll._load_cached_snapshot()
    if not snap.get("ok") or snap.get("lat") is None:
        return ""
    if not zones and pending == 0:
        return ""
    guard = assess_guard(snap)
    if not guard.get("ok"):
        return ""
    active = guard["active_zone"]
    if active:
        z_txt = f"Zone: {active['name']} ({int(round(guard['active_dist_m'] or 0))}m inside)"
    elif guard["home_km"] is not None:
        z_txt = f"Zone: AWAY ({guard['home_km']:.1f} km from Home)"
    else:
        z_txt = "Zone: unmapped"
    parts = [z_txt, f"Guard: {guard['risk_level']}"]
    if pending:
        parts.append(f"Geo-reminders: {pending}")
    if guard["risk_notes"]:
        parts.append("; ".join(guard["risk_notes"][:2]))
    return " | ".join(parts)
