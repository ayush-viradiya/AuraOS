"""Build and register the Chrome Native Messaging host for this JARVIS install."""
from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HOST_NAME = "com.marklvii.jarvis_chrome"
EXTENSION_ID_RE = re.compile(r"^[a-p]{32}$")
HERE = Path(__file__).resolve().parent


def _bridge_dir() -> Path:
    base = Path(os.environ.get(
        "LOCALAPPDATA", Path.home() / "AppData" / "Local"
    ))
    return base / "Mark-LVII" / "JarvisChromeBridge"


def _build_host(destination: Path) -> Path:
    if not importlib.util.find_spec("PyInstaller"):
        raise RuntimeError(
            "PyInstaller is required to build the host. Install it into this "
            "Python environment with: python -m pip install pyinstaller"
        )
    with tempfile.TemporaryDirectory(prefix="jarvis-chrome-host-") as work:
        work_dir = Path(work)
        subprocess.run([
            sys.executable, "-m", "PyInstaller",
            "--onefile", "--noconfirm",
            "--name", "jarvis_chrome_native_host",
            "--distpath", str(destination),
            "--workpath", str(work_dir / "build"),
            "--specpath", str(work_dir),
            str(HERE / "native_host.py"),
        ], check=True)
    executable = destination / "jarvis_chrome_native_host.exe"
    if not executable.is_file():
        raise RuntimeError("PyInstaller completed without creating the host executable")
    return executable


def install(extension_id: str) -> None:
    if os.name != "nt":
        raise RuntimeError("Chrome Native Messaging setup is currently Windows-only")
    if not EXTENSION_ID_RE.fullmatch(extension_id):
        raise ValueError("Chrome extension ID must be 32 letters from a through p")

    print("This registers one per-user Chrome Native Messaging host.")
    print("The extension can read tab titles/URLs and close or navigate a tab "
          "only when JARVIS requests it.")
    print("It does not read page contents, cookies, or incognito tabs.")
    if input("Type INSTALL to add the Chrome registry entry: ").strip() != "INSTALL":
        print("No files or registry entries were changed.")
        return

    directory = _bridge_dir()
    directory.mkdir(parents=True, exist_ok=True)
    executable = _build_host(directory)
    manifest_path = directory / "host_manifest.json"
    manifest_path.write_text(json.dumps({
        "name": HOST_NAME,
        "description": "JARVIS local Chrome tab bridge",
        "path": str(executable),
        "type": "stdio",
        "allowed_origins": [f"chrome-extension://{extension_id}/"],
    }, indent=2), encoding="utf-8")

    import winreg

    key_path = r"Software\Google\Chrome\NativeMessagingHosts" + "\\" + HOST_NAME
    with winreg.CreateKeyEx(
        winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE
    ) as key:
        winreg.SetValueEx(key, None, 0, winreg.REG_SZ, str(manifest_path))
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
        registered_path, _ = winreg.QueryValueEx(key, None)
    if registered_path != str(manifest_path):
        raise RuntimeError("Chrome registry entry did not retain the host manifest path")
    print("Chrome Native Messaging host registered for the current Windows user.")
    print("Restart Chrome and JARVIS to connect the extension.")


def main() -> int:
    if len(sys.argv) > 1:
        extension_id = sys.argv[1].strip()
    else:
        extension_id = input(
            "Paste the ID shown for JARVIS Chrome Bridge at chrome://extensions: "
        ).strip()
    try:
        install(extension_id)
        return 0
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Chrome bridge setup failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
