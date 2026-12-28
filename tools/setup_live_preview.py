"""Install verified local launch recognition weights. Run explicitly, never on startup."""
import hashlib
import tempfile
from pathlib import Path

import requests

from core.windows_prefix import _MODEL_DIR

_REVISION = "3d3d5dee26484f91867d81cb899cfcf72b96be6c"
_FILES = {
    "config.json": "f3bc3821e9fc76a27bae538e11ae5b677dcdd352b4600429ce7951d398569aeb",
    "tokenizer.json": "929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df",
    "vocabulary.txt": "ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf",
    "model.bin": "2a166925539a16005f14ff328359f9b9adb9dc4fb631bb3b227526862e93e2ef",
}


def _verified(path, digest):
    if not path.is_file():
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == digest


def install():
    from core.windows_prefix import _load_local_model
    _MODEL_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=_MODEL_DIR) as staging:
        for name, digest in _FILES.items():
            target = _MODEL_DIR / name
            if _verified(target, digest):
                continue
            print(f"Downloading {name} ...", flush=True)
            url = f"https://huggingface.co/Systran/faster-whisper-base.en/resolve/{_REVISION}/{name}"
            part = Path(staging) / name
            with requests.get(url, stream=True, timeout=(10, 120)) as response, part.open("wb") as out:
                response.raise_for_status()
                for data in response.iter_content(1024 ** 2):
                    out.write(data)
            if not _verified(part, digest):
                raise ValueError(f"Download failed verification for {name}")
            part.replace(target)
    if _load_local_model() is None:
        raise RuntimeError("Could not load the installed local model.")
    print("Whisper launch preview verified and ready.")


if __name__ == "__main__":
    install()
