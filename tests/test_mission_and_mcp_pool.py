"""Tests for Mission Control orchestrator and warm MCP session pool."""
from __future__ import annotations

import time

from core import mcp_client, mission_control
from plugins import mission_control as mc_plugin


class _HudPlayer:
    def __init__(self):
        self.contents: list[tuple[str, str]] = []
        self.logs: list[str] = []

    def show_content(self, title: str, text: str) -> None:
        self.contents.append((title, text))

    def write_log(self, text: str) -> None:
        self.logs.append(text)


def test_mission_control_runs_and_persists():
    p = _HudPlayer()
    m = mission_control.start_mission(
        "Unit test mission",
        [
            {"kind": "note", "title": "Check state", "args": {"text": "all clear"}},
            {"kind": "memory_search", "title": "Query memory", "args": {"query": "whatsapp", "limit": 2}},
        ],
        player=p,
    )
    mid = m["id"]
    deadline = time.monotonic() + 5.0
    final = None
    while time.monotonic() < deadline:
        final = mission_control.load_mission(mid)
        if final and final.get("status") in ("done", "failed", "aborted"):
            break
        time.sleep(0.05)

    assert final is not None
    assert final["status"] == "done"
    assert all(s["status"] == "done" for s in final["steps"])
    assert p.contents and "Mission: Unit test mission" in p.contents[-1][1]

    # Clean up test artifact file.
    mission_file = mission_control._MISSIONS_DIR / f"{mid}.json"
    mission_file.unlink(missing_ok=True)


def test_mission_control_plugin_contract():
    assert mc_plugin.PLUGIN["name"] == "mission_control"
    res = mc_plugin.run({"action": "list"})
    assert "status=done" in res


def test_mcp_pool_close_empty():
    mcp_client.close_pooled_client("nonexistent")
    mcp_client.close_all_pooled_clients()
