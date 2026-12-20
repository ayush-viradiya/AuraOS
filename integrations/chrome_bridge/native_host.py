"""Chrome Native Messaging host that relays messages to the local JARVIS app."""
from __future__ import annotations

import json
import os
import queue
import socket
import struct
import sys
import threading
from pathlib import Path

_MAX_MESSAGE = 1024 * 1024
_MAX_LINE = 2 * 1024 * 1024


def _read_exact(stream, size: int) -> bytes | None:
    parts = []
    remaining = size
    while remaining:
        chunk = stream.read(remaining)
        if not chunk:
            return None
        parts.append(chunk)
        remaining -= len(chunk)
    return b"".join(parts)


def _read_native_message():
    header = _read_exact(sys.stdin.buffer, 4)
    if header is None:
        return None
    size = struct.unpack("=I", header)[0]
    if size > _MAX_MESSAGE:
        raise ValueError(f"native message exceeds {_MAX_MESSAGE} bytes")
    payload = _read_exact(sys.stdin.buffer, size)
    if payload is None:
        return None
    return json.loads(payload.decode("utf-8"))


_stdout_lock = threading.Lock()


def _write_native_message(message: dict) -> None:
    payload = json.dumps(message, ensure_ascii=False).encode("utf-8")
    if len(payload) > _MAX_MESSAGE:
        raise ValueError(f"native response exceeds {_MAX_MESSAGE} bytes")
    with _stdout_lock:
        sys.stdout.buffer.write(struct.pack("=I", len(payload)))
        sys.stdout.buffer.write(payload)
        sys.stdout.buffer.flush()


def _read_native_input(messages: queue.Queue) -> None:
    try:
        while True:
            message = _read_native_message()
            if message is None:
                break
            messages.put(message)
    except Exception as error:
        print(f"[JARVIS Chrome host] Native input failed: {error}", file=sys.stderr)
    finally:
        messages.put(None)


def _read_socket_line(
    connection: socket.socket, timeout: float | None = 3.0,
) -> bytes | None:
    connection.settimeout(timeout)
    data = bytearray()
    while len(data) <= _MAX_LINE:
        chunk = connection.recv(1)
        if not chunk:
            return None
        if chunk == b"\n":
            return bytes(data)
        data.extend(chunk)
    raise ValueError("JARVIS bridge line is too large")


def _read_socket_messages(
    connection: socket.socket, disconnected: threading.Event,
) -> None:
    try:
        reader = connection.makefile("rb")
        while True:
            line = reader.readline(_MAX_LINE + 1)
            if line is None:
                break
            if not line:
                break
            if len(line) > _MAX_LINE:
                raise ValueError("JARVIS bridge line is too large")
            _write_native_message(json.loads(line.decode("utf-8")))
        reader.close()
    except Exception as error:
        print(f"[JARVIS Chrome host] App connection ended: {error}", file=sys.stderr)
    finally:
        disconnected.set()


def _connection_config() -> dict | None:
    path = Path(sys.executable).resolve().parent / "connection.json"
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if value.get("host") != "127.0.0.1":
        return None
    if not isinstance(value.get("port"), int) or not value.get("token"):
        return None
    return value


def _connect_to_jarvis() -> socket.socket | None:
    config = _connection_config()
    if not config:
        return None
    try:
        connection = socket.create_connection(
            (config["host"], config["port"]), timeout=2.0
        )
        hello = json.dumps({"token": config["token"]}).encode("utf-8") + b"\n"
        connection.sendall(hello)
        ready = _read_socket_line(connection)
        if ready is None or json.loads(ready).get("type") != "ready":
            connection.close()
            return None
        connection.settimeout(None)
        return connection
    except (OSError, ValueError, json.JSONDecodeError):
        return None


def main() -> int:
    if os.name != "nt":
        print("This native messaging host is currently Windows-only.", file=sys.stderr)
        return 2

    messages: queue.Queue = queue.Queue()
    threading.Thread(
        target=_read_native_input,
        args=(messages,),
        daemon=True,
        name="chrome-native-input",
    ).start()

    connection = None
    disconnected = threading.Event()
    while True:
        if connection is None or disconnected.is_set():
            if connection:
                connection.close()
                connection = None
            disconnected.clear()
            if not _connection_config():
                return 0
            connection = _connect_to_jarvis()
            if connection:
                threading.Thread(
                    target=_read_socket_messages,
                    args=(connection, disconnected),
                    daemon=True,
                    name="jarvis-bridge-input",
                ).start()

        try:
            message = messages.get(timeout=0.25 if connection else 1.0)
        except queue.Empty:
            continue
        if message is None:
            return 0
        if connection is None or disconnected.is_set():
            continue
        try:
            payload = json.dumps(message, ensure_ascii=False).encode("utf-8")
            if len(payload) > _MAX_LINE:
                print("[JARVIS Chrome host] Extension message too large", file=sys.stderr)
                continue
            connection.sendall(payload + b"\n")
        except OSError as error:
            print(f"[JARVIS Chrome host] Could not relay message: {error}", file=sys.stderr)
            disconnected.set()


if __name__ == "__main__":
    raise SystemExit(main())
