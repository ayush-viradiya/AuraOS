"""
core/win_ocr.py — Zero-dependency Windows built-in WinRT OCR helper & secret guard.

Inspired by OpenUltron's `server/screen_text.py` + `ocr.ps1`:
- Uses Windows 10/11 built-in `Windows.Media.Ocr.OcrEngine` (no Tesseract needed!)
  via a compact PowerShell reflection script returning word bounding boxes.
- Includes `find_text(words, query)` for exact `(center_x, center_y, line)` lookup
  and multilingual `asks_for_secret(text)` (English + Hindi `पासवर्ड` + PIN/OTP/CVV).
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

_SECRET_PROMPT_RE = re.compile(
    r"(?i)(?:\b(?:password|passcode|passphrase|pin|otp|cvv|cvc|2fa|verification\s+code|"
    r"security\s+code|card\s+number|secret\s+key)\b|पासवर्ड|पिन|ओटीपी)"
)
_KIND_WORDS = frozenset({"button", "link", "tab", "menu", "icon", "field", "box", "input"})

_PS_OCR_SCRIPT = r"""
param([string]$ImgPath)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType=WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null

$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await($op, [Type]$t) {
    $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op))
    $task.Wait() | Out-Null
    return $task.Result
}

$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($ImgPath)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$dec = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bmp = Await ($dec.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
$res = Await ($engine.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
$out = @()
foreach ($line in $res.Lines) {
    $words = @()
    foreach ($w in $line.Words) {
        $r = $w.BoundingRect
        $words += @{ text = $w.Text; x = [int]$r.X; y = [int]$r.Y; w = [int]$r.Width; h = [int]$r.Height }
    }
    $out += @{ line = $line.Text; words = $words }
}
$out | ConvertTo-Json -Compress -Depth 5
"""


def asks_for_secret(text: str) -> bool:
    """Return True if screen/OCR text appears to prompt for a password, PIN, OTP, or CVV."""
    return bool(_SECRET_PROMPT_RE.search(str(text or "")))


def find_text(ocr_lines: list[dict[str, Any]], query: str) -> tuple[int, int, str] | None:
    """Locate `query` inside normalized OCR lines, returning `(cx, cy, line_text)`."""
    tokens = [
        t for t in re.findall(r"[a-zA-Z0-9\u0900-\u097F]+", str(query or "").lower())
        if t not in _KIND_WORDS
    ]
    if not tokens:
        return None
    needle = " ".join(tokens)
    for item in ocr_lines or []:
        line_txt = str(item.get("line") or "")
        if needle not in line_txt.lower():
            continue
        words = item.get("words") or []
        if not words:
            continue
        matched = [w for w in words if str(w.get("text") or "").lower() in tokens]
        group = matched if matched else words
        xs = [int(w.get("x", 0)) for w in group]
        ys = [int(w.get("y", 0)) for w in group]
        x2s = [int(w.get("x", 0)) + int(w.get("w", 0)) for w in group]
        y2s = [int(w.get("y", 0)) + int(w.get("h", 0)) for w in group]
        return (min(xs) + max(x2s)) // 2, (min(ys) + max(y2s)) // 2, line_txt
    return None


def ocr_image_file(image_path: str | Path, timeout: float = 15.0) -> list[dict[str, Any]]:
    """Run Windows built-in WinRT OCR on an image file, returning line + word boxes."""
    if sys.platform != "win32":
        return []
    path = Path(image_path).resolve()
    if not path.is_file():
        return []
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS_OCR_SCRIPT, "-ImgPath", str(path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        raw = (proc.stdout or "").strip()
        if proc.returncode != 0 or not raw:
            return []
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return [parsed]
        return parsed if isinstance(parsed, list) else []
    except Exception:
        return []
