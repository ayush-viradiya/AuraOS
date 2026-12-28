"""Unit tests for proposal-only Skill Lab (plugins/skill_lab.py)."""
from __future__ import annotations

from unittest.mock import patch

from core import gemini
from plugins import skill_lab


def test_validate_source_catches_unsafe_and_missing():
    ok, issues = skill_lab._validate_source("import PyQt6\neval('1+1')\n", "bad_plug")
    assert ok is False
    assert any("PyQt6" in i for i in issues)
    assert any("eval(" in i for i in issues)
    assert any("PLUGIN" in i for i in issues)


def test_propose_never_writes_to_live_plugins():
    with patch.object(gemini, "text", return_value=""):
        res = skill_lab.run({"action": "propose", "name": "unit_demo_skill", "spec": "say hi"})
    assert "installed=false" in res
    live = skill_lab._PLUGINS_DIR / "unit_demo_skill.py"
    prop = skill_lab._PROPOSALS_DIR / "unit_demo_skill.py"
    assert not live.exists()
    assert prop.exists()
    prop.unlink(missing_ok=True)
