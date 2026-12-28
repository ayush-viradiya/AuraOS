"""
plugins/git_workspace.py — Read-only Git & Project Workspace Inspector for JARVIS.

Lets JARVIS inspect git status, recent commits, branches, and diff summaries
for any local repository (defaulting to the current workspace).
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from core import outcome

PLUGIN = {
    "name": "git_workspace",
    "description": (
        "Inspect a Git repository's status, branches, recent commits, or diff summary."
    ),
    "tier": "extra",
    "brief": "Inspect git status, branches, recent commits, or diff.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: status, log, diff, branches, audit",
            },
            "path": {
                "type": "STRING",
                "description": "Repository path (defaults to current workspace)",
            },
        },
        "required": [],
    },
}


def _git(cwd: Path, *args: str) -> str:
    r = subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True, text=True, timeout=10, encoding="utf-8", errors="replace",
    )
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or f"git exited {r.returncode}")
    return r.stdout.strip()


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        action = str((parameters or {}).get("action") or "status").strip().lower()
        repo = Path(str((parameters or {}).get("path") or ".").strip()).resolve()
        if not repo.is_dir():
            return outcome.failed("git_workspace", f"directory does not exist: {repo}")

        if action == "status":
            out = _git(repo, "status", "--short", "--branch") or "Clean working tree."
        elif action == "log":
            out = _git(repo, "log", "-n", "10", "--oneline") or "No commits."
        elif action == "diff":
            out = _git(repo, "diff", "--stat") or "No unstaged changes."
        elif action == "branches":
            out = _git(repo, "branch", "-a") or "No branches."
        elif action == "audit":
            # Read-only secret-leak audit across staged + unstaged git diff!
            from core import redaction
            staged = _git(repo, "diff", "--cached")
            unstaged = _git(repo, "diff")
            findings: list[str] = []
            for label, diff_txt in (("STAGED", staged), ("UNSTAGED", unstaged)):
                for line in diff_txt.splitlines():
                    if line.startswith("+") and not line.startswith("+++"):
                        if redaction.contains_secret(line[1:]):
                            findings.append(f"[{label}] {redaction.redact(line[1:].strip())[:100]}")
            if findings:
                out = f"WARNING: {len(findings)} potential secret(s) detected in git diff!\n" + "\n".join(findings[:15])
            else:
                out = "CLEAN: No secrets, API keys, tokens, or private keys detected in staged/unstaged diff."
        else:
            return outcome.failed("git_workspace", f"unknown action '{action}'")

        if player:
            try:
                player.show_content(f"GIT {action.upper()} — {repo.name}", out)
            except Exception:
                pass
        return outcome.done("git_workspace", action=action, repo=str(repo), output=out[:3000])
    except Exception as e:
        return outcome.failed("git_workspace", f"Git error: {e}")
