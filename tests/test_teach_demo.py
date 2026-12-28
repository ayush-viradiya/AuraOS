"""Unit tests for Teach-by-Demonstration recipe plugin (plugins/teach_demo.py)."""
from __future__ import annotations

import json
from unittest.mock import patch

from core import mission_control
from plugins import teach_demo


def test_teach_demo_create_preview_disable_run_delete():
    name = "_test_recipe_x"
    # Underscore start is disallowed by _NAME_RE — verify clean rejection.
    assert "status=failed" in teach_demo.run({"action": "create", "name": name})

    valid_name = "test_recipe_demo"
    steps = [{"kind": "note", "title": "Greet {person}", "args": {"text": "Hi {person}"}}]
    r1 = teach_demo.run(
        {
            "action": "create",
            "name": valid_name,
            "goal": "Greet {person}",
            "inputs_json": json.dumps(["person"]),
            "steps_json": json.dumps(steps),
        }
    )
    assert "status=done" in r1

    # Missing input asks cleanly.
    r_miss = teach_demo.run({"action": "preview", "name": valid_name, "inputs_json": "{}"})
    assert "status=ask" in r_miss

    # Preview substitutes inputs without running.
    r_prev = teach_demo.run({"action": "preview", "name": valid_name, "inputs_json": json.dumps({"person": "Ayush"})})
    assert "preview_only=true" in r_prev
    assert "Greet Ayush" in r_prev

    # Disable blocks run.
    teach_demo.run({"action": "disable", "name": valid_name})
    r_blocked = teach_demo.run({"action": "run", "name": valid_name, "inputs_json": json.dumps({"person": "Ayush"})})
    assert "disabled" in r_blocked.lower()

    # Re-enable and run via mocked mission_control.
    teach_demo.run({"action": "enable", "name": valid_name})
    with patch.object(mission_control, "start_mission", return_value={"id": "m_demo"}) as mock_start:
        r_run = teach_demo.run({"action": "run", "name": valid_name, "inputs_json": json.dumps({"person": "Ayush"})})
    assert "status=started" in r_run
    mock_start.assert_called_once()

    # Clean up test recipe file.
    r_del = teach_demo.run({"action": "delete", "name": valid_name})
    assert "status=done" in r_del
