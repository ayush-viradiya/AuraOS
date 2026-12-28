"""Tests for Phase 4: Hybrid FTS5 Memory, recall_all plugin, and Phone Mirror."""
from __future__ import annotations

import pathlib

from core import hybrid_memory
from plugins import android_control, recall_all


class _MirrorPlayer:
    def __init__(self):
        self.states: list[bool] = []

    def set_phone_mirror(self, show: bool) -> None:
        self.states.append(bool(show))


def test_hybrid_memory_rebuild_and_stats():
    counts = hybrid_memory.rebuild_index()
    assert counts["total"] >= 0
    st = hybrid_memory.stats()
    assert st["total_entries"] == counts["total"]


def test_recall_all_plugin_contract():
    assert recall_all.PLUGIN["name"] == "recall_all"
    res = recall_all.run({"action": "stats"})
    assert "total_entries" in res


def test_android_mirror_actions():
    from unittest.mock import patch
    from core import android_bridge

    p = _MirrorPlayer()
    with patch.object(android_bridge, "start_scrcpy", return_value=(False, "mock")), \
         patch.object(android_bridge, "stop_scrcpy", return_value=(False, "mock")):
        r1 = android_control.run({"action": "mirror"}, player=p)
        assert "opened" in r1.lower()
        r2 = android_control.run({"action": "close_mirror"}, player=p)
        assert "closed" in r2.lower()
    assert p.states == [True, False]


def test_phone_mirror_no_dict_get_on_theme():
    src = pathlib.Path("gui/phone_mirror.py").read_text(encoding="utf-8")
    assert "C.get(" not in src
