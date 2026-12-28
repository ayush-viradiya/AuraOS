"""
core/conditional_dag.py — Stage-parallel DAG engine with REAL conditional branch pruning.

Fixes the gap we discovered in OpenUltron's `workflow/engine.py`:
- Uses an AST allowlist interpreter (`safe_eval`) — NEVER Python `eval()`.
- Runs DFS cycle validation + Kahn's topological `execution_stages()`.
- **Actually evaluates `edge.condition`** and skips downstream nodes whose
  incoming gated edges all evaluate to False!
"""
from __future__ import annotations

import ast
import operator
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Callable

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}


def safe_eval(expr: str, ctx: dict[str, Any]) -> Any:
    """Evaluate a tiny safe boolean/comparison expression without `eval()`."""
    tree = ast.parse(str(expr or "").strip(), mode="eval")

    def _walk(node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return _walk(node.body)
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            if node.id not in ctx:
                return None
            return ctx[node.id]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return not bool(_walk(node.operand))
        if isinstance(node, ast.BoolOp):
            vals = [_walk(v) for v in node.values]
            if isinstance(node.op, ast.And):
                return all(bool(v) for v in vals)
            if isinstance(node.op, ast.Or):
                return any(bool(v) for v in vals)
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and len(node.comparators) == 1:
            op_fn = _BIN_OPS.get(type(node.ops[0]))
            if op_fn is None:
                raise ValueError(f"Unsupported operator: {type(node.ops[0]).__name__}")
            return op_fn(_walk(node.left), _walk(node.comparators[0]))
        if isinstance(node, ast.BinOp):
            op_fn = _BIN_OPS.get(type(node.op))
            if op_fn is None:
                raise ValueError(f"Unsupported operator: {type(node.op).__name__}")
            return op_fn(_walk(node.left), _walk(node.right))
        raise ValueError(f"Disallowed AST node: {type(node).__name__}")

    return _walk(tree)


@dataclass(frozen=True)
class Edge:
    src: str
    dst: str
    condition: str = ""


class ConditionalDAG:
    """Validated DAG with parallel stage execution and live conditional pruning."""

    def __init__(self) -> None:
        self.nodes: set[str] = set()
        self.edges: list[Edge] = []

    def add_node(self, node_id: str) -> None:
        self.nodes.add(str(node_id))

    def connect(self, src: str, dst: str, condition: str = "") -> None:
        self.add_node(src)
        self.add_node(dst)
        self.edges.append(Edge(str(src), str(dst), str(condition or "").strip()))

    def execution_stages(self) -> list[list[str]]:
        """Kahn's topological stages; raises ValueError on cycles."""
        indeg = {n: 0 for n in self.nodes}
        adj: dict[str, list[str]] = {n: [] for n in self.nodes}
        for e in self.edges:
            adj[e.src].append(e.dst)
            indeg[e.dst] += 1

        q = deque(sorted(n for n, d in indeg.items() if d == 0))
        stages: list[list[str]] = []
        seen = 0
        while q:
            wave = list(q)
            q.clear()
            stages.append(wave)
            seen += len(wave)
            nxt: list[str] = []
            for u in wave:
                for v in adj[u]:
                    indeg[v] -= 1
                    if indeg[v] == 0:
                        nxt.append(v)
            for v in sorted(nxt):
                q.append(v)
        if seen != len(self.nodes):
            raise ValueError("Cycle detected in ConditionalDAG")
        return stages

    def execute(
        self,
        runners: dict[str, Callable[[dict[str, Any]], Any]],
        initial_ctx: dict[str, Any] | None = None,
        *,
        max_workers: int = 4,
    ) -> dict[str, Any]:
        """Run stages in parallel, genuinely skipping nodes whose incoming edges fail."""
        ctx: dict[str, Any] = dict(initial_ctx or {})
        incoming: dict[str, list[Edge]] = {n: [] for n in self.nodes}
        for e in self.edges:
            incoming[e.dst].append(e)

        active: set[str] = set()
        results: dict[str, Any] = {}
        skipped: list[str] = []

        for wave in self.execution_stages():
            to_run: list[str] = []
            for n in wave:
                inc = incoming[n]
                if not inc:
                    to_run.append(n)
                else:
                    # Run if at least one incoming edge comes from an active node AND passes its condition.
                    ok = False
                    for e in inc:
                        if e.src in active and (not e.condition or bool(safe_eval(e.condition, ctx))):
                            ok = True
                            break
                    if ok:
                        to_run.append(n)
                    else:
                        skipped.append(n)

            if not to_run:
                continue

            def _run_one(nid: str) -> tuple[str, Any]:
                fn = runners.get(nid)
                return nid, (fn(ctx) if fn else None)

            with ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(to_run)))) as ex:
                for nid, val in ex.map(_run_one, to_run):
                    active.add(nid)
                    results[nid] = val
                    ctx[nid] = val

        return {"results": results, "skipped": skipped, "ctx": ctx}
