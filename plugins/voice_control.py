"""
plugins/voice_control.py — Quick voice switching & emotion-aware tone control.

Actions:
- list: list all available expressive Gemini Live voices with personality notes
- switch: switch JARVIS's live voice immediately (persisted via config_manager)
- mode: set emotion/tone mode (auto, warm, crisp, calm, lively)
- status: show active voice, tone mode, and current time-of-day mood
"""
from __future__ import annotations

import time

from core import outcome
from core.voice_realism import reconnect_hooks as _RECONNECT_HOOKS
from memory import config_manager as cm

PLUGIN = {
    "name": "voice_control",
    "description": (
        "Switch JARVIS's human voice on demand (Orus, Algieba, Enceladus, Achird, "
        "Charon, Puck, Fenrir, Aoede, Kore, Sulafat), list available voices, "
        "or set emotion-aware speech tone mode (auto, warm, crisp, calm, lively)."
    ),
    "tier": "core",
    "brief": "Switch JARVIS voice or emotion tone mode (list, switch, mode, status).",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: list, switch, mode, status, preview, profiles",
            },
            "text": {
                "type": "STRING",
                "description": "Sample line to analyze humanized speech & emotion prosody (for action='preview').",
            },
            "voice": {
                "type": "STRING",
                "description": "Voice name to switch to (for action='switch').",
            },
            "mode": {
                "type": "STRING",
                "description": "Tone mode: auto, warm, crisp, calm, or lively (for action='mode').",
            },
        },
        "required": ["action"],
    },
}

_VALID_MODES = ("auto", "warm", "crisp", "calm", "lively")


def register_reconnect_hook(fn) -> None:
    """Allow main.py / Live session to hot-reload voice immediately on switch."""
    if callable(fn) and fn not in _RECONNECT_HOOKS:
        _RECONNECT_HOOKS.append(fn)


def _request_reload(voice):
    requested = False
    for hook in list(_RECONNECT_HOOKS):
        try:
            if hook(voice) is not False:
                requested = True
        except Exception as exc:
            print(f"[Voice] Reconnect request failed ({type(exc).__name__})")
    return requested


def current_time_mood(hour: int | None = None) -> tuple[str, str]:
    h = time.localtime().tm_hour if hour is None else (int(hour) % 24)
    if 5 <= h < 11:
        return "morning_warm", "Warm, fresh, encouraging morning tone"
    if 11 <= h < 18:
        return "day_crisp", "Sharp, energetic, focused daytime tone"
    if 18 <= h < 22:
        return "evening_relaxed", "Relaxed, easy-going conversational tone"
    return "night_soft", "Softer, calmer, slower late-night tone"


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "status").strip().lower()
        voices = list(cm.AVAILABLE_VOICES)
        profiles = getattr(cm, "VOICE_PROFILES", {})

        if action == "list":
            active = cm.get_voice()
            lines = [
                f"{'→ ' if v == active else '  '}{v}: {profiles.get(v, 'Expressive Live voice')}"
                for v in voices
            ]
            if player:
                try:
                    player.show_content("JARVIS Human Voices", "\n".join(lines))
                except Exception:
                    pass
            return f"Active voice is {active}. Available voices: {', '.join(voices)}."

        if action == "switch":
            req = str(params.get("voice") or "").strip()
            match = next((v for v in voices if v.lower() == req.lower()), None)
            if not match:
                return outcome.failed(
                    "voice_control",
                    f"unknown voice '{req}'. Available: {', '.join(voices)}",
                )
            cm.save_voice(match)
            if cm.get_voice() != match:
                return outcome.failed("voice_control", "The saved voice could not be verified.")
            desc = profiles.get(match, "natural Live voice")
            reconnected = _request_reload(match)
            return outcome.done(
                "voice_control",
                action="switch",
                voice=match,
                profile=desc,
                hot_reloaded=False,
                reconnect_requested=reconnected,
                note=(
                    "Voice saved. Live reconnect requested, not yet verified."
                    if reconnected
                    else "Saved — reconnect the Live session to hear the new voice."
                ),
            )

        if action == "mode":
            mode = str(params.get("mode") or "auto").strip().lower()
            if mode not in _VALID_MODES:
                return outcome.failed("voice_control", f"unknown mode '{mode}'. Use one of: {', '.join(_VALID_MODES)}")
            if cm.load_api_keys().get("voice_tone_mode", "auto") == mode:
                return outcome.done("voice_control", action="mode", voice_tone_mode=mode, unchanged=True)
            cm.update_config(voice_tone_mode=mode)
            if cm.load_api_keys().get("voice_tone_mode") != mode:
                return outcome.failed("voice_control", "The saved tone could not be verified.")
            return outcome.done("voice_control", action="mode", voice_tone_mode=mode,
                                reconnect_requested=_request_reload(cm.get_voice()))

        if action == "profiles":
            from core import voice_realism as vr
            lines = [
                f"- {emo.upper()}: rate {p['edge_rate']}, pitch {p['edge_pitch']}, pause {p['pause_ms']}ms | {p['cue']}"
                for emo, p in vr.EMOTION_PROFILES.items()
            ]
            if player:
                try:
                    player.show_content("Human Voice Emotion Profiles", "\n".join(lines))
                except Exception:
                    pass
            return f"Loaded {len(vr.EMOTION_PROFILES)} emotion vocal profiles: {', '.join(vr.EMOTION_PROFILES.keys())}."

        if action == "preview":
            from core import voice_realism as vr
            sample = str(params.get("text") or "Welcome back! Everything is running smoothly.").strip()
            cfg = cm.load_api_keys()
            mode = str(cfg.get("voice_tone_mode") or "auto").lower()
            spoken = vr.humanize_for_speech(sample)
            emo = vr.analyze_vocal_emotion(sample, tone_mode=mode)
            return outcome.done(
                "voice_control",
                action="preview",
                emotion=emo["emotion"],
                spoken_text=spoken,
                edge_rate=emo["edge_rate"],
                edge_pitch=emo["edge_pitch"],
                kokoro_speed=emo["kokoro_speed"],
                pause_ms=emo["pause_ms"],
                cue=emo["cue"],
            )

        if action == "status":
            active = cm.get_voice()
            cfg = cm.load_api_keys()
            mode = str(cfg.get("voice_tone_mode") or "auto").lower()
            mood_id, mood_desc = current_time_mood()
            return outcome.done(
                "voice_control",
                active_voice=active,
                voice_profile=profiles.get(active, ""),
                tone_mode=mode,
                time_mood=mood_id,
                time_mood_desc=mood_desc,
            )

        return outcome.failed("voice_control", f"unknown action '{action}'")
    except Exception as e:
        return outcome.failed("voice_control", f"Voice control error: {e}")
