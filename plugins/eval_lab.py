"""
plugins/eval_lab.py — Safe Evaluation & Rehearsal Lab for Aura OS.

Runs safe, zero-side-effect benchmark checks across Aura's core subsystems,
records timestamped scorecards in `memory/eval_runs/`, and compares against the
previous run to catch regressions early.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from core import outcome

PLUGIN = {
    "name": "eval_lab",
    "description": (
        "Run Aura OS's safe Evaluation & Rehearsal Lab scorecard across core "
        "subsystems (plugin/action discovery, hybrid memory latency, conversation "
        "correction safety, browser DOM ambiguity guard, Android/scrcpy readiness), "
        "save snapshots, and compare against the previous run. "
        "Actions: run (default), history, compare."
    ),
    "tier": "extra",
    "brief": "Run safe subsystem scorecards and compare against previous runs.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: run (default), history, compare",
            },
        },
    },
}

_BASE_DIR = Path(__file__).resolve().parent.parent
_RUNS_DIR = _BASE_DIR / "memory" / "eval_runs"


def _timed(fn) -> tuple[bool, float, str]:
    t0 = time.monotonic()
    try:
        detail = str(fn())
        return True, round((time.monotonic() - t0) * 1000.0, 1), detail
    except Exception as exc:
        return False, round((time.monotonic() - t0) * 1000.0, 1), f"{type(exc).__name__}: {exc}"


def _run_suite() -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def _check_plugins():
        from core.plugin_loader import discover_plugins
        reg = discover_plugins(_BASE_DIR / "plugins", set(), logger=lambda _m: None)
        rej = sum(1 for r in reg._all_records if not r.valid and not r.builtin)
        if rej > 0:
            raise RuntimeError(f"{rej} plugin(s) rejected")
        return f"{len(reg._plugins)} active, 0 rejected"

    def _check_memory():
        from core import hybrid_memory
        hits = hybrid_memory.search("aura", limit=3)
        st = hybrid_memory.stats()
        return f"{st['total_entries']} entries, {len(hits)} hits"

    def _check_conversation():
        from core import conversation
        c = conversation.correction("open spotify, no actually open notepad")
        if c is None or c.tool != "open_app" or "notepad" not in c.request.lower():
            raise RuntimeError("Correction rewrite failed")
        if conversation.correction("open spotify and delete files") is not None:
            raise RuntimeError("Unsafe multi-action rewrite allowed")
        return "correction & multi-action guard OK"

    def _check_browser_dom():
        from core import browser_dom
        sample = [
            {"role": "button", "name": "Save", "visible": True, "enabled": True, "in_viewport": True, "context": "header", "rect": {"x": 10, "y": 10, "width": 50, "height": 24}},
            {"role": "button", "name": "Save", "visible": True, "enabled": True, "in_viewport": True, "context": "footer", "rect": {"x": 10, "y": 500, "width": 50, "height": 24}},
        ]
        res = browser_dom.match_controls(sample, "Save")
        if res.status != "ambiguous":
            raise RuntimeError(f"Expected ambiguous on duplicates, got {res.status}")
        return "duplicate guard OK"

    def _check_tooling():
        from core import android_bridge
        adb = bool(android_bridge.find_adb())
        scrcpy = bool(android_bridge.find_scrcpy())
        return f"ADB={'OK' if adb else 'NO'}, scrcpy={'OK' if scrcpy else 'NO'}"

    def _check_chrome_bridge():
        from core import chrome_bridge
        ok = chrome_bridge.host_installed()
        return f"host_installed={ok}"

    for label, fn in (
        ("plugin_discovery", _check_plugins),
        ("hybrid_memory", _check_memory),
        ("conversation_guard", _check_conversation),
        ("browser_dom_guard", _check_browser_dom),
        ("android_tooling", _check_tooling),
        ("chrome_bridge", _check_chrome_bridge),
    ):
        ok, ms, detail = _timed(fn)
        checks.append({"name": label, "ok": ok, "ms": ms, "detail": detail})

    passed = sum(1 for c in checks if c["ok"])
    total = len(checks)
    run_doc = {
        "timestamp": time.time(),
        "passed": passed,
        "total": total,
        "score_pct": round((passed / total) * 100.0, 1) if total else 0.0,
        "total_ms": round(sum(c["ms"] for c in checks), 1),
        "checks": checks,
    }
    _RUNS_DIR.mkdir(parents=True, exist_ok=True)
    snap = _RUNS_DIR / f"eval_{int(run_doc['timestamp'])}.json"
    snap.write_text(json.dumps(run_doc, indent=2), encoding="utf-8")
    return run_doc


def _recent_runs(limit: int = 5) -> list[dict[str, Any]]:
    if not _RUNS_DIR.is_dir():
        return []
    files = sorted(_RUNS_DIR.glob("eval_*.json"), reverse=True)
    out = []
    for f in files[:limit]:
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except Exception:
            continue
    return out


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        action = str((parameters or {}).get("action") or "run").strip().lower()

        if action == "history":
            runs = _recent_runs(6)
            brief = [{"score_pct": r["score_pct"], "passed": r["passed"], "total": r["total"], "total_ms": r["total_ms"]} for r in runs]
            return outcome.done("eval_lab", count=len(brief), runs=brief)

        if action == "compare":
            runs = _recent_runs(2)
            if len(runs) < 2:
                return outcome.done("eval_lab", message="Need at least 2 saved eval runs to compare.")
            cur, prev = runs[0], runs[1]
            delta_score = round(cur["score_pct"] - prev["score_pct"], 1)
            delta_ms = round(cur["total_ms"] - prev["total_ms"], 1)
            return outcome.done(
                "eval_lab",
                current_score=cur["score_pct"],
                previous_score=prev["score_pct"],
                score_delta=delta_score,
                latency_delta_ms=delta_ms,
            )

        doc = _run_suite()
        lines = [
            "=== AURA EVALUATION & REHEARSAL LAB ===",
            f"Score: {doc['passed']}/{doc['total']} ({doc['score_pct']}%) in {doc['total_ms']} ms",
            "",
        ]
        for c in doc["checks"]:
            mark = "PASS" if c["ok"] else "FAIL"
            lines.append(f"  [{mark}] {c['name']} ({c['ms']} ms) — {c['detail']}")
        report = "\n".join(lines)
        if player and hasattr(player, "show_content"):
            try:
                player.show_content("Aura Eval Lab Scorecard", report)
            except Exception:
                pass
        return outcome.done(
            "eval_lab",
            passed=doc["passed"],
            total=doc["total"],
            score_pct=doc["score_pct"],
            total_ms=doc["total_ms"],
        )
    except Exception as e:
        return outcome.failed("eval_lab", str(e))
