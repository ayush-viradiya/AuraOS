"""
plugins/voice_id.py — Speaker Voice Biometrics, Roommate/Friend Voice Memory &
Owner-Priority Ownership Plugin for AuraOS / JARVIS.

Actions:
- enroll: record & memorize the owner's or a roommate/friend's voiceprint
- identify: listen briefly and identify who is speaking (owner vs friend vs stranger)
- list: show all memorized voice profiles with priority, pitch & depth score
- forget: delete a voice profile
- policy: check if a command is allowed for a given speaker status/role
- ownership: fused Face + Voice dual-biometric ownership status
- history: recent speaker recognition log
"""
from __future__ import annotations

import threading
import time

from core import face_memory as fm
from core import outcome
from core import voice_id as vid

PLUGIN = {
    "name": "voice_id",
    "description": (
        "Recognize and memorize voices (owner, roommate, friend, family, guest), "
        "enforce owner-voice priority and sensitive-command permissions, and check "
        "fused Face + Voice ownership status. Actions: enroll, identify, list, "
        "forget, policy, ownership, history."
    ),
    "tier": "core",
    "brief": "Speaker voice biometrics & owner priority (enroll, identify, list, ownership).",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: enroll, identify, list, forget, policy, ownership, history",
            },
            "name": {
                "type": "STRING",
                "description": "Person's name (for enroll, forget).",
            },
            "role": {
                "type": "STRING",
                "description": "One of: owner, family, roommate, trusted, friend, colleague, guest.",
            },
            "notes": {
                "type": "STRING",
                "description": "Optional notes about the speaker.",
            },
            "samples": {
                "type": "INTEGER",
                "description": "Number of short speech clips to record during enrollment (default 6 owner, 4 others).",
            },
            "command": {
                "type": "STRING",
                "description": "Command text to check permission for (for action='policy').",
            },
            "speaker_status": {
                "type": "STRING",
                "description": "owner | known | unknown (for action='policy').",
            },
            "limit": {
                "type": "INTEGER",
                "description": "History limit (for action='history').",
            },
        },
        "required": ["action"],
    },
}

_LOCK = threading.Lock()
_ENROLLING = False


def _recent_match(events, valid_events, enrolled):
    """Keep history useful without treating enrollment or an old visit as presence."""
    if not events or not isinstance(events[0], dict):
        return "unknown"
    event = events[0]
    if event.get("event") not in valid_events:
        return "unknown"
    try:
        timestamp = time.mktime(time.strptime(event["ts"], "%Y-%m-%d %H:%M:%S"))
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return "unknown"
    if not 0 <= time.time() - timestamp <= 30:
        return "unknown"
    if event.get("role") == "owner":
        return "owner" if enrolled else "unknown"
    return "known" if event.get("role") not in (None, "unknown") else "unknown"


def run(parameters: dict, player=None, session_memory=None) -> str:
    global _ENROLLING
    try:
        params = parameters or {}
        action = str(params.get("action") or "list").strip().lower()

        if action == "list":
            speakers = vid.list_speakers()
            if not speakers:
                return "No voice profiles enrolled yet. Use voice_id with action='enroll' to memorize your voice or a roommate's."
            lines = [
                f"- {s['name']} [{s['role'].upper()} | prio {s['priority']}] | "
                f"Depth: {s['depth_score']}/100 | Samples: {s['sample_count']} | "
                f"Pitch: {s['pitch_hz']} Hz | Heard: {s['heard_count']}x | Last: {s['last_heard'] or 'never'}"
                for s in speakers
            ]
            if player:
                try:
                    player.show_content(f"Memorized Voices ({len(speakers)})", "\n".join(lines))
                except Exception:
                    pass
            summary = ", ".join(f"{s['name']} ({s['role']})" for s in speakers)
            return f"Memorized {len(speakers)} voice(s): {summary}."

        if action == "forget":
            target = str(params.get("name") or "").strip()
            if not target:
                return outcome.failed("voice_id", "name is required to forget a voice profile")
            rem = vid.delete_speaker(target)
            if not rem:
                return outcome.failed("voice_id", f"no voice profile found for '{target}'")
            return f"Forgot voice profile for {rem}."

        if action == "history":
            limit = max(1, min(50, int(params.get("limit") or 15)))
            evs = vid.recent_events(limit=limit)
            if not evs:
                return "No speaker recognition events logged yet."
            lines = [
                f"{e.get('ts', '')} | {e.get('event', '')} | {e.get('name', 'Unknown')} "
                f"({e.get('role', '')}) | conf {e.get('conf', e.get('score', 0))}"
                for e in evs
            ]
            if player:
                try:
                    player.show_content(f"Recent Voice Events ({len(evs)})", "\n".join(lines))
                except Exception:
                    pass
            return f"Loaded {len(evs)} voice event(s). Latest: {evs[0].get('name', 'Unknown')} at {evs[0].get('ts', '')}."

        if action == "policy":
            cmd = str(params.get("command") or "").strip()
            st = str(params.get("speaker_status") or "unknown").strip().lower()
            role = str(params.get("role") or "unknown").strip().lower()
            allowed, reason = vid.is_action_allowed_for_speaker(cmd, st, role)
            return outcome.done("voice_id", action="policy", command=cmd, allowed=allowed, reason=reason,
                                simulation_only=True, verified=False)

        if action == "ownership":
            owner_face = fm.get_owner() is not None
            speakers = vid.list_speakers()
            owner_voice = any(s.get("role") == "owner" or s.get("id") == "owner" for s in speakers)
            latest_v = _recent_match(vid.recent_events(1), {"heard"}, owner_voice)
            latest_f = _recent_match(fm.recent_observations(1), {"scan", "watch_seen"}, owner_face)
            return outcome.done(
                "voice_id",
                action="ownership",
                owner_face_enrolled=owner_face,
                owner_voice_enrolled=owner_voice,
                total_voices_memorized=len(speakers),
                recent_face=latest_f,
                recent_voice=latest_v,
                verdict="recent observations only" if "unknown" not in (latest_f, latest_v)
                        else "insufficient recent observations",
                verified=False,
            )

        if action == "identify":
            pcm = vid.record_utterance(duration_s=3.2)
            if pcm is None:
                return outcome.failed("voice_id", "could not record from microphone")
            vp = vid.extract_voiceprint(pcm, neural=True)
            if vp is None:
                return outcome.done("voice_id", action="identify", speaker_status="unknown", reason="no clear speech detected")
            res = vid.identify_speaker(vp, log_match=True)
            return outcome.done("voice_id", action="identify", speaker_status=res.pop("status"), **res)

        if action == "enroll":
            role = str(params.get("role") or "friend").strip().lower()
            if role not in vid.ROLE_PRIORITY or role == "unknown":
                return outcome.failed("voice_id", "Please specify a valid speaker role.")
            name = str(params.get("name") or ("Owner" if role == "owner" else "")).strip()
            if not name:
                return outcome.failed("voice_id", "please provide the speaker's name to enroll")
            notes = str(params.get("notes") or "").strip()
            goal = int(params.get("samples") or (vid.OWNER_DEFAULT_SAMPLES if role == "owner" else vid.PERSON_DEFAULT_SAMPLES))
            goal = max(3, min(10, goal))

            def _do_enroll() -> None:
                global _ENROLLING
                try:
                    from core import voice_enrollment, live_speaker_gate
                    def notice(message):
                        if player:
                            player.write_log(f"Voice ID: {message}")
                        else:
                            print(f"[Voice ID] {message}", flush=True)
                    prof = voice_enrollment.collect(name, role, goal, notes, notice)
                    if role == "owner":
                        live_speaker_gate.gate().restore()
                        notice("Owner-only listening enabled and saved.")
                    if player:
                        try:
                            player.write_log(
                                f"Voice ID: Enrolled {prof['name']} ({prof['role']}, priority {prof['priority']}) — "
                                f"depth {prof['depth_score']}/100, pitch {prof['pitch_hz']} Hz."
                            )
                            player.show_content(
                                f"Voice Enrolled — {prof['name']}",
                                f"Name: {prof['name']}\nRole: {prof['role']}\nPriority: {prof['priority']}\n"
                                f"Samples: {prof['sample_count']}\nPitch: {prof['pitch_hz']} Hz\n"
                                f"Depth Score: {prof['depth_score']}/100\nConsistency: {prof['intra_mean_cos']:.3f}\n",
                            )
                        except Exception:
                            pass
                except Exception as exc:
                    if player:
                        try:
                            player.write_log(f"Voice ID enroll error: {exc}")
                        except Exception:
                            pass
                finally:
                    with _LOCK:
                        vid.ENROLLING.clear()
                        _ENROLLING = False

            with _LOCK:
                if _ENROLLING or vid.ENROLLING.is_set():
                    return outcome.started("voice_id", action="enroll", already_running=True)
                if not vid.registry_healthy():
                    return outcome.failed("voice_id", "Voice registry is unreadable. Existing profiles were preserved.")
                vid.ENROLLING.set()
                _ENROLLING = True
                try:
                    threading.Thread(target=_do_enroll, daemon=True, name="voice-id-enroll").start()
                except Exception:
                    vid.ENROLLING.clear()
                    _ENROLLING = False
                    raise
            return outcome.started(
                "voice_id",
                action="enroll",
                name=name,
                role=role,
                target_samples=goal,
                message=f"Voice enrollment started for {name} ({role}). Wait for each Speak now prompt in the log. Speak one sentence, then pause.",
            )

        return outcome.failed("voice_id", f"unknown action '{action}'")
    except Exception as e:
        return outcome.failed("voice_id", f"Voice ID error: {e}")
