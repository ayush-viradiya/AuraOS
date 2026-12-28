"""Explicit response preferences, topic briefings and workflow suggestions."""
from __future__ import annotations

from core import adaptive, outcome, project_memory

PLUGIN_SETTINGS = {
    "namespace": adaptive.NAMESPACE,
    "title": "ADAPTIVE ASSISTANT",
    "fields": [
        {"key": key, "label": label, "type": "choice",
         "options": list(adaptive.OPTIONS[key]), "default": adaptive.DEFAULTS[key]}
        for key, label in (("language", "Response language"), ("length", "Response length"), ("teaching", "Teaching style"),
                           ("suggestions", "Suggest workflows during check-ins"))
    ],
}

PLUGIN = {
    "name": "adaptive_assistant",
    "tier": "extra",
    "brief": "Remember response and teaching preferences, recap a topic or suggest recurring workflows.",
    "description": (
        "Use profile to view defaults. Save response language, length and teaching style "
        "with set. Use set or reset only when the user explicitly asks "
        "for a lasting preference. Use brief to reconstruct a project or study topic from "
        "local notes, chats, reports and mission checkpoints. Use suggest to show repeated mission patterns without running them."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "profile, set, reset, brief, suggest"},
            "language": {"type": "STRING", "description": "auto, hinglish, hindi or english"},
            "length": {"type": "STRING", "description": "auto, brief or detailed"},
            "teaching": {"type": "STRING", "description": "auto, example, steps or guided"},
            "suggestions": {"type": "STRING", "description": "on or off for routine hints at check-ins"},
            "topic": {"type": "STRING", "description": "Distinctive topic keywords for a briefing"},
        },
        "required": ["action"],
    },
}


def _brief(topic, player):
    if not topic:
        return outcome.ask("adaptive_assistant", "Which topic should I look up?")
    records = project_memory.analyze(topic, limit=12, infer=False)
    sections = []
    for source, label in (("long_term", "Saved facts"), ("chat", "Conversation"),
                          ("report", "Reports"), ("mission", "Mission checkpoints")):
        hits = [h for h in records if h["source"] == source][:2]
        if hits:
            sections.append(label + "\n" + project_memory.render("related", hits))
    if not sections:
        return outcome.ask("adaptive_assistant", "No complete match. Which name or keywords should I try?")
    text = "\n\n".join(sections)
    if player:
        player.show_content(f"Topic recap · {topic}", text)
    return outcome.done("adaptive_assistant", sources=len(sections)) + "\n" + outcome.untrusted(
        "topic-recap", text
    )


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "profile").strip().lower()
        if action == "brief":
            return _brief(str(params.get("topic") or "").strip(), player)
        if action == "suggest":
            patterns = adaptive.patterns()
            if not patterns:
                return outcome.done("adaptive_assistant", message="No repeated multi-step pattern yet.")
            text = "\n".join(f"{p['count']} times · {p['sequence']}" for p in patterns)
            if player:
                player.show_content("Recurring workflows", text)
            return outcome.done("adaptive_assistant", workflows=text, executed=False)
        if action == "profile":
            profile = adaptive.preferences()
        elif action == "set":
            changes = {k: str(params[k]).strip().lower() for k in adaptive.OPTIONS if k in params}
            profile = adaptive.set_preferences(changes)
        elif action == "reset":
            profile = adaptive.set_preferences(adaptive.DEFAULTS)
        else:
            return outcome.failed("adaptive_assistant", "Unknown preference action.")
        return outcome.done("adaptive_assistant", **profile,
                            style=adaptive.style_prompt(profile) or "Use normal conversational defaults.")
    except Exception as exc:
        return outcome.failed("adaptive_assistant", str(exc))
