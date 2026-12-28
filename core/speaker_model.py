"""Private, bounded local IPC for speaker features. No calls to network services."""
import atexit
import base64
import json
from pathlib import Path
import queue
import subprocess
import sys
import threading

import numpy as np

_lock = threading.RLock()
_proc = None
_replies = None


def _read(proc, replies):
    try:
        for line in proc.stdout:
            replies.put(line)
    finally:
        replies.put(None)


def _receive(seconds):
    line = _replies.get(timeout=seconds)
    if not line:
        raise RuntimeError("Speaker worker exited. Check the model and faster-whisper installation.")
    result = json.loads(line)
    if "error" in result:
        raise RuntimeError("Local speaker analysis failed: " + str(result["error"]))
    return result


@atexit.register
def close():
    global _proc, _replies
    with _lock:
        if _proc is None:
            return
        proc, _proc, _replies = _proc, None, None
        proc.stdin.close()
        try:
            proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2)
        proc.stdout.close()


def prepare():
    global _proc, _replies
    with _lock:
        if _proc is not None and _proc.poll() is None:
            return
        close()
        if getattr(sys, "frozen", False):
            raise RuntimeError("Speaker matching requires a Python interpreter.")
        _proc = subprocess.Popen(
            [sys.executable, "-B", "-u", "-m", "core.speaker_worker"],
            cwd=Path(__file__).resolve().parents[1],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        _replies = queue.SimpleQueue()
        threading.Thread(target=_read, args=(_proc, _replies), daemon=True, name="speaker-results").start()
        try:
            if not _receive(12).get("ready"):
                raise RuntimeError("Speaker worker did not start")
        except Exception:
            close()
            raise


def analyze(audio, mode="check"):
    if mode not in {"check", "enroll", "vad"}:
        raise ValueError("Invalid speaker operation")
    payload = base64.b64encode(np.asarray(audio, dtype="<f4").tobytes())
    with _lock:
        prepare()
        try:
            _proc.stdin.write(mode.encode("ascii") + b" " + payload + b"\n")
            _proc.stdin.flush()
            return _receive(3)
        except Exception:
            close()
            raise
