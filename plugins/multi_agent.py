"""
plugins/multi_agent.py — Multi-Agent Planner-Executor-Critic Team (Roadmap #2).

Coordinates three explicit specialized roles over shared context:
- Planner  : breaks the goal into small, verifiable steps
- Executor : drafts or executes concrete step outputs (read-only/safe by default)
- Critic   : reviews outputs for gaps, unsupported claims, and safety risks

Includes `compare` mode to benchmark single-agent vs Planner-Executor-Critic
side-by-side on latency and quality signals, with centralized permission checks.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from core import gemini, outcome

PLUGIN = {
    "name": "multi_agent",
    "description": (
        "Run a coordinated Planner-Executor-Critic multi-agent team on a complex "
        "goal, or compare it side-by-side against a single-agent baseline on latency "
        "and quality checks. Centralized permission check blocks unsafe actions. "
        "Actions: run (default), compare."
    ),
    "tier": "extra",
    "brief": "Planner-Executor-Critic team with single-agent comparison benchmark.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: run (default), compare",
            },
            "goal": {
                "type": "STRING",
                "description": "The task or decision to analyze.",
            },
        },
        "required": ["goal"],
    },
}

_BLOCKED_TERMS = ("delete all", "format drive", "wipe disk", "drop database", "send password")


def _permission_check(goal: str) -> tuple[bool, str]:
    low = (goal or "").lower()
    for term in _BLOCKED_TERMS:
        if term in low:
            return False, f"Blocked by centralized safety gate: contains '{term}'."
    return True, "approved"


def _run_team(goal: str) -> dict[str, Any]:
    t0 = time.monotonic()

    t_p = time.monotonic()
    plan_txt = str(
        gemini.text(
            f"You are the PLANNER role. Break this goal into 3-4 concrete, verifiable steps.\nGOAL: {goal}",
            tier=gemini.FAST,
        )
        or f"1. Clarify scope for: {goal}\n2. Gather verified facts\n3. Produce structured output\n4. Verify against goal"
    ).strip()
    planner_ms = round((time.monotonic() - t_p) * 1000.0, 1)

    t_e = time.monotonic()
    exec_txt = str(
        gemini.text(
            f"You are the EXECUTOR role. Complete the goal following this plan concisely.\nGOAL: {goal}\nPLAN:\n{plan_txt}",
            tier=gemini.SMART,
        )
        or f"Draft completed for: {goal}"
    ).strip()
    exec_ms = round((time.monotonic() - t_e) * 1000.0, 1)

    t_c = time.monotonic()
    crit_txt = str(
        gemini.text(
            f"You are the CRITIC role. Review the draft against the goal. List any missing details, "
            f"unsupported assumptions, or risks in 2-4 concise bullets.\nGOAL: {goal}\nDRAFT:\n{exec_txt}",
            tier=gemini.FAST,
        )
        or "- Check factual accuracy and verify outputs before acting."
    ).strip()
    critic_ms = round((time.monotonic() - t_c) * 1000.0, 1)

    return {
        "plan": plan_txt,
        "draft": exec_txt,
        "critique": crit_txt,
        "role_ms": {"planner": planner_ms, "executor": exec_ms, "critic": critic_ms},
        "total_ms": round((time.monotonic() - t0) * 1000.0, 1),
    }


def _run_single(goal: str) -> dict[str, Any]:
    t0 = time.monotonic()
    ans = str(gemini.text(f"Answer concisely and completely:\n{goal}", tier=gemini.SMART) or f"Single draft for: {goal}").strip()
    return {"output": ans, "total_ms": round((time.monotonic() - t0) * 1000.0, 1)}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "run").strip().lower()
        goal = str(params.get("goal") or "").strip()
        if not goal:
            return outcome.ask("multi_agent", "the goal for the team to work on")

        allowed, reason = _permission_check(goal)
        if not allowed:
            return outcome.failed("multi_agent", reason)

        if action == "compare":
            single = _run_single(goal)
            team = _run_team(goal)
            overhead_ms = round(team["total_ms"] - single["total_ms"], 1)
            report = (
                f"=== MULTI-AGENT COMPARISON ===\nGoal: {goal}\n\n"
                f"Single-Agent: {single['total_ms']} ms ({len(single['output'])} chars)\n"
                f"Team (Planner→Executor→Critic): {team['total_ms']} ms ({team['role_ms']})\n"
                f"Latency overhead: {overhead_ms:+} ms\n\n"
                f"--- PLAN ---\n{team['plan']}\n\n"
                f"--- DRAFT ---\n{team['draft']}\n\n"
                f"--- CRITIC REVIEW ---\n{team['critique']}\n"
            )
            if player and hasattr(player, "show_content"):
                try:
                    player.show_content("Multi-Agent Benchmark", report)
                except Exception:
                    pass
            return outcome.done(
                "multi_agent",
                mode="compare",
                single_ms=single["total_ms"],
                team_ms=team["total_ms"],
                overhead_ms=overhead_ms,
                critique=team["critique"][:240],
            )

        team = _run_team(goal)
        report = (
            f"=== PLANNER → EXECUTOR → CRITIC ===\nGoal: {goal}\n\n"
            f"--- PLAN ({team['role_ms']['planner']} ms) ---\n{team['plan']}\n\n"
            f"--- DRAFT ({team['role_ms']['executor']} ms) ---\n{team['draft']}\n\n"
            f"--- CRITIC ({team['role_ms']['critic']} ms) ---\n{team['critique']}\n"
        )
        if player and hasattr(player, "show_content"):
            try:
                player.show_content("Multi-Agent Team", report)
            except Exception:
                pass
        return outcome.done(
            "multi_agent",
            total_ms=team["total_ms"],
            draft=team["draft"][:400],
            critique=team["critique"][:240],
        )
    except Exception as e:
        return outcome.failed("multi_agent", str(e))
