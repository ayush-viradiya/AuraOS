"""
core/learned_router.py — Trace-driven empirical model router.

Learns which model/provider performs best per query class using:
    score = 0.6 * success_rate + 0.4 * avg_feedback
Overrides the default model only after `min_samples` observations so cold
starts stay safe and predictable.
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from typing import Any

_CLASS_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("coding", re.compile(r"(?i)\b(code|python|bug|error|traceback|pytest|git|refactor|function|api|script)\b")),
    ("desktop", re.compile(r"(?i)\b(open|click|window|calculator|notepad|taskbar|screenshot|volume|brightness|lock)\b")),
    ("research", re.compile(r"(?i)\b(search|research|compare|latest|news|summary|report|explain|analyze)\b")),
    ("math", re.compile(r"(?i)\b(calculate|add|subtract|multiply|divide|equation|percent|sum)\b|\d+\s*[+\-*/]\s*\d+")),
)


def classify_query(query: str) -> str:
    s = str(query or "")
    for label, pat in _CLASS_PATTERNS:
        if pat.search(s):
            return label
    return "chat"


@dataclass
class _Arm:
    trials: int = 0
    successes: int = 0
    feedback_sum: float = 0.0

    @property
    def score(self) -> float:
        if self.trials == 0:
            return 0.0
        sr = self.successes / self.trials
        fb = self.feedback_sum / self.trials
        return 0.6 * sr + 0.4 * fb


class LearnedRouter:
    """Thread-safe online empirical router keyed by `(query_class, model_name)`."""

    def __init__(self, min_samples: int = 5):
        self.min_samples = max(1, int(min_samples))
        self._lock = threading.Lock()
        self._arms: dict[tuple[str, str], _Arm] = {}

    def observe(self, query: str, model: str, *, success: bool, feedback: float = 0.5) -> None:
        qclass = classify_query(query)
        fb = max(0.0, min(1.0, float(feedback)))
        with self._lock:
            arm = self._arms.setdefault((qclass, str(model)), _Arm())
            arm.trials += 1
            if success:
                arm.successes += 1
            arm.feedback_sum += fb

    def choose(self, query: str, candidates: list[str], default: str | None = None) -> str:
        """Pick the highest-scoring model if any candidate has >= `min_samples`."""
        if not candidates:
            return default or ""
        fallback = default if (default and default in candidates) else candidates[0]
        qclass = classify_query(query)
        with self._lock:
            qualified = [
                (self._arms[(qclass, m)].score, m)
                for m in candidates
                if (qclass, m) in self._arms and self._arms[(qclass, m)].trials >= self.min_samples
            ]
        if not qualified:
            return fallback
        qualified.sort(key=lambda item: item[0], reverse=True)
        return qualified[0][1]

    def summary(self) -> dict[str, list[dict[str, Any]]]:
        with self._lock:
            out: dict[str, list[dict[str, Any]]] = {}
            for (qclass, model), arm in self._arms.items():
                out.setdefault(qclass, []).append({
                    "model": model,
                    "trials": arm.trials,
                    "score": round(arm.score, 3),
                })
            return out


# ── Self-Learning Zero-LLM Command Phrase Router ─────────────────────────────

import json
from pathlib import Path

_PHRASE_STORE = Path(__file__).resolve().parent.parent / "memory" / "learned_commands.json"
_PHRASE_LOCK = threading.RLock()
_PROMOTE_HITS = 2
_MAX_PHRASES = 120

# Strict allowlist: ONLY safe/read-only plugin+action pairs may ever be auto-learned!
_SAFE_LEARN_ACTIONS: dict[str, frozenset[str]] = {
    "aura_diagnostics": frozenset({"report", "readiness", "mcp"}),
    "skill_packs": frozenset({"list"}),
    "apex_lab": frozenset({"status", "iq", "scorecard", "health_full"}),
    "brain_forge": frozenset({"brains", "hardware"}),
    "dream_engine": frozenset({"report", "twin_profile"}),
    "live_location": frozenset({"current", "status", "weather", "zones", "reminders", "guard", "history"}),
    "smart_desk": frozenset({"health", "privacy_status", "behavior_check", "speaker_gate"}),
    "voice_control": frozenset({"status", "list"}),
    "face_memory": frozenset({"list", "audit"}),
    "autonomous_academy": frozenset({"status", "report", "tracks"}),
}


def _norm_phrase(text: str) -> str:
    low = " ".join(str(text or "").casefold().split()).rstrip(".!?। ")
    low = re.sub(r"^(?:hey\s+)?(?:aura|jarvis)[, ]+", "", low).strip()
    low = re.sub(r"^please\s+|\s+please$", "", low)
    return low[:80]


def _load_phrases() -> dict[str, dict[str, Any]]:
    try:
        if _PHRASE_STORE.is_file():
            data = json.loads(_PHRASE_STORE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def _save_phrases(data: dict[str, dict[str, Any]]) -> None:
    try:
        _PHRASE_STORE.parent.mkdir(parents=True, exist_ok=True)
        _PHRASE_STORE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def observe_command_phrase(phrase: str, plugin_name: str, params: dict[str, Any]) -> bool:
    """Record a safe, read-only user phrase -> tool mapping for zero-LLM promotion."""
    key = _norm_phrase(phrase)
    if len(key) < 3 or len(key.split()) > 8:
        return False
    action = str((params or {}).get("action") or "").strip().lower()
    allowed = _SAFE_LEARN_ACTIONS.get(str(plugin_name))
    if not allowed or action not in allowed:
        return False
    if len(params or {}) != 1:
        return False

    with _PHRASE_LOCK:
        store = _load_phrases()
        cur = store.get(key)
        if cur and cur.get("plugin") == plugin_name and cur.get("action") == action:
            cur["hits"] = int(cur.get("hits", 1)) + 1
        else:
            store[key] = {"plugin": plugin_name, "action": action, "hits": 1}
        if len(store) > _MAX_PHRASES:
            ranked = sorted(store.items(), key=lambda kv: int(kv[1].get("hits", 0)), reverse=True)
            store = dict(ranked[:_MAX_PHRASES])
        _save_phrases(store)
    return True


def match_learned_command(phrase: str) -> tuple[str, dict[str, Any]] | None:
    """Return `(plugin_name, {'action': action})` once a safe phrase hits >= `_PROMOTE_HITS`."""
    key = _norm_phrase(phrase)
    if not key:
        return None
    with _PHRASE_LOCK:
        store = _load_phrases()
        rec = store.get(key)
    if not rec or int(rec.get("hits", 0)) < _PROMOTE_HITS:
        return None
    plugin = str(rec.get("plugin") or "")
    action = str(rec.get("action") or "")
    if action not in _SAFE_LEARN_ACTIONS.get(plugin, frozenset()):
        return None
    return (plugin, {"action": action})


def learned_phrases_count() -> int:
    with _PHRASE_LOCK:
        store = _load_phrases()
    return sum(1 for v in store.values() if int(v.get("hits", 0)) >= _PROMOTE_HITS)
