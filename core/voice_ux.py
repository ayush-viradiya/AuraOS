"""
core/voice_ux.py — Precision voice echo-cancellation, barge-in & short-clip guards.

Adopted from OpenUltron's battle-tested `echo.ts` + `voiceCheck.ts`:
- `is_past_echo(heard, said)`: only treats words inside a 3+ consecutive
  matching run (4-char prefix match for STT fuzz) as echo; drops only at
  4+ words AND >=70% echo share.
- `is_barge_in(heard, speaking)`: requires 3+ real words (`len > 3`) with
  <30% overlap against currently spoken speech.
- `should_barge_in(phase, heard, speaking)`: bilingual stop words cut off
  BOTH `thinking` and `speaking`; ordinary speech ONLY cuts off `speaking`
  (never kills an in-flight `thinking` reply due to late STT!).
- `too_short_to_judge(heard)`: checks recognized word count (not noise length).
"""
from __future__ import annotations

import re

_WORD_RE = re.compile(r"[a-zA-Z0-9\u0900-\u097F]+")

STOP_WORDS = frozenset({
    "stop", "wait", "hold", "cancel", "abort", "enough", "quiet", "silence",
    "ruko", "ruk", "bas", "chup", "band", "roko",
})


def _tokens(text: str) -> list[str]:
    return [w.lower() for w in _WORD_RE.findall(str(text or ""))]


def _prefix_eq(a: str, b: str) -> bool:
    if a == b:
        return True
    if len(a) >= 4 and len(b) >= 4:
        return a[:4] == b[:4]
    return False


def is_stop_word(heard: str) -> bool:
    toks = _tokens(heard)
    return bool(toks) and len(toks) <= 3 and any(t in STOP_WORDS for t in toks)


def is_past_echo(heard: str, said: str) -> bool:
    """Return True if `heard` is mostly echo from Aura's own `said` output."""
    h = _tokens(heard)
    s = _tokens(said)
    if len(h) < 4 or len(s) < 3:
        return False

    in_run = [False] * len(h)
    for i in range(len(h) - 2):
        for j in range(len(s) - 2):
            if _prefix_eq(h[i], s[j]) and _prefix_eq(h[i + 1], s[j + 1]) and _prefix_eq(h[i + 2], s[j + 2]):
                in_run[i] = in_run[i + 1] = in_run[i + 2] = True
                break
    ratio = sum(in_run) / float(len(h))
    return ratio >= 0.70


def is_barge_in(heard: str, speaking: str) -> bool:
    """Return True if `heard` contains genuine new user speech interrupting `speaking`."""
    h_real = [w for w in _tokens(heard) if len(w) > 3]
    if len(h_real) < 3:
        return False
    s_set = set(w for w in _tokens(speaking) if len(w) > 3)
    if not s_set:
        return True
    overlap = sum(1 for w in h_real if any(_prefix_eq(w, sw) for sw in s_set))
    return (overlap / float(len(h_real))) < 0.30


def should_barge_in(phase: str, heard: str, speaking: str = "") -> bool:
    """Stop words interrupt BOTH thinking & speaking; normal speech interrupts only speaking."""
    if is_stop_word(heard):
        return phase in ("thinking", "speaking")
    if phase != "speaking":
        return False
    return is_barge_in(heard, speaking)


def too_short_to_judge(heard: str, min_words: int = 3) -> bool:
    """Count recognized words (not noisy audio seconds) before judging speaker ID."""
    return len(_tokens(heard)) < max(1, int(min_words))
