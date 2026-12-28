"""
plugins/autonomous_academy.py — Safe Autonomous Self-Learning Academy Plugin.
"""
from __future__ import annotations

from core import autonomous_academy as acad, outcome

PLUGIN = {
    "name": "autonomous_academy",
    "description": (
        "Safe Autonomous Self-Learning Academy with live internet browsing & discovery: "
        "searches the public web safely (SSRF + prompt-injection + secret firewall), "
        "reads & synthesizes multiple sources on Windows automation, browser debugging, "
        "ethical/defensive web security, Python engineering, or ANY safe topic you ask, "
        "refines playbooks (v1->v2->v3), updates Knowledge Graph, and saves PENDING_OWNER_REVIEW "
        "proposals. Actions: start, research, stop, status, report, tracks."
    ),
    "tier": "extra",
    "brief": "Browse the web safely & learn/refine skills while idle or on any topic.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: start, continuous, research, recall, quiz, stop, status, report, tracks",
            },
            "query": {
                "type": "STRING",
                "description": "Topic to browse the web and learn (for action='research').",
            },
            "track": {
                "type": "STRING",
                "description": (
                    "Optional track: windows_mastery, browser_automation, ethical_security, "
                    "web_debugging, software_engineering, ai_agent_skills, web_research"
                ),
            },
            "count": {
                "type": "INTEGER",
                "description": "How many lessons/pages to study in this session (1-6, default 2).",
            },
        },
        "required": ["action"],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "status").strip().lower()

        if action == "tracks":
            return outcome.done("autonomous_academy", tracks=sorted(acad.CURRICULUM.keys()))

        if action == "research":
            query = str(p.get("query") or "").strip()
            if not query:
                return outcome.ask("autonomous_academy", "which topic you want me to browse and learn")
            pages = max(1, min(4, int(p.get("count") or 2)))
            track = str(p.get("track") or "web_research").strip().lower()
            res = acad.discover_and_study(
                query,
                track=track,
                max_pages=pages,
                strict_allowlist=False,
                player=player,
            )
            if not res.get("ok"):
                return outcome.failed("autonomous_academy", res.get("error") or "web research failed")
            return (
                f"Learned '{res['query']}' (v{res['version']}) from {len(res['sources'])} safe web source(s). "
                f"Summary: {res['summary']}"
            )

        if action == "start":
            track = str(p.get("track") or "").strip().lower()
            count = max(1, min(6, int(p.get("count") or 2)))
            res = acad.start_session(track=track, lessons_count=count, player=player)
            if res.get("already_running"):
                return f"Academy is already studying '{res.get('topic', '')}'."
            return outcome.started(
                "autonomous_academy",
                count=res["count"],
                tracks=res["tracks"],
                topics=res["topics"],
                message=(
                    f"Autonomous Academy started ({res['count']} safe lesson(s): "
                    + ", ".join(res["topics"])
                    + "). Proposals wait for owner review; pauses automatically if you move the mouse."
                ),
            )

        if action == "continuous":
            track = str(p.get("track") or "").strip().lower()
            cap = max(1, min(20, int(p.get("count") or 12)))
            res = acad.start_continuous_session(track=track, max_lessons=cap, player=player)
            if res.get("already_running"):
                return f"Academy is already running on '{res.get('topic', '')}'."
            focus = f" on track '{track}'" if track else ""
            return (
                f"Continuous sleep-learning mode started{focus} (up to {res['max_lessons']} safe lessons one by one). "
                "It will stop automatically when you wake up and move the mouse, or if battery drops below 25%."
            )

        if action == "recall":
            query = str(p.get("query") or "").strip()
            hits = acad.search_lessons(query, limit=5)
            if not hits:
                return f"No learned Academy lessons matched '{query}'." if query else "No Academy lessons learned yet."
            lines = [f"- [{h['track']}] **{h['topic']} (v{h['version']})**: {h['summary']}" for h in hits]
            if player is not None:
                try:
                    player.show_content(f"Academy Recall: {query or 'Latest'}", "\n\n".join(h["playbook_md"][:900] for h in hits[:3]))
                except Exception:
                    pass
            return f"Found {len(hits)} learned lesson(s): " + " | ".join(f"{h['topic']} (v{h['version']})" for h in hits)

        if action == "quiz":
            if not acad.export_lessons_text(limit=3):
                return "No Academy lessons learned yet — run 'start academy' first!"
            from plugins import study_coach
            count = max(3, min(8, int(p.get("count") or 5)))
            return study_coach.run({"action": "quiz", "source": "academy", "topic": "Autonomous Academy Learnings", "count": count}, player=player)

        if action == "stop":
            acad.stop_session()
            return outcome.done("autonomous_academy", stopped=True)

        if action == "report":
            rep = acad.morning_report()
            if player is not None:
                try:
                    player.show_content("Autonomous Academy Report", rep)
                except Exception:
                    pass
            st = acad.status()
            return (
                f"Academy has learned {st['total_lessons']} lesson(s) "
                f"({st['total_refinements']} refined), {st['pending_proposals']} proposal(s) awaiting review."
            )

        return outcome.done("autonomous_academy", **acad.status())
    except Exception as exc:
        return outcome.failed("autonomous_academy", f"academy error: {exc}")
