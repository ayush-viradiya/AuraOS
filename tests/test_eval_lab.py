"""Unit tests for Aura Evaluation & Rehearsal Lab (plugins/eval_lab.py)."""
from __future__ import annotations

from plugins import eval_lab


def test_eval_lab_runs_and_scores():
    assert eval_lab.PLUGIN["name"] == "eval_lab"
    res = eval_lab.run({"action": "run"})
    assert "status=done" in res
    assert "score_pct=" in res
    hist = eval_lab.run({"action": "history"})
    assert "status=done" in hist
