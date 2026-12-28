"""
plugins/skill_packs.py — Discover, preview, and run declarative TOML Skill Packs
through AuraOS's existing `core.mission_control` engine.
"""
from __future__ import annotations

import json

from core import outcome, skill_loader

PLUGIN = {
    "name": "skill_packs",
    "description": (
        "Discover, inspect, preview, and run AuraOS's 22+ portable declarative TOML "
        "Skill Packs (research, docs, code, file hygiene, digest, lecture-to-flashcards, "
        "project preflight). Compiles directly into Mission Control plans with zero "
        "duplicate executor. Actions: list (default), inspect, preview, run."
    ),
    "tier": "core",
    "brief": "List, preview, and execute reusable TOML Skill Packs via Mission Control.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: list (default), search, verify, inspect, preview, run",
            },
            "name": {
                "type": "STRING",
                "description": "Skill pack name (for inspect, preview, run) or search query (for search)",
            },
            "inputs_json": {
                "type": "STRING",
                "description": "Optional JSON object of input values for the skill pack",
            },
        },
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "list").strip().lower()

        if action == "list":
            packs = skill_loader.list_skills()
            summary = "\n".join(f"- {p.name} [{p.category}] v{p.version}: {p.description}" for p in packs)
            if player and hasattr(player, "show_content") and summary:
                try:
                    player.show_content(f"Skill Packs ({len(packs)})", summary)
                except Exception:
                    pass
            return outcome.done(
                "skill_packs",
                count=len(packs),
                skills=[p.name for p in packs],
            )

        if action == "search":
            query = str(params.get("name") or "").strip()
            hits = skill_loader.find_skills(query)
            return outcome.done(
                "skill_packs",
                query=query,
                matches=[p.name for p in hits],
            )

        if action == "verify":
            packs = skill_loader.list_skills()
            results = [skill_loader.check_skill_readiness(p) for p in packs]
            ready_count = sum(1 for r in results if r["ready"] and r["integrity_ok"])
            broken = [r for r in results if not (r["ready"] and r["integrity_ok"])]
            return outcome.done(
                "skill_packs",
                total=len(results),
                ready=ready_count,
                issues=broken,
            )

        name = str(params.get("name") or "").strip()
        if not name:
            return outcome.ask("skill_packs", "which skill pack name you want to use")

        pack = skill_loader.get_skill(name)
        if pack is None:
            return outcome.failed("skill_packs", f"Skill pack '{name}' not found.")

        if action == "inspect":
            return outcome.done(
                "skill_packs",
                name=pack.name,
                version=pack.version,
                category=pack.category,
                description=pack.description,
                inputs=list(pack.inputs),
                required_tools=list(pack.required_tools),
                step_count=len(pack.steps),
                sha256=pack.sha256[:12],
            )

        raw_inputs = params.get("inputs_json") or "{}"
        try:
            args = json.loads(raw_inputs) if isinstance(raw_inputs, str) else dict(raw_inputs)
            if not isinstance(args, dict):
                args = {}
        except Exception:
            return outcome.failed("skill_packs", "inputs_json must be a valid JSON object.")

        steps, missing = skill_loader.compile_to_mission_steps(pack, args)
        if missing:
            return outcome.ask(
                "skill_packs",
                f"the missing input(s) for '{pack.name}': {', '.join(missing)}",
            )

        if action == "preview":
            return outcome.done(
                "skill_packs",
                name=pack.name,
                preview=True,
                steps=steps,
            )

        if action == "run":
            from plugins import mission_control as mc
            return mc.run(
                {
                    "action": "start",
                    "goal": f"Skill Pack: {pack.name} — {pack.description}",
                    "steps_json": json.dumps(steps),
                },
                player=player,
                session_memory=session_memory,
            )

        return outcome.failed("skill_packs", f"Unknown action '{action}'. Use list, inspect, preview, or run.")
    except Exception as e:
        return outcome.failed("skill_packs", str(e))
