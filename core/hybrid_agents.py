"""
core/hybrid_agents.py — Cost-optimal multi-model orchestration patterns.

Implements OpenUltron's highest-ROI hybrid agent topologies cleanly:
- `run_advisors`: Executor drafts -> cheap local Critic gives hints/flaws
  (never rewrites) -> Executor refines final answer.
- `run_minions`: Splits large context into bounded chunks processed in parallel
  by a cheap local worker, then synthesized once by a supervisor.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Callable


def run_advisors(
    task: str,
    *,
    executor_fn: Callable[[str], str],
    advisor_fn: Callable[[str], str],
) -> dict[str, str]:
    """Execute Draft -> Critique (hints only) -> Refined Final Answer."""
    draft = str(executor_fn(task) or "").strip()
    critique_prompt = (
        "Review this draft answer for factual gaps, missing steps, or mistakes. "
        "Return concise critique and improvement hints ONLY — do NOT rewrite the full answer.\n\n"
        f"TASK: {task}\n\nDRAFT:\n{draft}"
    )
    critique = str(advisor_fn(critique_prompt) or "").strip()
    refine_prompt = (
        "Improve your draft answer by addressing every valid point in the critique.\n\n"
        f"TASK: {task}\n\nDRAFT:\n{draft}\n\nCRITIQUE:\n{critique}"
    )
    final = str(executor_fn(refine_prompt) or "").strip()
    return {"draft": draft, "critique": critique, "final": final}


def chunk_text(text: str, max_chunk_chars: int = 2000) -> list[str]:
    """Split long text cleanly along paragraph/line boundaries."""
    s = str(text or "")
    size = max(200, int(max_chunk_chars))
    if len(s) <= size:
        return [s] if s else []
    chunks: list[str] = []
    cur = 0
    while cur < len(s):
        end = min(len(s), cur + size)
        if end < len(s):
            nl = s.rfind("\n", cur, end)
            if nl > cur + size // 3:
                end = nl + 1
        chunks.append(s[cur:end])
        cur = end
    return chunks


def run_minions(
    question: str,
    context: str,
    *,
    worker_fn: Callable[[str], str],
    supervisor_fn: Callable[[str], str],
    max_chunk_chars: int = 2000,
    max_workers: int = 4,
) -> dict[str, object]:
    """Parallel local-worker extraction over chunks -> single supervisor synthesis."""
    parts = chunk_text(context, max_chunk_chars=max_chunk_chars)
    if not parts:
        return {"notes": [], "answer": str(supervisor_fn(question) or "").strip()}

    def _ask(idx_chunk: tuple[int, str]) -> str:
        idx, body = idx_chunk
        p = f"Extract ONLY facts relevant to: {question}\n\nCHUNK {idx + 1}/{len(parts)}:\n{body}"
        return str(worker_fn(p) or "").strip()

    with ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(parts)))) as ex:
        notes = [n for n in ex.map(_ask, enumerate(parts)) if n]

    synth_prompt = (
        f"Answer the question using ONLY these extracted worker notes.\n"
        f"QUESTION: {question}\n\nNOTES:\n" + "\n---\n".join(notes)
    )
    answer = str(supervisor_fn(synth_prompt) or "").strip()
    return {"notes": notes, "answer": answer}
