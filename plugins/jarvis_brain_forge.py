"""
plugins/jarvis_brain_forge.py — AuraOS Cognitive Forge: unifies Multi-Brain
Hedged Inference (NVIDIA/OpenRouter/Groq/Ollama), Advisors deep reasoning,
Minions chunked file analysis, zero-dep Windows WinRT OCR, dual-layer
read-only SQLite explorer, and AST-allowlisted Python execution.
"""
from __future__ import annotations

from pathlib import Path

from core import (
    code_sandbox,
    hardware_advisor,
    hybrid_agents,
    multi_brain,
    outcome,
    readonly_sql,
    win_ocr,
)

PLUGIN = {
    "name": "brain_forge",
    "description": (
        "AuraOS Cognitive Forge — advanced multi-brain & local power tools. "
        "Actions: brains (status of NVIDIA/OpenRouter/Groq/Ollama + GPU sizing), "
        "hardware (detect GPU/RAM & best local model), "
        "think (Advisors Draft->Critique->Refine deep reasoning), "
        "digest (Minions parallel chunked analysis of a local file), "
        "safe_python (AST-allowlisted sandboxed Python math/JSON/regex runner), "
        "sql (dual-layer read-only SQLite query), "
        "ocr_image (zero-dependency Windows built-in WinRT OCR on an image file)."
    ),
    "tier": "core",
    "brief": "Multi-brain status, Advisors deep thinking, file digest, safe Python, RO SQL & WinRT OCR.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: brains, hardware, think, digest, safe_python, sql, ocr_image",
            },
            "prompt": {"type": "STRING", "description": "Question, task, Python code, or SQL query"},
            "path": {"type": "STRING", "description": "Local file path (for digest, sql DB, or ocr_image)"},
        },
        "required": ["action"],
    },
}


def _ask_default(text: str) -> str:
    try:
        _who, ans = multi_brain.ask_sequential(text, include_local=True)
        return ans
    except Exception:
        from core import gemini
        return str(gemini.text(text, tier=gemini.FAST) or "")


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "brains").strip().lower()
        prompt = str(p.get("prompt") or "").strip()
        path_str = str(p.get("path") or "").strip()

        if action == "hardware":
            rec = hardware_advisor.recommend_model()
            return outcome.done("brain_forge", **rec)

        if action == "brains":
            st = multi_brain.status()
            lines = [
                "PROVIDERS:",
                *[
                    f"  - {b['name']} ({'local' if b['local'] else 'cloud'}): "
                    f"{'READY' if b['configured'] else 'no key'} · primary={b['model']}"
                    for b in st["providers"]
                ],
                "",
                "FULL FAILOVER CHAIN (order tried when any model fails):",
                *[
                    f"  {i+1}. {c['slot']}  [{'READY' if c['configured'] else 'NO KEY'}]"
                    + ("  (COOLING DOWN)" if c["cooling_down"] else "")
                    for i, c in enumerate(st.get("chain") or [])
                ],
            ]
            hw = st["recommended_local"]
            summary = "\n".join(lines) + f"\n\nHardware: {hw['vram_gb']} GB VRAM / {hw['ram_gb']} GB RAM -> {hw['recommended_model']}"
            if player and hasattr(player, "show_content"):
                try:
                    player.show_content("AuraOS Multi-Brain Failover Chain", summary)
                except Exception:
                    pass
            return outcome.done(
                "brain_forge",
                configured=[b["name"] for b in st["providers"] if b["configured"]],
                connected_models=sum(1 for c in (st.get("chain") or []) if c["configured"]),
                total_models=len(st.get("chain") or []),
                omniroute_configured=bool(st.get("omniroute_configured")),
                recommended_local=hw["recommended_model"],
                vram_gb=hw["vram_gb"],
                ram_gb=hw["ram_gb"],
            )

        if action == "safe_python":
            if not prompt:
                return outcome.ask("brain_forge", "the Python code snippet to run")
            res = code_sandbox.run_python(prompt)
            if not res.ok:
                return outcome.failed("brain_forge", res.error)
            return outcome.done("brain_forge", output=res.output)

        if action == "sql":
            if not (path_str and prompt):
                return outcome.ask("brain_forge", "the SQLite database path and read-only SELECT query")
            res = readonly_sql.query_sqlite_ro(path_str, prompt)
            if player and hasattr(player, "show_content") and res["table"]:
                try:
                    player.show_content(f"SQL RO: {Path(path_str).name}", res["table"])
                except Exception:
                    pass
            return outcome.done("brain_forge", rows=len(res["rows"]), truncated=res["truncated"], table=res["table"][:600])

        if action == "ocr_image":
            if not path_str:
                return outcome.ask("brain_forge", "the image file path to OCR")
            lines = win_ocr.ocr_image_file(path_str)
            joined = "\n".join(str(x.get("line") or "") for x in lines)
            if win_ocr.asks_for_secret(joined):
                return outcome.done("brain_forge", lines=len(lines), secret_prompt_detected=True, text="[redacted — screen asks for secret/OTP/password]")
            return outcome.done("brain_forge", lines=len(lines), secret_prompt_detected=False, text=joined[:800])

        if action == "think":
            if not prompt:
                return outcome.ask("brain_forge", "the hard question to reason through with Advisors mode")
            res = hybrid_agents.run_advisors(
                prompt,
                executor_fn=_ask_default,
                advisor_fn=_ask_default,
            )
            if player and hasattr(player, "show_content"):
                try:
                    player.show_content("Advisors Deep Reasoning", f"CRITIQUE:\n{res['critique']}\n\nFINAL:\n{res['final']}")
                except Exception:
                    pass
            return outcome.done("brain_forge", answer=res["final"][:800], critiqued=bool(res["critique"]))

        if action == "digest":
            if not (path_str and prompt):
                return outcome.ask("brain_forge", "the file path and question to analyze with Minions mode")
            fp = Path(path_str).resolve()
            if not fp.is_file():
                return outcome.failed("brain_forge", f"File not found: {fp}")
            text = fp.read_text(encoding="utf-8", errors="replace")[:40000]
            res = hybrid_agents.run_minions(
                prompt,
                text,
                worker_fn=_ask_default,
                supervisor_fn=_ask_default,
            )
            return outcome.done("brain_forge", chunks_used=len(res["notes"]), answer=str(res["answer"])[:800])

        return outcome.failed("brain_forge", f"Unknown action '{action}'.")
    except Exception as e:
        return outcome.failed("brain_forge", str(e))
