"""
plugins/teach_demo.py — Parameterized Workflow Recipes ('Teach by Demonstration').

Saves user-approved multi-step workflows in `memory/recipes/<name>.json` with:
- Explicit named inputs (`inputs: ["topic", "filename"]`)
- Preconditions and preview-before-run
- Enable / disable / delete controls
- Executes via `core.mission_control` (live HUD checklist, retries, abort).
"""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any

from core import mission_control, outcome

PLUGIN = {
    "name": "teach_demo",
    "description": (
        "Save, preview, enable/disable, delete, and run reusable parameterized "
        "workflow recipes ('teach by demonstration'). Always previews exact "
        "substituted steps before running via Mission Control. "
        "Actions: create, list, preview, run, enable, disable, delete."
    ),
    "tier": "extra",
    "brief": "Save, preview, and run reusable parameterized workflow recipes.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: create, list, preview, run, enable, disable, delete",
            },
            "name": {"type": "STRING", "description": "Recipe name (lowercase, underscores)."},
            "goal": {"type": "STRING", "description": "Human description of the workflow (for create)."},
            "inputs_json": {"type": "STRING", "description": "JSON list of required input names, e.g. '[\"topic\"]' (create) OR JSON object of values (preview/run)."},
            "steps_json": {"type": "STRING", "description": "JSON list of mission_control step templates using {input_name} placeholders."},
        },
        "required": ["action"],
    },
}

_BASE_DIR = Path(__file__).resolve().parent.parent
_RECIPES_DIR = _BASE_DIR / "memory" / "recipes"
_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,40}$")
_FILE_LOCK = threading.Lock()


def _path(name: str) -> Path:
    return _RECIPES_DIR / f"{name}.json"


def _load(name: str) -> dict[str, Any] | None:
    p = _path(name)
    with _FILE_LOCK:
        if not p.is_file():
            return None
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return None


def _save(name: str, recipe: dict[str, Any]) -> None:
    with _FILE_LOCK:
        _RECIPES_DIR.mkdir(parents=True, exist_ok=True)
        p = _path(name)
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(recipe, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)


def _substitute(obj: Any, values: dict[str, Any]) -> Any:
    if isinstance(obj, str):
        out = obj
        for k, v in values.items():
            out = out.replace("{" + str(k) + "}", str(v))
        return out
    if isinstance(obj, list):
        return [_substitute(x, values) for x in obj]
    if isinstance(obj, dict):
        return {k: _substitute(v, values) for k, v in obj.items()}
    return obj


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "list").strip().lower()
        name = str(params.get("name") or "").strip().lower().replace(" ", "_")

        if action == "list":
            items = []
            if _RECIPES_DIR.is_dir():
                for f in sorted(_RECIPES_DIR.glob("*.json")):
                    r = _load(f.stem)
                    if r:
                        items.append(
                            {
                                "name": r.get("name"),
                                "goal": r.get("goal"),
                                "enabled": bool(r.get("enabled", True)),
                                "inputs": r.get("inputs") or [],
                                "steps": len(r.get("steps") or []),
                            }
                        )
            return outcome.done("teach_demo", count=len(items), recipes=items)

        if not _NAME_RE.match(name):
            return outcome.failed("teach_demo", "Provide a valid recipe name (lowercase letters/digits/underscores).")

        if action == "create":
            goal = str(params.get("goal") or name).strip()
            inputs_raw = params.get("inputs_json") or "[]"
            steps_raw = params.get("steps_json") or "[]"
            try:
                inputs = json.loads(inputs_raw) if isinstance(inputs_raw, str) else list(inputs_raw)
                steps = json.loads(steps_raw) if isinstance(steps_raw, str) else list(steps_raw)
            except Exception as exc:
                return outcome.failed("teach_demo", f"Invalid JSON: {exc}")
            if not isinstance(steps, list) or not steps:
                return outcome.failed("teach_demo", "steps_json must be a non-empty JSON list.")
            recipe = {
                "name": name,
                "goal": goal,
                "enabled": True,
                "inputs": [str(x).strip() for x in inputs if str(x).strip()],
                "steps": steps,
            }
            _save(name, recipe)
            return outcome.done("teach_demo", saved=name, inputs=recipe["inputs"], steps=len(steps))

        recipe = _load(name)
        if not recipe:
            return outcome.failed("teach_demo", f"Recipe '{name}' not found.")

        if action == "delete":
            _path(name).unlink(missing_ok=True)
            return outcome.done("teach_demo", deleted=name)

        if action in ("enable", "disable"):
            recipe["enabled"] = action == "enable"
            _save(name, recipe)
            return outcome.done("teach_demo", name=name, enabled=recipe["enabled"])

        # preview / run
        raw_vals = params.get("inputs_json") or "{}"
        try:
            vals = json.loads(raw_vals) if isinstance(raw_vals, str) else dict(raw_vals)
        except Exception as exc:
            return outcome.failed("teach_demo", f"inputs_json must be a JSON object: {exc}")
        if not isinstance(vals, dict):
            vals = {}
        missing = [k for k in (recipe.get("inputs") or []) if k not in vals or str(vals[k]).strip() == ""]
        if missing:
            return outcome.ask("teach_demo", f"missing input(s) for recipe '{name}': {', '.join(missing)}")

        resolved_goal = _substitute(recipe["goal"], vals)
        resolved_steps = _substitute(recipe["steps"], vals)

        if action == "preview":
            lines = [f"=== RECIPE PREVIEW: {name} ===", f"Goal: {resolved_goal}", f"Enabled: {recipe.get('enabled', True)}", ""]
            for i, s in enumerate(resolved_steps, 1):
                lines.append(f"{i}. [{s.get('kind')}] {s.get('title') or ''} -> {s.get('args')}")
            text = "\n".join(lines)
            if player and hasattr(player, "show_content"):
                try:
                    player.show_content(f"Recipe Preview: {name}", text)
                except Exception:
                    pass
            return outcome.done("teach_demo", name=name, goal=resolved_goal, steps=len(resolved_steps), preview_only=True)

        if action == "run":
            if not recipe.get("enabled", True):
                return outcome.failed("teach_demo", f"Recipe '{name}' is disabled. Enable it first.")
            m = mission_control.start_mission(resolved_goal, resolved_steps, player=player)
            return outcome.started("teach_demo", name=name, mission_id=m["id"], goal=resolved_goal)

        return outcome.failed("teach_demo", f"Unknown action: {action}")
    except Exception as e:
        return outcome.failed("teach_demo", str(e))
