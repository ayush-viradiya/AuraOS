"""
core/camera_hub.py — Shared, reference-counted Camera Frame Hub for AuraOS.

Prevents DirectShow/MSMF webcam collisions and reduces CPU/RAM usage by sharing
one live camera stream across Face Lock, Face Memory, Sentry Mode, and Presence Guard.
Opens lazily on first consumer and closes automatically when the last consumer releases.
"""
from __future__ import annotations

import threading
import time
from typing import Optional

import numpy as np

from core import cameras


class CameraHub:
    """Thread-safe singleton-style shared webcam reader."""

    def __init__(self, target_fps: float = 12.0):
        self._lock = threading.RLock()
        self._consumers: dict[str, int] = {}
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._latest: Optional[np.ndarray] = None
        self._latest_ts: float = 0.0
        self._target_fps = max(2.0, min(30.0, float(target_fps)))

    def acquire(self, consumer: str) -> None:
        name = str(consumer or "default").strip()
        with self._lock:
            self._consumers[name] = self._consumers.get(name, 0) + 1
            if self._thread is None or not self._thread.is_alive():
                self._stop.clear()
                self._thread = threading.Thread(
                    target=self._run,
                    daemon=True,
                    name="aura-camera-hub",
                )
                self._thread.start()

    def release(self, consumer: str) -> None:
        name = str(consumer or "default").strip()
        with self._lock:
            if self._consumers.get(name, 0) > 1:
                self._consumers[name] -= 1
            else:
                self._consumers.pop(name, None)
            if not self._consumers:
                self._stop.set()
                self._latest = None
                self._latest_ts = 0.0

    def healthy(self) -> bool:
        """An idle hub needs no camera. Active readers need a recent frame."""
        with self._lock:
            return not self._consumers or bool(
                self._thread and self._thread.is_alive() and self._latest is not None
                and time.monotonic() - self._latest_ts <= 2.5
            )

    def active_consumers(self) -> list[str]:
        with self._lock:
            return sorted(self._consumers)

    def latest_frame(self, max_age_s: float = 1.5) -> Optional[np.ndarray]:
        with self._lock:
            if self._latest is None:
                return None
            if (time.monotonic() - self._latest_ts) > max_age_s:
                return None
            return self._latest.copy()

    def grab_fresh(self, timeout_s: float = 2.0) -> Optional[np.ndarray]:
        start_ts = self._latest_ts
        deadline = time.monotonic() + max(0.2, timeout_s)
        while time.monotonic() < deadline:
            with self._lock:
                if self._latest is not None and self._latest_ts > start_ts:
                    return self._latest.copy()
            time.sleep(0.04)
        return self.latest_frame(max_age_s=2.5)

    def _run(self) -> None:
        cam = None
        interval = 1.0 / self._target_fps
        try:
            cam_idx = cameras.chosen() if hasattr(cameras, "chosen") else None
            cam = cameras.Camera(cam_idx)
            while not self._stop.is_set():
                frame = cam.read()
                if frame is not None:
                    with self._lock:
                        if self._stop.is_set():
                            break
                        self._latest = frame
                        self._latest_ts = time.monotonic()
                else:
                    self._stop.wait(0.25)
                    continue
                self._stop.wait(interval)
        except Exception as exc:
            print(f"[CameraHub] stopped: {exc}", flush=True)
        finally:
            if cam is not None:
                try:
                    cam.release()
                except Exception:
                    pass
            with self._lock:
                self._latest = None
                self._latest_ts = 0.0
                self._thread = None
                # Acquire may have raced the last release while the driver
                # was closing. Only restart for that handoff, never on a fault.
                if self._stop.is_set() and self._consumers:
                    self._stop.clear()
                    self._thread = threading.Thread(target=self._run, daemon=True, name="aura-camera-hub")
                    self._thread.start()


_HUB = CameraHub()


def hub() -> CameraHub:
    return _HUB


class HubStream:
    """Thin drop-in reader matching the .read()/.release() pattern."""

    def __init__(self, consumer: str):
        self.consumer = str(consumer or "generic")
        self._released = False
        _HUB.acquire(self.consumer)

    def read(self) -> Optional[np.ndarray]:
        return _HUB.latest_frame(max_age_s=1.8)

    def read_fresh(self, timeout_s: float = 1.5) -> Optional[np.ndarray]:
        return _HUB.grab_fresh(timeout_s=timeout_s)

    def release(self) -> None:
        if not self._released:
            self._released = True
            _HUB.release(self.consumer)
