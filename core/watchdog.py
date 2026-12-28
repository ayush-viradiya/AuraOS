"""
core/watchdog.py — Self-Healing Live Subsystem Watchdog for AuraOS.

Monitors registered subsystems (CameraHub, Voice ID, Face Lock, Telegram, etc.)
via lightweight probe functions and runs each subsystem's auto-recovery hook
with cooldown backoff whenever a fault is detected.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable, Optional


class LiveWatchdog:
    def __init__(self, recovery_cooldown_s: float = 15.0):
        self._lock = threading.RLock()
        self._services: dict[str, dict[str, Any]] = {}
        self._cooldown_s = max(2.0, float(recovery_cooldown_s))

    def register(
        self,
        name: str,
        probe: Callable[[], bool],
        recover: Optional[Callable[[], Any]] = None,
    ) -> None:
        key = str(name or "").strip()
        if not key or not callable(probe):
            return
        with self._lock:
            self._services[key] = {
                "probe": probe,
                "recover": recover,
                "healthy": None,
                "failures": 0,
                "recoveries": 0,
                "last_check": "",
                "last_recover_ts": None,
                "recovering": False,
                "last_error": "",
            }

    def check_all(self, auto_recover: bool = True) -> dict[str, Any]:
        now = time.monotonic()
        now_str = time.strftime("%H:%M:%S")
        with self._lock:
            items = list(self._services.items())

        results: dict[str, dict[str, Any]] = {}
        healthy_count = 0

        for name, svc in items:
            ok = False
            err = ""
            try:
                ok = bool(svc["probe"]())
            except Exception as exc:
                ok = False
                err = str(exc)

            recovered = False
            if not ok and auto_recover and callable(svc["recover"]):
                with self._lock:
                    last = svc["last_recover_ts"]
                    repair = not svc["recovering"] and (last is None or now - last >= self._cooldown_s)
                    if repair:
                        svc["last_recover_ts"] = now
                        svc["recovering"] = True
                if repair:
                    try:
                        svc["recover"]()
                        ok = bool(svc["probe"]())
                        recovered = ok
                        if ok:
                            with self._lock:
                                svc["recoveries"] += 1
                        else:
                            err = "probe still failing after recovery"
                    except Exception as rexc:
                        err = f"recover failed: {rexc}"
                    finally:
                        with self._lock:
                            svc["recovering"] = False

            with self._lock:
                svc["healthy"] = ok
                svc["last_check"] = now_str
                svc["last_error"] = err if not ok else ""
                if not ok:
                    svc["failures"] += 1

            if ok:
                healthy_count += 1

            results[name] = {
                "healthy": ok,
                "recovered": recovered,
                "failures": svc["failures"],
                "recoveries": svc["recoveries"],
                "last_error": svc["last_error"],
            }

        total = len(items)
        return {
            "total": total,
            "healthy": healthy_count,
            "all_healthy": (healthy_count == total),
            "services": results,
            "checked_at": now_str,
        }

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                name: {
                    "healthy": s["healthy"],
                    "failures": s["failures"],
                    "recoveries": s["recoveries"],
                    "last_check": s["last_check"],
                    "last_error": s["last_error"],
                }
                for name, s in self._services.items()
            }


_WATCHDOG = LiveWatchdog()


def watchdog() -> LiveWatchdog:
    return _WATCHDOG
