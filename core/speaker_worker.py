"""Isolated CPU inference. Never import ONNX Runtime in the Qt process on Windows."""
from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

import numpy as np


def _session(path):
    import onnxruntime as ort
    opts = ort.SessionOptions()
    opts.inter_op_num_threads = opts.intra_op_num_threads = 1
    return ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])


class Models:
    def __init__(self):
        root = Path(__file__).resolve().parents[1]
        model = root / "models/speaker/3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx"
        if hashlib.sha256(model.read_bytes()).hexdigest() != "98daf9bcf1c8abf3db374fec4c27a5eda7c58705bb3f180d057b085a72a88bb5":
            raise ValueError("Speaker model integrity check failed")
        spec = importlib.util.find_spec("faster_whisper")
        if not spec or not spec.origin:
            raise RuntimeError("Local speech recognition requires faster-whisper with Silero VAD v6")
        self.vad = _session(Path(spec.origin).parent / "assets/silero_vad_v6.onnx")
        self.model = _session(model)
        # 80 Kaldi mel filters, 25 ms Povey window, 10 ms shift at 16 kHz.
        mel = np.log1p(np.fft.rfftfreq(512, 1/16000) / 700)
        lo, hi = np.log1p(np.array([20, 8000]) / 700)
        center = np.linspace(lo, hi, 82)[1:-1]
        self.filters = np.maximum(0, 1 - np.abs(mel[:, None] - center) * 81 / (hi-lo)).astype('f')
        self.window = (np.hanning(400) ** .85).astype('f')

    def speech(self, x):
        # Each 32 ms VAD frame receives the preceding 64 samples as context.
        padded = np.pad(x, (64, -len(x) % 512))
        frames = np.lib.stride_tricks.sliding_window_view(padded, 576)[::512].copy()
        initial = np.zeros((1, 1, 128), dtype='f')
        scores = self.vad.run(None, dict(input=frames, h=initial, c=initial))[0].ravel()
        return scores > .65

    def embedding(self, x):
        frames = np.lib.stride_tricks.sliding_window_view(x, 400)[::160].copy()
        frames -= frames.mean(axis=1, keepdims=True)
        frames[:, 1:] -= .97 * frames[:, :-1]
        frames[:, 0] *= .03
        power = np.abs(np.fft.rfft(frames * self.window, 512)) ** 2
        feats = np.log(np.maximum(power.astype('f') @ self.filters, np.finfo('f').eps))
        feats -= feats.mean(axis=0)
        emb = self.model.run(None, {self.model.get_inputs()[0].name: feats[None]})[0].ravel()
        norm = np.linalg.norm(emb)
        if not np.isfinite(norm) or norm < 1e-6 or emb.size != 512:
            raise ValueError("Invalid speaker embedding")
        return (emb / norm).tolist()

    def analyze(self, x, mode):
        if not 512 <= x.size <= 16000 * 10 or not np.isfinite(x).all():
            raise ValueError("Invalid audio")
        voiced = self.speech(x)
        count = int(voiced.sum())
        result = dict(speech_ms=32*count, tail_ms=0)
        if not count:
            return result
        first, last = np.flatnonzero(voiced)[[0, -1]]
        result["tail_ms"] = 32 * int(len(voiced) - last - 1)
        start = max(0, int(first-2) * 512)
        end = min(len(x), int(last+3) * 512)
        clip = x[start:end]
        result.update(start=start, end=end)
        if mode == "vad" or count < (40 if mode == "enroll" else 13):
            return result
        if np.mean(clip ** 2) < .003 ** 2 or np.mean(np.abs(clip) > .995) > .02:
            return result
        result["vector"] = self.embedding(clip)
        return result


def main():
    models = Models()
    print('{"ready":true}', flush=True)
    for line in sys.stdin.buffer:
        try:
            mode, payload = line.split(b" ", 1)
            x = np.frombuffer(base64.b64decode(payload), dtype="<f4")
            result = models.analyze(x, mode.decode("ascii"))
        except Exception as exc:
            result = {"error": type(exc).__name__}
        print(json.dumps(result, allow_nan=False), flush=True)


if __name__ == "__main__":
    main()
