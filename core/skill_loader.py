"""
core/skill_loader.py — Declarative TOML Skill Pack loader & Mission Control compiler.

WHY THIS EXISTS
    OpenUltron stores reusable workflows as portable TOML manifests. AuraOS
    adopts that exact clean portability WITHOUT creating a second execution
    engine: every skill pack compiles directly into `core.mission_control`
    steps so it inherits DAG dependencies, budgets, HUD checklists,
    file-digest verification, and resume/recovery automatically.

Uses Python 3.11+ stdlib `tomllib` (zero extra dependencies).
"""
from __future__ import annotations

import hashlib
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SKILLS_DIR = Path(__file__).resolve().parent.parent / "skills"
_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")


@dataclass(frozen=True)
class SkillPack:
    name: str
    version: str
    description: str
    category: str
    inputs: tuple[str, ...]
    required_tools: tuple[str, ...]
    steps: tuple[dict[str, Any], ...]
    source_path: str
    sha256: str = ""
    defaults: dict[str, str] = field(default_factory=dict)


def _substitute(value: Any, values: dict[str, str]) -> Any:
    if isinstance(value, str):
        return _PLACEHOLDER_RE.sub(lambda m: str(values.get(m.group(1), m.group(0))), value)
    if isinstance(value, list):
        return [_substitute(v, values) for v in value]
    if isinstance(value, dict):
        return {k: _substitute(v, values) for k, v in value.items()}
    return value


def load_skill_file(path: Path) -> SkillPack | None:
    """Parse and validate a single `skills/*.toml` manifest."""
    if not path.is_file():
        return None
    raw_bytes = path.read_bytes()
    data = tomllib.loads(raw_bytes.decode("utf-8"))
    if not isinstance(data, dict):
        return None
    name = str(data.get("name") or path.stem).strip()
    steps = data.get("steps")
    if not name or not isinstance(steps, list) or not steps:
        return None
    raw_inputs = data.get("inputs") or []
    inputs = tuple(str(x).strip() for x in raw_inputs if str(x).strip())
    raw_tools = data.get("required_tools") or []
    req_tools = tuple(str(x).strip() for x in raw_tools if str(x).strip())
    defaults = {str(k): str(v) for k, v in (data.get("defaults") or {}).items()}
    return SkillPack(
        name=name,
        version=str(data.get("version") or "1.0.0"),
        description=str(data.get("description") or "").strip(),
        category=str(data.get("category") or "general").strip(),
        inputs=inputs,
        required_tools=req_tools,
        steps=tuple(dict(s) for s in steps if isinstance(s, dict)),
        source_path=str(path),
        sha256=hashlib.sha256(raw_bytes).hexdigest(),
        defaults=defaults,
    )


def list_skills(skills_dir: Path | None = None) -> list[SkillPack]:
    """Discover all valid TOML skill packs sorted by name."""
    root = skills_dir or SKILLS_DIR
    if not root.is_dir():
        return []
    packs: list[SkillPack] = []
    for p in sorted(root.glob("*.toml")):
        try:
            sp = load_skill_file(p)
            if sp is not None:
                packs.append(sp)
        except Exception:
            continue
    return packs


def get_skill(name: str, skills_dir: Path | None = None) -> SkillPack | None:
    needle = str(name or "").strip().lower()
    if not needle:
        return None
    for sp in list_skills(skills_dir):
        if sp.name.lower() == needle:
            return sp
    return None


def compile_to_mission_steps(skill: SkillPack, args: dict[str, Any] | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    """Substitute inputs and return `(mission_steps, missing_required_inputs)`."""
    provided = {str(k): str(v) for k, v in (args or {}).items() if v is not None}
    merged = dict(skill.defaults)
    merged.update(provided)
    missing = [inp for inp in skill.inputs if inp not in merged or not str(merged[inp]).strip()]
    compiled = [_substitute(step, merged) for step in skill.steps]
    return compiled, missing


def verify_integrity(skill: SkillPack, expected_sha256: str = "") -> bool:
    """Verify the TOML file's current bytes still match its recorded (or expected) SHA-256."""
    p = Path(skill.source_path)
    if not p.is_file():
        return False
    digest = hashlib.sha256(p.read_bytes()).hexdigest()
    target = (expected_sha256 or skill.sha256).strip().lower()
    return bool(target) and digest == target


def find_skills(query: str, skills_dir: Path | None = None, limit: int = 5) -> list[SkillPack]:
    """Rank skill packs matching a natural-language query across name, category, desc, and tools."""
    tokens = [t for t in re.findall(r"[a-z0-9]+", str(query or "").lower()) if len(t) >= 2]
    if not tokens:
        return list_skills(skills_dir)[:limit]
    scored: list[tuple[int, SkillPack]] = []
    for sp in list_skills(skills_dir):
        name_txt = sp.name.replace("-", " ").lower()
        meta_txt = f"{sp.category} {sp.description} {' '.join(sp.required_tools)}".lower()
        score = 0
        for tok in tokens:
            if tok in name_txt:
                score += 5
            elif tok in meta_txt:
                score += 2
        if score > 0:
            scored.append((score, sp))
    scored.sort(key=lambda item: (-item[0], item[1].name))
    return [sp for _s, sp in scored[:limit]]


def check_skill_readiness(skill: SkillPack) -> dict[str, Any]:
    """Check whether every tool listed in `required_tools` exists in `plugins/` or `actions/`."""
    base = Path(__file__).resolve().parent.parent
    available = set()
    for folder in (base / "plugins", base / "actions"):
        if folder.is_dir():
            for f in folder.glob("*.py"):
                if not f.name.startswith("_"):
                    available.add(f.stem)
    # Handle known alias names where tool name differs from filename.
    aliases = {"desktop_control": "desktop"}
    missing = [
        t for t in skill.required_tools
        if t not in available and aliases.get(t, "") not in available
    ]
    return {
        "name": skill.name,
        "ready": len(missing) == 0,
        "required": list(skill.required_tools),
        "missing_tools": missing,
        "integrity_ok": verify_integrity(skill),
    }


def canonical_manifest_bytes(skill: SkillPack) -> bytes:
    """Deterministic canonical JSON representation (fixes delimiter-collision flaws)."""
    import json
    payload = {
        "name": skill.name,
        "version": skill.version,
        "category": skill.category,
        "description": skill.description,
        "inputs": list(skill.inputs),
        "required_tools": list(skill.required_tools),
        "defaults": dict(sorted(skill.defaults.items())),
        "steps": list(skill.steps),
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sign_manifest_hmac(skill: SkillPack, secret_key: str) -> str:
    """Compute a canonical HMAC-SHA256 signature over a skill pack manifest."""
    import hmac
    return hmac.new(str(secret_key).encode("utf-8"), canonical_manifest_bytes(skill), hashlib.sha256).hexdigest()


def verify_manifest_hmac(skill: SkillPack, signature: str, secret_key: str) -> bool:
    """Constant-time verification of a canonical HMAC-SHA256 manifest signature."""
    import hmac
    expected = sign_manifest_hmac(skill, secret_key)
    return hmac.compare_digest(expected, str(signature or "").strip().lower())
