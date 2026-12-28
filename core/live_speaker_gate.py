"""Optional local speaker filtering for the desktop mic. Never an authentication factor."""
from __future__ import annotations

import asyncio
import threading
import time

import numpy as np

from core import voice_id as vid


class LiveSpeakerGate:
    """Global preferences only. Each mic session owns its audio buffers."""

    def __init__(self, sr=vid.SAMPLE_RATE, owner_only=False):
        self.sr = sr
        self._lock = threading.RLock()
        self._policy = (0, bool(owner_only))
        self._last_status = "idle"
        self.manual = False

    def restore(self):
        mode = vid.filter_mode()
        with self._lock:
            self.manual = mode == "manual"
            self._policy = (self._policy[0] + 1, mode == "neural")
            self._last_status = "waiting" if mode == "neural" else mode
        return mode

    @property
    def policy(self):
        return self._policy

    def configure(self, enabled=None, owner_only=None):
        if any(v is not None and type(v) is not bool for v in (enabled, owner_only)):
            raise ValueError("Speaker settings must be booleans")
        if enabled is None and owner_only is None:
            return self.status()
        active = bool(owner_only if owner_only is not None else enabled) and enabled is not False
        with self._lock:
            if active or self._policy[1] or self.manual:
                vid.save_filter(active)
            self.manual = False
            self._policy = (self._policy[0] + 1, active)
            self._last_status = "waiting" if active else "off"
            return self.status()

    def status(self):
        with self._lock:
            active = self.policy[1]
            return dict(enabled=active, owner_only=active, last_status=self._last_status,
                        scope="desktop and dashboard microphones", needs_enrollment=self.manual,
                        privileged_ok=False)

    def feed_pcm(self, chunk):
        """Evaluate one independent window on a worker. No owner holdover across speakers."""
        policy = self.policy
        if not policy[1]:
            return dict(allow=True, status="passthrough", filtered=False, privileged_ok=False)
        try:
            x = np.asarray(chunk, dtype=np.float32).ravel()
            from core import owner_voice_guard as ovg
            speech_s = ovg.speech_seconds(x, sr=self.sr) if np.isfinite(x).all() else 0.0
            vp = vid.extract_voiceprint(x, sr=self.sr, neural=True) if (np.isfinite(x).all() and speech_s >= 0.2) else None
            status = "unclear"
            if vp is not None:
                status = vid.identify_speaker(vp, log_match=False).get("status", "unknown")
        except Exception:
            status = "unavailable"
        with self._lock:
            if policy != self.policy:
                status = "discarded"
            else:
                self._last_status = status
        return dict(allow=status == "owner", status=status, filtered=status != "owner",
                    privileged_ok=False)


class MicFilter:
    """Preserve the start of each accepted clip and never expose unchecked audio to preview."""

    def __init__(self, gate, allowed, deliver):
        self.gate = gate
        self.allowed = allowed
        self.deliver = deliver
        self.queue = asyncio.Queue(maxsize=32)
        self.epoch = 0
        self.closed = False

    def reset(self):
        self.epoch += 1
        while not self.queue.empty():
            self.queue.get_nowait()

    def submit(self, frames, interrupt=False):
        """Called only on the voice loop. The normal path does no recognition or disk I/O."""
        if self.closed or not self.allowed():
            self.reset()
            return
        policy = self.gate.policy
        if not policy[1]:
            self.deliver(frames, interrupt)
            return
        for frame in frames:
            if self.queue.full():
                self.reset()
            self.queue.put_nowait((self.epoch, policy, time.monotonic(), frame, interrupt))

    async def run(self):
        frames = []
        last = None
        last_time = 0.0
        quiet = 0
        try:
            while True:
                epoch, policy, captured, data, barge = await self.queue.get()
                key = (epoch, policy, barge)
                if last != key or captured - last_time > .23:
                    frames.clear()
                    quiet = 0
                last, last_time = key, captured
                # Queue wait cap (1.2s) kept separate from ONNX inference time (up to 4.0s total)
                # so a brief CPU spike never silently discards valid owner audio.
                if (policy != self.gate.policy or not self.allowed()
                        or time.monotonic() - captured > 1.2):
                    frames.clear()
                    continue
                # Input is 1024 samples of mono signed 16-bit PCM at 16 kHz.
                samples = np.frombuffer(data, dtype="<i2").astype(np.float32)
                voiced = samples.size and np.mean(samples * samples) >= 180 ** 2
                if not voiced and not frames:
                    if not barge:
                        self.deliver((bytes(len(data)),), False)
                    continue
                frames.append(data)
                quiet = 0 if voiced else quiet + 1
                if len(frames) < 16 and not (quiet >= 3 and len(frames) >= 11):
                    continue
                batch, frames = tuple(frames), []
                quiet = 0
                clip = np.frombuffer(b"".join(batch), dtype="<i2").astype(np.float32) / 32768.
                result = await asyncio.to_thread(self.gate.feed_pcm, clip)
                if (self.closed or epoch != self.epoch or policy != self.gate.policy
                        or not self.allowed() or time.monotonic() - captured > 4.0):
                    continue
                if result["status"] == "owner" and result["allow"]:
                    self.deliver(batch, barge)
                elif not barge:
                    # Signal a pause to provider VAD without forwarding rejected speech.
                    self.deliver(tuple(bytes(len(f)) for f in batch), False)
        finally:
            self.closed = True
            self.reset()


_GATE = LiveSpeakerGate()


def gate() -> LiveSpeakerGate:
    return _GATE
