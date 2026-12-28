"""Exercise the bridge with local, disposable JSON-RPC subprocesses."""
from concurrent.futures import ThreadPoolExecutor
import json
import sys
import threading
import time

import pytest

from core import mcp_client as mcp
from plugins import aura_diagnostics, mcp_bridge as bridge


SERVER = """
import json, os, sys, time
for line in sys.stdin:
    message = json.loads(line)
    if "id" not in message:
        continue
    method = message["method"]
    if method == "initialize":
        if os.getenv("TEST_INIT") == "hang":
            time.sleep(30)
        result = {"capabilities": {}}
    elif method == "tools/list":
        result = {"tools": [{"name": "echo", "description": str(os.getpid())}]}
    else:
        params = message["params"]
        name = params["name"]
        if name == "hang":
            time.sleep(30)
        if name == "exit":
            sys.exit(0)
        text = str(os.getpid()) + "/" + str(params["arguments"].get("value"))
        result = {"content": [{"text": text}], "isError": name == "error"}
    print(json.dumps({"id": message["id"], "jsonrpc": "2.0", "result": result}), flush=True)
"""


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setattr(mcp, "MCP_CONFIG_PATH", tmp_path / "servers.json")
    script = tmp_path / "test server.py"
    script.write_text(SERVER, encoding="utf-8")
    mcp.add_server("sample", sys.executable, [str(script)])
    try:
        yield mcp.load_servers()["sample"]
    finally:
        mcp.close_all_pooled_clients()


def call(value=0, name="echo"):
    return bridge.run({"action": "call_tool", "server": "sample", "tool_name": name,
                       "arguments_json": json.dumps({"value": value})})


def test_list_and_parallel_calls_share_one_process(server):
    before = mcp.pool_stats()
    listing = bridge.run({"action": "list_tools", "server": "sample"})
    process = mcp._POOL["sample"]._proc
    assert str(process.pid) in listing
    with ThreadPoolExecutor(max_workers=6) as workers:
        replies = list(workers.map(call, range(10)))
    for i, reply in enumerate(replies):
        assert f"{process.pid}/{i}\n" in reply
    stats = mcp.pool_stats()
    assert stats["starts"] == before["starts"] + 1
    assert stats["reuses"] == before["reuses"] + 10
    assert "active=1" in aura_diagnostics.run({"action": "mcp"})
    assert mcp.remove_server("sample")
    assert process.poll() is not None


def test_config_change_invalidates_pending_and_active_clients(server):
    assert call().startswith("status=done")
    old = mcp._POOL["sample"]._proc
    mcp.add_server("sample", server["command"], server["args"], {"TEST_ENV": "new"})
    assert old.poll() is not None
    assert bridge._execute_mcp_tool(server, "sample", "echo", {}).startswith("status=failed")
    assert call().startswith("status=done")
    assert mcp._POOL["sample"].env["TEST_ENV"] == "new"


def test_tool_error_and_process_exit(server):
    assert call(name="error").startswith("status=failed")
    assert call(name="exit").startswith("status=unverified")
    assert not mcp.pool_stats()["active"]
    assert call().startswith("status=done")
    proc = mcp._POOL["sample"]._proc
    mcp.close_all_pooled_clients()
    assert proc.poll() is not None


def test_timeout_discards_session_and_allows_new_request(server):
    with pytest.raises(TimeoutError):
        with mcp.session("sample", server) as client:
            proc = client._proc
            client.timeout = 0.15
            client.call_tool("hang")
    assert proc.poll() is not None
    assert "sample" not in mcp._POOL
    assert call().startswith("status=done")


def test_failed_initialization_does_not_leave_child_running(server, monkeypatch):
    processes = []
    launch = mcp.subprocess.Popen

    def capture(*args, **kwargs):
        processes.append(launch(*args, **kwargs))
        return processes[-1]

    monkeypatch.setattr(mcp.subprocess, "Popen", capture)
    with pytest.raises(TimeoutError):
        mcp.get_pooled_client("bad", {**server, "env": {"TEST_INIT": "hang"}}, timeout=0.2)
    assert processes[0].poll() is not None
    assert "bad" not in mcp._POOL


def test_idle_expiry_and_independent_servers(server, monkeypatch):
    monkeypatch.setattr(mcp, "_IDLE_SECONDS", 0.1)
    mcp.add_server("second", server["command"], server["args"])
    with mcp.session("sample", server) as first:
        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(bridge.run, {"action": "list_tools", "server": "second"})
            assert "echo" in result.result(timeout=3)
        assert first.alive()
        proc = first._proc
    proc.wait(timeout=3)
    assert not first.alive()


def test_slow_operation_reports_once_to_hud():
    ready = threading.Event()
    delivered = threading.Event()
    results = []

    class Player:
        def show_content(self, title, body):
            results.append((title, body))
            delivered.set()

    def operation():
        ready.wait(5)
        return "result"

    result = bridge._responsive(operation, Player(), "sample")
    assert result.startswith("status=started")
    ready.set()
    assert delivered.wait(2)
    assert results == [("sample", "result")]
