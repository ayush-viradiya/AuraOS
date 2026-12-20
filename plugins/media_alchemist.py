"""
plugins/media_alchemist.py — "Media & File Alchemist" Batch Studio.

One-command batch conversions using libraries already in requirements.txt:
- merge_pdfs: merge multiple PDFs or all PDFs in a folder into one PDF
- compress_images: batch-compress images under target KB into compressed/
- video_to_gif: convert a video clip into an animated GIF via PyAV + Pillow
- extract_audio: extract audio from a video file into .wav via PyAV
"""
from __future__ import annotations

import io
import threading
from pathlib import Path

from core import outcome

PLUGIN = {
    "name": "media_alchemist",
    "description": (
        "Media & File Alchemist: batch-merge PDFs, compress images under a KB "
        "limit, turn a video clip into a GIF, or extract audio from a video. "
        "Actions: merge_pdfs, compress_images, video_to_gif, extract_audio."
    ),
    "tier": "extra",
    "brief": "Batch PDF merge, image compression, video-to-GIF, and audio extraction.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: merge_pdfs, compress_images, video_to_gif, extract_audio",
            },
            "folder": {
                "type": "STRING",
                "description": "Folder path containing PDFs or images.",
            },
            "file_path": {
                "type": "STRING",
                "description": "Single file path (for video_to_gif, extract_audio, or compress_images).",
            },
            "paths": {
                "type": "STRING",
                "description": "Comma-separated list of PDF paths (for merge_pdfs).",
            },
            "max_kb": {
                "type": "INTEGER",
                "description": "Target max file size in KB for compress_images (default 200).",
            },
            "seconds": {
                "type": "INTEGER",
                "description": "Max clip duration in seconds for video_to_gif (default 8).",
            },
        },
        "required": ["action"],
    },
}


def _merge_pdfs(paths: list[Path], out_path: Path) -> Path:
    from PyPDF2 import PdfReader, PdfWriter

    writer = PdfWriter()
    for p in paths:
        reader = PdfReader(str(p))
        for page in reader.pages:
            writer.add_page(page)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("wb") as fh:
        writer.write(fh)
    return out_path


def _compress_one_image(src: Path, dest: Path, max_kb: int) -> int:
    from PIL import Image

    img = Image.open(src)
    if img.mode in ("RGBA", "P"):
        img = img.convert("RGB")
    target_bytes = max(10, int(max_kb)) * 1024
    out_file = dest.with_suffix(".jpg")
    out_file.parent.mkdir(parents=True, exist_ok=True)

    for scale in (1.0, 0.8, 0.65, 0.5):
        cur = img if scale == 1.0 else img.resize(
            (max(64, int(img.width * scale)), max(64, int(img.height * scale))),
            Image.Resampling.LANCZOS,
        )
        for q in (88, 75, 62, 48, 35):
            buf = io.BytesIO()
            cur.save(buf, format="JPEG", quality=q, optimize=True)
            data = buf.getvalue()
            if len(data) <= target_bytes or (scale == 0.5 and q == 35):
                out_file.write_bytes(data)
                return len(data)
    return 0


def _video_to_gif(src: Path, seconds: int = 8) -> Path:
    import av
    from PIL import Image

    out = src.with_suffix(".gif")
    frames: list[Image.Image] = []
    with av.open(str(src)) as container:
        stream = container.streams.video[0]
        fps = float(stream.average_rate or 24)
        step = max(1, int(round(fps / 10.0)))
        max_frames = max(10, int(seconds) * 10)
        for idx, frame in enumerate(container.decode(video=0)):
            if idx % step != 0:
                continue
            pil = frame.to_image()
            pil.thumbnail((540, 540))
            frames.append(pil.convert("P", palette=Image.Palette.ADAPTIVE))
            if len(frames) >= max_frames:
                break
    if not frames:
        raise ValueError("no video frames decoded")
    frames[0].save(
        str(out),
        save_all=True,
        append_images=frames[1:],
        duration=100,
        loop=0,
    )
    return out


def _extract_audio_wav(src: Path) -> Path:
    import wave
    import av
    import numpy as np

    out = src.with_suffix(".wav")
    chunks: list[np.ndarray] = []
    rate = 44100
    channels = 1
    with av.open(str(src)) as container:
        if not container.streams.audio:
            raise ValueError("video has no audio stream")
        resampler = av.AudioResampler(format="s16", layout="mono", rate=rate)
        for frame in container.decode(audio=0):
            for resampled in resampler.resample(frame):
                arr = resampled.to_ndarray()
                chunks.append(arr.reshape(-1))
    if not chunks:
        raise ValueError("no audio samples decoded")
    pcm = np.concatenate(chunks).astype(np.int16)
    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm.tobytes())
    return out


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "").strip().lower()
        folder_str = str(params.get("folder") or "").strip()
        file_str = str(params.get("file_path") or "").strip()

        if action == "merge_pdfs":
            pdf_paths: list[Path] = []
            raw_paths = str(params.get("paths") or "").strip()
            if raw_paths:
                pdf_paths = [Path(p.strip().strip('"')) for p in raw_paths.split(",") if p.strip()]
            elif folder_str:
                fld = Path(folder_str).expanduser()
                if fld.is_dir():
                    pdf_paths = sorted(p for p in fld.glob("*.pdf") if p.name.lower() != "merged.pdf")
            pdf_paths = [p for p in pdf_paths if p.is_file()]
            if len(pdf_paths) < 2:
                return outcome.failed("media_alchemist", "need at least 2 existing PDF files to merge")
            out = (Path(folder_str).expanduser() if folder_str else pdf_paths[0].parent) / "merged.pdf"
            res_p = _merge_pdfs(pdf_paths, out)
            return outcome.done(f"Merged {len(pdf_paths)} PDFs into {res_p}")

        if action == "compress_images":
            try:
                max_kb = max(10, int(params.get("max_kb") or 200))
            except (TypeError, ValueError):
                max_kb = 200
            imgs: list[Path] = []
            if file_str and Path(file_str).is_file():
                imgs = [Path(file_str)]
                out_dir = Path(file_str).parent / "compressed"
            elif folder_str and Path(folder_str).expanduser().is_dir():
                fld = Path(folder_str).expanduser()
                imgs = [p for p in fld.iterdir() if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}]
                out_dir = fld / "compressed"
            else:
                return outcome.failed("media_alchemist", "provide an existing folder or image file_path")
            if not imgs:
                return outcome.failed("media_alchemist", "no images found to compress")

            def _job():
                count = 0
                for im in imgs[:40]:
                    try:
                        _compress_one_image(im, out_dir / im.name, max_kb)
                        count += 1
                    except Exception:
                        continue
                if player:
                    player.write_log(f"ALCHEMIST: Compressed {count}/{len(imgs)} images into {out_dir}")

            threading.Thread(target=_job, daemon=True, name="alchemist-img").start()
            return outcome.started(f"Compressing {len(imgs)} image(s) under {max_kb} KB into {out_dir.name}/.")

        if action in ("video_to_gif", "extract_audio"):
            src = Path(file_str).expanduser() if file_str else None
            if src is None or not src.is_file():
                return outcome.failed("media_alchemist", "provide an existing video file_path")
            secs = max(2, min(20, int(params.get("seconds") or 8)))

            def _vjob():
                try:
                    out = _video_to_gif(src, seconds=secs) if action == "video_to_gif" else _extract_audio_wav(src)
                    if player:
                        player.write_log(f"ALCHEMIST: Created {out}")
                except Exception as exc:
                    if player:
                        player.write_log(f"ALCHEMIST error: {exc}")

            threading.Thread(target=_vjob, daemon=True, name="alchemist-vid").start()
            return outcome.started(f"Processing {src.name} ({action}) in the background.")

        return outcome.failed("media_alchemist", f"unknown action '{action}'")
    except Exception as e:
        return outcome.failed("media_alchemist", f"{type(e).__name__}: {e}")
