"""Unit tests for Hybrid AI Brain route inspector (plugins/ai_router.py)."""
from __future__ import annotations

from unittest.mock import patch

from plugins import ai_router


def test_ai_router_privacy_blocks_cloud():
    with patch.object(ai_router, "_probe_ollama", return_value={"reachable": False, "latency_ms": 5.0, "models": []}):
        res = ai_router.run({"action": "route_preview", "task": "summarize my bank statement", "private": True})
    assert "cloud_allowed=false" in res
    assert "blocked_needs_consent_or_local" in res


def test_ai_router_private_uses_local_when_online():
    with patch.object(ai_router, "_probe_ollama", return_value={"reachable": True, "latency_ms": 12.0, "models": ["qwen2.5:3b"]}):
        res = ai_router.run({"action": "route_preview", "task": "read private note", "private": True})
    assert "local_ollama" in res
    assert "cloud_allowed=false" in res


def test_ai_router_status():
    with patch.object(ai_router, "_probe_ollama", return_value={"reachable": False, "latency_ms": 4.0, "models": []}):
        res = ai_router.run({"action": "status"})
    assert "status=done" in res
