"""
plugins/dream_engine.py — AuraOS Dream Engine (Project Lucid Twin).

Combines REM-style memory consolidation, zero-LLM Markov workflow anticipation,
and an inspectable Cognitive Twin profile — 100% local & privacy-first.
"""
from __future__ import annotations

from core import dream_engine as de, outcome

PLUGIN = {
    "name": "dream_engine",
    "description": (
        "AuraOS Dream Engine (Project Lucid Twin) — your local subconscious "
        "intelligence layer: REM-style memory consolidation, zero-LLM Markov "
        "anticipation of your next app/workflow, and an inspectable Cognitive Twin "
        "profile of how you think, write, and decide. "
        "Actions: report (default), dream (consolidate), predict, learn_flow, "
        "set_trait, twin_profile, clear."
    ),
    "tier": "core",
    "brief": "Run Dream consolidation, predict next workflow, or inspect your Cognitive Twin.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: report, dream, predict, learn_flow, set_trait, twin_profile, clear",
            },
            "current": {"type": "STRING", "description": "Current app/context (for predict or learn_flow source)"},
            "next_item": {"type": "STRING", "description": "Next app/context (for learn_flow destination)"},
            "trait_key": {"type": "STRING", "description": "Cognitive Twin trait key (e.g. tone, coding_style, brevity)"},
            "trait_value": {"type": "STRING", "description": "Cognitive Twin trait value"},
        },
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "report").strip().lower()

        if action == "dream":
            res = de.consolidate_cycle()
            text = "\n".join(f"- {x}" for x in res["insights"]) or "No new insights yet."
            if player and hasattr(player, "show_content"):
                try:
                    player.show_content("Dream Engine Consolidation", text)
                except Exception:
                    pass
            return outcome.done("dream_engine", **res)

        if action == "learn_flow":
            src = str(p.get("current") or "").strip()
            dst = str(p.get("next_item") or "").strip()
            if not (src and dst):
                return outcome.ask("dream_engine", "both the current and next app/context")
            de.record_transition(src, dst)
            return outcome.done("dream_engine", learned=f"{src} -> {dst}")

        if action == "predict":
            cur = str(p.get("current") or "").strip()
            if not cur:
                return outcome.ask("dream_engine", "the current app or context to predict from")
            preds = de.predict_next(cur)
            return outcome.done("dream_engine", current=cur, predictions=preds)

        if action == "set_trait":
            k = str(p.get("trait_key") or "").strip()
            v = str(p.get("trait_value") or "").strip()
            if not (k and v):
                return outcome.ask("dream_engine", "both trait_key and trait_value")
            saved = de.set_twin_trait(k, v)
            return outcome.done("dream_engine", **saved)

        if action == "twin_profile":
            prof = de.get_twin_profile()
            if player and hasattr(player, "show_content") and prof:
                try:
                    body = "\n".join(f"- {k}: {v}" for k, v in prof.items())
                    player.show_content("Cognitive Twin Profile", body)
                except Exception:
                    pass
            return outcome.done("dream_engine", traits=prof)

        if action == "clear":
            de.clear_all()
            return outcome.done("dream_engine", cleared=True)

        if action == "report":
            cur = str(p.get("current") or "").strip()
            rep = de.dream_report(current_context=cur)
            if player and hasattr(player, "show_content"):
                try:
                    lines = ["Subconscious Insights:"]
                    for r in rep["recent_insights"]:
                        lines.append(f"  - [{r['kind']}] {r['summary']}")
                    if rep["predictions"]:
                        lines.append("\nPredicted Next:")
                        for pr in rep["predictions"]:
                            lines.append(f"  - {pr['next']} ({int(pr['confidence']*100)}%)")
                    if rep["twin_profile"]:
                        lines.append("\nCognitive Twin:")
                        for k, v in rep["twin_profile"].items():
                            lines.append(f"  - {k}: {v}")
                    player.show_content("Dream Engine Report", "\n".join(lines))
                except Exception:
                    pass
            return outcome.done("dream_engine", **rep)

        return outcome.failed("dream_engine", f"Unknown action '{action}'.")
    except Exception as e:
        return outcome.failed("dream_engine", str(e))
