"""
core/failover_router.py — OmniRoute-style multi-provider failover pool with cooldowns.

Tracks per-provider failures, rate-limit cooldowns, and average latency so
AuraOS can transparently step through an ordered provider chain
(e.g., gemini -> groq -> openrouter_free -> ollama_local) with zero stalls.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Callable


@dataclass
class ProviderHealth:
    name: str
    calls: int = 0
    errors: int = 0
    cooldown_until: float = 0.0
    last_error: str = ""
    avg_ms: float = 0.0


class FailoverRouter:
    """Thread-safe ordered failover router with per-provider cooldown tracking."""

    def __init__(self, order: list[str] | None = None, cooldown_s: float = 45.0):
        self.order: list[str] = list(order or ["gemini", "groq", "openrouter", "ollama"])
        self.cooldown_s = float(cooldown_s)
        self._lock = threading.Lock()
        self._health: dict[str, ProviderHealth] = {n: ProviderHealth(n) for n in self.order}

    def available_order(self, now: float | None = None) -> list[str]:
        t = time.monotonic() if now is None else now
        with self._lock:
            ready = [n for n in self.order if self._health.setdefault(n, ProviderHealth(n)).cooldown_until <= t]
            # If every provider is cooling down, try them in original order rather than deadlocking.
            return ready if ready else list(self.order)

    def record_success(self, name: str, elapsed_ms: float) -> None:
        with self._lock:
            h = self._health.setdefault(name, ProviderHealth(name))
            h.calls += 1
            h.cooldown_until = 0.0
            h.avg_ms = elapsed_ms if h.calls == 1 else (h.avg_ms * 0.7 + elapsed_ms * 0.3)

    def record_failure(self, name: str, error: str, *, cooldown_s: float | None = None, now: float | None = None) -> None:
        t = time.monotonic() if now is None else now
        cd = self.cooldown_s if cooldown_s is None else float(cooldown_s)
        with self._lock:
            h = self._health.setdefault(name, ProviderHealth(name))
            h.calls += 1
            h.errors += 1
            h.last_error = str(error or "")[:160]
            h.cooldown_until = t + max(0.0, cd)

    def execute(self, handlers: dict[str, Callable[[], Any]]) -> tuple[str, Any]:
        """Try available providers in order, returning `(provider_name, result)`."""
        errors: list[str] = []
        for name in self.available_order():
            fn = handlers.get(name)
            if fn is None:
                continue
            t0 = time.monotonic()
            try:
                res = fn()
                if res is not None:
                    self.record_success(name, (time.monotonic() - t0) * 1000.0)
                    return name, res
                self.record_failure(name, "returned None")
                errors.append(f"{name}: None")
            except Exception as exc:
                self.record_failure(name, f"{type(exc).__name__}: {exc}")
                errors.append(f"{name}: {type(exc).__name__}")
        raise RuntimeError("All providers failed: " + "; ".join(errors or ["none configured"]))

    def status(self, now: float | None = None) -> list[dict[str, Any]]:
        t = time.monotonic() if now is None else now
        with self._lock:
            out: list[dict[str, Any]] = []
            for n in self.order:
                h = self._health.setdefault(n, ProviderHealth(n))
                out.append({
                    "name": n,
                    "calls": h.calls,
                    "errors": h.errors,
                    "avg_ms": round(h.avg_ms, 1),
                    "cooling_down": h.cooldown_until > t,
                    "last_error": h.last_error,
                })
            return out

    def promote(self, name: str) -> None:
        """Sticky adaptive routing: move the winning provider to index 0."""
        with self._lock:
            if name in self.order and self.order[0] != name:
                self.order.remove(name)
                self.order.insert(0, name)

    def execute_hedged(
        self,
        handlers: dict[str, Callable[[], Any]],
        *,
        patience_s: float = 4.5,
        per_call_timeout_s: float = 15.0,
    ) -> tuple[str, Any]:
        """Race providers with hedged launch (inspired by OpenUltron PilotRules.quickest).

        Starts route 0 immediately. If no valid reply arrives within `patience_s`,
        launches the next route in parallel while earlier routes stay in flight.
        First non-None result wins and is promoted to index 0.
        """
        candidates = [n for n in self.available_order() if n in handlers]
        if not candidates:
            raise RuntimeError("No candidate providers configured for hedged execution.")

        done_ev = threading.Event()
        win_lock = threading.Lock()
        winner: dict[str, Any] = {}
        errors: list[str] = []
        active_threads: list[threading.Thread] = []

        def _worker(name: str, fn: Callable[[], Any]) -> None:
            t0 = time.monotonic()
            try:
                res = fn()
                if res is not None:
                    elapsed = (time.monotonic() - t0) * 1000.0
                    self.record_success(name, elapsed)
                    with win_lock:
                        if not done_ev.is_set():
                            winner["name"] = name
                            winner["value"] = res
                            done_ev.set()
                    return
                self.record_failure(name, "returned None")
                with win_lock:
                    errors.append(f"{name}: None")
            except Exception as exc:
                self.record_failure(name, f"{type(exc).__name__}: {exc}")
                with win_lock:
                    errors.append(f"{name}: {type(exc).__name__}")

        for i, name in enumerate(candidates):
            if done_ev.is_set():
                break
            t = threading.Thread(target=_worker, args=(name, handlers[name]), daemon=True)
            active_threads.append(t)
            t.start()
            # Wait `patience_s` before hedging the next route.
            if i < len(candidates) - 1 and done_ev.wait(timeout=max(0.05, float(patience_s))):
                break

        if not done_ev.is_set():
            done_ev.wait(timeout=max(0.1, float(per_call_timeout_s)))

        if "name" in winner:
            self.promote(winner["name"])
            return winner["name"], winner["value"]
        raise RuntimeError("All hedged providers failed: " + "; ".join(errors or ["timeout"]))
