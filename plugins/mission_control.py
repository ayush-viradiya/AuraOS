"""
plugins/mission_control.py — Cross-Domain Mission Orchestrator plugin for Aura OS.

Plans and runs tracked multi-step missions across Laptop, Android Phone,
Telegram Bot, and Hybrid Memory with a live HUD checklist, progress tracking, and abort.
"""
from __future__ import annotations

import json

from core import mission_control, mission_plan, outcome

PLUGIN = {
    "name": "mission_control",
    "description": (
        "Run tracked, multi-step cross-domain missions spanning laptop apps, "
        "Android phone actions, Telegram bot alerts, and hybrid memory searches — "
        "with a live checklist on the HUD, one active mission at a time, persistence, and abort. "
        "Actions: preview, start, list, status, recovery, resume, verify, abort, pause, continue, change."
    ),
    "tier": "core",
    "brief": "Run tracked cross-domain multi-step missions with live HUD checklist.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "pause/continue gate the active mission. change replaces one exact pending target. resume restarts an unfinished checkpoint by ID. Also preview, start, list, status, recovery, verify, abort.",
            },
            "kind": {"type": "STRING", "description": "For change only, open_app or memory_search."},
            "old_target": {"type": "STRING", "description": "Exact pending app name or memory query."},
            "new_target": {"type": "STRING", "description": "New app name or query explicitly requested."},
            "goal": {
                "type": "STRING",
                "description": "Overall mission goal for preview or start.",
            },
            "topics": {
                "type": "ARRAY", "items": {"type": "STRING"},
                "description": "One to eight project memory queries instead of steps_json. Searches saved facts, chats and reports.",
            },
            "output": {"type": "STRING", "description": "For topics use screen (default), markdown or pdf."},
            "filename": {"type": "STRING", "description": "New .md filename for topic exports, without folders."},
            "budget_s": {"type": "INTEGER", "description": "Time budget per attempt, 1 to 900 seconds. Default 120."},
            "steps_json": {
                "type": "STRING",
                "description": (
                    "JSON array of step objects: "
                    "[{\"kind\":\"open_app|phone_op|memory_search|write_file|to_pdf|telegram|wait|note\","
                    "\"title\":\"...\",\"args\":{...}}]. Use {last} in write_file/telegram to "
                    "pass the previous step's output; use telegram with {\"action\":\"file\"} "
                    "to beam the PDF created by to_pdf. Optional step id names an output. "
                    "Set input_from on write_file or to_pdf to reuse a named earlier output "
                    "instead of the previous one. A write_file can combine a list of input IDs. "
                    "Only independent memory_search, note or wait steps may set depends_on "
                    "to [] or a list of earlier IDs. Omit for sequential execution. Use preview to check the plan without running it."
                ),
            },
            "query": {
                "type": "STRING",
                "description": "Optional goal keywords for recovery of unfinished work. Review only.",
            },
            "mission_id": {
                "type": "STRING",
                "description": "Mission ID for status or recovery. Required for verify or explicitly requested resume.",
            },
        },
        "required": ["action"],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "list").strip().lower()

        if action == "list":
            items = mission_control.list_missions(limit=8)
            return outcome.done("mission_control", count=len(items), missions=items)

        if action == "recovery":
            mid = str(params.get("mission_id") or "").strip()
            if mid:
                record = mission_control.load_mission(mid)
                if not record or record.get("status") not in {"failed", "blocked", "aborted", "unconfirmed"}:
                    return outcome.failed("mission_control", "No unfinished checkpoint for that ID.")
            else:
                matches = list(mission_control.recovery_candidates(str(params.get("query") or "")))
                if not matches:
                    return outcome.done("mission_control", count=0, message="No matching unfinished work.")
                if len(matches) > 1:
                    choices = [f"{m['id']} {str(m['goal'])[:80]}" for m in matches[:4]]
                    return outcome.ask("mission_control", "Which unfinished mission do you mean?",
                                       choices=outcome.untrusted("missions", " / ".join(choices)))
                record = matches[0]
            review = mission_control.recovery_review(record)
            if player:
                player.show_content("Mission recovery", review)
            return outcome.done("mission_control", executed=False, id=record["id"]) + "\n" + outcome.untrusted(
                "mission-review", review
            )

        if action in ("resume", "verify"):
            mid = str(params.get("mission_id") or "").strip()
            if not mid:
                return outcome.ask("mission_control", "the mission ID")
            if action == "resume":
                m = mission_control.resume_mission(mid, player, budget_s=params.get("budget_s"))
                return outcome.started("mission_control", id=mid, attempt=m["attempt"])
            m = mission_control.load_mission(mid)
            if not m:
                return outcome.failed("mission_control", "Mission not found.")
            issue = mission_plan.verify_outputs(m["steps"])
            if issue:
                return outcome.unverified("mission_control", issue, id=mid)
            if (m["status"] != "done" or not m["steps"]
                    or any(s["status"] != "done" for s in m["steps"])):
                return outcome.unverified("mission_control", "Mission incomplete.", id=mid)
            files = sum(s["kind"] in mission_plan.FILES for s in m["steps"])
            return outcome.done("mission_control", id=mid, files_checked=files,
                                recorded_steps=len(m["steps"]), external_actions_rechecked=False)

        if action == "status":
            mid = str(params.get("mission_id") or "").strip()
            if not mid:
                items = mission_control.list_missions(limit=1)
                mid = items[0]["id"] if items else ""
            m = mission_control.load_mission(mid) if mid else None
            if not m:
                return outcome.failed("mission_control", "Mission not found.")
            return outcome.done(
                "mission_control",
                id=m["id"],
                mission_status=m["status"], attempt=m.get("attempt", 1),
            ) + "\n" + outcome.untrusted("mission-status", mission_control.format_checklist(m))

        if action == "change":
            mid, number = mission_control.change_pending(
                str(params.get("kind") or ""), str(params.get("old_target") or ""),
                str(params.get("new_target") or ""), str(params.get("mission_id") or ""))
            if player:
                current = mission_control.load_mission(mid)
                if current:
                    player.show_content("Aura Mission Control", mission_control.format_checklist(current))
            return outcome.done("mission_control", id=mid, changed_step=number, target=params["new_target"])

        if action in ("pause", "continue"):
            mid = mission_control.pause_current(action == "pause", str(params.get("mission_id") or ""))
            if not mid:
                return outcome.failed("mission_control", "No matching active mission.")
            return outcome.done("mission_control", id=mid, paused=action == "pause", in_flight_may_finish=True)

        if action == "abort":
            ok = mission_control.abort_current()
            if not ok:
                return outcome.failed("mission_control", "No active mission.")
            return outcome.started("mission_control", cancellation_requested=True)

        if action in ("preview", "start"):
            goal = str(params.get("goal") or "").strip()
            raw_steps = params.get("steps_json") or "[]"
            if not goal:
                return outcome.ask("mission_control", "the mission goal")
            budget = mission_plan.budget_seconds(params.get("budget_s"))
            if "topics" in params:
                if params.get("steps_json"):
                    return outcome.ask("mission_control", "choose either topics or steps_json")
                steps = mission_plan.topic_plan(params["topics"], params.get("output") or "screen",
                                                params.get("filename"))
            else:
                try:
                    steps = json.loads(raw_steps) if isinstance(raw_steps, str) else raw_steps
                except ValueError as e:
                    return outcome.failed("mission_control", f"Invalid steps_json: {e}")
            if not isinstance(steps, list) or not steps:
                return outcome.failed("mission_control", "steps_json must be a non-empty JSON array")
            if action == "preview":
                plan = mission_control.plan_steps(steps)
                checklist = mission_control.format_checklist(
                    {"goal": goal, "id": "preview", "status": "planned", "budget_s": budget, "steps": plan}
                )
                if player:
                    player.show_content("Mission preview", checklist)
                return outcome.done("mission_control", executed=False, checklist=checklist)
            m = mission_control.start_mission(goal, steps, player=player, budget_s=budget)
            return outcome.started("mission_control", id=m["id"], goal=goal, steps=len(m["steps"]))

        return outcome.failed("mission_control", f"Unknown action: {action}")
    except Exception as e:
        return outcome.failed("mission_control", str(e))
