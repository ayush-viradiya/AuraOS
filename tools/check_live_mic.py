"""Explicit local microphone test: python -m tools.check_live_mic --mic

No cloud provider, accounts, recordings, screenshots or real launches.
"""
import argparse
import asyncio
import time
from unittest.mock import patch

import sounddevice as sd

from core import audio_devices, live_session
from core.windows_prefix import WindowsPrefix
from memory.config_manager import get_input_device


class Console:
    def write_log(self, text):
        print(text, flush=True)

    def show_operator_hint(self, text):
        pass


async def check():
    start = time.monotonic()
    live = live_session.LiveSession(Console(), early=True)
    detector = WindowsPrefix(live, lambda: True)
    worker = asyncio.create_task(detector.run())
    loop = asyncio.get_running_loop()
    receipts = []

    def mock_launch(target):
        receipts.append(target)
        return "status=started verified=false"

    def callback(data, frames, timing, status):
        loop.call_soon_threadsafe(detector.feed, bytes(data))

    with patch.object(live_session, "_launch", mock_launch):
        try:
            async with asyncio.timeout(15):
                while not detector._neural_ready and not worker.done():
                    await asyncio.sleep(.05)
                    if detector._ready and time.monotonic() - start > 5:
                        break
            if not (detector._neural_ready or detector._ready):
                raise RuntimeError("No local recognizer available.")
            device = audio_devices.resolve(get_input_device(), "input")
            with sd.RawInputStream(samplerate=16000, channels=1, dtype="int16",
                                   blocksize=1024, device=device, callback=callback):
                print("Listening for 15 seconds. Say 'Open GitHub and tell me how repositories work'.",
                      flush=True)
                await asyncio.sleep(15)
            await asyncio.sleep(.9)
            print(f"Mock launches: {len(receipts)}. No desktop actions were performed.")
            if not receipts:
                print("No local launch. Check input and speak the command after a short silence.")
            return receipts == ["https://github.com"]
        finally:
            live.close()
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mic", action="store_true", required=True,
                        help="Use the selected microphone for 15 seconds.")
    parser.parse_args()
    raise SystemExit(0 if asyncio.run(check()) else 1)
