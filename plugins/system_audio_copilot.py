"""
plugins/system_audio_copilot.py — System Audio "Ears" (Live Call, Meeting & Video Copilot).

Continuously listens to system loopback audio (Stereo Mix / Virtual Cable /
Monitor) and automatically fails over to the active microphone if loopback has
no signal (e.g. when audio is routed to Bluetooth headphones). Transcribes
speech in 8-second chunks via local Whisper or Gemini REST.
"""
from __future__ import annotations

import io
import threading
import time
import wave
from pathlib import Path

import numpy as np

from core import gemini, outcome

_BASE_DIR = Path(__file__).resolve().parent.parent
_TRANSCRIPT_FILE = _BASE_DIR / "memory" / "meeting_transcript.txt"

_LOOPBACK_HINTS = (
    "stereo mix", "what u hear", "loopback", "cable output", "voicemeeter",
    "blackhole", "soundflower", "monitor of", "wave out",
)

PLUGIN = {
    "name": "system_audio_copilot",
    "description": (
        "Live Call, Meeting & Video Copilot that listens to system audio/meetings, "
        "transcribes them continuously (English, Hindi, any language), answers "
        "questions about what was just said, and summarizes key decisions & action "
        "items. Actions: start, stop, status, transcript, ask, summarize, extract_notes, clear."
    ),
    "tier": "core",
    "brief": "Listen to calls/videos, transcribe live, ask questions, summarize, or extract lecture notes & deadlines.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: start, stop, status, transcript, ask, summarize, extract_notes, clear",
            },
            "question": {
                "type": "STRING",
                "description": "Question to ask about the live call/video transcript (for action='ask').",
            },
            "source": {
                "type": "STRING",
                "description": "Optional audio source: auto (default), loopback, or mic.",
            },
        },
        "required": ["action"],
    },
}

_LOCK = threading.Lock()
_STATE: dict = {
    "running": False,
    "stop_event": None,
    "thread": None,
    "source_mode": "",
    "last_rms": 0.0,
    "segments": [],
}
_MAX_SEGMENTS = 240
_SILENCE_RMS = 0.0005


def _pick_wasapi_loopback() -> tuple[int, int, int, str] | None:
    """Find the active Windows default playback device's WASAPI loopback (works on Bluetooth too)."""
    try:
        import pyaudiowpatch as pa
        p = pa.PyAudio()
        try:
            wasapi = p.get_host_api_info_by_type(pa.paWASAPI)
            def_out = p.get_device_info_by_index(wasapi["defaultOutputDevice"])
            def_name = str(def_out.get("name") or "")
            loop = None
            for d in p.get_loopback_device_info_generator():
                if def_name and def_name in str(d.get("name") or ""):
                    loop = d
                    break
            if loop is None:
                for d in p.get_loopback_device_info_generator():
                    loop = d
                    break
            if loop is not None:
                idx = int(loop["index"])
                sr = int(loop.get("defaultSampleRate") or 48000)
                ch = max(1, int(loop.get("maxInputChannels") or 2))
                return idx, sr, ch, f"WASAPI loopback ({loop.get('name')})"
        finally:
            p.terminate()
    except Exception:
        pass
    return None


def _pick_capture_device(prefer: str = "auto") -> tuple[int | None, int, str, int | None, int, str]:
    """Return (primary_idx, sr, label, fallback_idx, fb_sr, fb_label)."""
    wasapi_pick = _pick_wasapi_loopback() if prefer != "mic" else None
    try:
        import sounddevice as sd
        devices = sd.query_devices()

        loop_pick = None
        mic_pick = None

        default_in = sd.default.device[0]
        if default_in is not None and int(default_in) >= 0:
            d = devices[int(default_in)]
            if int(d.get("max_input_channels") or 0) > 0:
                mic_pick = (int(default_in), int(d.get("default_samplerate") or 16000), f"microphone ({d.get('name')})")

        for idx, dev in enumerate(devices):
            if int(dev.get("max_input_channels") or 0) <= 0:
                continue
            name = str(dev.get("name") or "").lower()
            sr = int(dev.get("default_samplerate") or 16000)
            if loop_pick is None and any(h in name for h in _LOOPBACK_HINTS):
                loop_pick = (idx, sr, f"loopback ({dev.get('name')})")
            elif mic_pick is None and "microphone" in name:
                mic_pick = (idx, sr, f"microphone ({dev.get('name')})")

        if prefer == "mic" and mic_pick is not None:
            return mic_pick[0], mic_pick[1], mic_pick[2], None, 16000, ""
        if wasapi_pick is not None:
            w_idx, w_sr, _w_ch, w_lbl = wasapi_pick
            if prefer == "loopback" or mic_pick is None:
                return w_idx, w_sr, w_lbl, None, 16000, ""
            return w_idx, w_sr, w_lbl, mic_pick[0], mic_pick[1], mic_pick[2]
        if prefer == "loopback" and loop_pick is not None:
            return loop_pick[0], loop_pick[1], loop_pick[2], None, 16000, ""
        if loop_pick is not None and mic_pick is not None:
            return loop_pick[0], loop_pick[1], loop_pick[2], mic_pick[0], mic_pick[1], mic_pick[2]
        if loop_pick is not None:
            return loop_pick[0], loop_pick[1], loop_pick[2], None, 16000, ""
        if mic_pick is not None:
            return mic_pick[0], mic_pick[1], mic_pick[2], None, 16000, ""
    except Exception:
        if wasapi_pick is not None:
            return wasapi_pick[0], wasapi_pick[1], wasapi_pick[3], None, 16000, ""
    return None, 16000, "default input", None, 16000, ""


def _pcm_to_wav_bytes(pcm_int16: np.ndarray, sample_rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_int16.tobytes())
    return buf.getvalue()


def _transcribe_chunk(pcm_float: np.ndarray, sample_rate: int) -> tuple[str, float]:
    """Transcribe a mono float32 chunk using local Whisper if available, else Gemini REST."""
    if pcm_float.size == 0:
        return "", 0.0
    rms = float(np.sqrt(np.mean(pcm_float * pcm_float)))
    if rms < _SILENCE_RMS:
        return "", rms

    # Normalize quiet speaker/mic pickup so Gemini/Whisper hears it clearly
    peak = float(np.max(np.abs(pcm_float)))
    if 0.0008 < peak < 0.25:
        gain = min(12.0, 0.4 / peak)
        pcm_norm = np.clip(pcm_float * gain, -1.0, 1.0)
    else:
        pcm_norm = pcm_float
    pcm16 = np.clip(pcm_norm * 32767.0, -32768, 32767).astype(np.int16)

    # 1. Try local faster-whisper if installed (zero API cost)
    try:
        from core.stt import FasterWhisperSTT
        if sample_rate != 16000:
            n_out = max(1, int(len(pcm_float) * 16000 / sample_rate))
            pcm_16k = np.interp(
                np.linspace(0, len(pcm_float) - 1, n_out),
                np.arange(len(pcm_float)),
                pcm_float,
            ).astype(np.float32)
        else:
            pcm_16k = pcm_float.astype(np.float32)
        txt = (FasterWhisperSTT().transcribe(pcm_16k) or "").strip()
        if txt:
            return txt, rms
    except Exception:
        pass

    # 2. Gemini REST fallback (core.gemini skips LIVE automatically for audio bytes)
    try:
        from google.genai import types
        wav_bytes = _pcm_to_wav_bytes(pcm16, sample_rate)
        part = types.Part.from_bytes(data=wav_bytes, mime_type="audio/wav")
        resp = gemini.call(
            [part, "Transcribe all spoken words verbatim in their original language "
                   "(English, Hindi, Hinglish, or any other language). "
                   "Only reply with NONE if there is pure silence or no speech."],
            tier=gemini.FAST,
            timeout_ms=20_000,
        )
        txt = str(getattr(resp, "text", "") or "").strip()
        if txt and txt.upper() != "NONE":
            return txt, rms
    except Exception:
        pass
    return "", rms


def _record_wasapi_window(dev_idx: int, sr: int, seconds: float, stop_event: threading.Event) -> np.ndarray:
    """Record `seconds` from a pyaudiowpatch WASAPI loopback endpoint and return mono float32."""
    import pyaudiowpatch as pa
    p = pa.PyAudio()
    chunks: list[np.ndarray] = []
    try:
        info = p.get_device_info_by_index(dev_idx)
        ch = max(1, int(info.get("maxInputChannels") or 2))
        stream = p.open(
            format=pa.paInt16,
            channels=ch,
            rate=sr,
            frames_per_buffer=2048,
            input=True,
            input_device_index=dev_idx,
        )
        try:
            deadline = time.monotonic() + seconds
            while time.monotonic() < deadline and not stop_event.is_set():
                avail = stream.get_read_available()
                if avail >= 512:
                    raw = stream.read(min(avail, 4096), exception_on_overflow=False)
                    arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
                    if ch > 1:
                        arr = arr.reshape(-1, ch).mean(axis=1)
                    chunks.append(arr)
                elif stop_event.wait(0.05):
                    break
        finally:
            stream.stop_stream()
            stream.close()
    finally:
        p.terminate()
    return np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)


def _record_window(dev_idx: int | None, sr: int, seconds: float, stop_event: threading.Event) -> np.ndarray:
    """Record `seconds` from `dev_idx` using a dedicated InputStream (never calls global sd.stop())."""
    import sounddevice as sd
    chunks: list[np.ndarray] = []

    def _cb(indata, frames, time_info, status):
        chunks.append(indata[:, 0].copy())

    with sd.InputStream(samplerate=sr, channels=1, dtype="float32", device=dev_idx, callback=_cb):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if stop_event.wait(0.25):
                break
    return np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)


def _audio_loop(
    player,
    stop_event: threading.Event,
    dev_idx: int | None,
    sr: int,
    mode: str,
    fb_idx: int | None,
    fb_sr: int,
    fb_mode: str,
) -> None:
    try:
        cur_idx, cur_sr, cur_mode = dev_idx, sr, mode
        silent_chunks = 0

        def _grab(idx, rate, lbl, secs):
            if lbl.startswith("WASAPI loopback") and idx is not None:
                return _record_wasapi_window(idx, rate, secs, stop_event)
            return _record_window(idx, rate, secs, stop_event)

        # Fast 1-second probe on loopback so we switch to mic immediately if silent
        if fb_idx is not None and "loopback" in cur_mode.lower() and not stop_event.is_set():
            probe = _grab(cur_idx, cur_sr, cur_mode, 1.0)
            p_rms = float(np.sqrt(np.mean(probe * probe))) if probe.size else 0.0
            if p_rms < 0.0003:
                cur_idx, cur_sr, cur_mode = fb_idx, fb_sr, fb_mode
                fb_idx = None
                with _LOCK:
                    _STATE["source_mode"] = cur_mode
                if player:
                    player.write_log(f"AUDIO: Loopback silent ({p_rms:.5f}) — switched immediately to {cur_mode}.")

        while not stop_event.is_set():
            mono = _grab(cur_idx, cur_sr, cur_mode, 8.0)
            if stop_event.is_set():
                break

            text, rms = _transcribe_chunk(mono, cur_sr)
            with _LOCK:
                _STATE["last_rms"] = round(rms, 5)

            if rms < _SILENCE_RMS:
                silent_chunks += 1
                # Auto-failover if loopback (e.g. Stereo Mix) is silent because Bluetooth is active
                if silent_chunks >= 1 and fb_idx is not None and "loopback" in cur_mode:
                    cur_idx, cur_sr, cur_mode = fb_idx, fb_sr, fb_mode
                    fb_idx = None
                    silent_chunks = 0
                    with _LOCK:
                        _STATE["source_mode"] = cur_mode
                    if player:
                        player.write_log(
                            f"AUDIO: Loopback had no signal (Bluetooth/muted output?) — switched to {cur_mode}."
                        )
                continue

            silent_chunks = 0
            if text:
                line = f"[{time.strftime('%H:%M:%S')}] {text}"
                with _LOCK:
                    _STATE["segments"].append(line)
                    if len(_STATE["segments"]) > _MAX_SEGMENTS:
                        _STATE["segments"] = _STATE["segments"][-_MAX_SEGMENTS:]
                try:
                    _TRANSCRIPT_FILE.parent.mkdir(parents=True, exist_ok=True)
                    with _TRANSCRIPT_FILE.open("a", encoding="utf-8") as fh:
                        fh.write(line + "\n")
                except Exception:
                    pass
                if player:
                    player.write_log(f"AUDIO: {line}")
    except Exception as e:
        if player:
            player.write_log(f"AUDIO COPILOT error: {e}")
    finally:
        with _LOCK:
            if _STATE.get("stop_event") is stop_event:
                _STATE["running"] = False
                _STATE["stop_event"] = None
                _STATE["thread"] = None


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "status").strip().lower()

        if action == "status":
            with _LOCK:
                running = _STATE["running"]
                mode = _STATE["source_mode"]
                count = len(_STATE["segments"])
                rms = _STATE["last_rms"]
            return (
                f"System Audio Copilot is {'listening via ' + mode if running else 'idle'}. "
                f"Captured segments: {count}, last audio level (RMS): {rms}."
            )

        if action == "start":
            prefer = str(params.get("source") or "auto").strip().lower()
            dev_idx, sr, mode, fb_idx, fb_sr, fb_mode = _pick_capture_device(prefer)
            with _LOCK:
                old = _STATE.get("stop_event")
                if old is not None:
                    old.set()
                ev = threading.Event()
                t = threading.Thread(
                    target=_audio_loop,
                    args=(player, ev, dev_idx, sr, mode, fb_idx, fb_sr, fb_mode),
                    daemon=True,
                    name="sys-audio-copilot",
                )
                _STATE.update({
                    "running": True,
                    "stop_event": ev,
                    "thread": t,
                    "source_mode": mode,
                    "last_rms": 0.0,
                })
            t.start()
            return outcome.started(
                f"System Audio Copilot started on {mode}"
                + (f" (auto-failover ready: {fb_mode})" if fb_idx is not None else "")
                + "."
            )

        if action == "stop":
            with _LOCK:
                ev = _STATE.get("stop_event")
                _STATE["running"] = False
                _STATE["stop_event"] = None
            if ev is not None:
                ev.set()
            return outcome.done("System Audio Copilot stopped.")

        if action == "clear":
            with _LOCK:
                _STATE["segments"].clear()
            if _TRANSCRIPT_FILE.is_file():
                _TRANSCRIPT_FILE.unlink()
            return outcome.done("Cleared live call/video transcript.")

        with _LOCK:
            segs = list(_STATE["segments"])
        minutes = float(params.get("minutes") or 0)
        if minutes > 0 and segs:
            cutoff_sec = time.time() - minutes * 60.0
            cutoff_hms = time.strftime("%H:%M:%S", time.localtime(cutoff_sec))
            recent = [s for s in segs if len(s) >= 10 and s[0] == "[" and s[1:9] >= cutoff_hms]
            if recent:
                segs = recent
        full_txt = "\n".join(segs[-80:])

        if action in ("transcript", "recent"):
            if not segs:
                return outcome.done("No speech has been transcribed yet.")
            return outcome.done("\n".join(segs[-15:]))

        if action == "ask":
            q = str(params.get("question") or "").strip()
            if not q:
                return outcome.failed("system_audio_copilot", "provide a question")
            if not full_txt:
                return outcome.failed("system_audio_copilot", "no transcript captured yet")
            from core import redaction
            safe_txt = redaction.redact(full_txt)
            prompt = (
                "Based ONLY on this live call/video transcript, answer the user's question concisely:\n\n"
                f"TRANSCRIPT:\n{safe_txt}\n\nQUESTION: {q}"
            )
            ans = gemini.text(prompt, tier=gemini.SMART, timeout_ms=15_000)
            if not ans:
                # Keyword-matching fallback when Gemini is out of quota
                q_words = {w.lower() for w in q.split() if len(w) > 2}
                hits = [s for s in segs if any(w in s.lower() for w in q_words)]
                ans = "Matching transcript lines:\n" + "\n".join((hits or segs[-5:])[-5:])
            return outcome.done(ans)

        if action == "extract_notes":
            if not full_txt:
                return outcome.failed("system_audio_copilot", "no transcript captured yet")
            from core import knowledge_graph as kg, redaction
            safe_txt = redaction.redact(full_txt)
            prompt = (
                "Extract structured lecture/meeting notes from this transcript.\n"
                "Return JSON ONLY:\n"
                '{"title": "...", "entities": ["person/project/topic"], "key_points": ["..."], "formulas_or_definitions": ["..."], '
                '"deadlines": [{"title": "...", "when": "YYYY-MM-DD HH:MM or text"}]}\n\n'
                f"TRANSCRIPT:\n{safe_txt}"
            )
            data = gemini.as_json(prompt, tier=gemini.SMART, timeout_ms=20_000) or {}
            title = str(data.get("title") or "Lecture / Meeting Notes").strip()
            # Auto-index key meeting/lecture entities into AuraOS's local Knowledge Graph
            for ent in (data.get("entities") or [])[:8]:
                ename = redaction.redact(str(ent)).strip()[:60]
                if ename:
                    try:
                        kg.upsert_entity(ename, kind="meeting_topic")
                        kg.add_relation(title[:60], "mentions", ename)
                    except Exception:
                        pass
            pts = data.get("key_points") or segs[-10:]
            forms = data.get("formulas_or_definitions") or []
            deadlines = data.get("deadlines") or []

            md_lines = [f"# {title}", "", "## Key Points"]
            md_lines += [f"- {p}" for p in pts]
            if forms:
                md_lines += ["", "## Formulas & Definitions"] + [f"- {f}" for f in forms]
            created_rems: list[str] = []
            if deadlines:
                md_lines += ["", "## Deadlines & Reminders"]
                for d in deadlines:
                    if isinstance(d, dict):
                        dt_title = str(d.get("title") or "").strip()
                        when = str(d.get("when") or "").strip()
                        if dt_title:
                            md_lines.append(f"- **{dt_title}** ({when or 'TBD'})")
                            if when:
                                try:
                                    from actions.reminder import reminder
                                    reminder({"action": "set", "message": dt_title, "time": when})
                                    created_rems.append(dt_title)
                                except Exception:
                                    pass

            md_text = "\n".join(md_lines)
            try:
                from core.user_dirs import user_dirs
                desk = Path(user_dirs().get("desktop") or (Path.home() / "Desktop")) / "JARVIS_Outputs"
            except Exception:
                desk = Path.home() / "Desktop" / "JARVIS_Outputs"
            desk.mkdir(parents=True, exist_ok=True)
            out_file = desk / f"Lecture_Notes_{time.strftime('%Y-%m-%d_%H%M')}.md"
            out_file.write_text(md_text, encoding="utf-8")
            if player:
                player.show_content("Lecture Notes Extracted", md_text[:4000])
            note_msg = f"Saved structured notes to {out_file}"
            if created_rems:
                note_msg += f" and set {len(created_rems)} reminder(s)"
            return outcome.done(note_msg + ".")

        if action == "summarize":
            if not full_txt:
                return outcome.failed("system_audio_copilot", "no transcript captured yet")
            prompt = (
                "Summarize this call/video transcript into:\n"
                "1. Key Points\n2. Decisions Made\n3. Action Items\n\n"
                f"TRANSCRIPT:\n{full_txt}"
            )
            summary = gemini.text(prompt, tier=gemini.SMART, timeout_ms=20_000)
            if not summary:
                summary = "Live Transcript Highlights (AI summary unavailable):\n" + "\n".join(segs[-12:])
            if player:
                player.show_content("Call / Video Summary", summary)
            return outcome.done(summary)

        return outcome.failed("system_audio_copilot", f"unknown action '{action}'")
    except Exception as e:
        return outcome.failed("system_audio_copilot", f"{type(e).__name__}: {e}")
