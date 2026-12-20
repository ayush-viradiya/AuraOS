"""
core/av_player.py — Software Video + Audio player using PyAV (av) + sounddevice.

Fallback when QtMultimedia has no backend (QMediaPlayer.isAvailable() == False).
Supports local files, direct media URLs, and split YouTube video+audio streams.
"""
from __future__ import annotations

import threading
import time
from typing import Callable, Optional


_HDR_LOCK = threading.Lock()
_URL_HEADERS: dict[str, str] = {}


def register_headers(url: str, headers: dict | None) -> None:
    """Store the exact User-Agent yt-dlp used so PyAV doesn't get 403 Forbidden."""
    if not url or not isinstance(headers, dict):
        return
    ua = str(headers.get("User-Agent") or "").strip()
    if not ua:
        return
    with _HDR_LOCK:
        if len(_URL_HEADERS) > 64:
            _URL_HEADERS.clear()
        _URL_HEADERS[url] = ua


class AVPlayer:
    """Thread-safe PyAV + sounddevice media player."""

    def __init__(
        self,
        on_frame: Callable[[bytes, int, int], None],
        on_error: Optional[Callable[[str], None]] = None,
        on_eof: Optional[Callable[[], None]] = None,
    ):
        self._on_frame = on_frame      # (rgb_bytes, width, height)
        self._on_error = on_error
        self._on_eof = on_eof

        self._stop = threading.Event()
        self._pause = threading.Event()
        self._muted = True
        self._pos_ms = 0
        self._dur_ms = 0
        self._seek_req: Optional[float] = None
        self._lock = threading.Lock()
        self._threads: list[threading.Thread] = []
        self._tmp_files: list[str] = []

    @property
    def muted(self) -> bool:
        return self._muted

    @property
    def paused(self) -> bool:
        return self._pause.is_set()

    @property
    def position_ms(self) -> int:
        return self._pos_ms

    @property
    def duration_ms(self) -> int:
        return self._dur_ms

    def set_muted(self, muted: bool) -> None:
        self._muted = bool(muted)

    def set_paused(self, paused: bool) -> None:
        if paused:
            self._pause.set()
        else:
            self._pause.clear()

    def seek(self, ms: int) -> None:
        with self._lock:
            self._seek_req = max(0.0, ms / 1000.0)

    def stop(self) -> None:
        self._stop.set()
        self._pause.clear()
        for t in list(self._threads):
            if t.is_alive() and t is not threading.current_thread():
                t.join(timeout=0.5)
        self._threads.clear()
        import os
        for p in list(self._tmp_files):
            try:
                if os.path.exists(p):
                    os.unlink(p)
            except OSError:
                pass
        self._tmp_files.clear()

    def play(self, video_source: str, audio_source: str = "", muted: bool = True) -> None:
        self.stop()
        self._stop.clear()
        self._pause.clear()
        self._muted = bool(muted)
        self._pos_ms = 0
        self._dur_ms = 0
        self._seek_req = None

        t_vid = threading.Thread(
            target=self._video_worker, args=(video_source,), daemon=True, name="av-video"
        )
        self._threads.append(t_vid)
        t_vid.start()

        aud_src = audio_source or video_source
        t_aud = threading.Thread(
            target=self._audio_worker, args=(aud_src,), daemon=True, name="av-audio"
        )
        self._threads.append(t_aud)
        t_aud.start()

    def _open_container(self, source: str):
        import tempfile
        import av

        if not source.startswith(("http://", "https://")):
            return av.open(source)

        with _HDR_LOCK:
            ua = _URL_HEADERS.get(source, "")
        ua = ua or "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        opts = {
            "reconnect": "1",
            "reconnect_streamed": "1",
            "reconnect_delay_max": "3",
            "user_agent": ua,
        }
        try:
            return av.open(source, options=opts)
        except Exception as first_err:
            if "403" not in str(first_err) and "HTTP" not in str(first_err).upper():
                raise
            # Fallback: fetch via yt-dlp's own HTTP handler (matches TLS/cookies/headers)
            # to a temp file so MP4 seeking works reliably with zero 403s.
            tf = tempfile.NamedTemporaryFile(delete=False, suffix=".mp4")
            try:
                try:
                    import yt_dlp
                    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True}) as ydl:
                        resp = ydl.urlopen(source)
                        try:
                            while not self._stop.is_set():
                                chunk = resp.read(131072)
                                if not chunk:
                                    break
                                tf.write(chunk)
                        finally:
                            resp.close()
                except Exception:
                    import requests
                    r = requests.get(source, headers={"User-Agent": ua}, stream=True, timeout=15)
                    r.raise_for_status()
                    for chunk in r.iter_content(chunk_size=131072):
                        if self._stop.is_set():
                            break
                        if chunk:
                            tf.write(chunk)
            finally:
                tf.close()
            self._tmp_files.append(tf.name)
            return av.open(tf.name)

    def _video_worker(self, source: str) -> None:
        container = None
        try:
            container = self._open_container(source)
            vstreams = [s for s in container.streams if s.type == "video"]
            if not vstreams:
                return
            vs = vstreams[0]
            vs.thread_type = "AUTO"
            if vs.duration and vs.time_base:
                self._dur_ms = int(float(vs.duration * vs.time_base) * 1000)
            elif container.duration:
                self._dur_ms = int(container.duration / 1000)

            fps = float(vs.average_rate) if vs.average_rate else 30.0
            fps = max(10.0, min(60.0, fps))
            frame_dt = 1.0 / fps
            t_start = time.monotonic()
            pts_base: Optional[float] = None

            for packet in container.demux(vs):
                if self._stop.is_set():
                    break
                with self._lock:
                    sr = self._seek_req
                    self._seek_req = None
                if sr is not None:
                    try:
                        container.seek(int(sr * 1_000_000), any_frame=False, backward=True)
                        pts_base = None
                        t_start = time.monotonic()
                    except Exception:
                        pass
                    continue

                for frame in packet.decode():
                    if self._stop.is_set():
                        break
                    while self._pause.is_set() and not self._stop.is_set():
                        time.sleep(0.05)
                        t_start += 0.05
                    if self._stop.is_set():
                        break

                    pts_s = float(frame.pts * vs.time_base) if (frame.pts is not None and vs.time_base) else None
                    if pts_s is not None:
                        self._pos_ms = int(pts_s * 1000)
                        if pts_base is None:
                            pts_base = pts_s
                            t_start = time.monotonic()
                        else:
                            target_wall = t_start + (pts_s - pts_base)
                            delay = target_wall - time.monotonic()
                            if 0 < delay < 0.5:
                                time.sleep(delay)
                    else:
                        time.sleep(frame_dt)

                    rgb = frame.to_ndarray(format="rgb24")
                    h, w = rgb.shape[:2]
                    self._on_frame(rgb.tobytes(), w, h)

            if not self._stop.is_set() and self._on_eof:
                self._on_eof()
        except Exception as e:
            if not self._stop.is_set() and self._on_error:
                self._on_error(str(e))
        finally:
            if container is not None:
                try:
                    container.close()
                except Exception:
                    pass

    def _audio_worker(self, source: str) -> None:
        container = None
        stream = None
        try:
            import av
            import numpy as np
            import sounddevice as sd

            container = self._open_container(source)
            astreams = [s for s in container.streams if s.type == "audio"]
            if not astreams:
                return
            aus = astreams[0]
            dev = None
            try:
                from core import audio_devices
                from memory.config_manager import get_output_device
                dev = audio_devices.resolve("output", get_output_device())
            except Exception:
                dev = None
            resampler = av.AudioResampler(format="flt", layout="stereo", rate=44100)
            stream = sd.OutputStream(samplerate=44100, channels=2, dtype="float32", device=dev)
            stream.start()

            for packet in container.demux(aus):
                if self._stop.is_set():
                    break
                for frame in packet.decode():
                    if self._stop.is_set():
                        break
                    while self._pause.is_set() and not self._stop.is_set():
                        time.sleep(0.05)
                    if self._stop.is_set():
                        break
                    for resampled in resampler.resample(frame):
                        arr = resampled.to_ndarray()
                        if arr.ndim == 2 and arr.shape[0] == 1:
                            arr = arr.reshape(-1, 2)
                        elif arr.ndim == 2 and arr.shape[0] == 2:
                            arr = arr.T
                        elif arr.ndim == 1:
                            arr = arr.reshape(-1, 2)
                        arr = np.ascontiguousarray(arr, dtype=np.float32)
                        if self._muted:
                            arr.fill(0.0)
                        stream.write(arr)
        except Exception as e:
            print(f"[AVPlayer] audio error: {e}")
        finally:
            if stream is not None:
                try:
                    stream.stop()
                    stream.close()
                except Exception:
                    pass
            if container is not None:
                try:
                    container.close()
                except Exception:
                    pass
