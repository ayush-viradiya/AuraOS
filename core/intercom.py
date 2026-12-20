"""Laptop speaker intercom & security siren for remote voice/alert playback."""
from __future__ import annotations

import asyncio
import subprocess
import sys
import threading

_SPEAK_LOCK = threading.Lock()

_BT_KEYWORDS = (
    "bluetooth", "hands-free", "handsfree", "headphone", "headset",
    "earbud", "buds", "airpods", "bth", "wh-", "wf-", "tws", "wireless",
)
_SPEAKER_KEYWORDS = (
    "speaker", "realtek", "high definition", "conexant", "intel",
    "amd", "synaptics", "built-in", "internal", "macbook",
)


def _find_builtin_speaker_device() -> int | None:
    """Best-effort index of the built-in laptop speaker (skipping Bluetooth)."""
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        best_idx = None
        best_score = -1
        for idx, dev in enumerate(devices):
            if int(dev.get("max_output_channels") or 0) <= 0:
                continue
            name = str(dev.get("name") or "").lower()
            if any(bt in name for bt in _BT_KEYWORDS):
                continue
            score = 1
            if any(sp in name for sp in _SPEAKER_KEYWORDS):
                score += 5
            if "speaker" in name:
                score += 4
            if "mapper" in name or "primary sound driver" in name:
                score = 0
            if score > best_score:
                best_score = score
                best_idx = idx
        return best_idx
    except Exception:
        return None


def _play_audio_bytes_on(audio_bytes: bytes, device: int | None = None) -> None:
    import miniaudio
    import numpy as np
    import sounddevice as sd

    decoded = miniaudio.decode(
        audio_bytes,
        output_format=miniaudio.SampleFormat.FLOAT32,
        nchannels=1,
    )
    samples = np.array(decoded.samples, dtype=np.float32)
    sd.play(samples, decoded.sample_rate, device=device)
    sd.wait()


def speak_aloud(text: str, prefer_speakers: bool = True) -> tuple[bool, str]:
    """Speak `text` through the laptop speakers (EdgeTTS -> OS native fallback)."""
    msg = " ".join(str(text or "").split()).strip()
    if not msg:
        return False, "no text provided"

    dev = _find_builtin_speaker_device() if prefer_speakers else None

    with _SPEAK_LOCK:
        # 1. Try EdgeTTS (neural voice, already in core/tts.py)
        try:
            from core.tts import EdgeTTSEngine
            eng = EdgeTTSEngine()
            loop = asyncio.new_event_loop()
            try:
                audio_bytes = loop.run_until_complete(eng._synth(msg))
            finally:
                loop.close()
            if audio_bytes:
                _play_audio_bytes_on(audio_bytes, device=dev)
                return True, (
                    "spoken on built-in laptop speakers"
                    if dev is not None else "spoken via EdgeTTS"
                )
        except Exception:
            pass

        # 2. OS-native offline fallback (always works without internet)
        if sys.platform == "win32":
            try:
                import win32com.client
                voice = win32com.client.Dispatch("SAPI.SpVoice")
                if prefer_speakers:
                    try:
                        outputs = voice.GetAudioOutputs()
                        for i in range(outputs.Count):
                            tok = outputs.Item(i)
                            desc = str(tok.GetDescription() or "").lower()
                            if not any(bt in desc for bt in _BT_KEYWORDS) and any(
                                sp in desc for sp in _SPEAKER_KEYWORDS
                            ):
                                voice.AudioOutput = tok
                                break
                    except Exception:
                        pass
                voice.Speak(msg)
                return True, "spoken via Windows SAPI"
            except Exception as e:
                return False, f"SAPI failed: {e}"
        if sys.platform == "darwin":
            try:
                subprocess.run(["say", msg], check=True, timeout=30)
                return True, "spoken via macOS say"
            except Exception as e:
                return False, f"say failed: {e}"
        for cmd in (["espeak-ng", msg], ["espeak", msg]):
            try:
                subprocess.run(cmd, check=True, timeout=30)
                return True, f"spoken via {cmd[0]}"
            except Exception:
                continue
        return False, "no available TTS backend"


def _siren_samples(seconds: float = 2.5, sample_rate: int = 24000):
    """Generate a dual-tone attention siren waveform (float32 mono)."""
    import numpy as np
    dur = max(0.5, min(float(seconds), 8.0))
    t = np.linspace(0.0, dur, int(sample_rate * dur), endpoint=False, dtype=np.float32)
    freq = np.where(((t * 4.0).astype(np.int32) % 2) == 0, 880.0, 660.0).astype(np.float32)
    phase = 2.0 * np.pi * np.cumsum(freq) / float(sample_rate)
    wave = 0.35 * np.sin(phase)
    return wave.astype(np.float32), sample_rate


def play_alarm(seconds: float = 2.5, prefer_speakers: bool = True) -> tuple[bool, str]:
    """Play a short attention-grabbing alarm tone on the laptop speakers."""
    try:
        import sounddevice as sd
        dev = _find_builtin_speaker_device() if prefer_speakers else None
        samples, sr = _siren_samples(seconds=seconds)
        sd.play(samples, sr, device=dev)
        sd.wait()
        return True, "alarm played"
    except Exception as e:
        return False, f"alarm failed: {e}"
