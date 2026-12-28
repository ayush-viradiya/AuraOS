"""Conservative handling of explicit corrections in a single user utterance."""
from __future__ import annotations

import re
from dataclasses import dataclass


_COMMAND = re.compile(
    r"^(?P<prefix>(?:(?:hey )?(?:jarvis|aura)[, ]+)?(?:please )?"
    r"(?P<verb>open|launch|search for|search|look up|google|find videos about)\s+)"
    r"(?P<target>.+)$", re.I,
)
_CHANGE = re.compile(
    r"(?:(?:\s*[,—–]\s*|\s+-\s+|\s+no[, ]+)(?:no[, ]+)?actually"
    r"|(?:\s*[,—–]\s*|\s+-\s+|\s+)(?:no[, ]+)?(?:i meant|i mean|make that|mera matlab))"
    r"[, —–]+", re.I,
)
_COMPLEX = re.compile(
    r"""["“”‘’`\n;:/]|\b(?:and|then|also|or|except|without|unless|but|don't|do not|"""
    r"""not|never|cancel|stop|wait|send|delete|remove|close|instead of|never mind)\b""", re.I,
)


@dataclass(frozen=True)
class Correction:
    request: str
    tool: str
    field: str
    discarded: tuple[str, ...]

    def supersedes(self, name, args):
        if name != self.tool:
            return False
        value = str((args or {}).get(self.field) or "").strip().casefold()
        return value in self.discarded


def correction(text: str) -> Correction | None:
    """Only replace a single app/search target. Leave free text and multi-actions intact."""
    if not text or len(text) > 400 or _COMPLEX.search(text) or "'" in text:
        return None
    command = _COMMAND.fullmatch(text.strip())
    if not command:
        return None
    if text.rstrip().endswith("?"):
        return None
    parts = _CHANGE.split(command["target"])
    if len(parts) < 2:
        return None
    opening = command["verb"].lower() in {"open", "launch"}
    targets = []
    for part in parts:
        part = part.strip().rstrip(".!?")
        repeated = _COMMAND.fullmatch(part)
        if repeated:
            if repeated["verb"].lower() != command["verb"].lower():
                return None
            part = repeated["target"]
        if re.fullmatch(r"(?:the )?(?:other|first|second|previous|next|same)(?: one)?|it|that|this", part, re.I):
            return None
        if not part or len(part.split()) > (4 if opening else 12) or "," in part:
            return None
        targets.append(part)
    final = targets[-1]
    discarded = tuple(t.casefold() for t in targets[:-1] if t.casefold() != final.casefold())
    if not discarded:
        return None
    return Correction(command["prefix"] + final, "open_app" if opening else "web_search",
                      "app_name" if opening else "query", discarded)


def user_request(text: str) -> str:
    change = correction(text)
    return change.request if change else text
