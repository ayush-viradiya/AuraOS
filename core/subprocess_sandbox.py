"""
core/subprocess_sandbox.py — Hardened child-process runner for Aura OS.

Provides:
- Strict environment variable allowlist (`build_safe_env`) so API keys/tokens
  never leak into untrusted child processes.
- Output byte cap (102 KB default) preventing memory blow-ups.
- Reliable full process-tree kill on timeout (`taskkill /F /T /PID` on Windows,
  `os.killpg` on POSIX) so no orphan workers linger.
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
from dataclasses import dataclass

MAX_OUTPUT_BYTES = 102_400  # 100 KB

_SAFE_ENV_VARS = frozenset({
    "PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP",
    "USERPROFILE", "HOME", "HOMEDRIVE", "HOMEPATH", "LOCALAPPDATA", "APPDATA",
    "LANG", "LC_ALL", "TERM", "PYTHONUTF8", "PYTHONIOENCODING",
})


@dataclass(frozen=True)
class SandboxResult:
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False
    truncated: bool = False


def build_safe_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Return a minimal allowlisted environment stripped of all secret/key vars."""
    env = {k: v for k, v in os.environ.items() if k.upper() in _SAFE_ENV_VARS}
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    if extra:
        for k, v in extra.items():
            env[str(k)] = str(v)
    return env


def _kill_tree(pid: int) -> None:
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(pid)],
            capture_output=True,
            timeout=5,
        )
    else:
        try:
            os.killpg(os.getpgid(pid), signal.SIGKILL)
        except Exception:
            pass


def _cap_bytes(data: bytes | None, limit: int) -> tuple[str, bool]:
    if not data:
        return "", False
    truncated = len(data) > limit
    chunk = data[:limit]
    return chunk.decode("utf-8", errors="replace"), truncated


def run_sandboxed(
    argv: list[str],
    *,
    cwd: str | None = None,
    timeout: float = 15.0,
    max_output_bytes: int = MAX_OUTPUT_BYTES,
    extra_env: dict[str, str] | None = None,
) -> SandboxResult:
    """Execute `argv` (never `shell=True`) with env allowlist, byte cap, and tree kill."""
    if not isinstance(argv, list) or not argv:
        raise ValueError("argv must be a non-empty list of strings")

    kwargs: dict = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "env": build_safe_env(extra_env),
        "cwd": cwd,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True

    proc = subprocess.Popen(argv, **kwargs)
    timed_out = False
    try:
        out_b, err_b = proc.communicate(timeout=max(0.5, float(timeout)))
        rc = proc.returncode
    except subprocess.TimeoutExpired:
        timed_out = True
        _kill_tree(proc.pid)
        out_b, err_b = proc.communicate(timeout=5)
        rc = -9

    out_s, trunc_o = _cap_bytes(out_b, max_output_bytes)
    err_s, trunc_e = _cap_bytes(err_b, max_output_bytes)
    return SandboxResult(
        returncode=rc,
        stdout=out_s,
        stderr=err_s,
        timed_out=timed_out,
        truncated=(trunc_o or trunc_e),
    )
