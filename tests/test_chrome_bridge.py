import asyncio
import io
import json
import os
import socket
import struct
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from core.chrome_bridge import ChromeBridge
from integrations.chrome_bridge import native_host


class ChromeBridgeTests(unittest.IsolatedAsyncioTestCase):
    async def test_authenticated_extension_request_and_disconnect(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ, {"LOCALAPPDATA": directory}
        ):
            bridge = ChromeBridge()
            await bridge.start()
            try:
                config = json.loads(
                    (bridge_dir := bridge._config_path).read_text(encoding="utf-8")
                )
                reader, writer = await asyncio.open_connection(
                    config["host"], config["port"]
                )
                writer.write(b'{"token":"wrong"}\n')
                await writer.drain()
                self.assertEqual(await asyncio.wait_for(reader.read(), 1), b"")
                writer.close()
                await writer.wait_closed()

                reader, writer = await asyncio.open_connection(
                    config["host"], config["port"]
                )
                writer.write(json.dumps({"token": config["token"]}).encode() + b"\n")
                await writer.drain()
                self.assertEqual(json.loads(await reader.readline()), {"type": "ready"})

                request = asyncio.create_task(asyncio.to_thread(
                    bridge.request, "list_tabs", timeout=1.0
                ))
                bad_reader, bad_writer = await asyncio.open_connection(
                    config["host"], config["port"]
                )
                bad_writer.write(b'{"token":"wrong"}\n')
                await bad_writer.drain()
                self.assertEqual(
                    await asyncio.wait_for(bad_reader.read(), 1), b""
                )
                bad_writer.close()
                await bad_writer.wait_closed()

                command = json.loads(await asyncio.wait_for(reader.readline(), 1))
                self.assertEqual(command["action"], "list_tabs")
                writer.write(json.dumps({
                    "type": "response",
                    "id": command["id"],
                    "result": {"status": "done", "tabs": []},
                }).encode() + b"\n")
                await writer.drain()
                self.assertEqual(
                    await asyncio.wait_for(request, 1),
                    {"status": "done", "tabs": []},
                )

                writer.close()
                await writer.wait_closed()
            finally:
                await bridge.stop()
            self.assertFalse(bridge_dir.exists())


class NativeHostFramingTests(unittest.TestCase):
    def test_reads_length_prefixed_native_message(self):
        message = {"type": "command", "url": "https://example.com/"}
        payload = json.dumps(message).encode("utf-8")
        stream = io.BytesIO(struct.pack("=I", len(payload)) + payload)
        fake_sys = SimpleNamespace(
            stdin=SimpleNamespace(buffer=stream),
        )
        with patch.object(native_host, "sys", fake_sys):
            self.assertEqual(native_host._read_native_message(), message)
            self.assertIsNone(native_host._read_native_message())

    def test_rejects_oversized_native_message_header(self):
        stream = io.BytesIO(struct.pack("=I", native_host._MAX_MESSAGE + 1))
        fake_sys = SimpleNamespace(stdin=SimpleNamespace(buffer=stream))
        with patch.object(native_host, "sys", fake_sys):
            with self.assertRaises(ValueError):
                native_host._read_native_message()

    def test_writes_length_prefixed_native_message(self):
        output = io.BytesIO()
        fake_sys = SimpleNamespace(stdout=SimpleNamespace(buffer=output))
        message = {"type": "response", "status": "done"}
        with patch.object(native_host, "sys", fake_sys):
            native_host._write_native_message(message)
        frame = output.getvalue()
        size = struct.unpack("=I", frame[:4])[0]
        self.assertEqual(size, len(frame) - 4)
        self.assertEqual(json.loads(frame[4:]), message)

    def test_reads_newline_delimited_bridge_message(self):
        reader, writer = socket.socketpair()
        try:
            writer.sendall(b'{"type":"ready"}\n')
            self.assertEqual(native_host._read_socket_line(reader), b'{"type":"ready"}')
        finally:
            reader.close()
            writer.close()


if __name__ == "__main__":
    unittest.main()
