"""Tests for Phase 5 git worktree sandbox, multi-provider failover router, and CI file."""
from __future__ import annotations

import subprocess
from pathlib import Path

from core import failover_router, worktree_sandbox


def test_failover_router_skips_failed_provider_and_cools_down():
    router = failover_router.FailoverRouter(order=["p1", "p2", "p3"], cooldown_s=60.0)

    def fail_p1():
        raise RuntimeError("429 quota exceeded")

    provider, value = router.execute({
        "p1": fail_p1,
        "p2": lambda: "ok-from-p2",
        "p3": lambda: "ok-from-p3",
    })
    assert provider == "p2"
    assert value == "ok-from-p2"
    # p1 is now cooling down, so p2 is tried first.
    assert router.available_order()[0] == "p2"
    st = {r["name"]: r for r in router.status()}
    assert st["p1"]["cooling_down"] is True
    assert st["p2"]["calls"] == 1


def test_worktree_sandbox_isolated_from_main_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Tester"], cwd=repo, check=True)
    (repo / "hello.txt").write_text("v1", encoding="utf-8")
    subprocess.run(["git", "add", "hello.txt"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)

    wt = worktree_sandbox.create_worktree(repo, "demo fix")
    try:
        wt_file = Path(wt.path) / "hello.txt"
        wt_file.write_text("v2", encoding="utf-8")
        # Main working tree MUST stay untouched!
        assert (repo / "hello.txt").read_text(encoding="utf-8") == "v1"
        summary = worktree_sandbox.diff_summary(wt.path)
        assert "hello.txt" in summary["status"]
    finally:
        assert worktree_sandbox.remove_worktree(wt, delete_branch=True) is True


def test_ci_workflow_exists():
    ci = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "ci.yml"
    assert ci.is_file()
    txt = ci.read_text(encoding="utf-8")
    assert "pytest" in txt and "compileall" in txt
