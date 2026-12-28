"""
Local command matching for Telegram and live desktop tools.

Routes frequent security, face recognition, and voice-switch commands directly
to their plugins without waiting for an LLM round-trip.
"""
from __future__ import annotations

import re
from typing import Optional


def match_fast_command(text: str) -> Optional[tuple[str, dict]]:
    """Return (plugin_name, params_dict) for an exact local fast-path command, else None."""
    raw = str(text or "").strip()
    if not raw:
        return None
    low = " ".join(raw.casefold().split()).rstrip(".!?। ")
    low = re.sub(r"^(?:hey\s+)?(?:aura|jarvis)[, ]+", "", low).strip()
    low = re.sub(r"^please\s+|\s+please$", "", low)

    if low in ("lock", "lock pc", "lock karo", "lock laptop", "face lock"):
        return ("face_lock", {"action": "lock"})
    if low in ("lockdown", "panic lockdown", "emergency lockdown", "full lockdown"):
        return ("face_lock", {"action": "lockdown"})
    if low in ("security check", "security status", "check security", "security score"):
        return ("face_lock", {"action": "security_check"})
    if low in ("threat report", "threat status", "show threats"):
        return ("face_lock", {"action": "threat_report"})
    if low in ("show intruders", "list intruders", "intruders"):
        return ("face_lock", {"action": "intruders"})
    if low in ("who is here", "scan face", "scan faces", "kaun hai", "who's here"):
        return ("face_memory", {"action": "scan"})
    if low in ("list faces", "memorized faces", "show faces"):
        return ("face_memory", {"action": "list"})
    if low in ("face audit", "biometric audit"):
        return ("face_memory", {"action": "audit"})
    if low in ("list voices", "show voices", "voices dikhao"):
        return ("voice_control", {"action": "list"})
    if low in ("voice status", "current voice", "abhi kaunsi voice hai"):
        return ("voice_control", {"action": "status"})
    if low in ("who is speaking", "whose voice", "kaun bol raha hai", "identify voice"):
        return ("voice_id", {"action": "identify"})
    if low in ("list voice profiles", "memorized voices", "voice profiles"):
        return ("voice_id", {"action": "list"})
    if low in ("ownership status", "check ownership", "who owns"):
        return ("voice_id", {"action": "ownership"})
    if low in ("system health", "health card", "watchdog status", "health", "system health dikhao",
               "system kaisa chal raha hai", "health check karo"):
        return ("smart_desk", {"action": "health"})
    if low in ("privacy status", "privacy check", "privacy status dikhao"):
        return ("smart_desk", {"action": "privacy_status"})
    if low in ("speaker gate status", "voice filter status"):
        return ("smart_desk", {"action": "speaker_gate"})
    if low in ("privacy hide", "hide sensitive", "privacy mode"):
        return ("smart_desk", {"action": "privacy_hide"})
    if low in ("privacy restore", "restore windows", "show sensitive"):
        return ("smart_desk", {"action": "privacy_restore"})
    if low in ("behavior check", "anomaly check", "check behavior"):
        return ("smart_desk", {"action": "behavior_check"})
    if low in ("smart desk arrive", "restore desk windows"):
        return ("smart_desk", {"action": "arrive"})
    if low in ("smart desk leave", "stepping away", "leaving desk"):
        return ("smart_desk", {"action": "leave"})
    if low in ("speaker gate on", "owner voice only", "sirf meri awaaz suno", "sirf meri awaz suno"):
        return ("smart_desk", {"action": "speaker_gate", "enabled": True, "owner_only": True})
    if low in ("speaker gate off", "allow all voices", "sabki awaaz suno", "voice filter band karo"):
        return ("smart_desk", {"action": "speaker_gate", "enabled": False, "owner_only": False})
    if low in ("diagnostics", "aura diagnostics", "run diagnostics", "diagnostic report", "system diagnostics"):
        return ("aura_diagnostics", {"action": "report"})
    if low in ("readiness", "readiness check", "backend status", "fallback status", "check readiness"):
        return ("aura_diagnostics", {"action": "readiness"})
    if low in ("mcp status", "mcp sessions", "check mcp"):
        return ("aura_diagnostics", {"action": "mcp"})
    if low in ("list skill packs", "show skill packs", "skill packs", "list skills", "show skills", "skills dikhao"):
        return ("skill_packs", {"action": "list"})
    if low in ("apex status", "apex lab", "apex engines"):
        return ("apex_lab", {"action": "status"})
    if low in ("run iq test", "aura iq", "toolcall15", "iq test", "iq"):
        return ("apex_lab", {"action": "iq"})
    if low in ("apex scorecard", "capability scorecard", "run scorecard", "scorecard"):
        return ("apex_lab", {"action": "scorecard"})
    if low in ("full health", "apex health", "full check"):
        return ("apex_lab", {"action": "health_full"})
    if low in ("brain status", "check brains", "multi brain"):
        return ("brain_forge", {"action": "brains"})
    if low in ("my hardware", "hardware check", "recommended model", "local model check"):
        return ("brain_forge", {"action": "hardware"})
    if low in ("dream report", "subconscious report", "lucid twin"):
        return ("dream_engine", {"action": "report"})
    if low in ("run dream", "dream now", "consolidate memory"):
        return ("dream_engine", {"action": "dream"})
    if low in ("my twin", "cognitive twin", "twin profile"):
        return ("dream_engine", {"action": "twin_profile"})
    if low in ("my location", "where am i", "meri location", "kahan hu main", "kaha hu main",
               "live location", "location batao", "current location"):
        return ("live_location", {"action": "current"})
    if low in ("refresh location", "update location", "location refresh karo"):
        return ("live_location", {"action": "refresh"})
    if low in ("local weather", "weather here", "mausam kaisa hai", "yahan ka mausam", "aaj ka mausam"):
        return ("live_location", {"action": "weather"})
    if low in ("save home", "set home zone", "yeh ghar hai", "ye ghar hai", "mark home"):
        return ("live_location", {"action": "save_zone", "name": "Home", "kind": "home"})
    if low in ("my zones", "saved zones", "geo zones", "zones dikhao"):
        return ("live_location", {"action": "zones"})
    if low in ("location guard", "travel guard", "wifi security", "location security"):
        return ("live_location", {"action": "guard"})
    if low in ("location reminders", "geo reminders", "zone reminders"):
        return ("live_location", {"action": "reminders"})
    if low in ("start academy", "study mode", "learn now", "kuchh naya sikho", "kuch naya sikho", "academy start"):
        return ("autonomous_academy", {"action": "start", "count": 2})
    if low in ("continuous learning", "sleep learning", "raat bhar sikho", "keep learning", "auto learn"):
        return ("autonomous_academy", {"action": "continuous", "count": 12})
    if low in ("stop academy", "padhai band karo", "academy stop"):
        return ("autonomous_academy", {"action": "stop"})
    if low in ("academy status", "kya sikha", "learning report", "academy report"):
        return ("autonomous_academy", {"action": "report"})

    m = re.fullmatch(r"(?:switch|change)\s+voice\s+(?:to\s+)?([a-zA-Z]+)", low)
    if m:
        return ("voice_control", {"action": "switch", "voice": m.group(1).capitalize()})

    m_mode = re.fullmatch(r"(?:set\s+)?voice\s+(?:mode|tone)\s+(?:to\s+)?(auto|warm|crisp|calm|lively)(?:\s+(?:rakho|karo))?", low)
    if m_mode:
        return ("voice_control", {"action": "mode", "mode": m_mode.group(1)})

    # Self-learning zero-LLM command fallback (only promoted safe read-only phrases)
    try:
        from core import learned_router
        learned = learned_router.match_learned_command(low)
        if learned:
            return learned
    except Exception:
        pass

    return None


def desktop_report(text):
    """Only exact read-only queries are eligible for automatic desktop reports."""
    match = match_fast_command(text)
    if match:
        name, params = match
        if (name == "smart_desk" and params["action"] in ("health", "privacy_status", "behavior_check", "speaker_gate")
                and len(params) == 1) or (name == "voice_control" and params["action"] in ("status", "list")) \
                or (name == "aura_diagnostics" and params["action"] in ("report", "readiness", "mcp")) \
                or (name == "skill_packs" and params["action"] == "list") \
                or (name == "apex_lab" and params["action"] in ("status", "iq", "scorecard", "health_full")) \
                or (name == "brain_forge" and params["action"] in ("brains", "hardware")) \
                or (name == "dream_engine" and params["action"] in ("report", "dream", "twin_profile")) \
                or (name == "live_location" and params["action"] in ("current", "status", "weather", "zones", "reminders", "guard")) \
                or (name == "autonomous_academy" and params["action"] in ("status", "report", "tracks")):
            return match
    return None


def try_fast_command(text: str, player=None) -> Optional[str]:
    """Execute a fast-path command directly if matched, returning result string or None."""
    hit = match_fast_command(text)
    if not hit:
        return None
    return execute_match(*hit, player=player)


def execute_match(plugin_name, params, player=None):
    from core import outcome
    try:
        from memory.config_manager import get_plugin_enabled
        if not get_plugin_enabled(plugin_name):
            return outcome.failed(plugin_name, "Plugin disabled.")
        if plugin_name == "face_lock":
            from plugins import face_lock as mod
        elif plugin_name == "face_memory":
            from plugins import face_memory as mod
        elif plugin_name == "voice_control":
            from plugins import voice_control as mod
        elif plugin_name == "voice_id":
            from plugins import voice_id as mod
        elif plugin_name == "smart_desk":
            from plugins import smart_desk as mod
        elif plugin_name == "aura_diagnostics":
            from plugins import aura_diagnostics as mod
        elif plugin_name == "skill_packs":
            from plugins import skill_packs as mod
        elif plugin_name == "apex_lab":
            from plugins import apex_lab as mod
        elif plugin_name == "brain_forge":
            from plugins import jarvis_brain_forge as mod
        elif plugin_name == "dream_engine":
            from plugins import dream_engine as mod
        elif plugin_name == "live_location":
            from plugins import live_location as mod
        elif plugin_name == "autonomous_academy":
            from plugins import autonomous_academy as mod
        else:
            return None
        return mod.run(params, player=player)
    except Exception as exc:
        return outcome.failed(plugin_name, f"Fast command unavailable ({type(exc).__name__}).")
