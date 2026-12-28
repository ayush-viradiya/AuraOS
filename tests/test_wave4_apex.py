"""Tests for Wave 4 (Master Smart Plan V2): spec_guard, canonical signing, conditional DAG, A2A."""
from __future__ import annotations

import pytest

from core import a2a_card, conditional_dag, skill_loader, spec_guard


def test_spec_guard_hardcoded_tier_and_benchmark_gate():
    # AI cannot downgrade MANUAL or REVIEW edits to AUTO!
    assert spec_guard.assign_risk_tier("CHANGE_SECURITY", requested_tier="AUTO") == spec_guard.MANUAL
    assert spec_guard.assign_risk_tier("PATCH_PROMPT", requested_tier="AUTO") == spec_guard.REVIEW
    assert spec_guard.assign_risk_tier("SET_TIMEOUT") == spec_guard.AUTO

    ok = spec_guard.benchmark_gate({"a": 0.70, "b": 0.80}, {"a": 0.75, "b": 0.82})
    assert ok.approved is True

    reg = spec_guard.benchmark_gate({"a": 0.70, "b": 0.80}, {"a": 0.90, "b": 0.70})
    assert reg.approved is False and "regression" in reg.reason

    flat = spec_guard.benchmark_gate({"a": 0.70}, {"a": 0.71})
    assert flat.approved is False


def test_canonical_manifest_hmac_signing():
    pack = skill_loader.get_skill("topic-research")
    assert pack is not None
    sig = skill_loader.sign_manifest_hmac(pack, "test-signing-key-123")
    assert len(sig) == 64
    assert skill_loader.verify_manifest_hmac(pack, sig, "test-signing-key-123")
    assert not skill_loader.verify_manifest_hmac(pack, sig, "wrong-key")


def test_conditional_dag_prunes_inactive_branches_and_blocks_cycles():
    dag = conditional_dag.ConditionalDAG()
    dag.connect("start", "rain_branch", condition="rain == True")
    dag.connect("start", "sun_branch", condition="rain == False")
    dag.connect("rain_branch", "end")
    dag.connect("sun_branch", "end")

    out = dag.execute(
        {
            "start": lambda ctx: "ok",
            "rain_branch": lambda ctx: "take umbrella",
            "sun_branch": lambda ctx: "wear sunglasses",
            "end": lambda ctx: "done",
        },
        initial_ctx={"rain": True},
    )
    assert "rain_branch" in out["results"]
    assert "sun_branch" in out["skipped"]
    assert out["results"]["end"] == "done"

    cyc = conditional_dag.ConditionalDAG()
    cyc.connect("a", "b")
    cyc.connect("b", "a")
    with pytest.raises(ValueError):
        cyc.execution_stages()

    with pytest.raises(ValueError):
        conditional_dag.safe_eval("__import__('os').system('ls')", {})


def test_a2a_card_auth_and_jsonrpc():
    card = a2a_card.build_agent_card("AuraOS", "https://pc.tailnet.ts.net/", ["research", "code"])
    assert card["name"] == "AuraOS" and len(card["skills"]) == 2

    tok = "super-secret-a2a-token-999"
    assert a2a_card.verify_bearer(tok, f"Bearer {tok}")
    assert not a2a_card.verify_bearer(tok, "Bearer wrong")

    store = a2a_card.A2ATaskStore()
    send_res = store.handle_jsonrpc(
        {"jsonrpc": "2.0", "id": 1, "method": "tasks/send", "params": {"message": "ping"}},
        lambda msg: f"echo:{msg}",
    )
    tid = send_res["result"]["id"]
    assert send_res["result"]["output"] == "echo:ping"

    get_res = store.handle_jsonrpc({"jsonrpc": "2.0", "id": 2, "method": "tasks/get", "params": {"id": tid}}, lambda m: m)
    assert get_res["result"]["state"] == "completed"

    cancel_res = store.handle_jsonrpc({"jsonrpc": "2.0", "id": 3, "method": "tasks/cancel", "params": {"id": tid}}, lambda m: m)
    assert cancel_res["result"]["state"] == "canceled"
