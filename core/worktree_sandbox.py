"""
core/worktree_sandbox.py — Safe, opt-in git worktree isolation for self-dev changes.

Inspired by OpenUltron's `server/self_dev.py`: creates an isolated branch and
worktree so experimental edits, syntax checks, and tests NEVER overwrite the
user's uncommitted working tree. Never auto-merges or auto-pushes.
"""
from __future__ import annotations

import re
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class WorktreeInfo:
    repo_root: str
    path: str
    branch: str


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(text or "task").lower()).strip("-")
    return s[:28] or "task"


def _git(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )


def create_worktree(repo_root: str | Path, task_name: str = "task", base_ref: str = "HEAD") -> WorktreeInfo:
    """Create a fresh isolated git worktree + branch without touching the main working tree."""
    root = Path(repo_root).resolve()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    branch = f"aura-sandbox/{_slug(task_name)}-{stamp}"
    wt_dir = Path(tempfile.mkdtemp(prefix=f"aura-wt-{_slug(task_name)}-"))
    # Git expects the worktree target directory not to already exist or to be empty.
    wt_dir.rmdir()
    res = _git(["worktree", "add", "-b", branch, str(wt_dir), base_ref], root)
    if res.returncode != 0:
        raise RuntimeError(f"git worktree add failed: {(res.stderr or res.stdout).strip()}")
    return WorktreeInfo(repo_root=str(root), path=str(wt_dir), branch=branch)


def diff_summary(worktree_path: str | Path) -> dict[str, str]:
    """Return compact `status` and `stat` output for human review."""
    wt = Path(worktree_path).resolve()
    st = _git(["status", "--short"], wt)
    df = _git(["diff", "--stat"], wt)
    return {
        "status": (st.stdout or "").strip(),
        "diff_stat": (df.stdout or "").strip(),
    }


def remove_worktree(info: WorktreeInfo, *, delete_branch: bool = False) -> bool:
    """Cleanly remove a sandbox worktree (and optionally its unmerged branch)."""
    root = Path(info.repo_root).resolve()
    res = _git(["worktree", "remove", "--force", info.path], root)
    ok = res.returncode == 0
    if delete_branch:
        _git(["branch", "-D", info.branch], root)
    return ok
