"""Tests for Wave 2 (Master Smart Plan V2): Hedged racing, Learned Router, Hybrid Agents & Voice UX."""
from __future__ import annotations

import time

from core import failover_router, hybrid_agents, learned_router, voice_ux


def test_failover_router_hedged_promotes_fast_winner():
    router = failover_router.FailoverRouter(order=["slow", "fast"], cooldown_s=30.0)

    def slow_fn():
        time.sleep(0.5)
        return "from-slow"

    def fast_fn():
        time.sleep(0.02)
        return "from-fast"

    who, val = router.execute_hedged({"slow": slow_fn, "fast": fast_fn}, patience_s=0.08, per_call_timeout_s=2.0)
    assert who == "fast" and val == "from-fast"
    assert router.available_order()[0] == "fast"  # sticky winner promotion!


def test_learned_router_respects_min_samples_and_picks_best():
    lr = learned_router.LearnedRouter(min_samples=3)
    assert lr.choose("fix python traceback", ["local", "cloud"], default="local") == "local"

    for _ in range(3):
        lr.observe("fix python bug", "local", success=False, feedback=0.2)
        lr.observe("fix python error", "cloud", success=True, feedback=0.95)
    assert lr.choose("debug python function", ["local", "cloud"], default="local") == "cloud"


def test_hybrid_agents_advisors_and_minions():
    adv = hybrid_agents.run_advisors(
        "Explain caching",
        executor_fn=lambda p: "refined answer" if "CRITIQUE:" in p else "initial draft",
        advisor_fn=lambda p: "mention TTL and eviction",
    )
    assert adv["draft"] == "initial draft"
    assert "TTL" in adv["critique"]
    assert adv["final"] == "refined answer"

    long_ctx = ("fact line\n" * 60) + "TARGET_VALUE=42\n"
    mn = hybrid_agents.run_minions(
        "What is TARGET_VALUE?",
        long_ctx,
        worker_fn=lambda p: "TARGET_VALUE=42" if "TARGET_VALUE=42" in p else "",
        supervisor_fn=lambda p: "42" if "TARGET_VALUE=42" in p else "unknown",
        max_chunk_chars=300,
    )
    assert mn["answer"] == "42"


def test_voice_ux_echo_barge_in_and_short_clip():
    said = "The weather in Pune today is twenty eight degrees and sunny outside"
    assert voice_ux.is_past_echo("weather in Pune today is twenty eight", said)
    assert not voice_ux.is_past_echo("what about Mumbai tomorrow evening", said)

    # Stop words cut off BOTH thinking and speaking
    assert voice_ux.should_barge_in("thinking", "ruko", said)
    assert voice_ux.should_barge_in("speaking", "stop", said)
    # Normal speech must NOT cut off thinking!
    assert not voice_ux.should_barge_in("thinking", "please check my calendar tomorrow morning", said)
    assert voice_ux.should_barge_in("speaking", "please check my calendar tomorrow morning", said)

    assert voice_ux.too_short_to_judge("yes")
    assert not voice_ux.too_short_to_judge("yes please proceed")
