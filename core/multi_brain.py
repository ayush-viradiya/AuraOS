"""
core/multi_brain.py — Unified Multi-Model Failover & Hedged Router for AuraOS.

Keeps ALL configured providers & models connected in ONE priority cascade:
    Gemini (core/gemini.py)
      -> NVIDIA NIM (multiple free/NIM models)
      -> OpenRouter (multiple :free / frontier models)
      -> Groq (ultra-fast LPU models)
      -> Optional OmniRoute / custom OpenAI-compatible proxy (`OMNIROUTE_BASE_URL`)
      -> Local Ollama (auto-sized via `core.hardware_advisor.recommend_model()`)

If ANY model fails (429 quota, timeout, 5xx, empty reply, connection error),
ONLY that model enters cooldown and the request automatically flows to the
NEXT connected model in the chain.

Security:
- Scrubs outgoing prompts through `core.redaction.redact()` before any cloud call.
- Sets `reasoning_effort="none"` on Nemotron models to save latency & tokens.
- Reads keys from env vars OR `config/api_keys.json` (via `memory.config_manager`).
- Never prints, logs, or returns raw API keys.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

import httpx

from core import failover_router, hardware_advisor, redaction


@dataclass(frozen=True)
class BrainSpec:
    name: str
    base_url: str
    model: str
    env_key: str
    is_local: bool = False
    disable_reasoning: bool = False

    @property
    def slot_id(self) -> str:
        return f"{self.name}:{self.model}"


_DEFAULT_MODEL_LISTS: dict[str, tuple[str, ...]] = {
    "nvidia": (
        "nvidia/nemotron-3.5-lightning-30b-a3b",
        "meta/llama-3.3-70b-instruct",
        "deepseek-ai/deepseek-r1-distill-llama-8b",
    ),
    "openrouter": (
        "nvidia/nemotron-3.5-lightning:free",
        "meta-llama/llama-3.3-70b-instruct:free",
        "qwen/qwen-2.5-72b-instruct:free",
    ),
    "groq": (
        "llama-3.3-70b-versatile",
        "llama-3.1-8b-instant",
    ),
}


def _load_cfg() -> dict[str, Any]:
    try:
        from memory import config_manager
        cfg = config_manager.load_api_keys() if hasattr(config_manager, "load_api_keys") else {}
        return cfg if isinstance(cfg, dict) else {}
    except Exception:
        return {}


def _models_for(provider: str, single_env: str, list_env: str, cfg_key: str) -> list[str]:
    # Priority: explicit list env -> single model env -> config list -> built-in curated list
    raw_list = str(os.environ.get(list_env) or "").strip()
    if raw_list:
        items = [m.strip() for m in raw_list.split(",") if m.strip()]
        if items:
            return items
    single = str(os.environ.get(single_env) or "").strip()
    cfg = _load_cfg()
    cfg_val = cfg.get(cfg_key)
    defaults = list(_DEFAULT_MODEL_LISTS.get(provider, ()))
    if isinstance(cfg_val, list):
        extra = [str(m).strip() for m in cfg_val if str(m).strip()]
        if extra:
            defaults = extra
    elif isinstance(cfg_val, str) and cfg_val.strip():
        extra = [m.strip() for m in cfg_val.split(",") if m.strip()]
        if extra:
            defaults = extra
    if single:
        return [single] + [m for m in defaults if m != single]
    return defaults


def _omniroute_url() -> str:
    env_u = str(os.environ.get("OMNIROUTE_BASE_URL") or "").strip()
    if env_u:
        return env_u
    return str(_load_cfg().get("omniroute_base_url") or "").strip()


def default_brains() -> list[BrainSpec]:
    """One primary BrainSpec per vendor (backwards-compatible summary list)."""
    rec = hardware_advisor.recommend_model()
    nv = _models_for("nvidia", "AURA_NVIDIA_MODEL", "AURA_NVIDIA_MODELS", "nvidia_models")
    or_m = _models_for("openrouter", "AURA_OPENROUTER_MODEL", "AURA_OPENROUTER_MODELS", "openrouter_models")
    gq = _models_for("groq", "AURA_GROQ_MODEL", "AURA_GROQ_MODELS", "groq_models")
    brains = [
        BrainSpec(
            name="nvidia",
            base_url="https://integrate.api.nvidia.com/v1",
            model=nv[0],
            env_key="NVIDIA_API_KEY",
            disable_reasoning=True,
        ),
        BrainSpec(
            name="openrouter",
            base_url="https://openrouter.ai/api/v1",
            model=or_m[0],
            env_key="OPENROUTER_API_KEY",
            disable_reasoning=True,
        ),
        BrainSpec(
            name="groq",
            base_url="https://api.groq.com/openai/v1",
            model=gq[0],
            env_key="GROQ_API_KEY",
        ),
        BrainSpec(
            name="ollama",
            base_url=os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1"),
            model=os.environ.get("AURA_OLLAMA_MODEL", rec["recommended_model"]),
            env_key="",
            is_local=True,
        ),
    ]
    omni = _omniroute_url()
    if omni:
        brains.insert(
            0,
            BrainSpec(
                name="omniroute",
                base_url=omni.rstrip("/"),
                model=str(os.environ.get("AURA_OMNIROUTE_MODEL") or _load_cfg().get("omniroute_model") or "auto"),
                env_key="OMNIROUTE_API_KEY",
                is_local=("127.0.0.1" in omni or "localhost" in omni),
            ),
        )
    return brains


def all_brain_specs(*, include_local: bool = True) -> list[BrainSpec]:
    """Full ordered multi-model failover chain across every provider."""
    rec = hardware_advisor.recommend_model()
    specs: list[BrainSpec] = []

    omni = _omniroute_url()
    if omni:
        specs.append(BrainSpec(
            name="omniroute",
            base_url=omni.rstrip("/"),
            model=str(os.environ.get("AURA_OMNIROUTE_MODEL") or _load_cfg().get("omniroute_model") or "auto"),
            env_key="OMNIROUTE_API_KEY",
            is_local=("127.0.0.1" in omni or "localhost" in omni),
        ))

    for m in _models_for("nvidia", "AURA_NVIDIA_MODEL", "AURA_NVIDIA_MODELS", "nvidia_models"):
        specs.append(BrainSpec(
            name="nvidia",
            base_url="https://integrate.api.nvidia.com/v1",
            model=m,
            env_key="NVIDIA_API_KEY",
            disable_reasoning=True,
        ))
    for m in _models_for("openrouter", "AURA_OPENROUTER_MODEL", "AURA_OPENROUTER_MODELS", "openrouter_models"):
        specs.append(BrainSpec(
            name="openrouter",
            base_url="https://openrouter.ai/api/v1",
            model=m,
            env_key="OPENROUTER_API_KEY",
            disable_reasoning=True,
        ))
    for m in _models_for("groq", "AURA_GROQ_MODEL", "AURA_GROQ_MODELS", "groq_models"):
        specs.append(BrainSpec(
            name="groq",
            base_url="https://api.groq.com/openai/v1",
            model=m,
            env_key="GROQ_API_KEY",
        ))
    if include_local:
        specs.append(BrainSpec(
            name="ollama",
            base_url=os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1"),
            model=os.environ.get("AURA_OLLAMA_MODEL", rec["recommended_model"]),
            env_key="",
            is_local=True,
        ))
    return specs


_ROUTER = failover_router.FailoverRouter(order=["nvidia", "openrouter", "groq", "ollama"], cooldown_s=60.0)
_SLOT_ROUTER = failover_router.FailoverRouter(order=[], cooldown_s=60.0)


def _sync_slot_order(specs: list[BrainSpec]) -> None:
    ids = [s.slot_id for s in specs]
    with _SLOT_ROUTER._lock:
        for sid in ids:
            if sid not in _SLOT_ROUTER.order:
                _SLOT_ROUTER.order.append(sid)
                _SLOT_ROUTER._health.setdefault(sid, failover_router.ProviderHealth(sid))


def _key_for(spec: BrainSpec) -> str:
    if spec.env_key:
        env_val = str(os.environ.get(spec.env_key) or "").strip()
        if env_val:
            return env_val
    if spec.is_local or not spec.env_key:
        return ""
    cfg = _load_cfg()
    direct = str(cfg.get(spec.env_key.lower()) or "").strip()
    if direct:
        return direct
    provs = cfg.get("providers") or {}
    if isinstance(provs, dict):
        for section in provs.values():
            if isinstance(section, dict):
                url = str(section.get("base_url") or "").lower()
                api_k = str(section.get("api_key") or "").strip()
                if api_k and spec.name in url:
                    return api_k
    return ""


def has_cloud_key() -> bool:
    """True if at least one non-local multi-brain API key or OmniRoute proxy is configured."""
    if _omniroute_url():
        return True
    for spec in default_brains():
        if not spec.is_local and _key_for(spec):
            return True
    return False


def save_provider_key(provider: str, api_key: str, models: list[str] | None = None) -> dict[str, Any]:
    """Persist a provider API key (and optional model priority list) via config_manager."""
    from memory import config_manager
    p = str(provider or "").strip().lower()
    key_map = {
        "nvidia": ("nvidia_api_key", "nvidia_models"),
        "openrouter": ("openrouter_api_key", "openrouter_models"),
        "groq": ("groq_api_key", "groq_models"),
        "omniroute": ("omniroute_api_key", "omniroute_model"),
    }
    if p not in key_map:
        raise ValueError(f"Unsupported provider '{provider}'. Choose: nvidia, openrouter, groq, omniroute.")
    k_field, m_field = key_map[p]
    updates: dict[str, Any] = {k_field: str(api_key or "").strip()}
    if models:
        clean = [str(m).strip() for m in models if str(m).strip()]
        updates[m_field] = clean[0] if p == "omniroute" else clean
    config_manager.update_config(**updates)
    return {"provider": p, "saved": bool(updates[k_field]), "models_set": bool(models)}


def build_payload(spec: BrainSpec, prompt: str, *, system: str = "", max_tokens: int = 800, temperature: float = 0.4) -> dict[str, Any]:
    """Build an OpenAI-compatible chat payload with egress redaction for cloud calls."""
    user_text = prompt if spec.is_local else redaction.redact(prompt)
    messages: list[dict[str, str]] = []
    if system:
        messages.append({"role": "system", "content": system if spec.is_local else redaction.redact(system)})
    messages.append({"role": "user", "content": user_text})
    payload: dict[str, Any] = {
        "model": spec.model,
        "messages": messages,
        "max_tokens": int(max_tokens),
        "temperature": float(temperature),
    }
    if spec.disable_reasoning and "nemotron" in spec.model.lower():
        payload["reasoning_effort"] = "none"
    return payload


def _call_brain(
    spec: BrainSpec,
    prompt: str,
    *,
    system: str = "",
    timeout_s: float = 18.0,
    max_tokens: int = 800,
    temperature: float = 0.4,
) -> str | None:
    key = _key_for(spec)
    if not spec.is_local and not key:
        raise RuntimeError(f"missing {spec.env_key}")
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    if spec.name == "openrouter":
        headers["HTTP-Referer"] = "https://github.com/auraos"
        headers["X-Title"] = "AuraOS JARVIS"
    url = spec.base_url.rstrip("/") + "/chat/completions"
    payload = build_payload(spec, prompt, system=system, max_tokens=max_tokens, temperature=temperature)
    with httpx.Client(timeout=timeout_s) as client:
        resp = client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()
    choices = data.get("choices") or []
    if not choices:
        return None
    msg = choices[0].get("message") or {}
    content = str(msg.get("content") or "").strip()
    return content or None


def configured_specs(*, include_local: bool = True) -> list[BrainSpec]:
    """Return every connected BrainSpec in priority failover order."""
    out: list[BrainSpec] = []
    for spec in all_brain_specs(include_local=include_local):
        if spec.is_local or _key_for(spec):
            out.append(spec)
    return out


def ask_sequential(
    prompt: str,
    *,
    system: str = "",
    include_local: bool = True,
    timeout_s: float = 16.0,
    max_tokens: int = 800,
    temperature: float = 0.4,
) -> tuple[str, str]:
    """Try EVERY connected model in order until one succeeds.
    Failed models cool down independently so the next call skips them immediately.
    Returns `(slot_id, reply_text)`.
    """
    specs = configured_specs(include_local=include_local)
    if not specs:
        raise RuntimeError("No multi-brain models configured.")
    _sync_slot_order(specs)
    handlers = {
        s.slot_id: (
            lambda sp=s: _call_brain(
                sp,
                prompt,
                system=system,
                timeout_s=timeout_s,
                max_tokens=max_tokens,
                temperature=temperature,
            )
        )
        for s in specs
    }
    return _SLOT_ROUTER.execute(handlers)


def ask_hedged(
    prompt: str,
    *,
    system: str = "",
    patience_s: float = 4.5,
    include_local: bool = True,
) -> tuple[str, str]:
    """Ask configured brains with hedged racing; returns `(winner_name, reply_text)`."""
    specs = configured_specs(include_local=include_local)
    if not specs:
        raise RuntimeError("No candidate providers configured for hedged execution.")
    _sync_slot_order(specs)
    handlers = {
        s.slot_id: (lambda sp=s: _call_brain(sp, prompt, system=system))
        for s in specs
    }
    return _SLOT_ROUTER.execute_hedged(handlers, patience_s=patience_s)


def status() -> dict[str, Any]:
    """Return secret-free configuration status for all providers and full model chain."""
    specs = default_brains()
    chain = all_brain_specs(include_local=True)
    _sync_slot_order(chain)
    health_map = {h["name"]: h for h in _SLOT_ROUTER.status()}
    rec = hardware_advisor.recommend_model()
    return {
        "providers": [
            {
                "name": s.name,
                "model": s.model,
                "configured": True if s.is_local else bool(_key_for(s)),
                "local": s.is_local,
                "base_url": s.base_url,
            }
            for s in specs
        ],
        "chain": [
            {
                "slot": s.slot_id,
                "provider": s.name,
                "model": s.model,
                "configured": True if s.is_local else bool(_key_for(s)),
                "local": s.is_local,
                "cooling_down": bool((health_map.get(s.slot_id) or {}).get("cooling_down")),
                "avg_ms": (health_map.get(s.slot_id) or {}).get("avg_ms", 0.0),
                "errors": (health_map.get(s.slot_id) or {}).get("errors", 0),
                "last_error": (health_map.get(s.slot_id) or {}).get("last_error", ""),
            }
            for s in chain
        ],
        "omniroute_configured": bool(_omniroute_url()),
        "recommended_local": rec,
        "router_health": _SLOT_ROUTER.status(),
    }
