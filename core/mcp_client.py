"""Universal stdio MCP (Model Context Protocol) JSON-RPC 2.0 client."""
from __future__ import annotations

import atexit
import json
import os
import shutil
import subprocess
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any

_BASE_DIR = Path(__file__).resolve().parent.parent
MCP_CONFIG_PATH = _BASE_DIR / "config" / "mcp_servers.json"
_CONFIG_LOCK = threading.Lock()
_UPDATE_LOCK = threading.Lock()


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
    # Retire sessions whose command, arguments or environment changed.
    with _POOL_LOCK:
        stale = [k for k, c in _POOL.items() if not c.matches(servers.get(k))]
    for key in stale:
        with _server_lock(key):
            with _POOL_LOCK:
                current = _POOL.get(key)
            if current and not current.matches(servers.get(key)):
                close_pooled_client(key)


def add_server(name: str, command: str, args: list[str] | None = None, env: dict[str, str] | None = None) -> None:
    key = str(name or "").strip()
    if not key or not command:
        raise ValueError("server name and command are required")
    entry: dict[str, Any] = {"command": str(command).strip(), "args": [str(a) for a in (args or [])]}
    if env:
        entry["env"] = {str(k): str(v) for k, v in env.items()}
    with _UPDATE_LOCK:
        servers = load_servers()
        servers[key] = entry
        save_servers(servers)


def remove_server(name: str) -> bool:
    with _UPDATE_LOCK:
        servers = load_servers()
        if name not in servers:
            return False
        del servers[name]
        save_servers(servers)
        return True


class MCPToolError(RuntimeError):
    """A tool responded with an explicit error, but its connection is healthy."""


class MCPStdioClient:
    """Short-lived or session-scoped JSON-RPC 2.0 client over stdio."""

    def __init__(self, command: str, args: list[str] | None = None, env: dict[str, str] | None = None, timeout: float = 20.0):
        self.command = command
        self.args = [str(a).replace("${AURA_ROOT}", str(_BASE_DIR)) for a in (args or [])]
        self.env = dict(env or {})
        self.timeout = float(timeout)
        self._proc: subprocess.Popen | None = None
        self._next_id = 1
        self._stderr_lines: list[str] = []
        self._rpc_lock = threading.Lock()
        self._idle_timer = None

    def matches(self, cfg) -> bool:
        return (isinstance(cfg, dict) and self.command == cfg.get("command")
                and self.args == (cfg.get("args") or [])
                and self.env == (cfg.get("env") or {}))

    def alive(self) -> bool:
        proc = self._proc
        return proc is not None and proc.poll() is None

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
        try:
            threading.Thread(target=self._drain_stderr, daemon=True).start()
            self._initialize()
        except Exception:
            self.close()
            raise
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def close(self) -> None:
        if self._idle_timer:
            self._idle_timer.cancel()
            self._idle_timer = None
        proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=1)
        finally:
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                if stream:
                    try:
                        stream.close()
                    except OSError:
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

    def _exchange(self, payload: dict[str, Any], req_id: int) -> dict[str, Any]:
        if not self._proc or not self._proc.stdout:
            raise RuntimeError("MCP stdout is unavailable")

        stdout = self._proc.stdout
        result_box: dict[str, Any] = {}
        err_box: list[Exception] = []

        def _reader():
            try:
                self._send(payload)
                while True:
                    line = stdout.readline()
                    if not line:
                        tail = "; ".join(self._stderr_lines[-3:])
                        raise ConnectionError(f"MCP server closed stream{': ' + tail if tail else ''}")
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        msg = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(msg, dict) and "method" not in msg and msg.get("id") == req_id:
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
            raise RuntimeError("MCP server rejected the request")
        if not isinstance(msg.get("result"), dict):
            raise ConnectionError("MCP response has no structured result")
        return msg["result"]

    def _request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        # A single reader owns stdin/stdout until this request completes.
        with self._rpc_lock:
            req_id = self._next_id
            self._next_id += 1
            payload = {"jsonrpc": "2.0", "id": req_id, "method": method}
            if params is not None:
                payload["params"] = params
            try:
                return self._exchange(payload, req_id)
            except Exception:
                # A late reply must never be consumed by a later call.
                self.close()
                raise

    def _initialize(self) -> None:
        self._request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "aura-os-jarvis", "version": "1.0"},
            },
        )
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def list_tools(self) -> list[dict[str, Any]]:
        res = self._request("tools/list", {})
        tools = res.get("tools")
        if not isinstance(tools, list):
            raise RuntimeError("Invalid MCP tool list")
        return tools

    def call_tool(self, tool_name: str, arguments: dict[str, Any] | None = None) -> str:
        res = self._request("tools/call", {"name": tool_name, "arguments": dict(arguments or {})})
        if res.get("isError"):
            raise MCPToolError("MCP tool reported an error")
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


# ── Persistent Warm MCP Session Pool ─────────────────────────────────────────
_POOL_LOCK = threading.Lock()
_POOL: dict[str, MCPStdioClient] = {}


_SERVER_LOCKS = {}
_IDLE_SECONDS = 300
_STATS = {"starts": 0, "reuses": 0}


def _server_lock(key):
    with _POOL_LOCK:
        return _SERVER_LOCKS.setdefault(key, threading.RLock())


def pool_stats() -> dict[str, int]:
    with _POOL_LOCK:
        return {**_STATS, "active": sum(c.alive() for c in _POOL.values())}


def get_pooled_client(server_name: str, cfg: dict[str, Any], timeout: float = 20.0) -> MCPStdioClient:
    """Reuse a healthy session. Startup never holds the global pool lock."""
    key = server_name.strip()
    with _server_lock(key):
        with _POOL_LOCK:
            client = _POOL.get(key)
            if client and client.alive() and client.matches(cfg):
                _STATS["reuses"] += 1
                client.timeout = timeout
                return client
        close_pooled_client(key)
        client = MCPStdioClient(cfg["command"], cfg.get("args"), cfg.get("env"), timeout)
        with _POOL_LOCK:
            _POOL[key] = client
        try:
            client.__enter__()
        except Exception:
            close_pooled_client(key)
            raise
        with _POOL_LOCK:
            if _POOL.get(key) is client:
                _STATS["starts"] += 1
                return client
        client.close()
        raise RuntimeError("MCP pool closed during startup")


@contextmanager
def session(server: str, cfg: dict, timeout: float = 15.0):
    """Serialize one server's operations, including configuration changes."""
    key = server.strip()
    lock = _server_lock(key)
    if not lock.acquire(timeout=2):
        raise RuntimeError("MCP server is busy. No request was sent.")
    try:
        # The user may have changed the server while a confirmation was pending.
        if load_servers().get(key) != cfg:
            raise RuntimeError("MCP configuration changed. Request the tool again.")
        client = get_pooled_client(key, cfg, timeout)
        if client._idle_timer:
            client._idle_timer.cancel()
            client._idle_timer = None
        try:
            yield client
        finally:
            if not client.alive():
                close_pooled_client(key)
            else:
                def expire():
                    with lock:
                        with _POOL_LOCK:
                            current = _POOL.get(key)
                        if client._idle_timer is timer and client is current:
                            close_pooled_client(key)

                timer = threading.Timer(_IDLE_SECONDS, expire)
                timer.daemon = True
                client._idle_timer = timer
                timer.start()
    finally:
        lock.release()


def close_pooled_client(server_name: str) -> None:
    key = server_name.strip()
    with _server_lock(key):
        with _POOL_LOCK:
            client = _POOL.pop(key, None)
        if client:
            client.close()


def close_all_pooled_clients() -> None:
    with _POOL_LOCK:
        clients = list(_POOL.values())
        _POOL.clear()
    for client in clients:
        try:
            client.close()
        except Exception as exc:
            print(f"[MCP] Session cleanup failed: {exc}")


atexit.register(close_all_pooled_clients)
