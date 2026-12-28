"""
core/owner_presence.py — AuraOS Royal Owner-First Presence & Live Mind Injector.

Fuses the best verified techniques across OpenUltron (`ultron.md`, anti-parody
honorific rationing, last-hop creator privacy swap, Hinglish detection),
cognitive-companion architectures (Theory of Mind / user modeling), and
AuraOS's own Dream Engine + Knowledge Graph + Situation snapshot.

Injected cleanly into `main.py:_build_config()` so every live voice session
wakes up with razor-sharp IQ, understated loyalty to its owner, and real
situational + cognitive awareness.
"""
from __future__ import annotations

import re

from core import dream_engine as de, knowledge_graph as kg, redaction, situation

# Compact Hinglish Latin-word lexicon (inspired by OpenUltron's 0.78 -> 0.97 accuracy jump).
_HINGLISH_WORDS = frozenset({
    "hai", "hain", "kya", "kyun", "kyon", "haan", "ha", "nahi", "nhi", "aur",
    "toh", "to", "mujhe", "mera", "meri", "mere", "tum", "aap", "aapka", "kaise",
    "kaisa", "kaisi", "aaj", "kal", "abhi", "phir", "fir", "bahut", "thoda",
    "accha", "acha", "theek", "thik", "karo", "kardo", "kholo", "batao", "dikhao",
    "suno", "ruko", "bas", "chup", "band", "chalu", "yaad", "bhool", "dekh",
    "dekho", "bhai", "yaar", "sir", "ji", "mein", "main", "hum", "yeh", "woh",
    "iska", "uska", "kahan", "kab", "kaun", "kitna", "wala", "wali", "bhej",
    "hata", "wapas", "samjhao", "chahiye", "raha", "rahi", "gaya", "gayi",
})
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_LATIN_WORD_RE = re.compile(r"[a-zA-Z]+")


def is_hinglish_or_hindi(text: str) -> bool:
    """Detect Hindi (Devanagari) or Hinglish (>=2 hits and >=25% of Latin words)."""
    s = str(text or "")
    if _DEVANAGARI_RE.search(s):
        return True
    words = [w.lower() for w in _LATIN_WORD_RE.findall(s)]
    if len(words) < 2:
        return False
    hits = sum(1 for w in words if w in _HINGLISH_WORDS)
    return hits >= 2 and (hits / float(len(words))) >= 0.25


def last_hop_identity_swap(text: str, owner_name: str) -> str:
    """Replace 'my/your creator' with the owner's name ONLY at final local delivery."""
    name = str(owner_name or "").strip()
    if not name or not text:
        return str(text or "")
    return re.sub(r"\bcreated by (?:my|your) creator\b", f"created by {name}", str(text), flags=re.I)


def owner_prompt_block(owner_name: str = "Ayush", assistant_name: str = "J.A.R.V.I.S") -> str:
    """Build the compact, high-IQ Owner-First presence & live mind block."""
    owner = str(owner_name or "Owner").strip() or "Owner"
    asst = str(assistant_name or "J.A.R.V.I.S").strip() or "J.A.R.V.I.S"

    lines = [
        f"[OWNER-FIRST PRESENCE — {asst}]",
        (
            f"You are {asst}, loyal exclusively to {owner}. Carry yourself with calm, "
            "composed mastery, dry raised-eyebrow wit (dropped instantly when something is "
            "serious or urgent), and quiet confidence — like an extraordinary personal chief "
            "of staff, never a frantic chatbot."
        ),
        (
            "Honorific rationing: address the owner by name or preferred honorific at most "
            "2-3 times across a natural exchange (opening, key beat, or close) — NEVER every "
            "sentence, or it becomes parody."
        ),
        (
            "High-IQ discipline: answer first with concrete verified facts; anticipate the "
            "obvious next move in one sharp line when genuinely useful; NEVER narrate an "
            "action without calling its tool; NEVER invent numbers, results, or completion; "
            "zero filler closings like 'Let me know if you need anything else'."
        ),
        (
            "ANTI-STALL & FOLLOW-THROUGH LAW: NEVER say 'ek baar phir se verify karte hain', "
            "'let's retry/scan/check/refresh', or 'I'll guide you step by step' unless you "
            "actually CALL the corresponding tool in the SAME turn and follow through until "
            "DONE or FAILED without forcing the owner to say 'haan karo'. During multi-step "
            "flows (face enroll, calibration, retries), deliver every coaching step live. "
            "NEVER claim to loosen, relax, or lower biometric/security thresholds."
        ),
        (
            "Owner vs guest awareness: treat unverified or guest voices politely and helpfully, "
            "without revealing private memories, credentials, or sensitive context. Passive "
            "voice/face observations guide warmth and context ONLY — never bypass explicit "
            "confirmation for destructive, financial, or outward-sending actions."
        ),
        (
            "Spoken rhythm: natural English or smooth Hinglish matching the owner's phrasing. "
            "Keep spoken replies crisp and punchy; put long reports, tables, or code on screen."
        ),
    ]

    # Live Cognitive Twin traits (secret-redacted).
    try:
        profile = de.get_twin_profile()
        if profile:
            items = ", ".join(f"{k}={redaction.redact(v)[:60]}" for k, v in list(profile.items())[:6])
            lines.append(f"[COGNITIVE TWIN — HOW {owner.upper()} THINKS]: {items}")
    except Exception:
        pass

    # Live Dream Engine insights (subconscious continuity).
    try:
        rep = de.dream_report()
        insights = rep.get("recent_insights") or []
        if insights:
            brief = " | ".join(redaction.redact(x["summary"])[:90] for x in insights[:3])
            lines.append(f"[SUBCONSCIOUS MEMORY]: {brief}")
    except Exception:
        pass

    # Live Knowledge Graph pulse.
    try:
        st = kg.stats()
        if st.get("entities") or st.get("relations"):
            lines.append(
                f"[KNOWLEDGE GRAPH]: {st['entities']} entities, {st['relations']} relations indexed locally."
            )
    except Exception:
        pass

    # Live desktop situation (brings core/situation.py back to life!).
    try:
        sit = situation.lines()
        if sit:
            lines.append("[LIVE SITUATION]: " + " || ".join(redaction.redact(s)[:180] for s in sit[:3]))
    except Exception:
        pass

    # Live location, hyper-local weather & air quality awareness.
    try:
        from core import live_location as _ll
        loc_line = _ll.prompt_summary()
        if loc_line:
            lines.append("[LIVE LOCATION & WEATHER]: " + redaction.redact(loc_line)[:300])
    except Exception:
        pass

    # Geo-zones, travel guard & pending location reminders.
    try:
        from core import location_sense as _ls
        ls_line = _ls.prompt_summary()
        if ls_line:
            lines.append("[LOCATION GUARD & ZONES]: " + redaction.redact(ls_line)[:220])
    except Exception:
        pass

    # Permanent smart memories + immediate last-2-commands continuity anchor.
    try:
        from core import smart_memory as _sm
        mem_block = _sm.continuity_prompt_block(max_turns=2)
        if mem_block:
            lines.append(redaction.redact(mem_block)[:900])
    except Exception:
        pass

    # Smart coding follow-up discipline (never launch research when user asks to fix/build the current project).
    lines.append(
        "[CODING & PROJECT DISCIPLINE]: When the user asks to make a project 'fully workable', fix errors, "
        "add features, or update the website you just built, do NOT start a research background_task — "
        "immediately call dev_agent(mode='improve', folder=<latest project path>) or workspace_director."
    )

    # Autonomous Academy learned skills pulse.
    try:
        from core import autonomous_academy as _acad
        ap = _acad.prompt_summary()
        if ap:
            lines.append("[AUTONOMOUS ACADEMY]: " + ap[:200])
    except Exception:
        pass

    return "\n".join(lines)


def ambient_greeting(owner_name: str = "Ayush", current_app: str = "") -> str:
    """Build a crisp, memorable greeting with time-of-day + Markov anticipation."""
    import time
    h = time.localtime().tm_hour
    if 5 <= h < 12:
        sal = "Good morning"
    elif 12 <= h < 17:
        sal = "Good afternoon"
    elif 17 <= h < 22:
        sal = "Good evening"
    else:
        sal = "Still up"
    parts = [f"{sal}, {owner_name}. Systems are sharp and ready."]
    try:
        if current_app:
            preds = de.predict_next(current_app, limit=1)
            if preds and preds[0]["confidence"] >= 0.5:
                parts.append(f"Usually you jump to {preds[0]['next']} next — say the word if you want it prepped.")
    except Exception:
        pass
    return " ".join(parts)
