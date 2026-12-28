"""Run with python -m tools.check_early_open on Windows. No live mic, API or browser."""
import asyncio
import base64
import os
from pathlib import Path
import subprocess
import time
from unittest.mock import Mock, patch

from core import live_session, windows_prefix


def _example_audio():
    # Render directly into memory without opening a playback device.
    script = """
    $ErrorActionPreference = "Stop"
    Add-Type -AssemblyName System.Speech
    $voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
    $format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,16,1)
    $buffer = New-Object System.IO.MemoryStream
    $voice.SetOutputToAudioStream($buffer, $format)
    $voice.Speak("Open GitHub, sign in with my email and password and make a new repository named Jarvis.")
    [Convert]::ToBase64String($buffer.ToArray())
    $voice.Dispose()
    """
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    return base64.b64decode(subprocess.check_output(
        [str(shell), "-NoProfile", "-NonInteractive", "-Command", script],
        creationflags=subprocess.CREATE_NO_WINDOW, timeout=12))


async def check():
    if os.name != "nt":
        raise SystemExit("This check needs Windows English speech recognition and synthesis.")
    audio = _example_audio()
    duration = len(audio) / 32000
    ui = Mock()
    ui.write_log.side_effect = print
    live = live_session.LiveSession(ui, early=True)
    preview = windows_prefix.WindowsPrefix(live, lambda: True)
    job = asyncio.create_task(preview.run())
    calls = []

    def fake_launch(target):
        calls.append((target, time.monotonic() - start))
        return "status=started"

    with patch.object(live_session, "_launch", fake_launch):
        try:
            async with asyncio.timeout(12):
                while not preview._ready:
                    if job.done():
                        raise RuntimeError("Windows speech preview did not start.")
                    await asyncio.sleep(.02)
            for trial in range(1, 4):
                live.finish()
                calls.clear()
                start = time.monotonic()
                for pos in range(0, len(audio), 2048):
                    await asyncio.sleep(max(0, start + min(pos + 2048, len(audio)) / 32000 - time.monotonic()))
                    preview.feed(audio[pos:pos + 2048])
                if len(calls) != 1 or calls[0][0] != "https://github.com" or calls[0][1] >= duration:
                    raise RuntimeError(f"Expected one GitHub request before speech ended. Observed {calls}")
                print(f"Trial {trial} · mock launch at {calls[0][1]:.2f}s · sentence ended at {duration:.2f}s")
        finally:
            live.close()
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)


if __name__ == "__main__":
    asyncio.run(check())
