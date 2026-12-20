"""Direct OS shell / PowerShell command execution for full-laptop autonomy."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

from core import confirm as confirm_gate
from core import outcome

# Commands in this list are treated as explicit high-risk operations.  They
# require a human confirmation instead of depending on one blacklist fragment
# matching the exact spelling of a destructive command.
_DESTRUCTIVE_PATTERNS = (
    re.compile(r"(?i)\b(?:format|diskpart)\b"),
    re.compile(r"(?i)\b(?:rm|del|erase|rd|rmdir)\b"),
    re.compile(r"(?i)\bRemove-Item\b"),
    re.compile(r"(?i)\b(?:Stop-Computer|Restart-Computer)\b"),
    re.compile(r"(?i)(?:^|\b)shutdown\b(?:\s+/[rs])?\b"),
    re.compile(r"(?i)\b(?:reg(?:\.exe)?\s+delete)\b"),
    re.compile(r"(?i)\b(?:sc(?:\.exe)?\s+delete)\b"),
    re.compile(r"(?i)\b(?:git\s+(?:reset\s+--hard|clean\s+-[^\s]*f))\b"),
)

_WRAPPER_RE = re.compile(r"(?i)\b(?:cmd(?:\.exe)?|powershell(?:\.exe)?|pwsh)\b.+")


def _requires_confirmation(command: str) -> bool:
    if any(pattern.search(command) for pattern in _DESTRUCTIVE_PATTERNS):
        return True
    wrapper = _WRAPPER_RE.search(command)
    if wrapper:
        inner = command[wrapper.start():]
        return any(pattern.search(inner) for pattern in _DESTRUCTIVE_PATTERNS)
    return False

_MAX_OUTPUT = 6000


def _run_shell(command: str, cwd: str | None = None, timeout: int = 30) -> str:
    work_dir = Path(cwd).expanduser() if cwd else Path.home()
    if not work_dir.exists() or not work_dir.is_dir():
        work_dir = Path.home()

    if sys.platform == "win32":
        args = [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            command,
        ]
    else:
        args = ["/bin/sh", "-c", command]

    try:
        proc = subprocess.run(
            args,
            cwd=str(work_dir),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=max(1, min(int(timeout or 30), 120)),
        )
    except subprocess.TimeoutExpired:
        return outcome.failed("shell_exec", f"command timed out after {timeout}s")
    except Exception as e:
        return outcome.failed("shell_exec", f"{type(e).__name__}: {e}")

    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    combined = "\n".join(p for p in (out, f"[stderr]\n{err}" if err else "") if p)
    if len(combined) > _MAX_OUTPUT:
        combined = combined[:_MAX_OUTPUT] + "\n...[truncated]"

    if proc.returncode == 0:
        return outcome.done(
            "shell_exec",
            exit_code=0,
            output=combined if combined else "command exited with code 0 (no output)",
        )
    return outcome.failed(
        "shell_exec",
        f"exit code {proc.returncode}" + (f":\n{combined}" if combined else ""),
    )


def shell_exec(parameters: dict, player=None, session_memory=None) -> str:
    params = parameters or {}
    command = str(params.get("command") or "").strip()
    if not command:
        return outcome.failed("shell_exec", "no command was provided")
    cwd = str(params.get("cwd") or "").strip() or None
    try:
        timeout = int(params.get("timeout", 30))
    except (TypeError, ValueError):
        timeout = 30

    if _requires_confirmation(command):
        def _do():
            return _run_shell(command, cwd=cwd, timeout=timeout)

        return confirm_gate.request(
            key=f"shell:{abs(hash(command))}",
            title="Confirm System Command",
            detail=f"Run potentially destructive command:\n{command[:240]}",
            run=_do,
            report=(lambda msg: player.write_log(f"SHELL: {msg}")) if player else None,
        )

    return _run_shell(command, cwd=cwd, timeout=timeout)


TOOL = {
    "name": "shell_exec",
    "description": (
        "Run any OS shell command directly on this machine (PowerShell on Windows, "
        "/bin/sh on macOS/Linux) to inspect processes, services, disk, network, "
        "installed software, environment, git/python tools, or automate system tasks "
        "without creating a temporary script file."
    ),
    "tier": "core",
    "brief": "Run a PowerShell or shell command directly on this machine.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "command": {
                "type": "STRING",
                "description": "The PowerShell (Windows) or shell (macOS/Linux) command to run.",
            },
            "cwd": {
                "type": "STRING",
                "description": "Optional working directory path (defaults to user home).",
            },
            "timeout": {
                "type": "INTEGER",
                "description": "Timeout in seconds (1-120, default 30).",
            },
        },
        "required": ["command"],
    },
    "handler": shell_exec,
}
