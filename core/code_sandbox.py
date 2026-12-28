"""
core/code_sandbox.py — AST-allowlisted Python code interpreter running in
`core.subprocess_sandbox` with `-I -B -S` isolation.

Defeats obfuscated bypasses structurally via AST validation before execution:
- Tiny import allowlist (`json`, `math`, `time`, `statistics`, `datetime`, `re`).
- Blocks wildcard imports, private/dunder attributes (`_...`), dunder names,
  and dangerous escape/IO builtins (`eval`, `exec`, `open`, `getattr`, etc.).
"""
from __future__ import annotations

import ast
import sys
from dataclasses import dataclass

from core import subprocess_sandbox

ALLOWED_IMPORTS = frozenset({"json", "math", "time", "statistics", "datetime", "re"})
BLOCKED_NAMES = frozenset({
    "eval", "exec", "compile", "__import__", "open", "input", "breakpoint",
    "globals", "locals", "vars", "getattr", "setattr", "delattr",
    "memoryview", "help", "exit", "quit",
})


@dataclass(frozen=True)
class CodeResult:
    ok: bool
    output: str
    error: str = ""
    timed_out: bool = False


def validate_ast(code: str) -> tuple[bool, str]:
    """Structurally validate Python source before running it in the sandbox."""
    try:
        tree = ast.parse(str(code or ""), mode="exec")
    except SyntaxError as exc:
        return False, f"SyntaxError: {exc.msg} (line {exc.lineno})"

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root not in ALLOWED_IMPORTS:
                    return False, f"Import blocked: '{alias.name}'"
        elif isinstance(node, ast.ImportFrom):
            mod = (node.module or "").split(".")[0]
            if mod not in ALLOWED_IMPORTS:
                return False, f"ImportFrom blocked: '{node.module}'"
            if any(a.name == "*" for a in node.names):
                return False, "Wildcard import blocked"
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("_"):
                return False, f"Private/dunder attribute blocked: '.{node.attr}'"
        elif isinstance(node, ast.Name):
            if node.id in BLOCKED_NAMES or (node.id.startswith("__") and node.id.endswith("__")):
                return False, f"Blocked name: '{node.id}'"
    return True, "ok"


def run_python(code: str, *, timeout: float = 8.0) -> CodeResult:
    """Validate AST and run isolated Python via `subprocess_sandbox`."""
    ok, reason = validate_ast(code)
    if not ok:
        return CodeResult(ok=False, output="", error=reason)
    res = subprocess_sandbox.run_sandboxed(
        [sys.executable, "-I", "-B", "-S", "-c", str(code)],
        timeout=timeout,
    )
    if res.timed_out:
        return CodeResult(ok=False, output=res.stdout, error="Execution timed out", timed_out=True)
    if res.returncode != 0:
        return CodeResult(ok=False, output=res.stdout, error=(res.stderr or f"exit {res.returncode}").strip())
    out = res.stdout.strip() or "(no output — use print() to return a value)"
    return CodeResult(ok=True, output=out)
