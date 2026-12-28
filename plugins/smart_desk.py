"""
plugins/smart_desk.py — Unified Smart Desk Mode, Privacy Auto-Hide, Behavioral
Anomaly Monitor, Live Speaker Gate Control & Self-Healing System Health Card.

Actions:
- arrive: Restore windows on explicit request and suggest a time-aware tone.
- leave: Hide sensitive windows. Locking is a separate command.
- privacy_hide / privacy_restore / privacy_status: direct Privacy Guard control.
- behavior_check: evaluates live behavioral anomaly score (0-100).
- speaker_gate: enable/disable/status of real-time owner-priority speaker gate.
- health: unified System Health Card + Watchdog probe check.
"""
from __future__ import annotations

import time

from core import behavior_guard, camera_hub, face_memory, live_speaker_gate
from core import outcome, power_sense, privacy_guard, return_briefing, voice_id, watchdog

PLUGIN = {
    "name": "smart_desk",
    "description": (
        "Smart Desk. Only restore windows (arrive or privacy_restore) on explicit request. "
        "Leave hides windows without locking. Includes "
        "behavioral anomaly detection, real-time owner-priority speaker gate, and "
        "system health diagnostics. Actions: arrive, leave, privacy_hide, "
        "privacy_restore, privacy_status, behavior_check, speaker_gate, health."
    ),
    "tier": "core",
    "brief": "Smart Desk Mode, Privacy Auto-Hide, Behavior Guard, Speaker Gate & Health Card.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": (
                    "One of: arrive, leave, privacy_hide, privacy_restore, "
                    "privacy_status, behavior_check, speaker_gate, health"
                ),
            },
            "enabled": {
                "type": "BOOLEAN",
                "description": "Enable/disable live speaker gate (for action='speaker_gate').",
            },
            "owner_only": {
                "type": "BOOLEAN",
                "description": "Filter out non-owner voices (for action='speaker_gate').",
            },
            "dry_run": {
                "type": "BOOLEAN",
                "description": "Preview privacy window actions without minimizing/restoring.",
            },
        },
        "required": ["action"],
    },
}


def _desk_profile(hour: int | None = None) -> tuple[str, str]:
    h = time.localtime().tm_hour if hour is None else (int(hour) % 24)
    if 5 <= h < 11:
        return "Morning Focus", "warm"
    if 11 <= h < 18:
        return "Deep Work", "crisp"
    if 18 <= h < 22:
        return "Evening Flow", "warm"
    return "Late-Night Calm", "calm"


def _ensure_watchdog_services() -> None:
    wd = watchdog.watchdog()
    known = wd.status()
    for name, probe in {
        "face_models": face_memory.models_ready,
        "camera_hub": camera_hub.hub().healthy,
        "voice_id": voice_id.registry_healthy,
        "privacy_guard": privacy_guard.healthy,
        "power_sense": lambda: power_sense.power_state().get("available", False),
    }.items():
        if name not in known:
            wd.register(name, probe=probe)


def _window_result(action, res, **facts):
    if res.get("failed_count"):
        return outcome.unverified("smart_desk", "Some window changes could not be verified.",
                                  action=action, **res, **facts)
    return outcome.done("smart_desk", action=action, **res, **facts)


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "health").strip().lower()
        dry_run = params.get("dry_run", False)
        if not isinstance(dry_run, bool):
            return outcome.failed("smart_desk", "dry_run must be a boolean")
        if action in ("privacy_restore", "arrive") and not dry_run:
            from core import inputlock
            if inputlock.held():
                return outcome.failed("smart_desk", "Unlock the assistant before restoring windows.")

        if action == "privacy_hide":
            res = privacy_guard.hide_sensitive_windows(dry_run=dry_run)
            return _window_result(action, res)

        if action == "privacy_restore":
            res = privacy_guard.restore_hidden_windows(dry_run=dry_run)
            return _window_result(action, res)

        if action == "privacy_status":
            return outcome.done("smart_desk", action="privacy_status", **privacy_guard.status())

        if action == "behavior_check":
            res = behavior_guard.guard().evaluate()
            if player:
                try:
                    player.show_content(
                        "Behavioral Anomaly Check",
                        f"Score: {res['score']}/100 ({res['level']})\n"
                        f"Observed window changes in the last minute: {res['switches_per_min']}\n"
                        f"Admin/Shell Tools: {', '.join(res['sensitive_tools']) or 'none'}\n"
                        f"Notes:\n" + "\n".join(f"  - {r}" for r in res["reasons"]),
                    )
                except Exception:
                    pass
            return outcome.done("smart_desk", action="behavior_check", **res)

        if action == "speaker_gate":
            g = live_speaker_gate.gate()
            if dry_run:
                return outcome.done("smart_desk", action="speaker_gate", dry_run=True, **g.status())
            if "enabled" in params or "owner_only" in params:
                st = g.configure(
                    enabled=params.get("enabled"),
                    owner_only=params.get("owner_only"),
                )
            else:
                st = g.status()
            return outcome.done("smart_desk", action="speaker_gate", **st)

        if action == "arrive":
            owner = face_memory.get_owner()
            owner_name = (owner.get("name") if owner else "") or "Owner"
            restored = privacy_guard.restore_hidden_windows(dry_run=dry_run)
            desk_mode, voice_mode = _desk_profile()
            brief = return_briefing.build_return_briefing(owner_name=owner_name)
            msg = f"{brief} Suggested desk mode is {desk_mode} ({voice_mode} tone)."
            if restored["restored_count"]:
                msg += f" Restored {restored['restored_count']} sensitive window(s)."
            if player and not dry_run:
                try:
                    player.write_log(f"Smart Desk: {msg}")
                except Exception:
                    pass
            return _window_result(
                action, restored,
                desk_mode=desk_mode,
                suggested_voice_mode=voice_mode,
                restored_windows=restored["restored_count"],
                briefing=brief,
            )

        if action == "leave":
            hidden = privacy_guard.hide_sensitive_windows(dry_run=dry_run)
            ps = power_sense.power_state()
            return _window_result(
                action, hidden,
                hidden_windows=hidden["hidden_count"],
                power_mode=ps["mode"],
                note="Locking is a separate action.",
            )

        if action == "health":
            _ensure_watchdog_services()
            wd_res = watchdog.watchdog().check_all(auto_recover=False)
            faults = [name for name, service in wd_res["services"].items() if not service["healthy"]]
            ps = power_sense.power_state()
            f_audit = face_memory.biometric_audit()
            v_cnt = len(voice_id.list_speakers()) if "voice_id" not in faults else "unavailable"
            cam_consumers = camera_hub.hub().active_consumers()
            priv = privacy_guard.status()
            beh = behavior_guard.guard().evaluate()
            sg = live_speaker_gate.gate().status()
            battery = "plugged" if ps["plugged"] else (
                f"{ps['percent']}%" if ps["percent"] is not None else "unavailable")

            card = (
                f"Watchdog: {wd_res['healthy']}/{wd_res['total']} healthy (checked {wd_res['checked_at']})\n"
                f"Needs attention: {', '.join(faults) or 'none'}\n"
                f"Face DB: {f_audit['total_people']} profile(s) | Health: {f_audit['health_score']}/100\n"
                f"Voice DB: {v_cnt} profile(s) | Speaker Gate: {'ON' if sg['enabled'] else 'OFF'} (owner_only={sg['owner_only']})\n"
                f"CameraHub Active Consumers: {', '.join(cam_consumers) or 'idle'}\n"
                f"Privacy Guard: {'ACTIVE (' + str(priv['hidden_count']) + ' hidden)' if priv['active'] else 'standby'}\n"
                f"Behavior Monitor: {beh['level']} ({beh['score']}/100)\n"
                f"Power Mode: {ps['mode']} ({battery})\n"
            )
            if player:
                try:
                    player.show_content("AuraOS System Health Card", card)
                except Exception:
                    pass
            return outcome.done(
                "smart_desk",
                action="health",
                watchdog_healthy=f"{wd_res['healthy']}/{wd_res['total']}",
                needs_attention=faults,
                face_health=f_audit["health_score"],
                voices_enrolled=v_cnt,
                privacy_active=priv["active"],
                behavior_level=beh["level"],
                power_mode=ps["mode"],
            )

        return outcome.failed("smart_desk", f"unknown action '{action}'")
    except Exception as e:
        return outcome.failed("smart_desk", f"Smart Desk error: {e}")
