"""Small on-device Windows speech preview for providers that deliver text late.

Only the opening of an utterance is sampled. The worker never opens a mic,
launches apps, saves recordings, or submits a transcript to the model.
"""
from __future__ import annotations

import asyncio
import base64
import os
import re
import subprocess
import sys
import time
from collections import deque
from pathlib import Path

import numpy as np

# A fixed command, with audio sent separately over stdin. Windows PowerShell
# supplies .NET Framework System.Speech even on hosts running PowerShell 7.
# Competing dictation and negative grammars prevent a forced choice of app.
_RECOGNIZER = r"""
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Speech
$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,16,1)
$rec = New-Object System.Speech.Recognition.SpeechRecognitionEngine([cultureinfo]"en-US")
$rec.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar))
$starts = New-Object System.Speech.Recognition.Choices(,[string[]]("open","please open","jarvis open","hey jarvis open","jarvis please open","aura open"))
$names = New-Object System.Speech.Recognition.Choices(,[string[]]("git hub","github","notepad","calculator","chrome","youtube","gmail","visual studio code"))
$join = New-Object System.Speech.Recognition.Choices(,[string[]]("and","then","sign","sign in","and sign","and sign in","and create","and start","and show","and make","log in","please","now","create"))
$block = New-Object System.Speech.Recognition.Choices(,[string[]]("desktop","or","no","not","on","on my phone","later","actually","instead","if","cancel","wait","stop","for example"))
function Add-PhraseGrammar($suffix, $name, $rest) {
  $g = New-Object System.Speech.Recognition.GrammarBuilder
  $g.Culture = $rec.RecognizerInfo.Culture
  $g.Append($starts)
  $g.Append($names)
  if ($suffix) { $g.Append($suffix) }
  if ($rest) { $g.AppendWildcard() }
  $grammar = New-Object System.Speech.Recognition.Grammar($g)
  $grammar.Name = $name
  if ($name -eq "prefix") { $grammar.Priority = 1 }
  $rec.LoadGrammar($grammar)
}
Add-PhraseGrammar $null "prefix" $false
Add-PhraseGrammar $join "prefix" $false
Add-PhraseGrammar $join "prefix" $true
Add-PhraseGrammar $block "deny" $false
Add-PhraseGrammar $block "deny" $true

# Accept only short, already-gated PCM windows. Never emit dictation or audio.
[Console]::WriteLine("READY")
while ($null -ne ($line = [Console]::ReadLine())) {
  $answer = "-"
  $pcm = [Convert]::FromBase64String($line)
  $stream = New-Object System.IO.MemoryStream(,$pcm)
  try {
    $rec.SetInputToAudioStream($stream, $fmt)
    $x = $rec.Recognize()
    if ($x -and $x.Grammar.Name -eq "prefix" -and $x.Confidence -ge 0.76) {
      $text = $x.Text -replace '^(?:(?:hey )?jarvis |aura )?(?:please )?open ', ''
      if ($x.Confidence -ge 0.85 -and $text -match '^(git hub|github|notepad|calculator|chrome|youtube|gmail|visual studio code)$') {
        $answer = $Matches[1]
      } elseif ($text -match '^(git hub|github|notepad|calculator|chrome|youtube|gmail|visual studio code) (and|then|sign|log|please|now|create)\b') {
        $answer = $Matches[1]
      }
    }
  } finally {
    $rec.SetInputToNull()
    $stream.Dispose()
  }
  [Console]::WriteLine($answer)
}
$rec.Dispose()
"""

# 16 kHz, 16-bit mono. A later sample gives slower speakers a second chance.
_WINDOWS = (32_768, 43_008, 65_536)
# Sample the leading phrase at 0.83, 1.15, 1.54, 2.05, 2.69, 3.33 and
# 4.10 seconds. Always keep the beginning so "don't" cannot fall off.
_WHISPER = tuple(n * 2048 for n in (13, 18, 24, 32, 42, 52, 64))
_MODEL_DIR = Path.home() / ".cache" / "auraos" / "whisper-base.en"
_NAMES = {"git hub", "github", "notepad", "calculator", "chrome", "youtube", "gmail",
          "visual studio code"}


def _load_local_model():
    """Offline only. Never download weights during a voice session."""
    if not all((_MODEL_DIR / f).is_file() for f in ("model.bin", "config.json", "tokenizer.json")):
        return None
    from faster_whisper import WhisperModel
    model = WhisperModel(str(_MODEL_DIR), device="cpu", compute_type="int8",
                         cpu_threads=max(1, min(4, (os.cpu_count() or 4) // 2)),
                         local_files_only=True)
    _decode(model, bytes(32000))
    return model


def _decode(model, pcm):
    """Never pass arbitrary recognized speech out of this local decoder."""
    from core.live_operator import launch_prefix
    audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
    segments, _ = model.transcribe(
        audio, language="en", beam_size=1, temperature=0, without_timestamps=True,
        vad_filter=False, condition_on_previous_text=False, max_new_tokens=40,
    )
    parts = list(segments)
    if not parts or any(p.no_speech_prob > .5 or p.avg_logprob < -.8 for p in parts):
        return None
    text = " ".join(p.text.strip() for p in parts).strip()
    if not launch_prefix(text):
        return None
    # Only literal app names. A question, alternative device or negation
    # must never become an automatic launch from this secondary transcript.
    m = re.match(
        r"^(?:(?:hey[, ]+)?(?:jarvis|aura)[, ]+)?(?:please )?open "
        r"(git ?hub|notepad|calculator|chrome|youtube|gmail|visual studio code|vs code)"
        r"(?=$|[.!]$|[, ]+(?:and|then|sign in|log in|please|now)\b)", text, re.I)
    if not m or re.search(r"\b(?:phone|android|desktop|don't|never|not|instead|cancel|wait|stop|or)\b",
                          text, re.I):
        return None
    name = m[1].casefold().replace("git hub", "github")
    return name, bool(text[m.end():].strip(" .,!\t"))


async def _start_neural():
    """Keep CTranslate2 out of the Qt process, including its worker threads.

    Qt may already have loaded an incompatible MSVCP140.dll. An access
    violation in native model initialization cannot be caught by Python.
    """
    if not (_MODEL_DIR / "model.bin").is_file():
        return None
    if getattr(sys, "frozen", False):
        raise RuntimeError("Whisper preview requires a Python interpreter")
    return await asyncio.create_subprocess_exec(
        sys.executable, "-B", "-u", "-m", "core.whisper_preview_worker",
        cwd=str(Path(__file__).resolve().parents[1]),
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


async def _stop_worker(proc):
    """Closing the input pipe normally releases the model. Bound shutdown time."""
    if proc is None:
        return
    try:
        proc.stdin.close()
        await asyncio.wait_for(proc.wait(), 1.5)
    except asyncio.TimeoutError:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
        await proc.wait()


async def _neural_result(proc, audio):
    proc.stdin.write(base64.b64encode(audio) + b"\n")
    await asyncio.wait_for(proc.stdin.drain(), 2)
    line = (await asyncio.wait_for(proc.stdout.readline(), 5)).strip()
    if line == b"-":
        return None
    flag, _, name = line.decode("ascii").partition(" ")
    if flag not in ("bare", "continued") or name not in _NAMES | {"vs code"}:
        raise RuntimeError("Invalid local preview response or worker exited")
    return name, flag == "continued"


class WindowsPrefix:
    def __init__(self, live, allowed):
        self.live = live
        self.allowed = allowed
        self._queue = asyncio.Queue(maxsize=1)
        self._neural = asyncio.Queue(maxsize=1)
        self._neural_ready = False
        self._sample_index = 0
        self._lead = deque(maxlen=2)
        self._pcm = bytearray()
        self._noise = 75.0
        self._levels = deque(maxlen=24)
        self._turn = None
        self._next = 0
        self._loud = 0
        self._ready = False
        self._last_frame = 0.0
        self._epoch = 0
        self._quiet = 0

    def reset(self):
        if (self._turn is not None and not self._turn.opening
                and not self._turn.provider_partial and not self._turn.text):
            self._turn.first_audio = 0.0
        self._epoch += 1
        self._turn = None
        self._lead.clear()
        self._levels.clear()
        self._pcm.clear()
        self._next = self._loud = 0
        self._sample_index = 0
        self._quiet = 0
        for queue in (self._queue, self._neural):
            if not queue.empty():
                queue.get_nowait()

    def _eligible(self, turn):
        return ((self._ready or self._neural_ready) and turn is self.live.turn and not turn.text and not turn.opening
                and not turn.provider_partial and not self.live.launch_blocked and self.live.early
                and self.allowed() and self.live.can_open())

    def feed(self, frame):
        """Non-blocking. Called on the voice loop, never in the audio callback."""
        if not (self._ready or self._neural_ready):
            return
        now = time.monotonic()
        turn = self.live.turn
        if turn is not self._turn or now - self._last_frame > 0.5:
            self.reset()
        self._last_frame = now
        if not self._eligible(turn):
            if self._turn:
                self.reset()
            return
        self._turn = turn
        if not frame or len(frame) % 2:
            return
        samples = np.frombuffer(frame, dtype="<i2").astype(np.float32)
        rms = float(np.sqrt(np.mean(samples * samples)))
        quiet = rms < max(135, 2.6 * self._noise)
        windows_done = not self._ready or self._next >= len(_WINDOWS)
        neural_done = not self._neural_ready or self._sample_index >= len(_WHISPER)
        if self._pcm or windows_done and neural_done:
            # Re-arm even during sampling. A short noise burst before the
            # command must not consume four seconds of the next utterance.
            self._levels.append(rms)
            # Steady fan noise above the initial floor used to lock the
            # recognizer out indefinitely. Require a full stable, low-level
            # window before recalibrating, never a single speech pause.
            if (len(self._levels) == self._levels.maxlen and max(self._levels) < 1100
                    and max(self._levels) < 1.5 * min(self._levels)):
                self._noise = sum(self._levels) / len(self._levels)
                self.reset()
                return
            self._quiet = self._quiet + len(frame) if quiet else 0
            if self._quiet >= 32_000:
                self.reset()
                return
            if windows_done and neural_done:
                self._pcm.clear()
                return
        if not self._pcm:
            if quiet:
                self._noise += .08 * (rms - self._noise)
                self._loud = 0
            else:
                self._loud += 1
            if self._loud < 2:
                self._lead.append(frame)
                return
            self._pcm.extend(b"".join(self._lead))
            self._lead.clear()
            turn.first_audio = now - (len(frame) * 2 / 32000)
        self._pcm.extend(frame)
        if not windows_done and len(self._pcm) >= _WINDOWS[self._next]:
            size = _WINDOWS[self._next]
            self._next += 1
            if not self._queue.empty():
                self._queue.get_nowait()
            self._queue.put_nowait((turn, self._epoch, now, bytes(self._pcm[:size])))
            windows_done = self._next == len(_WINDOWS)
        if not neural_done and len(self._pcm) >= _WHISPER[self._sample_index]:
            size = _WHISPER[self._sample_index]
            self._sample_index += 1
            if not self._neural.empty():
                self._neural.get_nowait()
            self._neural.put_nowait((turn, self._epoch, now, bytes(self._pcm[:size])))
            neural_done = self._sample_index == len(_WHISPER)
        if windows_done and neural_done:
            self._pcm.clear()

    async def _listen_local(self):
        proc = None
        try:
            proc = await _start_neural()
            if proc is None:
                self.live.player.write_log("Live Operator · local Whisper model not installed")
                return
            if (await asyncio.wait_for(proc.stdout.readline(), 25)).strip() != b"READY":
                raise RuntimeError("Whisper worker could not start")
            self._neural_ready = True
            self.live.player.write_log("Live Operator · Whisper ready for early opens")
            self.live.player.show_operator_hint("Live Operator · Whisper ready")
            previous = None
            while True:
                turn, epoch, sampled, audio = await self._neural.get()
                if epoch != self._epoch or not self._eligible(turn) or time.monotonic() - sampled > .75:
                    continue
                result = await _neural_result(proc, audio)
                if epoch != self._epoch or not self._eligible(turn) or time.monotonic() - sampled > 1.3:
                    continue
                if result is None:
                    previous = None
                    continue
                name, continued = result
                # An articulated continuation ("Open GitHub and ...") is
                # sufficient. Otherwise require agreement across two samples.
                if continued or previous == (epoch, name):
                    self.live.local_prefix("open " + name, source="Whisper")
                previous = epoch, name
        except Exception as exc:
            self.live.player.write_log(
                f"Live Operator · Whisper unavailable ({type(exc).__name__}). Other recognition continues.")
        finally:
            self._neural_ready = False
            await _stop_worker(proc)

    async def _recognize(self, proc):
        if (await asyncio.wait_for(proc.stdout.readline(), 10)).strip() != b"READY":
            raise RuntimeError("Windows English speech recognizer unavailable")
        self._ready = True
        self.live.player.write_log("Live Operator · local Windows launch recognition ready")
        while True:
            turn, epoch, sampled, audio = await self._queue.get()
            if not self._eligible(turn) or time.monotonic() - sampled > .6:
                continue
            proc.stdin.write(base64.b64encode(audio) + b"\n")
            await asyncio.wait_for(proc.stdin.drain(), 2)
            line = await asyncio.wait_for(proc.stdout.readline(), 3)
            name = line.decode("ascii", errors="ignore").strip().casefold()
            if name == "-":
                continue
            if name not in _NAMES:
                raise RuntimeError("Unrecognized Windows speech response")
            if epoch == self._epoch and self._eligible(turn) and time.monotonic() - sampled < .8:
                self.live.local_prefix("open " + name)

    async def run(self):
        async with asyncio.TaskGroup() as workers:
            workers.create_task(self._listen_local())
            workers.create_task(self._run_windows())

    async def _run_windows(self):
        proc = None
        try:
            shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
            proc = await asyncio.create_subprocess_exec(
                str(shell), "-NoProfile", "-NonInteractive", "-Command", _RECOGNIZER,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
            await self._recognize(proc)
        except Exception as exc:
            self.live.player.write_log(
                f"Live Operator · Windows preview unavailable ({type(exc).__name__}).")
        finally:
            self._ready = False
            if not self._neural_ready:
                self.reset()
            await _stop_worker(proc)
