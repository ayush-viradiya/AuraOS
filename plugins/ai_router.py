"""
plugins/ai_router.py — Hybrid AI Brain Route Inspector & Privacy Guard for Aura OS.

Roadmap Proposal #12:
- Shows which local and cloud AI routes are active, on cooldown, or reachable.
- Explains the exact recommended route (local vs cloud) for any task based on
  privacy sensitivity, offline preference, and latency.
- Zero silent cloud uploads: never sends private context anywhere during preview.
"""
from __future__ import annotations

import time
import urllib.request

from core import gemini, outcome

PLUGIN = {
    "name": "ai_router",
    "description": (
        "Inspect and preview Aura OS's Hybrid AI Brain routing between local "
        "(Ollama/sidecar) and cloud (Gemini/Groq) models. Shows active provider "
        "health, cooldowns, privacy-safe route recommendations, and local Ollama "
        "latency. Actions: status (default), route_preview, check_local."
    ),
    "tier": "core",
    "brief": "Inspect Hybrid AI Brain routing, privacy recommendations, and local model status.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: status (default), route_preview, check_local",
            },
            "task": {
                "type": "STRING",
                "description": "Task description for route_preview.",
            },
            "private": {
                "type": "BOOLEAN",
                "description": "True if the task contains private/sensitive data that must stay local.",
            },
            "offline": {
                "type": "BOOLEAN",
                "description": "True if the task must run offline without cloud calls.",
            },
        },
    },
}


def _probe_ollama(base_url: str = "http://127.0.0.1:11434", timeout: float = 2.5) -> dict:
    t0 = time.monotonic()
    try:
        req = urllib.request.Request(f"{base_url.rstrip('/')}/api/tags", method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            import json
            data = json.loads(resp.read().decode("utf-8", "replace") or "{}")
            models = [m.get("name") for m in (data.get("models") or []) if m.get("name")]
            return {
                "reachable": True,
                "latency_ms": round((time.monotonic() - t0) * 1000.0, 1),
                "models": models[:8],
            }
    except Exception as exc:
        return {
            "reachable": False,
            "latency_ms": round((time.monotonic() - t0) * 1000.0, 1),
            "error": f"{type(exc).__name__}: {exc}",
            "models": [],
        }


def _recommend_route(task: str, private: bool, offline: bool, local_ok: bool) -> dict:
    low = (task or "").lower()
    needs_vision = any(w in low for w in ("screen", "image", "photo", "screenshot", "camera", "look at"))
    needs_search = any(w in low for w in ("news", "today", "latest", "weather", "price", "search web"))
    is_sensitive = private or any(w in low for w in ("password", "api key", "secret", "bank", "aadhaar", "pan card", "private"))

    if offline or is_sensitive:
        if local_ok:
            return {
                "route": "local_ollama",
                "cloud_allowed": False,
                "reason": "Private or offline task routed strictly to local Ollama (no data leaves this laptop).",
            }
        return {
            "route": "blocked_needs_consent_or_local",
            "cloud_allowed": False,
            "reason": "Task is private/offline, but local Ollama is not running. Start Ollama or explicitly approve cloud use.",
        }
    if needs_search:
        return {
            "route": "cloud_search_rest",
            "cloud_allowed": True,
            "reason": "Live web grounding requires cloud REST search (with DDG fallback if quota is exhausted).",
        }
    if needs_vision:
        return {
            "route": "cloud_gemini_smart",
            "cloud_allowed": True,
            "reason": "Multimodal vision task uses Gemini SMART ladder with automatic timeout and fallback.",
        }
    return {
        "route": "cloud_fast_with_local_fallback",
        "cloud_allowed": True,
        "reason": "Standard task uses FAST ladder (Live/REST) and falls back cleanly to local Ollama if quota runs dry.",
    }


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "status").strip().lower()

        if action == "check_local":
            local = _probe_ollama()
            return outcome.done("ai_router", **local)

        local = _probe_ollama()
        if action == "route_preview":
            task = str(params.get("task") or "general request").strip()
            rec = _recommend_route(
                task,
                private=bool(params.get("private", False)),
                offline=bool(params.get("offline", False)),
                local_ok=bool(local.get("reachable")),
            )
            return outcome.done("ai_router", task=task[:80], local_ready=bool(local.get("reachable")), **rec)

        # status
        cooldowns = {}
        try:
            raw_cd = getattr(gemini, "_cooldowns", {}) or {}
            now = time.monotonic()
            for model, until in raw_cd.items():
                rem = int(until - now)
                if rem > 0:
                    cooldowns[str(model)] = f"{rem}s"
        except Exception:
            pass

        summary_lines = [
            "=== AURA HYBRID AI BRAIN ===",
            f"Local Ollama: {'ONLINE (' + str(local['latency_ms']) + ' ms)' if local['reachable'] else 'OFFLINE'}",
            f"Local Models: {', '.join(local['models']) if local['models'] else '(none detected)'}",
            f"Cloud Cooldowns: {cooldowns if cooldowns else 'None — all rungs ready'}",
        ]
        text = "\n".join(summary_lines)
        if player and hasattr(player, "show_content"):
            try:
                player.show_content("Hybrid AI Brain", text)
            except Exception:
                pass
        return outcome.done(
            "ai_router",
            local_reachable=bool(local.get("reachable")),
            local_latency_ms=local.get("latency_ms"),
            local_models=local.get("models") or [],
            cooldowns=cooldowns,
        )
    except Exception as e:
        return outcome.failed("ai_router", str(e))
