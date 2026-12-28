from __future__ import annotations

import json
import pytest

from core import fast_commands, live_location as ll, owner_presence
from plugins import live_location as ll_plugin


def _isolate(monkeypatch, tmp_path):
    monkeypatch.setattr(ll, "_CACHE_FILE", tmp_path / "live_location.json")
    monkeypatch.setattr(ll, "_HISTORY_FILE", tmp_path / "location_history.json")
    monkeypatch.setattr(ll, "_GEOCODE_CACHE_FILE", tmp_path / "geocode_cache.json")
    monkeypatch.setattr(ll, "_MEM_SNAPSHOT", {})
    monkeypatch.setattr(ll, "_SUBSCRIBERS", [])


def test_haversine_format_and_advisory():
    km = ll.haversine_km(23.1374, 72.5363, 23.0225, 72.5714)
    assert 12.0 < km < 14.5
    assert "N" in ll.format_coords(23.1374, 72.5363)
    assert "E" in ll.format_coords(23.1374, 72.5363)

    assert "umbrella" in ll.build_advisory({"weather": {"rain_pct": 80, "precip_mm": 0}}).lower()
    assert "aqi" in ll.build_advisory({"weather": {"rain_pct": 0, "aqi": 180}}).lower()
    assert "heat" in ll.build_advisory({"weather": {"rain_pct": 0, "temp_c": 41}}).lower()


def test_precision_cascade_prefers_windows_over_pinned_and_ip(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    monkeypatch.setattr(ll, "get_pinned_location", lambda: {"lat": 10.0, "lon": 20.0, "label": "Home"})
    monkeypatch.setattr(ll, "_fetch_windows_geolocation", lambda timeout_s=9.5: {
        "lat": 23.137415, "lon": 72.536261, "accuracy_m": 81.0,
        "altitude_m": 55.0, "source": "windows_wifi", "source_detail": "WiFi",
    })
    monkeypatch.setattr(ll, "reverse_geocode", lambda lat, lon: {
        "area": "Chandkheda", "city": "Ahmedabad", "district": "Ahmedabad",
        "state": "Gujarat", "country": "India", "postcode": "382424",
        "address": "Chandkheda, Ahmedabad, Gujarat, India",
    })
    monkeypatch.setattr(ll, "fetch_weather_and_aqi", lambda lat, lon: {
        "timezone": "Asia/Kolkata", "temp_c": 26.0, "feels_c": 27.0,
        "humidity_pct": 44, "wind_kmh": 11.0, "wind_dir": "NW",
        "condition": "Clear Sky", "icon": "clear", "is_day": True,
        "max_c": 31.0, "min_c": 16.0, "rain_pct": 5, "precip_mm": 0.0,
        "uv_max": 6.5, "sunrise": "07:18", "sunset": "18:01",
        "aqi": 48, "aqi_label": "GOOD", "aqi_tone": "GREEN",
        "pm25": 11.2, "pm10": 24.0,
    })

    snap = ll.resolve_live_snapshot(use_windows=True, include_weather=True)
    assert snap["ok"] is True
    assert snap["source"] == "windows_wifi"
    assert snap["source_badge"] == "WIFI ±81M"
    assert snap["short_place"] == "Chandkheda, Ahmedabad"
    assert ll.current_city() == "Ahmedabad"
    assert "Chandkheda, Ahmedabad" in ll.prompt_summary()
    assert "LIVE LOCATION & WEATHER" in owner_presence.owner_prompt_block("Ayush")


def test_ip_fallback_when_windows_unavailable(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    monkeypatch.setattr(ll, "get_pinned_location", lambda: {})
    monkeypatch.setattr(ll, "_fetch_windows_geolocation", lambda timeout_s=9.5: None)
    monkeypatch.setattr(ll, "_fetch_ip_location", lambda: {
        "lat": 23.0225, "lon": 72.5714, "accuracy_m": 8000.0,
        "altitude_m": None, "source": "ip_fallback",
        "source_detail": "IP Geolocation (ipwho.is)",
        "city": "Ahmedabad", "state": "Gujarat", "country": "India", "postal": "380001",
    })
    monkeypatch.setattr(ll, "reverse_geocode", lambda lat, lon: {
        "area": "", "city": "Ahmedabad", "district": "",
        "state": "Gujarat", "country": "India", "postcode": "380001",
        "address": "Ahmedabad, Gujarat, India",
    })
    snap = ll.resolve_live_snapshot(use_windows=True, include_weather=False)
    assert snap["ok"] is True
    assert snap["source"] == "ip_fallback"
    assert "IP" in snap["source_badge"]


def test_plugin_fast_commands_and_distance(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    snap = {
        "ok": True, "lat": 23.1374, "lon": 72.5363, "coords_text": "23.1374°N  72.5363°E",
        "accuracy_m": 81.0, "source": "windows_wifi", "source_badge": "WIFI ±81M",
        "short_place": "Chandkheda, Ahmedabad", "city": "Ahmedabad",
        "region_line": "Gujarat, India", "address": "Chandkheda, Ahmedabad, Gujarat, India",
        "weather": {
            "temp_c": 26.0, "feels_c": 27.0, "condition": "Clear Sky",
            "max_c": 31.0, "min_c": 16.0, "humidity_pct": 44, "wind_kmh": 11.0,
            "wind_dir": "NW", "rain_pct": 5, "aqi": 48, "aqi_label": "GOOD",
        },
        "advisory": "", "updated_at": "2026-12-26 06:25:00",
    }
    monkeypatch.setattr(ll, "get_snapshot", lambda refresh=False: snap)
    res = ll_plugin.run({"action": "current"})
    assert "Chandkheda, Ahmedabad" in res
    assert "81 meters" in res

    d_res = ll_plugin.run({"action": "distance", "lat": 23.0225, "lon": 72.5714, "place": "SG Highway"})
    assert "km" in d_res

    assert fast_commands.match_fast_command("meri location") == ("live_location", {"action": "current"})
    assert fast_commands.match_fast_command("mausam kaisa hai") == ("live_location", {"action": "weather"})
    assert fast_commands.match_fast_command("refresh location") == ("live_location", {"action": "refresh"})
