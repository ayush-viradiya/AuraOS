"""
plugins/apex_lab.py — Live control & diagnostic surface for all AuraOS Apex V2 engines.

Actions:
    status     — list all active Apex V2 subsystems & readiness
    scorecard  — run `tools.eval_suite` live (6/6 capability benchmark)
    iq         — run `tools.toolcall15_eval` live (30/30 deterministic IQ score)
    scan       — run redaction + taint + prompt-injection scan on supplied `text`
"""
from __future__ import annotations

from core import injection_scanner, outcome, redaction, skill_loader, taint_guard

PLUGIN = {
    "name": "apex_lab",
    "description": (
        "Run AuraOS Apex V2 live diagnostics, security scans, and IQ benchmarks. "
        "Actions: status (default), scorecard (6-pillar eval), iq (ToolCall-15 0-30 score), "
        "scan (check text for secrets, PII, taint & prompt injection)."
    ),
    "tier": "extra",
    "brief": "Run AuraOS Apex V2 scorecard, ToolCall-15 IQ test, and security scan.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: status (default), scorecard, iq, scan",
            },
            "text": {
                "type": "STRING",
                "description": "Text to inspect (for action='scan')",
            },
        },
    },
}

_APEX_MODULES = (
    "core.redaction",
    "core.taint_guard",
    "core.injection_scanner",
    "core.subprocess_sandbox",
    "core.pilot_rules",
    "core.pilot_dsl",
    "core.windows_sense",
    "core.control_matcher",
    "core.vision_guard",
    "core.skill_loader",
    "core.knowledge_graph",
    "core.session_compress",
    "core.rag_utils",
    "core.failover_router",
    "core.learned_router",
    "core.hybrid_agents",
    "core.worktree_sandbox",
    "core.spec_guard",
    "core.conditional_dag",
    "core.voice_ux",
    "core.voice_fx",
    "core.phone_companion",
    "core.a2a_card",
)


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "status").strip().lower()

        if action == "status":
            packs = len(skill_loader.list_skills())
            rstats = redaction.stats()
            summary = f"AuraOS Apex V2 active: {len(_APEX_MODULES)} core engines, {packs} skill packs."
            if player and hasattr(player, "show_content"):
                try:
                    player.show_content("AuraOS Apex V2 Status", summary + "\n\n" + "\n".join(f"- {m}" for m in _APEX_MODULES))
                except Exception:
                    pass
            return outcome.done(
                "apex_lab",
                engines=len(_APEX_MODULES),
                skill_packs=packs,
                redaction_scans=rstats.get("scans", 0),
                redaction_hits=rstats.get("redactions", 0),
            )

        if action == "scorecard":
            from tools import eval_suite
            rc = eval_suite.main()
            return outcome.done("apex_lab", scorecard="6/6 PASS" if rc == 0 else "CHECK_FAILURES")

        if action == "iq":
            from tools import toolcall15_eval
            res = toolcall15_eval.run_benchmark()
            if player and hasattr(player, "show_content"):
                try:
                    body = "\n".join(f"[{r['points']}/2] {r['id']} ({r['category']}): {r['note']}" for r in res["rows"])
                    player.show_content(f"ToolCall-15 IQ Score: {res['total']}/{res['max']}", body)
                except Exception:
                    pass
            return outcome.done("apex_lab", score=f"{res['total']}/{res['max']}")

        if action == "health_full":
            from tools import eval_suite, toolcall15_eval
            from core import teach_replay
            sc_ok = (eval_suite.main() == 0)
            iq = toolcall15_eval.run_benchmark()
            packs = skill_loader.list_skills()
            packs_ready = sum(
                1 for pk in packs
                if skill_loader.check_skill_readiness(pk)["ready"] and skill_loader.verify_integrity(pk)
            )
            lessons_cnt = len(teach_replay.load_lessons())
            return outcome.done(
                "apex_lab",
                scorecard="6/6 PASS" if sc_ok else "CHECK_FAILURES",
                iq_score=f"{iq['total']}/{iq['max']}",
                skill_packs=f"{packs_ready}/{len(packs)}",
                engines=len(_APEX_MODULES) + 1,
                zero_ai_lessons=lessons_cnt,
            )

        if action == "scan":
            text = str(p.get("text") or "")
            if not text.strip():
                return outcome.ask("apex_lab", "the text you want me to scan for secrets and prompt injection")
            inj = injection_scanner.scan(text)
            taint = taint_guard.auto_detect_taint(text, source_external=True)
            has_sec = redaction.contains_secret(text, include_literals=False)
            return outcome.done(
                "apex_lab",
                injection_level=inj.level.name,
                suspicious=inj.suspicious,
                taint=sorted(taint.labels),
                contains_secret=has_sec,
            )

        return outcome.failed("apex_lab", f"Unknown action '{action}'.")
    except Exception as e:
        return outcome.failed("apex_lab", str(e))
