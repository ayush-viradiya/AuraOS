"""
plugins/live_location.py — Live High-Accuracy Location, Hyper-Local Weather,
Air Quality, Distance & Smart Pinning Plugin.
"""
from __future__ import annotations

from core import live_location as ll
from core import location_sense as ls
from core import outcome

PLUGIN = {
    "name": "live_location",
    "description": (
        "Get the owner's live high-accuracy location (Windows GPS/Wi-Fi hardware location, "
        "user-pinned exact coordinates, or honest IP fallback), exact coordinates, address, "
        "hyper-local weather, AQI, sunrise/sunset, movement history, distance to any place, "
        "saved Geo-Zones (Home/Work/College), travel/open-Wi-Fi security guard, and "
        "location-aware arrive/leave reminders. Actions: current, status, refresh, weather, "
        "pin, unpin, distance, history, save_zone, zones, remove_zone, remind, reminders, guard."
    ),
    "tier": "core",
    "brief": "Live GPS/Wi-Fi location, weather, AQI, geo-zones, travel guard & reminders.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": (
                    "One of: current, status, refresh, weather, pin, unpin, distance, history, "
                    "save_zone, zones, remove_zone, remind, reminders, guard"
                ),
            },
            "lat": {"type": "NUMBER", "description": "Latitude (for pin, distance, or save_zone)."},
            "lon": {"type": "NUMBER", "description": "Longitude (for pin, distance, or save_zone)."},
            "label": {"type": "STRING", "description": "Optional name for pinned location."},
            "place": {"type": "STRING", "description": "Destination place name (for action='distance')."},
            "name": {"type": "STRING", "description": "Geo-zone name (for save_zone/remove_zone, e.g. Home, College)."},
            "kind": {"type": "STRING", "description": "Zone type: home, work, college, safe, custom."},
            "radius_m": {"type": "NUMBER", "description": "Geo-zone radius in meters (default 250)."},
            "text": {"type": "STRING", "description": "Reminder message (for action='remind')."},
            "trigger": {"type": "STRING", "description": "Reminder trigger: arrive or leave."},
            "zone": {"type": "STRING", "description": "Target zone name for reminder (default Home)."},
        },
        "required": ["action"],
    },
}


def _push_ui(player, snap: dict) -> None:
    if player is not None and snap.get("ok"):
        fn = getattr(player, "update_location", None)
        if callable(fn):
            try:
                fn(snap)
            except Exception:
                pass


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "current").strip().lower()

        if action in ("current", "status", "refresh"):
            snap = ll.get_snapshot(refresh=(action == "refresh"))
            if not snap.get("ok"):
                return outcome.failed("live_location", snap.get("error") or "location unavailable")
            _push_ui(player, snap)
            report = ll.format_detail_report(snap)
            if player is not None:
                try:
                    player.show_content("LIVE LOCATION & WEATHER", report)
                except Exception:
                    pass
            w = snap.get("weather") or {}
            acc = snap.get("accuracy_m")
            acc_txt = f"within {int(round(acc))} meters" if acc and acc < 1000 else (f"within {acc/1000:.1f} km" if acc else "unknown accuracy")
            temp_txt = f" It's {w['temp_c']:.0f}°C and {w.get('condition', '').lower()}." if w.get("temp_c") is not None else ""
            adv = f" {snap['advisory']}" if snap.get("advisory") else ""
            return (
                f"You're at {snap.get('short_place', 'an unknown location')} "
                f"({snap.get('source_badge', '')}, {acc_txt}).{temp_txt}{adv}"
            )

        if action == "weather":
            snap = ll.get_snapshot(refresh=False)
            if not snap.get("ok"):
                return outcome.failed("live_location", snap.get("error") or "location unavailable")
            _push_ui(player, snap)
            w = snap.get("weather") or {}
            if not w:
                return outcome.failed("live_location", "weather data unavailable right now")
            if player is not None:
                try:
                    player.show_content("LOCAL WEATHER & AQI", ll.format_detail_report(snap))
                except Exception:
                    pass
            adv = f" {snap['advisory']}" if snap.get("advisory") else ""
            return (
                f"At {snap.get('short_place')}: {w.get('temp_c', '--')}°C (feels {w.get('feels_c', '--')}°C), "
                f"{w.get('condition', '')}. High {w.get('max_c', '--')}°, low {w.get('min_c', '--')}°, "
                f"humidity {w.get('humidity_pct', '--')}%, wind {w.get('wind_kmh', '--')} km/h {w.get('wind_dir', '')}, "
                f"rain chance {w.get('rain_pct', 0)}%, AQI {w.get('aqi', '--')} ({w.get('aqi_label', '--')}).{adv}"
            )

        if action == "pin":
            if params.get("lat") is None or params.get("lon") is None:
                return outcome.failed("live_location", "provide both lat and lon to pin exact location")
            lat = float(params["lat"])
            lon = float(params["lon"])
            if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
                return outcome.failed("live_location", "latitude/longitude out of valid range")
            label = str(params.get("label") or "").strip()
            ll.set_pinned_location(lat, lon, label=label)
            snap = ll.resolve_live_snapshot(use_windows=False)
            _push_ui(player, snap)
            return outcome.done("live_location", action="pin", lat=lat, lon=lon, place=snap.get("short_place", ""))

        if action == "unpin":
            ll.clear_pinned_location()
            snap = ll.resolve_live_snapshot(use_windows=True)
            _push_ui(player, snap)
            return outcome.done("live_location", action="unpin", source=snap.get("source", ""), place=snap.get("short_place", ""))

        if action == "distance":
            snap = ll.get_snapshot(refresh=False)
            if not snap.get("ok"):
                return outcome.failed("live_location", "current location unavailable")
            dest_name = str(params.get("place") or "").strip()
            if params.get("lat") is not None and params.get("lon") is not None:
                d_lat, d_lon = float(params["lat"]), float(params["lon"])
                dest_name = dest_name or ll.format_coords(d_lat, d_lon, 3)
            elif dest_name:
                found = ll.forward_geocode(dest_name)
                if not found:
                    return outcome.failed("live_location", f"could not locate '{dest_name}'")
                d_lat, d_lon = found["lat"], found["lon"]
                dest_name = found["name"].split(",")[0].strip() or dest_name
            else:
                return outcome.failed("live_location", "provide a place name or lat/lon destination")
            km = ll.haversine_km(float(snap["lat"]), float(snap["lon"]), d_lat, d_lon)
            return (
                f"{dest_name} is {km:.1f} km straight-line from {snap.get('short_place', 'your location')}."
                if km >= 1.0
                else f"{dest_name} is {int(round(km * 1000))} meters from {snap.get('short_place', 'your location')}."
            )

        if action == "history":
            hist = ll.get_history(12)
            if not hist:
                return "No location movement history recorded yet."
            lines = [f"- {h.get('ts', '')} | {h.get('label', '')} ({h.get('source', '')})" for h in reversed(hist)]
            if player is not None:
                try:
                    player.show_content(f"Location History ({len(hist)})", "\n".join(lines))
                except Exception:
                    pass
            return f"Loaded {len(hist)} recent location check-in(s). Latest: {hist[-1].get('label', '')}."

        if action == "save_zone":
            z_name = str(params.get("name") or params.get("label") or "Home").strip()
            z = ls.save_zone(
                z_name,
                lat=params.get("lat"),
                lon=params.get("lon"),
                radius_m=float(params.get("radius_m") or 250.0),
                kind=str(params.get("kind") or ("home" if z_name.lower() == "home" else "safe")),
            )
            return (
                f"Saved geo-zone '{z['name']}' ({z['kind']}, radius {int(z['radius_m'])}m)"
                + (f" with trusted Wi-Fi '{z['trusted_ssid']}'." if z.get("trusted_ssid") else ".")
            )

        if action == "zones":
            zones = ls.list_zones()
            if not zones:
                return "No geo-zones saved yet. Say 'save home' to mark your current location."
            snap = ll.get_snapshot(refresh=False)
            lines = []
            for z in zones:
                dist = ""
                if snap.get("ok") and snap.get("lat") is not None:
                    km = ll.haversine_km(float(snap["lat"]), float(snap["lon"]), float(z["lat"]), float(z["lon"]))
                    dist = f" — {int(round(km * 1000))}m away" if km < 1.0 else f" — {km:.1f} km away"
                lines.append(f"- {z['name']} ({z['kind']}, r={int(z['radius_m'])}m){dist}")
            if player is not None:
                try:
                    player.show_content(f"Saved Geo-Zones ({len(zones)})", "\n".join(lines))
                except Exception:
                    pass
            return f"{len(zones)} geo-zone(s) saved: " + ", ".join(z["name"] for z in zones) + "."

        if action == "remove_zone":
            z_name = str(params.get("name") or "").strip()
            if not z_name:
                return outcome.failed("live_location", "specify zone name to remove")
            ok = ls.remove_zone(z_name)
            return outcome.done("live_location", action="remove_zone", removed=ok, name=z_name)

        if action == "remind":
            msg = str(params.get("text") or "").strip()
            if not msg:
                return outcome.failed("live_location", "provide reminder text")
            item = ls.add_reminder(
                msg,
                trigger=str(params.get("trigger") or "arrive"),
                zone=str(params.get("zone") or params.get("name") or "Home"),
            )
            return f"Set geo-reminder: '{item['text']}' when you {item['trigger']} {item['zone'].title()}."

        if action == "reminders":
            items = ls.list_reminders()
            if not items:
                return "No pending location reminders."
            lines = [f"- [{r['trigger'].upper()} {r['zone'].title()}] {r['text']}" for r in items]
            if player is not None:
                try:
                    player.show_content(f"Location Reminders ({len(items)})", "\n".join(lines))
                except Exception:
                    pass
            return f"{len(items)} pending location reminder(s)."

        if action == "guard":
            g = ls.assess_guard()
            if not g.get("ok"):
                return outcome.failed("live_location", g.get("reason") or "location unavailable")
            active = g["active_zone"]
            wifi = g["wifi"]
            lines = [
                f"Risk Level: {g['risk_level']}",
                f"Place: {g['place']}",
                f"Active Zone: {active['name']} ({int(round(g['active_dist_m'] or 0))}m inside)" if active else "Active Zone: Outside saved zones",
                f"Distance to Home: {g['home_km']:.1f} km" if g.get("home_km") is not None else "Distance to Home: no zone saved",
                f"Wi-Fi: {wifi.get('ssid') or 'Ethernet/Disconnected'} ({wifi.get('auth') or '--'})",
                f"Pending Geo-Reminders: {g['pending_reminders']}",
            ]
            if g["risk_notes"]:
                lines += ["", "Alerts:", *[f"  - {n}" for n in g["risk_notes"]]]
            if player is not None:
                try:
                    player.show_content("Location & Network Guard", "\n".join(lines))
                except Exception:
                    pass
            return (
                f"Location Guard status: {g['risk_level']}. "
                + (f"Inside {active['name']}." if active else "Outside saved zones.")
                + (f" {' '.join(g['risk_notes'])}" if g["risk_notes"] else "")
            )

        return outcome.failed("live_location", f"unknown action '{action}'")
    except Exception as exc:
        return outcome.failed("live_location", f"location error: {exc}")
