from __future__ import annotations

from core import fast_commands, live_location as ll, location_sense as ls, owner_presence
from plugins import live_location as ll_plugin


def _isolate(monkeypatch, tmp_path):
    monkeypatch.setattr(ls, "_ZONES_FILE", tmp_path / "geo_zones.json")
    monkeypatch.setattr(ls, "_REMINDERS_FILE", tmp_path / "location_reminders.json")
    monkeypatch.setattr(ls, "_STATE_FILE", tmp_path / "location_sense_state.json")
    monkeypatch.setattr(ls, "_ALERT_CALLBACKS", [])
    monkeypatch.setattr(ls, "inspect_wifi_security", lambda: {"connected": True, "ssid": "HomeWiFi", "auth": "WPA2-Personal", "is_open": False})


def test_geo_zones_arrive_leave_and_reminders(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    alerts = []
    ls.subscribe_alerts(lambda ev: alerts.append(ev))

    ls.save_zone("Home", lat=23.1374, lon=72.5362, radius_m=250.0, kind="home", trusted_ssid="HomeWiFi")
    ls.save_zone("College", lat=23.0300, lon=72.5460, radius_m=300.0, kind="college", trusted_ssid="CampusNet")
    assert len(ls.list_zones()) == 2

    ls.add_reminder("Take umbrella & ID card", trigger="leave", zone="Home")
    ls.add_reminder("Submit lab report", trigger="arrive", zone="College")
    assert len(ls.list_reminders()) == 2

    # First reading initializes inside Home (no false arrival spam)
    home_snap = {"ok": True, "lat": 23.1374, "lon": 72.5362, "short_place": "Home Area", "advisory": "High rain chance (70%)."}
    ev0 = ls.on_location_update(home_snap)
    assert ev0 == []

    # Move to College -> fires leave(Home) + umbrella reminder + arrive(College) + lab reminder
    college_snap = {"ok": True, "lat": 23.0300, "lon": 72.5460, "short_place": "College Area", "advisory": ""}
    ev1 = ls.on_location_update(college_snap)
    types = [e["type"] for e in ev1]
    assert "zone_leave" in types
    assert "zone_arrive" in types
    assert types.count("geo_reminder") == 2
    assert len(ls.list_reminders()) == 0
    assert len(alerts) == 4


def test_travel_guard_and_open_wifi_hardening(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    ls.save_zone("Home", lat=23.1374, lon=72.5362, radius_m=250.0, kind="home", trusted_ssid="HomeWiFi")

    # Simulate open Wi-Fi in Mumbai (~450 km away from Ahmedabad)
    monkeypatch.setattr(ls, "inspect_wifi_security", lambda: {"connected": True, "ssid": "FreeAirportWiFi", "auth": "Open", "is_open": True})
    mumbai = {"ok": True, "lat": 19.0760, "lon": 72.8777, "short_place": "Mumbai", "advisory": ""}

    g = ls.assess_guard(mumbai)
    assert g["travel_alert"] is True
    assert g["wifi_untrusted"] is True
    assert g["risk_level"] == "HIGH"

    ev = ls.on_location_update(mumbai)
    types = [e["type"] for e in ev]
    assert "travel_alert" in types
    assert "open_wifi_alert" in types

    # Second update does NOT spam travel or open_wifi alerts repeatedly
    ev2 = ls.on_location_update(mumbai)
    assert "travel_alert" not in [e["type"] for e in ev2]
    assert "open_wifi_alert" not in [e["type"] for e in ev2]


def test_plugin_actions_and_fast_commands(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    snap = {"ok": True, "lat": 23.1374, "lon": 72.5362, "short_place": "Daskroi Taluka, Ahmedabad", "city": "Ahmedabad", "advisory": ""}
    monkeypatch.setattr(ll, "_load_cached_snapshot", lambda: snap)
    monkeypatch.setattr(ll, "get_snapshot", lambda refresh=False: snap)

    assert "Saved geo-zone 'Home'" in ll_plugin.run({"action": "save_zone", "name": "Home", "kind": "home"})
    assert "1 geo-zone" in ll_plugin.run({"action": "zones"})
    assert "Set geo-reminder" in ll_plugin.run({"action": "remind", "text": "Charge powerbank", "trigger": "leave", "zone": "Home"})
    assert "1 pending" in ll_plugin.run({"action": "reminders"})
    assert "SAFE" in ll_plugin.run({"action": "guard"})
    assert "LOCATION GUARD & ZONES" in owner_presence.owner_prompt_block("Ayush")
    assert "removed=true" in ll_plugin.run({"action": "remove_zone", "name": "Home"})

    assert fast_commands.match_fast_command("save home") == ("live_location", {"action": "save_zone", "name": "Home", "kind": "home"})
    assert fast_commands.match_fast_command("my zones") == ("live_location", {"action": "zones"})
    assert fast_commands.match_fast_command("location guard") == ("live_location", {"action": "guard"})
