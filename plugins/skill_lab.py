"""
plugins/skill_lab.py — Safe, Proposal-Only Self-Improving Skills Lab (Roadmap #7).

Separates proposal from execution — NEVER silently edits live `plugins/`:
- propose   : drafts a new plugin inside `memory/skill_proposals/<name>.py`
- list      : shows pending proposals and saved backups
- review    : validates AST + PLUGIN contract + safety scan, shows code in HUD
- approve   : promotes a validated proposal to `plugins/<name>.py` (backing up any prior version)
- rollback  : restores the latest backed-up version of a plugin from `memory/skill_proposals/backups/`
"""
from __future__ import annotations

import ast
import re
import shutil
import time
from pathlib import Path

from core import gemini, outcome

PLUGIN = {
    "name": "skill_lab",
    "description": (
        "Proposal-only self-improving plugin lab. Drafts new plugins in isolation, "
        "runs safety/contract checks, lets you review before approving into live "
        "`plugins/`, and supports one-command rollback. Never silently changes live code. "
        "Actions: propose, list, review, approve, rollback."
    ),
    "tier": "extra",
    "brief": "Safely draft, validate, review, approve, and roll back plugin proposals.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: propose, list, review, approve, rollback",
            },
            "name": {
                "type": "STRING",
                "description": "Plugin identifier (lowercase letters, digits, underscores).",
            },
            "spec": {
                "type": "STRING",
                "description": "What the proposed plugin should do (for propose).",
            },
        },
        "required": ["action"],
    },
}

_BASE_DIR = Path(__file__).resolve().parent.parent
_PLUGINS_DIR = _BASE_DIR / "plugins"
_PROPOSALS_DIR = _BASE_DIR / "memory" / "skill_proposals"
_BACKUPS_DIR = _PROPOSALS_DIR / "backups"
_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{2,40}$")

_SAFETY_RULES = [
    ("PyQt6", "Plugins must never import PyQt6 directly (use thread-safe player methods)."),
    ("os.system(", "Avoid os.system(); use safe checked subprocess calls if needed."),
    ("shell=True", "Avoid shell=True command execution."),
    ("api_keys.json", "Never read or write config/api_keys.json directly."),
    ("eval(", "Avoid dynamic eval()."),
    ("exec(", "Avoid dynamic exec()."),
]


def _validate_source(code: str, name: str) -> tuple[bool, list[str]]:
    issues: list[str] = []
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return False, [f"SyntaxError at line {exc.lineno}: {exc.msg}"]

    has_plugin = False
    has_run = False
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == "PLUGIN":
                    has_plugin = True
        if isinstance(node, ast.FunctionDef) and node.name == "run":
            has_run = True

    if not has_plugin:
        issues.append("Missing module-level PLUGIN dict.")
    if not has_run:
        issues.append("Missing module-level def run(parameters, player=None, session_memory=None).")
    if name and f'"name": "{name}"' not in code and f"'name': '{name}'" not in code:
        issues.append(f"PLUGIN['name'] should match '{name}'.")

    for pattern, msg in _SAFETY_RULES:
        if pattern in code:
            issues.append(f"Safety flag ({pattern}): {msg}")

    if " in session_memory" in code or "session_memory[" in code:
        issues.append("State flag: Do not treat session_memory as a dict; use module-level state with a threading.Lock.")

    return len(issues) == 0, issues


def _draft_code(name: str, spec: str) -> str:
    prompt = (
        f"Write a single complete Python plugin file for Aura OS named '{name}'.\n"
        f"Goal: {spec}\n\n"
        "Requirements:\n"
        f"- Define module-level PLUGIN dict with name='{name}', description, parameters (type='OBJECT').\n"
        "- Define def run(parameters: dict, player=None, session_memory=None) -> str.\n"
        "- Return results with `from core import outcome` (`outcome.done(...)` / `outcome.failed(...)`), never hand-built JSON strings.\n"
        "- Use module-level state guarded by `threading.Lock()` — never treat `session_memory` as a dict.\n"
        "- Never raise exceptions (catch and return outcome.failed).\n"
        "- Never import PyQt6, never use eval/exec/shell=True/os.system, never touch api_keys.json.\n"
        "- Return ONLY valid Python code with no markdown fences."
    )
    raw = str(gemini.text(prompt, tier=gemini.SMART) or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:python)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw).strip()
    if raw and "PLUGIN" in raw and "def run(" in raw:
        return raw + "\n"

    # Safe fallback scaffold when cloud/local model is unavailable.
    return (
        f'"""Proposed Aura OS plugin: {name}."""\n'
        "from __future__ import annotations\n\n"
        "from core import outcome\n\n"
        "PLUGIN = {\n"
        f'    "name": "{name}",\n'
        f'    "description": "{spec[:140].replace(chr(34), chr(39))}",\n'
        '    "tier": "extra",\n'
        '    "parameters": {"type": "OBJECT", "properties": {}},\n'
        "}\n\n\n"
        "def run(parameters: dict, player=None, session_memory=None) -> str:\n"
        "    try:\n"
        f'        return outcome.done("{name}", message="Proposal scaffold ready — customize logic before use.")\n'
        "    except Exception as e:\n"
        f'        return outcome.failed("{name}", str(e))\n'
    )


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "list").strip().lower()
        name = str(params.get("name") or "").strip().lower()

        if action == "list":
            props = sorted(p.stem for p in _PROPOSALS_DIR.glob("*.py")) if _PROPOSALS_DIR.is_dir() else []
            baks = sorted(p.name for p in _BACKUPS_DIR.glob("*.py")) if _BACKUPS_DIR.is_dir() else []
            return outcome.done("skill_lab", proposals=props, backups=baks[-10:])

        if not _NAME_RE.match(name):
            return outcome.failed("skill_lab", "Provide a valid plugin name (lowercase letters/digits/underscores, 3-41 chars).")

        prop_path = _PROPOSALS_DIR / f"{name}.py"
        live_path = _PLUGINS_DIR / f"{name}.py"

        if action == "propose":
            spec = str(params.get("spec") or "").strip()
            if not spec:
                return outcome.ask("skill_lab", "what the proposed plugin should do")
            _PROPOSALS_DIR.mkdir(parents=True, exist_ok=True)
            code = _draft_code(name, spec)
            ok, issues = _validate_source(code, name)
            prop_path.write_text(code, encoding="utf-8")
            if player and hasattr(player, "show_content"):
                try:
                    player.show_content(f"Skill Proposal: {name}", f"Valid: {ok}\nIssues: {issues}\n\n{code}")
                except Exception:
                    pass
            return outcome.done(
                "skill_lab",
                proposal=str(prop_path),
                valid=ok,
                issues=issues,
                installed=False,
                note="Saved as proposal ONLY — review and call approve to install.",
            )

        if action == "review":
            if not prop_path.is_file():
                return outcome.failed("skill_lab", f"Proposal '{name}' not found.")
            code = prop_path.read_text(encoding="utf-8")
            ok, issues = _validate_source(code, name)
            if player and hasattr(player, "show_content"):
                try:
                    player.show_content(f"Review Proposal: {name}", f"Valid: {ok}\nIssues: {issues}\n\n{code}")
                except Exception:
                    pass
            return outcome.done("skill_lab", name=name, valid=ok, issues=issues, lines=len(code.splitlines()))

        if action == "approve":
            if not prop_path.is_file():
                return outcome.failed("skill_lab", f"Proposal '{name}' not found.")
            code = prop_path.read_text(encoding="utf-8")
            ok, issues = _validate_source(code, name)
            if not ok:
                return outcome.failed("skill_lab", f"Proposal '{name}' failed validation: {'; '.join(issues)}")
            if live_path.is_file():
                _BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
                bak = _BACKUPS_DIR / f"{name}.{int(time.time())}.py"
                shutil.copy2(live_path, bak)
            shutil.copy2(prop_path, live_path)
            return outcome.done("skill_lab", name=name, installed=str(live_path), note="Restart Aura OS to load the new plugin.")

        if action == "rollback":
            if not _BACKUPS_DIR.is_dir():
                return outcome.failed("skill_lab", f"No backups found for '{name}'.")
            matches = sorted(_BACKUPS_DIR.glob(f"{name}.*.py"), reverse=True)
            if not matches:
                return outcome.failed("skill_lab", f"No backups found for '{name}'.")
            shutil.copy2(matches[0], live_path)
            return outcome.done("skill_lab", name=name, restored_from=matches[0].name, note="Restart Aura OS to reload previous version.")

        return outcome.failed("skill_lab", f"Unknown action: {action}")
    except Exception as e:
        return outcome.failed("skill_lab", str(e))
