"""Explicit communication preferences and local, read-only workflow hints."""
from __future__ import annotations

import time
from collections import Counter

from memory import config_manager


NAMESPACE = "adaptive_assistant"
OPTIONS = {
    "language": {
        "auto": "",
        "hinglish": "Reply in conversational Hindi mixed with English (Hinglish). Use Roman script for text.",
        "hindi": "Reply in Hindi. Keep code, file names and identifiers unchanged.",
        "english": "Reply in English.",
    },
    "length": {
        "auto": "",
        "brief": "Lead with the answer. Keep the first reply short.",
        "detailed": "Explain important steps, assumptions and tradeoffs.",
    },
    "teaching": {
        "auto": "",
        "example": "When teaching, start with a concrete example, then explain the principle.",
        "guided": "When tutoring, give one hint at a time and let the user try.",
        "steps": "When explaining a process, use short numbered steps and a final check.",
    },
    "suggestions": {"off": "", "on": ""},
}
DEFAULTS = {key: next(iter(values)) for key, values in OPTIONS.items()}


def preferences():
    stored = config_manager.get_plugin_config(NAMESPACE)
    profile = DEFAULTS.copy()
    for key, choices in OPTIONS.items():
        value = stored.get(key)
        if isinstance(value, str) and value in choices:
            profile[key] = value
    return profile


def set_preferences(changes):
    if not changes:
        raise ValueError("Choose a response length, teaching style or suggestion setting.")
    for key, value in changes.items():
        if key not in OPTIONS or value not in OPTIONS[key]:
            raise ValueError(f"Invalid preference for {key}")
    config_manager.save_plugin_config(NAMESPACE, changes)
    saved = preferences()
    if any(saved[key] != val for key, val in changes.items()):
        raise RuntimeError("Could not verify saved preferences.")
    return saved


def style_prompt(profile=None):
    if not config_manager.get_plugin_enabled(NAMESPACE):
        return ""
    profile = preferences() if profile is None else profile
    instructions = [OPTIONS[k][profile.get(k, "auto")] for k in ("language", "length", "teaching")]
    if not any(instructions):
        return ""
    return " ".join(["Use these defaults unless the current request says otherwise.",
                     *filter(None, instructions)])


# Only fixed labels can appear in an automatic check-in. Do not include goals,
# tool arguments, results, contact names or document paths.
LABELS = {
    "open_app": "open an app",
    "phone_op": "use the phone",
    "memory_search": "look up notes",
    "write_file": "prepare a document",
    "to_pdf": "create a PDF",
    "telegram": "use Telegram",
}


def patterns():
    from core import mission_control

    counts = Counter()
    now = time.time()
    for mission in mission_control.recent_records(40):
        if mission.get("status") != "done":
            continue
        try:
            if not 0 <= now - float(mission["created_at"]) <= 30 * 86400:
                continue
            steps = mission["steps"]
            if not all(step["status"] == "done" for step in steps):
                continue
            kinds = tuple(step["kind"] for step in steps if step["kind"] not in ("note", "wait"))
            if 2 <= len(kinds) <= 8 and all(k in LABELS for k in kinds):
                counts[kinds] += 1
        except (TypeError, KeyError, ValueError):
            continue
    return [{"sequence": " → ".join(LABELS[k] for k in kinds), "count": count}
            for kinds, count in counts.most_common(3) if count >= 3]


def checkin_hint():
    if not config_manager.get_plugin_enabled(NAMESPACE) or preferences()["suggestions"] != "on":
        return ""
    matches = patterns()
    if not matches:
        return ""
    best = matches[0]
    return (f"A sequence occurred in {best['count']} completed missions recently. "
            f"{best['sequence']}. If relevant, offer to preview a similar plan. "
            "Do not start anything or assume the same details.")
