"""Universal stdio MCP (Model Context Protocol) JSON-RPC 2.0 client."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

_BASE_DIR = Path(__file__).resolve().parent.parent
MCP_CONFIG_PATH = _BASE_DIR / "config" / "mcp_servers.json"
_CONFIG_LOCK = threading.Lock()


def load_servers() -> dict[str, dict[str, Any]]:
    with _CONFIG_LOCK:
        if not MCP_CONFIG_PATH.is_file():
            return {}
        try:
            data = json.loads(MCP_CONFIG_PATH.read_text(encoding="utf-8"))
            servers = data.get("mcpServers", data) if isinstance(data, dict) else {}
            return servers if isinstance(servers, dict) else {}
        except Exception:
            return {}


def save_servers(servers: dict[str, dict[str, Any]]) -> None:
    with _CONFIG_LOCK:
        MCP_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({"mcpServers": servers}, indent=2, ensure_ascii=False)
        tmp = MCP_CONFIG_PATH.with_suffix(".json.tmp")
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, MCP_CONFIG_PATH)


def add_server(name: str, command: str, args: list[str] | None = None, env: dict[str, str] | None = None) -> None:
    key = str(name or "").strip()
    if not key or not command:
        raise ValueError("server name and command are required")
    servers = load_servers()
    entry: dict[str, Any] = {"command": str(command).strip(), "args": [str(a) for a in (args or [])]}
    if env:
        entry["env"] = {str(k): str(v) for k, v in env.items()}
    servers[key] = entry
    save_servers(servers)


def remove_server(name: str) -> bool:
    servers = load_servers()
    if name in servers:
        del servers[name]
        save_servers(servers)
        return True
    return False


class MCPStdioClient:
    """Short-lived or session-scoped JSON-RPC 2.0 client over stdio."""

    def __init__(self, command: str, args: list[str] | None = None, env: dict[str, str] | None = None, timeout: float = 20.0):
        self.command = command
        self.args = list(args or [])
        self.env = dict(env or {})
        self.timeout = float(timeout)
        self._proc: subprocess.Popen | None = None
        self._next_id = 1
        self._stderr_lines: list[str] = []

    def __enter__(self) -> "MCPStdioClient":
        merged_env = os.environ.copy()
        merged_env.update(self.env)
        cmd = shutil.which(self.command, path=merged_env.get("PATH")) or self.command
        self._proc = subprocess.Popen(
            [cmd, *self.args],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=merged_env,
        )
        threading.Thread(target=self._drain_stderr, daemon=True).start()
        self._initialize()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        proc = self._proc
        self._proc = None
        if proc is not None:
            try:
                if proc.stdin:
                    proc.stdin.close()
            except Exception:
                pass
            try:
                proc.terminate()
                proc.wait(timeout=2.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def _drain_stderr(self) -> None:
        proc = self._proc
        if not proc or not proc.stderr:
            return
        try:
            for line in proc.stderr:
                line = line.strip()
                if line:
                    self._stderr_lines.append(line)
                    if len(self._stderr_lines) > 20:
                        self._stderr_lines.pop(0)
        except Exception:
            pass

    def _send(self, payload: dict[str, Any]) -> None:
        if not self._proc or not self._proc.stdin:
            raise RuntimeError("MCP process is not running")
        self._proc.stdin.write(json.dumps(payload) + "\n")
        self._proc.stdin.flush()

    def _read_response(self, req_id: int) -> dict[str, Any]:
        if not self._proc or not self._proc.stdout:
            raise RuntimeError("MCP stdout is unavailable")

        result_box: dict[str, Any] = {}
        err_box: list[Exception] = []

        def _reader():
            try:
                while True:
                    line = self._proc.stdout.readline()
                    if not line:
                        tail = "; ".join(self._stderr_lines[-3:])
                        raise RuntimeError(f"MCP server closed stream{': ' + tail if tail else ''}")
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        msg = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(msg, dict) and msg.get("id") == req_id:
                        result_box["msg"] = msg
                        return
            except Exception as e:
                err_box.append(e)

        t = threading.Thread(target=_reader, daemon=True)
        t.start()
        t.join(timeout=self.timeout)
        if t.is_alive():
            raise TimeoutError(f"MCP server timed out after {self.timeout}s")
        if err_box:
            raise err_box[0]
        msg = result_box.get("msg") or {}
        if "error" in msg and msg["error"]:
            raise RuntimeError(str(msg["error"]))
        return msg.get("result") if isinstance(msg.get("result"), dict) else {}

    def _request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        req_id = self._next_id
        self._next_id += 1
        payload: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            payload["params"] = params
        self._send(payload)
        return self._read_response(req_id)

    def _initialize(self) -> None:
        self._request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "mark-lvii-jarvis", "version": "1.0"},
            },
        )
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def list_tools(self) -> list[dict[str, Any]]:
        res = self._request("tools/list", {})
        tools = res.get("tools")
        return tools if isinstance(tools, list) else []

    def call_tool(self, tool_name: str, arguments: dict[str, Any] | None = None) -> str:
        res = self._request("tools/call", {"name": tool_name, "arguments": dict(arguments or {})})
        content = res.get("content")
        if isinstance(content, list):
            parts = []
            for item in content:
                if isinstance(item, dict) and item.get("text") is not None:
                    parts.append(str(item["text"]))
                elif isinstance(item, dict):
                    parts.append(json.dumps(item, ensure_ascii=False))
            return "\n".join(parts) if parts else json.dumps(res, ensure_ascii=False)
        return json.dumps(res, ensure_ascii=False)
