"""
plugins/mcp_bridge.py — Universal MCP (Model Context Protocol) Bridge.

Connects JARVIS to any standard stdio MCP server (GitHub, Notion, Linear,
Slack, SQLite, Postgres, Playwright, etc.) configured in config/mcp_servers.json.
"""
from __future__ import annotations

import json
import shlex
import sys
import threading
from concurrent.futures import Future

from core import confirm as confirm_gate
from core import mcp_client, outcome

PLUGIN = {
    "name": "mcp_bridge",
    "description": (
        "Connect to and run tools from any external MCP (Model Context Protocol) "
        "server such as GitHub, Notion, Linear, Slack, SQLite, or Postgres. "
        "Actions: list_servers, add_server, remove_server, list_tools, call_tool."
    ),
    "tier": "extra",
    "brief": "Connect to external MCP servers and run their tools.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: list_servers, add_server, remove_server, list_tools, call_tool",
            },
            "server": {
                "type": "STRING",
                "description": "MCP server name (e.g. 'github', 'sqlite', 'notion').",
            },
            "command": {
                "type": "STRING",
                "description": "Executable for add_server (e.g. 'npx', 'uvx', 'python').",
            },
            "args": {
                "type": "STRING",
                "description": "Space-separated or JSON array of CLI arguments for add_server.",
            },
            "tool_name": {
                "type": "STRING",
                "description": "Tool name on the MCP server (for call_tool).",
            },
            "arguments_json": {
                "type": "STRING",
                "description": "JSON object string of arguments for call_tool (e.g. '{\"owner\": \"...\"}').",
            },
        },
        "required": ["action"],
    },
}

_DESTRUCTIVE_VERBS = ("delete", "drop", "remove", "destroy", "wipe", "purge", "send", "post", "merge")


def _parse_args(raw_args) -> list[str]:
    if isinstance(raw_args, list):
        return [str(a) for a in raw_args]
    txt = str(raw_args or "").strip()
    if not txt:
        return []
    if txt.startswith("["):
        try:
            parsed = json.loads(txt)
            if isinstance(parsed, list):
                return [str(a) for a in parsed]
        except Exception:
            pass
    return [a.strip('"') for a in shlex.split(txt, posix=(sys.platform != "win32"))]


def _execute_mcp_tool(cfg: dict, server: str, tool_name: str, arguments: dict, timeout=15.0) -> str:
    try:
        with mcp_client.session(server, cfg, timeout=timeout) as client:
            raw = client.call_tool(tool_name, arguments)
        return outcome.done("mcp_bridge") + "\n" + outcome.untrusted(f"mcp:{server}:{tool_name}", raw[:6000])
    except (TimeoutError, ConnectionError):
        return outcome.unverified("mcp_bridge", "MCP connection interrupted. Check the result before retrying.")
    except Exception as e:
        return outcome.failed("mcp_bridge", f"MCP '{server}/{tool_name}' failed: {e}")


def _responsive(operation, player, label):
    """Return fast results inline, delivering slow ones to the HUD exactly once."""
    if player is None:
        return operation()
    future = Future()

    def worker():
        try:
            result = operation()
        except Exception as exc:
            result = outcome.failed("mcp_bridge", str(exc))
        future.set_result(result)

    def deliver(completed):
        result = completed.result()
        try:
            player.show_content(label, result)
        except Exception:
            player.write_log(f"{label} {result[:300]}")

    threading.Thread(target=worker, daemon=True, name="mcp-operation").start()
    try:
        return future.result(timeout=2)
    except TimeoutError:
        future.add_done_callback(deliver)
        return outcome.started("mcp_bridge", operation=label, delivery="HUD")


def _list_tools(server, cfg, timeout):
    with mcp_client.session(server, cfg, timeout=timeout) as client:
        tools = client.list_tools()
    if not tools:
        return outcome.done(f"MCP server '{server}' exposes no tools.")
    lines = [f"- {t.get('name')}: {str(t.get('description') or '')[:100]}" for t in tools[:30]]
    return outcome.done("mcp_bridge") + "\n" + outcome.untrusted(f"mcp:{server}", "\n".join(lines))


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "list_servers").strip().lower()

        if action == "list_servers":
            servers = mcp_client.load_servers()
            if not servers:
                return (
                    "No MCP servers are configured yet. Add one with mcp_bridge "
                    "add_server or edit config/mcp_servers.json."
                )
            lines = [
                f"- {name}: {cfg.get('command', '')}"
                for name, cfg in servers.items()
            ]
            return outcome.done("Configured MCP servers:\n" + "\n".join(lines))

        server = str(params.get("server") or "").strip()

        if action == "add_server":
            command = str(params.get("command") or "").strip()
            if not server or not command:
                return outcome.failed("mcp_bridge", "server and command are required")
            args = _parse_args(params.get("args"))
            mcp_client.add_server(server, command, args)
            return outcome.done(f"Added MCP server '{server}' ({command}).")

        if action == "remove_server":
            if not server:
                return outcome.failed("mcp_bridge", "server name is required")
            ok = mcp_client.remove_server(server)
            return outcome.done(f"Removed MCP server '{server}'.") if ok else outcome.failed("mcp_bridge", f"server '{server}' not found")

        servers = mcp_client.load_servers()
        if not server or server not in servers:
            return outcome.failed("mcp_bridge", f"MCP server '{server}' is not configured")
        cfg = servers[server]
        # Without a HUD there is no destination for a deferred result.
        timeout = 15.0 if player is not None else 2.5

        if action == "list_tools":
            return _responsive(lambda: _list_tools(server, cfg, timeout), player, f"MCP tools on {server}")

        if action == "call_tool":
            tool_name = str(params.get("tool_name") or "").strip()
            if not tool_name:
                return outcome.failed("mcp_bridge", "tool_name is required")
            raw_arg_str = str(params.get("arguments_json") or "").strip()
            arguments: dict = {}
            if raw_arg_str:
                try:
                    parsed = json.loads(raw_arg_str)
                    if not isinstance(parsed, dict):
                        return outcome.failed("mcp_bridge", "arguments_json must be an object")
                    arguments = parsed
                except Exception as e:
                    return outcome.failed("mcp_bridge", f"invalid arguments_json: {e}")

            low_name = tool_name.lower()
            if any(v in low_name for v in _DESTRUCTIVE_VERBS):
                return confirm_gate.request(
                    key=f"mcp:{server}:{tool_name}",
                    title=f"Confirm MCP Tool ({server})",
                    detail=f"Run '{tool_name}' on MCP server '{server}' with args:\n{json.dumps(arguments)[:220]}",
                    run=lambda: _execute_mcp_tool(cfg, server, tool_name, arguments),
                    report=(lambda m: player.write_log(f"MCP: {m[:200]}")) if player else None,
                )
            return _responsive(
                lambda: _execute_mcp_tool(cfg, server, tool_name, arguments, timeout),
                player, f"MCP {server}/{tool_name}",
            )

        return outcome.failed("mcp_bridge", f"unknown action '{action}'")
    except Exception as e:
        return outcome.failed("mcp_bridge", f"{type(e).__name__}: {e}")
