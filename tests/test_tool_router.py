"""Unit tests for core/tool_router.py."""
from __future__ import annotations

from core import tool_router


def test_select_tools_keeps_core_and_ranks_matches():
    decls = [
        {"name": "open_app", "tier": "core", "description": "Open a desktop application"},
        {"name": "android_control", "tier": "core", "description": "Control Android phone"},
        {"name": "gmail", "tier": "extra", "description": "Read and send emails in Gmail inbox"},
        {"name": "planet_watch", "tier": "extra", "description": "Track satellites and ISS orbits"},
        {"name": "pushup_counter", "tier": "extra", "description": "Count pushup reps using webcam"},
    ]
    picked = tool_router.select_tools(decls, "check my latest email in gmail", max_tools=3)
    names = [d["name"] for d in picked]
    assert "open_app" in names
    assert "android_control" in names
    assert "gmail" in names
    assert len(names) == 3


def test_metrics_tracking():
    tool_router.record_call("unit_test_tool", 120.0, ok=True)
    tool_router.record_call("unit_test_tool", 80.0, ok=False)
    rows = tool_router.metrics_summary(top_n=10)
    match = next((r for r in rows if r["name"] == "unit_test_tool"), None)
    assert match is not None
    assert match["calls"] >= 2
    assert match["errors"] >= 1


def test_aura_diagnostics_plugin():
    from plugins import aura_diagnostics

    assert aura_diagnostics.PLUGIN["name"] == "aura_diagnostics"
    res = aura_diagnostics.run({"action": "tools"})
    assert "status=done" in res
