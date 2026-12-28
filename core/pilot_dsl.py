"""
core/pilot_dsl.py — Line-oriented streaming DSL for Turbo Pilot (`screen_agent`).

Inspired by OpenUltron's streaming Pilot DSL: instead of waiting for a full
multi-line JSON blob from an LLM, the model emits one command per line so
AuraOS can parse and execute each step **as soon as its newline arrives**.

Supported commands:
    open "App or URL"
    click "Button Name" [double|right]
    point <x> <y> [double|right]        (normalized 0..1000)
    type "Text to type" [enter]
    press <key or hotkey>               (e.g. enter, ctrl+s, alt+tab)
    scroll up|down [amount]
    wait <seconds>
    say "Short progress note"
    done "Final summary"
"""
from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field
from typing import Any

VALID_OPS = frozenset({
    "open", "switch", "click", "click_names", "point", "type", "press",
    "scroll", "wait", "verify", "say", "done",
})
_LINE_RE = re.compile(r"^\s*([a-zA-Z_]+)(?:\s+(.*))?$")


@dataclass(frozen=True)
class PilotCommand:
    op: str
    args: dict[str, Any] = field(default_factory=dict)
    raw: str = ""


def _split_tokens(rest: str) -> list[str]:
    if not rest:
        return []
    try:
        return shlex.split(rest, posix=True)
    except ValueError:
        return rest.split()


def parse_line(line: str) -> PilotCommand | None:
    """Parse one DSL line into a `PilotCommand`, or return None for noise/comments."""
    raw = str(line or "").strip()
    if not raw or raw.startswith(("#", "//", "```")):
        return None
    # Strip optional numbered list prefixes like "1. " or "- "
    raw = re.sub(r"^(?:\d+[.)]\s*|[-*]\s*)", "", raw).strip()
    m = _LINE_RE.match(raw)
    if not m:
        return None
    op = m.group(1).lower()
    if op not in VALID_OPS:
        return None
    rest = (m.group(2) or "").strip()
    toks = _split_tokens(rest)

    if op == "open":
        target = toks[0] if toks else ""
        return PilotCommand("open", {"target": target}, raw) if target else None

    if op == "switch":
        target = " ".join(toks) if toks else rest.strip('"\'')
        return PilotCommand("switch", {"target": target}, raw) if target else None

    if op == "click_names":
        return PilotCommand("click_names", {"names": toks}, raw) if toks else None

    if op == "verify":
        expected = " ".join(toks) if toks else rest.strip('"\'')
        return PilotCommand("verify", {"expected": expected}, raw) if expected else None

    if op == "click":
        if not toks:
            return None
        button = "left"
        if len(toks) >= 2 and toks[-1].lower() in ("double", "right"):
            button = toks[-1].lower()
            target = " ".join(toks[:-1])
        else:
            target = " ".join(toks)
        return PilotCommand("click", {"target": target, "button": button}, raw)

    if op == "point":
        if len(toks) < 2:
            return None
        try:
            x = max(0, min(1000, int(round(float(toks[0])))))
            y = max(0, min(1000, int(round(float(toks[1])))))
        except ValueError:
            return None
        button = toks[2].lower() if len(toks) >= 3 and toks[2].lower() in ("double", "right") else "left"
        return PilotCommand("point", {"x": x, "y": y, "button": button}, raw)

    if op == "type":
        if not toks:
            return None
        press_enter = len(toks) >= 2 and toks[-1].lower() in ("enter", "return")
        text = " ".join(toks[:-1]) if press_enter else (toks[0] if len(toks) == 1 else " ".join(toks))
        return PilotCommand("type", {"text": text, "enter": press_enter}, raw)

    if op == "press":
        if not toks:
            return None
        return PilotCommand("press", {"keys": toks[0].lower()}, raw)

    if op == "scroll":
        direction = toks[0].lower() if toks and toks[0].lower() in ("up", "down") else "down"
        amount = 4
        if len(toks) >= 2:
            try:
                amount = max(1, min(20, int(float(toks[1]))))
            except ValueError:
                amount = 4
        return PilotCommand("scroll", {"direction": direction, "amount": amount}, raw)

    if op == "wait":
        secs = 1.0
        if toks:
            try:
                secs = max(0.1, min(10.0, float(toks[0])))
            except ValueError:
                secs = 1.0
        return PilotCommand("wait", {"seconds": secs}, raw)

    if op in ("say", "done"):
        msg = " ".join(toks) if toks else rest.strip('"\'')
        return PilotCommand(op, {"text": msg}, raw)

    return None


class LineBuffer:
    """Incrementally yields completed `PilotCommand`s from streamed text chunks."""

    def __init__(self) -> None:
        self._buf = ""

    def feed(self, chunk: str) -> list[PilotCommand]:
        self._buf += str(chunk or "")
        out: list[PilotCommand] = []
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            cmd = parse_line(line)
            if cmd is not None:
                out.append(cmd)
        return out

    def flush(self) -> list[PilotCommand]:
        rem, self._buf = self._buf, ""
        cmd = parse_line(rem)
        return [cmd] if cmd is not None else []
