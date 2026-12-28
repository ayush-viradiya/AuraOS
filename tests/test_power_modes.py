"""Unit tests for plugins/power_modes.py."""
from __future__ import annotations

from unittest.mock import patch

from core import mission_control
from plugins import power_modes


def test_power_modes_list():
    res = power_modes.run({"mode": "list"})
    assert "status=done" in res
    assert "study_mode" in res
    assert "away_mode" in res


def test_power_modes_short_name_dispatches_mission():
    with patch.object(mission_control, "start_mission", return_value={"id": "m_fake"}) as mock_start:
        res = power_modes.run({"mode": "night"})
    assert "status=started" in res
    assert "night_mode" in res
    mock_start.assert_called_once()


def test_power_modes_unknown():
    res = power_modes.run({"mode": "banana"})
    assert "status=failed" in res
