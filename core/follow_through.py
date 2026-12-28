"""
core/follow_through.py — Universal 3-Layer Say->Do Follow-Through Engine.

Works across ALL AuraOS plugins & actions (NOT just face lock):
  Layer 1 (0ms Fast-Path): unambiguous safe read-only promises execute directly.
  Layer 2 (Universal Promise/Retry Detector): detects ANY English/Hinglish
          "I'm starting / checking / opening / retrying / let's do X" turn
          when no tool actually ran (or right after a failed/incomplete attempt).
  Layer 3 (Universal Self-Correction Nudge): builds a concise internal nudge
          telling the live session to immediately invoke the right tool across
          ALL 67+ plugins & actions — without forcing the user to say "karo na!".

Safety Guardrails:
- Hard blocks destructive, financial, secret-exposing, or outward-sending promises.
- Flags false claims about loosening/lowering security/biometric thresholds.
- Caller enforces cooldown + max consecutive auto-follow-through cap (never loops).
"""
from __future__ import annotations

import re
from typing import Any

# Strict safe allowlist for zero-LLM Layer 1 instant execution
_PROMISE_RULES: tuple[tuple[re.Pattern[str], str, dict[str, Any]], ...] = (
    (
        re.compile(
            r"(?i)(ek baar phir se verify|phir se verify karte|verify karte hain|"
            r"dobara verify|retry verification|verify again|let'?s verify again|"
            r"let me verify again|try verifying again)"
        ),
        "face_lock",
        {"action": "verify"},
    ),
    (
        re.compile(
            r"(?i)(location refresh karte|dobara location check|let me refresh (?:your )?location|"
            r"refreshing (?:your )?location now)"
        ),
        "live_location",
        {"action": "refresh"},
    ),
    (
        re.compile(
            r"(?i)(mausam check karte|weather check karte|let me check (?:the )?weather|"
            r"let'?s check (?:the )?weather)"
        ),
        "live_location",
        {"action": "weather"},
    ),
    (
        re.compile(
            r"(?i)(security check karte|let me run a security check|running security check)"
        ),
        "face_lock",
        {"action": "security_check"},
    ),
    (
        re.compile(
            r"(?i)(health check karte|system health check karte|diagnostics run karte|"
            r"let me run diagnostics)"
        ),
        "aura_diagnostics",
        {"action": "report"},
    ),
    (
        re.compile(
            r"(?i)(scan karte hain ki kaun|who is here check|let me scan (?:the )?faces|"
            r"scanning (?:the )?room now)"
        ),
        "face_memory",
        {"action": "scan"},
    ),
    (
        re.compile(
            r"(?i)(nayi cheez(?:ein)? seekh(?:unga|ungi|te hain)|naya seekh(?:unga|ungi|te hain)|"
            r"kuchh? naya sikh(?:unga|te hain)|start(?:ing)? (?:the )?academy|"
            r"let me learn something new)"
        ),
        "autonomous_academy",
        {"action": "start", "count": 2},
    ),
)

_ENROLL_PROMISE_RE = re.compile(
    r"(?i)(shots? lena shuru|enroll(?:ment)? (?:shuru|start)|scan (?:shuru|start) kar|"
    r"capture (?:shuru|start)|guide karta rahunga|guide karunga|"
    r"starting (?:the )?(?:face )?(?:enroll|scan)|i'?m ready.*(?:enroll|scan|shot))"
)
_USER_ENROLL_INTENT_RE = re.compile(r"(?i)\b(enroll|register|face\s+scan|scan\s+(?:my|mera)\s+face)\b")

_RETRY_VERIFY_RE = re.compile(
    r"(?i)(?:(?:abhi bhi |phir bhi |dobara )?verify nahi(?:n)? hua|not verified|score.*(?:better|neeche|kam|low)|threshold.*(?:neeche|kam|below))"
    r"[\s\S]{0,160}"
    r"(?:ek aur baar|ek baar (?:aur|phir)|phir se|dobara|try again|once more|camera ki taraf|seedha dekho|look straight)"
)
_LOOK_CAMERA_RETRY_RE = re.compile(
    r"(?i)(?:ek aur baar|ek baar (?:aur|phir)|dobara|phir se|once more|try again)[\s\S]{0,60}"
    r"(?:camera ki taraf|seedha dekho|bina hile|hold still|look straight)"
)

# Layer 2 — Universal English + Hindi/Hinglish promise/action detector (ALL domains!)
_GENERAL_PROMISE_RE = re.compile(
    r"(?i)("
    r"\b(?:kar|khol|check|dekh|bhej|dhundh|search|scan|start|run|open|close|play|stop|"
    r"setup|create|write|build|fix|debug|analyze|fetch|refresh|update|calculate|click|"
    r"type|launch|switch|lock|arm|calibrate|record|read|summarize|translate)\s+"
    r"(?:raha|rahi|rahe|deta|deti|leta|leti|karta|karti|kar\s+raha|kar\s+rahi|karte)\s*(?:hu|hoon|hain)?|"
    r"\b(?:shuru|start)\s+kar\s+(?:raha|rahi|deta|deti|karte)\s*(?:hu|hoon|hain)?|"
    r"\b(?:abhi|turant|chalo)\s+(?:main\s+)?(?:check|open|khol|search|run|start|scan|dekh|try)\b|"
    r"\b(?:let me|i'?ll|i am going to|i'?m going to|i am|i'?m)\s+"
    r"(?:check|open|launch|start|run|search|look up|scan|verify|fetch|refresh|read|"
    r"analyze|debug|format|clean|decode|summarize|translate|calculate|retry|try|switch|"
    r"create|write|play|stop|pause|mute|set|enable|disable|arm|lock|calibrate|inspect|"
    r"checking|opening|launching|starting|running|searching|scanning|verifying|fetching|"
    r"refreshing|reading|analyzing|debugging|retrying|trying|switching|calculating)\b|"
    r"\b(?:let'?s)\s+(?:check|open|start|run|search|scan|verify|try|retry|refresh|test|do it|fix)\b"
    r")"
)

# Post-tool failure/retry cue across ANY tool (e.g. search, pilot, voice, camera, etc.)
_GENERAL_RETRY_RE = re.compile(
    r"(?i)(?:nahi(?:n)? hua|fail(?:ed)?|couldn'?t|could not|unable to|didn'?t work|error|not found|retry)"
    r"[\s\S]{0,120}"
    r"(?:ek aur baar|phir se|dobara|try again|once more|retry|re-?run|phir try)"
)

# Hard safety gate: NEVER auto-execute or auto-nudge destructive, financial, or outward actions!
_UNSAFE_AUTO_RE = re.compile(
    r"(?i)\b(delete|erase|wipe|format|uninstall|destroy|remove\s+all|rm\s+-rf|clear\s+all|"
    r"send\s+(?:email|mail|message|whatsapp|telegram|sms|money|payment)|"
    r"transfer|pay|purchase|buy|order|shutdown|restart\s+(?:pc|laptop|computer|windows)|"
    r"reboot|post\s+(?:on|to)|publish|loosen|disable\s+(?:security|lock|firewall|antivirus))\b"
)

# Progress-only narration that should NOT re-trigger Follow-Through mid-task.
_PROGRESS_ONLY_RE = re.compile(
    r"(?i)\b(koshish kar raha|koshish kar rahi|try kar raha|try kar rahi|"
    r"chal raha hai|chal rahi hai|process mein hai|ek baar ho jaaye toh|"
    r"working on it|in progress|still running|already running)\b"
)

_LOOSEN_POLICY_RE = re.compile(
    r"(?i)(policy.*(?:loose|loosen|relax|lower)|threshold.*(?:loose|loosen|relax|lower|kam kar)|"
    r"temporarily.*(?:loose|loosen|disable|bypass).*(?:security|verification|lock|threshold))"
)

_POSE_SPOKEN_CUES: dict[str, str] = {
    "front": "Seedha camera ki taraf dekho.",
    "left": "Bahut badhiya! Ab halka sa left turn karo.",
    "right": "Perfect! Ab halka sa right turn karo.",
    "up": "Great! Ab halka sa chin upar karo.",
    "down": "Awesome! Ab thoda neeche dekho.",
}


def is_unsafe_to_auto_run(text: str) -> bool:
    """True when text mentions destructive, financial, outward-sending, or security-weakening actions."""
    return bool(_UNSAFE_AUTO_RE.search(str(text or "")))


def detect_unfulfilled_promise(
    assistant_text: str,
    tools_called_in_turn: int = 0,
    user_text: str = "",
    operator_busy: bool = False,
) -> tuple[str, dict[str, Any]] | None:
    """Layer 1 — exact safe fast-path `(plugin_name, params)` for instant zero-LLM follow-through."""
    if operator_busy:
        return None
    text = str(assistant_text or "").strip()
    if not text or is_unsafe_to_auto_run(text):
        return None
    if _RETRY_VERIFY_RE.search(text) or _LOOK_CAMERA_RETRY_RE.search(text):
        return ("face_lock", {"action": "verify"})
    if tools_called_in_turn > 0:
        return None
    if user_text and _USER_ENROLL_INTENT_RE.search(str(user_text)) and _ENROLL_PROMISE_RE.search(text):
        u_low = str(user_text).lower()
        role = "owner" if "owner" in u_low else "guest"
        return ("face_memory", {"action": "enroll", "role": role})
    for pat, plugin, params in _PROMISE_RULES:
        if pat.search(text):
            return (plugin, dict(params))
    return None


def detect_general_follow_through(
    assistant_text: str,
    tools_called_in_turn: int = 0,
    operator_busy: bool = False,
) -> bool:
    """Layer 2 — Universal detector for ANY domain promise without a tool call (or failed retry)."""
    if operator_busy:
        return False
    text = str(assistant_text or "").strip()
    if len(text) < 8 or is_unsafe_to_auto_run(text):
        return False
    # Ignore polite offers / questions (check the final sentence only so an earlier
    # sentence containing "check" doesn't falsely turn "open kar deta hoon?" into a command!)
    if text.endswith("?"):
        last_sent = re.split(r"[.!]\s+", text)[-1].strip().lower()
        if not re.search(r"\b(try again|retry|dobara try)\b", last_sent):
            return False
    if tools_called_in_turn > 0:
        if _PROGRESS_ONLY_RE.search(text) and not _GENERAL_RETRY_RE.search(text):
            return False
        return bool(_GENERAL_RETRY_RE.search(text))
    return bool(_GENERAL_PROMISE_RE.search(text) or _GENERAL_RETRY_RE.search(text))


def build_auto_continue_nudge(
    assistant_text: str,
    user_text: str = "",
    last_tool: str = "",
) -> str:
    """Layer 3 — Universal internal nudge instructing the live model to execute its promise NOW."""
    lines = [
        "[AUTO FOLLOW-THROUGH — EXECUTE YOUR PROMISED ACTION NOW]:",
        f"You just told the user: \"{str(assistant_text or '').strip()[:260]}\"",
    ]
    if user_text:
        lines.append(f"Latest user request: \"{str(user_text).strip()[:200]}\"")
    if last_tool:
        lines.append(f"Most recent tool used: {last_tool}")
    lines.append(
        "Call the EXACT matching tool RIGHT NOW without waiting for the user to say 'karo' or 'yes'. "
        "Do NOT repeat your promise. If the action is destructive, financial, or sends a message to "
        "someone else, ask for explicit confirmation instead. If no tool is actually needed, remain silent."
    )
    return "\n".join(lines)


def has_policy_loosening_claim(assistant_text: str) -> bool:
    """Detect misleading claims about lowering/loosening biometric security thresholds."""
    return bool(_LOOSEN_POLICY_RE.search(str(assistant_text or "")))


def spoken_pose_cue(target_pose: str, captured: int = 0, goal: int = 20) -> str:
    """Return a concise spoken guidance cue for deep face enrollment."""
    pose = str(target_pose or "front").strip().lower()
    base = _POSE_SPOKEN_CUES.get(pose, "Hold steady facing the camera.")
    if captured > 0 and goal > 0:
        return f"{captured} of {goal}. {base}"
    return base
