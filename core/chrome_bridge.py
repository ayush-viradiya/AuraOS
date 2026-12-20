"""Local authenticated bridge to the optional JARVIS Chrome extension."""
from __future__ import annotations

import asyncio
import concurrent.futures
import hmac
import json
import os
import secrets
import threading
import uuid
from pathlib import Path
from typing import Any

_MAX_BRIDGE_LINE = 1024 * 1024


def bridge_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get(
            "LOCALAPPDATA", Path.home() / "AppData" / "Local"
        ))
        return base / "Mark-LVII" / "JarvisChromeBridge"
    return Path.home() / ".local" / "share" / "mark-lvii" / "chrome-bridge"


def host_installed() -> bool:
    directory = bridge_dir()
    return (
        (directory / "jarvis_chrome_native_host.exe").is_file()
        and (directory / "host_manifest.json").is_file()
    )


class ChromeBridge:
    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._server: asyncio.AbstractServer | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._token = ""
        self._config_path: Path | None = None
        self._pending: dict[str, concurrent.futures.Future] = {}
        self._lock = threading.Lock()

    async def start(self) -> None:
        if self._server:
            return
        self._loop = asyncio.get_running_loop()
        directory = bridge_dir()
        directory.mkdir(parents=True, exist_ok=True)
        self._config_path = directory / "connection.json"
        self._token = secrets.token_urlsafe(32)
        self._server = await asyncio.start_server(
            self._handle_client, host="127.0.0.1", port=0,
            limit=_MAX_BRIDGE_LINE,
        )
        port = self._server.sockets[0].getsockname()[1]
        temporary = self._config_path.with_suffix(".tmp")
        temporary.write_text(json.dumps({
            "host": "127.0.0.1",
            "port": port,
            "token": self._token,
        }), encoding="utf-8")
        os.replace(temporary, self._config_path)
        print(f"[ChromeBridge] Local bridge listening on 127.0.0.1:{port}")

    async def stop(self) -> None:
        if self._server:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
        self._fail_pending("Chrome extension bridge stopped")
        writer = self._writer
        self._writer = None
        if writer:
            writer.close()
            try:
                await writer.wait_closed()
            except (ConnectionError, OSError):
                pass
        if self._config_path and self._config_path.exists():
            try:
                data = json.loads(self._config_path.read_text(encoding="utf-8"))
                if hmac.compare_digest(str(data.get("token", "")), self._token):
                    self._config_path.unlink()
            except (OSError, ValueError):
                pass

    async def _handle_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter,
    ) -> None:
        active_client = False
        try:
            raw = await asyncio.wait_for(reader.readline(), timeout=5.0)
            hello = json.loads(raw)
            if not isinstance(hello, dict) or not hmac.compare_digest(
                str(hello.get("token", "")), self._token
            ):
                return
            old_writer = self._writer
            self._writer = writer
            active_client = True
            writer.write(b'{"type":"ready"}\n')
            await writer.drain()
            if old_writer and old_writer is not writer:
                old_writer.close()

            while raw := await reader.readline():
                try:
                    message = json.loads(raw)
                except (json.JSONDecodeError, UnicodeDecodeError):
                    continue
                if isinstance(message, dict):
                    self._receive(message)
        except (
            asyncio.TimeoutError, ConnectionError, OSError, ValueError,
            UnicodeDecodeError, asyncio.LimitOverrunError,
        ):
            pass
        finally:
            was_active = self._writer is writer
            if was_active:
                self._writer = None
            writer.close()
            try:
                await writer.wait_closed()
            except (ConnectionError, OSError):
                pass
            if active_client and was_active:
                self._fail_pending("Chrome extension bridge disconnected")

    def _receive(self, message: dict[str, Any]) -> None:
        if message.get("type") != "response":
            return
        request_id = str(message.get("id") or "")
        with self._lock:
            future = self._pending.pop(request_id, None)
        if future and not future.done():
            future.set_result(message.get("result"))

    def _fail_pending(self, reason: str) -> None:
        with self._lock:
            pending = list(self._pending.values())
            self._pending.clear()
        for future in pending:
            if not future.done():
                future.set_exception(ConnectionError(reason))

    def request(
        self, action: str, *, timeout: float = 6.0, **parameters: Any,
    ) -> dict[str, Any] | None:
        loop = self._loop
        if not loop or not loop.is_running() or not self._writer:
            return None
        try:
            if asyncio.get_running_loop() is loop:
                return {
                    "status": "unverified",
                    "reason": "cannot block the Chrome bridge event loop thread",
                }
        except RuntimeError:
            pass

        request_id = uuid.uuid4().hex
        response: concurrent.futures.Future = concurrent.futures.Future()
        with self._lock:
            self._pending[request_id] = response

        async def send() -> None:
            writer = self._writer
            if not writer or writer.is_closing():
                raise ConnectionError("Chrome extension bridge is disconnected")
            writer.write((json.dumps({
                "type": "command",
                "id": request_id,
                "action": action,
                **parameters,
            }) + "\n").encode("utf-8"))
            await writer.drain()

        try:
            asyncio.run_coroutine_threadsafe(send(), loop).result(timeout=2.0)
            result = response.result(timeout=timeout)
            return result if isinstance(result, dict) else None
        except (concurrent.futures.TimeoutError, ConnectionError, OSError):
            return {
                "status": "unverified",
                "reason": "the extension did not return a result before the timeout",
            }
        finally:
            with self._lock:
                self._pending.pop(request_id, None)


_bridge = ChromeBridge()


async def start() -> None:
    await _bridge.start()


async def stop() -> None:
    await _bridge.stop()


def request(action: str, *, timeout: float = 6.0, **parameters: Any):
    return _bridge.request(action, timeout=timeout, **parameters)
