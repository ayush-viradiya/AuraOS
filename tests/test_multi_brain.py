"""Tests for NVIDIA NIM preset, full multi-model failover chain & Gemini fallback."""
from __future__ import annotations

from core import failover_router, gemini, multi_brain
from providers import llm_openai


def test_nvidia_nim_and_openrouter_presets_exist():
    assert "NVIDIA NIM" in llm_openai.PRESETS
    assert llm_openai.PRESETS["NVIDIA NIM"] == "https://integrate.api.nvidia.com/v1"
    assert "OpenRouter" in llm_openai.PRESETS
    assert "Groq" in llm_openai.PRESETS


def test_multi_brain_payload_redacts_and_disables_reasoning():
    spec = multi_brain.BrainSpec(
        name="nvidia",
        base_url="https://integrate.api.nvidia.com/v1",
        model="nvidia/nemotron-3.5-lightning-30b-a3b",
        env_key="NVIDIA_API_KEY",
        disable_reasoning=True,
    )
    payload = multi_brain.build_payload(spec, "My key is ghp_1234567890abcdefghijklmnopqrstuvwxyz")
    assert payload.get("reasoning_effort") == "none"
    assert "ghp_1234567890" not in payload["messages"][0]["content"]
    assert "[REDACTED]" in payload["messages"][0]["content"]


def test_multi_brain_status_never_leaks_keys(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-SUPERSECRETVALUE1234567890")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-SUPERSECRETVALUE1234567890")
    st = multi_brain.status()
    txt = str(st)
    assert "nvapi-SUPERSECRETVALUE1234567890" not in txt
    assert "sk-or-SUPERSECRETVALUE1234567890" not in txt
    by_name = {p["name"]: p for p in st["providers"]}
    assert by_name["nvidia"]["configured"] is True
    assert by_name["openrouter"]["configured"] is True
    assert by_name["ollama"]["local"] is True
    assert len(st["chain"]) >= 7


def test_sequential_failover_walks_every_connected_model(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-fake")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-fake")
    monkeypatch.setattr(multi_brain, "_SLOT_ROUTER", failover_router.FailoverRouter(order=[], cooldown_s=60.0))

    attempted: list[str] = []

    def _fake_call(spec, prompt, *, system="", timeout_s=16.0):
        attempted.append(spec.slot_id)
        # Fail every NVIDIA model and the first OpenRouter model; succeed on second OpenRouter model
        if spec.name == "nvidia":
            raise RuntimeError("429 quota exceeded")
        if spec.name == "openrouter" and spec.model == multi_brain._DEFAULT_MODEL_LISTS["openrouter"][0]:
            raise RuntimeError("503 overloaded")
        return f"OK from {spec.slot_id}"

    monkeypatch.setattr(multi_brain, "_call_brain", _fake_call)
    who, reply = multi_brain.ask_sequential("hello world", include_local=False)
    assert who.startswith("openrouter:")
    assert reply == f"OK from {who}"
    # Confirm EVERY NVIDIA model AND first OpenRouter model were tried before winning
    assert len([x for x in attempted if x.startswith("nvidia:")]) == 3
    assert attempted[-1] == who


def test_gemini_falls_back_to_multi_brain_when_rungs_fail(monkeypatch):
    monkeypatch.setattr(gemini, "usable_rungs", lambda _ladder: [])
    monkeypatch.setattr(gemini, "api_key", lambda: "fake-key")
    monkeypatch.setattr(multi_brain, "has_cloud_key", lambda: True)
    monkeypatch.setattr(multi_brain, "ask_sequential", lambda prompt, system="", include_local=True: ("openrouter:llama", "FAILOVER_OK"))

    ans = gemini.text("test prompt", tier=gemini.FAST)
    assert ans == "FAILOVER_OK"


def test_omniroute_optional_slot_detected(monkeypatch):
    monkeypatch.setenv("OMNIROUTE_BASE_URL", "http://127.0.0.1:20128/v1")
    chain = multi_brain.all_brain_specs(include_local=False)
    assert chain[0].name == "omniroute"
    assert multi_brain.status()["omniroute_configured"] is True
