"""
core/patch_apply.py — Strict unified-diff patch applier preserving CRLF/LF & `.bak` backup.

Inspired by OpenUltron's `tools/apply_patch.py`:
- Verifies every context (` `) and removal (`-`) line against the original
  before writing a single byte.
- Supports `/dev/null` creation (exclusive mode, refuses overwrite).
- Preserves original line endings (CRLF vs LF).
- Writes `<file>.bak` before overwriting existing files (optional).
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def apply_unified_diff(target_path: str | Path, diff_text: str, *, backup: bool = True) -> dict:
    """Apply a single-file unified diff strictly; raises ValueError on any mismatch."""
    path = Path(target_path)
    lines = str(diff_text or "").splitlines()
    is_new = any(ln.startswith("--- /dev/null") for ln in lines[:4])

    hunks: list[tuple[int, int, list[tuple[str, str]]]] = []
    i = 0
    while i < len(lines):
        m = _HUNK_RE.match(lines[i])
        if not m:
            i += 1
            continue
        old_start = int(m.group(1))
        old_count = int(m.group(2)) if m.group(2) is not None else 1
        i += 1
        ops: list[tuple[str, str]] = []
        while i < len(lines) and not lines[i].startswith(("@@ ", "--- ", "+++ ")):
            ln = lines[i]
            if ln.startswith("\\"):
                i += 1
                continue
            tag = ln[0] if ln else " "
            body = ln[1:] if ln else ""
            if tag not in (" ", "-", "+"):
                raise ValueError(f"Unexpected diff prefix '{tag}' in line: {ln!r}")
            ops.append((tag, body))
            i += 1
        hunks.append((old_start, old_count, ops))

    if not hunks:
        raise ValueError("No unified diff hunks found")

    if is_new:
        if path.exists():
            raise ValueError(f"Refusing to overwrite existing file for /dev/null creation: {path}")
        content = "\n".join(body for _s, _c, ops in hunks for tag, body in ops if tag == "+") + "\n"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
        return {"path": str(path), "created": True, "hunks": len(hunks)}

    if not path.is_file():
        raise ValueError(f"Target file does not exist: {path}")

    raw = path.read_bytes().decode("utf-8")
    eol = "\r\n" if "\r\n" in raw else "\n"
    trailing_nl = raw.endswith("\n")
    orig = raw.splitlines()
    out: list[str] = []
    cursor = 0

    for old_start, old_count, ops in hunks:
        idx = max(0, old_start - 1) if old_count > 0 else max(0, old_start)
        if idx < cursor or idx > len(orig):
            raise ValueError(f"Hunk out of bounds at line {old_start}")
        out.extend(orig[cursor:idx])
        pos = idx
        for tag, body in ops:
            if tag == " ":
                if pos >= len(orig) or orig[pos] != body:
                    raise ValueError(f"Context mismatch at line {pos + 1}: expected {body!r}")
                out.append(orig[pos])
                pos += 1
            elif tag == "-":
                if pos >= len(orig) or orig[pos] != body:
                    raise ValueError(f"Removal mismatch at line {pos + 1}: expected {body!r}")
                pos += 1
            elif tag == "+":
                out.append(body)
        cursor = pos

    out.extend(orig[cursor:])
    if backup:
        shutil.copy2(path, path.with_suffix(path.suffix + ".bak"))
    new_text = eol.join(out) + (eol if trailing_nl else "")
    path.write_bytes(new_text.encode("utf-8"))
    return {"path": str(path), "created": False, "hunks": len(hunks), "eol": "CRLF" if eol == "\r\n" else "LF"}
