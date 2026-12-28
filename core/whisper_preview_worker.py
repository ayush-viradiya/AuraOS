"""Private, headless Whisper decoder. No Qt, microphone or desktop access."""
import base64
import os
import sys


def main():
    if os.name == "nt":
        import ctypes
        # Never display an OS crash dialog for an optional voice helper.
        ctypes.windll.kernel32.SetErrorMode(0x0001 | 0x0002)

    from core.windows_prefix import _WHISPER, _decode, _load_local_model

    model = _load_local_model()
    if model is None:
        return 1
    print("READY", flush=True)
    for line in sys.stdin.buffer:
        audio = base64.b64decode(line.strip(), validate=True)
        if len(audio) not in _WHISPER:
            return 2
        result = _decode(model, audio)
        if result is None:
            print("-", flush=True)
        else:
            name, continued = result
            print("continued" if continued else "bare", name, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
