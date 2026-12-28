"""
core/spec_guard.py — Deterministic risk-tiered self-improvement & BenchmarkGate.

Inspired by OpenUltron's `spec_search/plan/risk_tier.py`:
- Hardcoded `TIER_TABLE` deterministically assigns risk tiers so an AI
  teacher/planner can NEVER downgrade its own edit's risk level.
- `benchmark_gate()` compares per-cluster before/after scores and rejects an
  edit if overall gain is too small OR any single cluster regresses beyond
  `max_regression`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

AUTO = "AUTO"
REVIEW = "REVIEW"
MANUAL = "MANUAL"

TIER_TABLE: dict[str, str] = {
    "SET_PARAM": AUTO,
    "SET_TIMEOUT": AUTO,
    "ADD_TAG": AUTO,
    "PATCH_PROMPT": REVIEW,
    "REPLACE_PROMPT": REVIEW,
    "ADD_TOOL": REVIEW,
    "REMOVE_TOOL": REVIEW,
    "EDIT_CODE": REVIEW,
    "CHANGE_SECURITY": MANUAL,
    "CHANGE_AUTH": MANUAL,
    "DELETE_DATA": MANUAL,
    "FINE_TUNE": MANUAL,
}


def assign_risk_tier(edit_op: str, *, requested_tier: str = "") -> str:
    """Always override any AI-requested tier with the hardcoded policy table."""
    op = str(edit_op or "").strip().upper()
    return TIER_TABLE.get(op, MANUAL)


@dataclass(frozen=True)
class GateDecision:
    approved: bool
    overall_delta: float
    worst_regression: float
    reason: str


def benchmark_gate(
    baseline: dict[str, float],
    candidate: dict[str, float],
    *,
    min_improvement: float = 0.02,
    max_regression: float = 0.05,
) -> GateDecision:
    """Accept only if overall mean improves > min_improvement with no cluster regression > max_regression."""
    clusters = sorted(set(baseline.keys()) & set(candidate.keys()))
    if not clusters:
        return GateDecision(False, 0.0, 0.0, "no overlapping benchmark clusters")

    deltas = [float(candidate[c]) - float(baseline[c]) for c in clusters]
    overall = sum(deltas) / float(len(deltas))
    worst = min(deltas)

    if worst < -abs(float(max_regression)):
        return GateDecision(
            False,
            round(overall, 4),
            round(worst, 4),
            f"cluster regression {worst:.3f} exceeds max_regression {-abs(max_regression):.3f}",
        )
    if overall <= float(min_improvement):
        return GateDecision(
            False,
            round(overall, 4),
            round(worst, 4),
            f"overall delta {overall:.3f} did not beat min_improvement {min_improvement:.3f}",
        )
    return GateDecision(True, round(overall, 4), round(worst, 4), "approved")
