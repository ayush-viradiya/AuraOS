"""
tools/eval_suite.py — Repeatable end-to-end AuraOS capability & latency scorecard.

Checks all 6 upgrade pillars safely without modifying user data, launching
apps, or calling paid cloud APIs.

Run:
    python -m tools.eval_suite
"""
from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

import numpy as np

from core import (
    failover_router,
    fast_commands,
    knowledge_graph as kg,
    outcome,
    phone_companion,
    pilot_dsl,
    pilot_rules,
    redaction,
    session_compress,
    skill_loader,
    voice_fx,
    windows_sense,
)


def _check(name: str, fn) -> tuple[str, bool, float, str]:
    t0 = time.perf_counter()
    try:
        detail = str(fn() or "ok")
        ms = (time.perf_counter() - t0) * 1000.0
        return name, True, ms, detail
    except Exception as exc:
        ms = (time.perf_counter() - t0) * 1000.0
        return name, False, ms, f"{type(exc).__name__}: {exc}"


def _eval_redaction() -> str:
    wrapped = outcome.untrusted("web", "key=ghp_1234567890abcdefghijklmnopqrstuvwxyz OTP: 918273 card=4111-1111-1111-1111")
    out = outcome.normalize_result("web_search", wrapped)
    assert out.startswith("<<<UNTRUSTED source=web>>>")
    assert "ghp_1234567890" not in out and "918273" not in out and "4111-1111-1111-1111" not in out
    return "markers+tokens+otp+luhn ok"


def _eval_pilot() -> str:
    assert pilot_rules.is_blocked_app("Bitwarden")
    assert not pilot_rules.is_blocked_app("Calculator")
    assert pilot_rules.unproved_numbers("Answer is 999", "Display is 42") == ["999"]
    cmds = pilot_dsl.LineBuffer().feed('switch "Notepad"\nclick_names "One" "Plus"\nverify "42"\n')
    assert [c.op for c in cmds] == ["switch", "click_names", "verify"]
    pb = windows_sense.build_context_playbook("Search YouTube", "Google Chrome")
    assert "SOCIAL MEDIA" in pb and "WEB BROWSER" in pb
    assert fast_commands.match_fast_command("readiness check")[0] == "aura_diagnostics"
    return "rules+dsl+playbooks+fast ok"


def _eval_skills() -> str:
    packs = skill_loader.list_skills()
    assert len(packs) == 22
    ready = sum(1 for p in packs if skill_loader.check_skill_readiness(p)["ready"] and skill_loader.verify_integrity(p))
    assert ready == 22
    return f"{ready}/22 packs verified"


def _eval_memory() -> str:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        db = Path(td) / "kg.sqlite3"
        kg.add_relation("AuraOS", "uses", "PyQt6", db_path=db)
        assert len(kg.neighbors("AuraOS", db_path=db)) == 1
    turns = [{"role": "user", "text": f"msg {i}"} for i in range(14)]
    assert session_compress.consolidate(turns, keep_recent=4)["compressed_count"] == 10
    return "kg+compression ok"


def _eval_failover() -> str:
    r = failover_router.FailoverRouter(order=["a", "b"], cooldown_s=30)
    who, val = r.execute({"a": lambda: (_ for _ in ()).throw(RuntimeError("429")), "b": lambda: "ok"})
    assert who == "b" and val == "ok" and r.available_order()[0] == "b"
    return "cooldown+failover ok"


def _eval_fx_and_mobile() -> str:
    sr = 24000
    w = 0.5 * np.sin(2.0 * np.pi * 220.0 * np.linspace(0, 0.1, int(sr * 0.1), dtype=np.float32))
    out = voice_fx.apply_fx(w, sr, "cinematic")
    assert out.shape == w.shape and float(np.max(np.abs(out))) <= 0.921
    tok = phone_companion.make_pairing_token()
    assert phone_companion.verify_pairing_token(tok, tok)
    assert phone_companion.is_tailnet_url("https://demo.tail123.ts.net")
    return "dsp_fx+tailnet_auth ok"


def main() -> int:
    checks = [
        ("Phase 1: Redaction & Untrusted Firewall", _eval_redaction),
        ("Phase 2: Pilot Safety, DSL & Playbooks", _eval_pilot),
        ("Phase 3: 22 Declarative Skill Packs", _eval_skills),
        ("Phase 4: Knowledge Graph & Compression", _eval_memory),
        ("Phase 5: Multi-Provider Failover", _eval_failover),
        ("Phase 6: DSP Voice FX & Mobile Auth", _eval_fx_and_mobile),
    ]
    failed = 0
    print("\n=== AuraOS Capability Scorecard ===")
    for name, fn in checks:
        label, ok, ms, detail = _check(name, fn)
        mark = "PASS" if ok else "FAIL"
        if not ok:
            failed += 1
        print(f"[{mark}] {label:<42} {ms:6.1f} ms  ({detail})")
    print(f"===================================\nResult: {len(checks) - failed}/{len(checks)} passed\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
