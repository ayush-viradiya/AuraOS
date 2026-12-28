"""Telegram remote interface for MARK LVII.

This is a thin long-polling transport. Incoming text is routed by the owning
application callback into MARK LVII's normal conversation/session; this module
does not maintain or call a separate model.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import mimetypes
import re
import sys
import threading
import time
from pathlib import Path
from typing import Awaitable, Callable, Optional
from datetime import datetime, timezone

import httpx

from memory.config_manager import (
    get_plugin_config,
    get_plugin_enabled,
)

NAMESPACE = "telegram_remote"
BASE_DIR = Path(__file__).resolve().parent.parent
STATE_PATH = BASE_DIR / "memory" / "telegram_state.json"
UPLOADS_DIR = BASE_DIR / "uploads" / "telegram"


def _read_state() -> dict:
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_state(data: dict) -> None:
    try:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_PATH.with_name(STATE_PATH.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(STATE_PATH)
    except Exception as e:
        print(f"[Telegram] Could not persist state: {type(e).__name__}")


def _safe_name(name: str) -> str:
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", str(name or "").strip())
    return name[:180] or "attachment"


class TelegramRemote:
    def __init__(
        self,
        on_text: Optional[Callable[[dict, list[str]], Awaitable[None]]] = None,
        on_file: Optional[Callable[[dict], Awaitable[None]]] = None,
        log=None,
    ):
        self.on_text = on_text
        self.on_file = on_file
        self.log = log or (lambda _text: None)
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._task: Optional[asyncio.Task] = None
        self._client: Optional[httpx.AsyncClient] = None
        self._running = False
        self._stop_requested = False
        self._last_error = ""
        self._reported_error = ""
        self._last_update = 0
        self._last_received = ""
        self._last_sent = ""
        self._last_chat_id = 0
        self._processed: set[int] = set()
        self._files: dict[str, list[str]] = {}
        self._delivery_log: list[dict] = []
        self._sent_hashes: set[str] = set()
        UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
        state = _read_state()
        try:
            self._last_update = int(state.get("last_update") or 0)
        except Exception:
            self._last_update = 0
        try:
            self._last_chat_id = int(state.get("last_chat_id") or 0)
        except Exception:
            self._last_chat_id = 0
        for key, value in (state.get("file_context") or {}).items():
            if isinstance(value, list):
                self._files[str(key)] = [str(p) for p in value[-20:] if isinstance(p, str)]

    def _token(self) -> str:
        return str(get_plugin_config(NAMESPACE).get("bot_token") or "").strip()

    def configured(self) -> bool:
        return bool(get_plugin_enabled("telegram_remote") and self._token())

    def running(self) -> bool:
        return self._running

    def status(self) -> dict:
        return {
            "configured": bool(self._token()),
            "enabled": bool(get_plugin_enabled("telegram_remote")),
            "running": self._running,
            "last_error": self._last_error,
            "last_received": self._last_received,
            "last_sent": self._last_sent,
            "chat_id": self._last_chat_id,
        }

    def _set_error(self, message: str) -> None:
        token = self._token()
        safe = str(message or "unknown error")
        if token:
            safe = safe.replace(token, "[redacted]")
        if safe == self._reported_error:
            self._last_error = safe
            return
        self._last_error = safe
        self._reported_error = safe
        self.log(f"ERR: Telegram connection — {safe}")

    def _clear_error(self) -> None:
        if self._last_error:
            self.log("SYS: Telegram connection restored.")
        self._last_error = ""
        self._reported_error = ""

    def start(self, loop: Optional[asyncio.AbstractEventLoop] = None) -> str:
        if not get_plugin_enabled("telegram_remote"):
            self._running = False
            return "Telegram integration is disabled."
        if not self._token():
            self._running = False
            return "Bot token is not configured."
        if self._running:
            return "Telegram polling is already running."
        if loop is None:
            loop = self._loop
        if loop is None:
            return "MARK LVII event loop is not ready."
        self._loop = loop
        self._stop_requested = False
        def _launch():
            if self._running and self._task and not self._task.done():
                return
            self._task = loop.create_task(self._run(), name="telegram-poller")
        loop.call_soon_threadsafe(_launch)
        self._running = True
        self.log("SYS: Telegram remote connection starting.")
        return "Telegram polling started."

    def stop(self) -> str:
        self._stop_requested = True
        self._running = False
        try:
            current_task = asyncio.current_task()
        except RuntimeError:
            current_task = None
        task = self._task
        loop = self._loop
        if task and not task.done() and task is not current_task:
            if loop and loop.is_running():
                loop.call_soon_threadsafe(task.cancel)
            else:
                task.cancel()
        self._task = None
        self.log("SYS: Telegram remote connection stopped.")
        return "Telegram polling stopped."

    def _authorized_ids(self) -> set[int]:
        cfg = get_plugin_config(NAMESPACE)
        raw = str(cfg.get("authorized_user_ids") or cfg.get("authorized_ids") or "")
        found = set()
        for match in re.findall(r"-?\d+", raw):
            try:
                found.add(int(match))
            except Exception:
                pass
        return found

    def _authorized_chat_ids(self) -> set[int]:
        cfg = get_plugin_config(NAMESPACE)
        raw = str(cfg.get("authorized_chat_ids") or "")
        return {
            int(match)
            for match in re.findall(r"-?\d+", raw)
            if match
        }

    def resolve_tool_chat(self, receiver: str = "", source_chat: Optional[int] = None) -> int:
        """Resolve an outgoing tool request without guessing between conversations."""
        raw = str(receiver or "").strip().lower()
        explicit = int(raw) if re.fullmatch(r"-?[0-9]+", raw) else None
        if explicit is None and raw not in {
            "", "me", "self", "myself", "bot", "telegram", "telegram bot",
            "aura", "jarvis", "current chat", "authorized chat", "current authorized chat",
        }:
            raise ValueError("Use an authorized numeric Telegram chat ID or the current chat.")
        chats = self._authorized_chat_ids()
        # source_chat comes from an authenticated incoming Telegram turn.
        if source_chat is not None:
            source = int(source_chat)
            if (chats and source not in chats) or (explicit is not None and explicit != source):
                raise ValueError("Telegram replies must stay in the authorized source chat.")
            return source
        allowed = chats or self._authorized_ids()
        if explicit is not None and explicit in allowed:
            return explicit
        if explicit is None and len(allowed) == 1:
            return next(iter(allowed))
        raise ValueError("Specify one authorized Telegram chat ID. No destination was selected.")

    def _is_authorized(self, message: dict) -> bool:
        user = message.get("from") or {}
        chat = message.get("chat") or {}
        users = self._authorized_ids()
        chats = self._authorized_chat_ids()
        user_id = int(user.get("id") or 0)
        chat_id = int(chat.get("id") or 0)
        if not users or user_id not in users:
            return False
        if chats and chat_id not in chats:
            return False
        return True

    async def _api(self, method: str, **kwargs):
        token = self._token()
        if not token:
            raise RuntimeError("Bot token is not configured")
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=httpx.Timeout(35.0))
        url = f"https://api.telegram.org/bot{token}/{method}"
        response = await self._client.post(url, json=kwargs)
        if response.status_code == 429:
            retry = int((response.json().get("parameters") or {}).get("retry_after") or 5)
            await asyncio.sleep(min(retry, 60))
        response.raise_for_status()
        data = response.json()
        if not data.get("ok"):
            raise RuntimeError(str(data.get("description") or "Telegram API error"))
        return data.get("result")

    async def _send_text(self, chat_id: int, text: str, reply_markup=None) -> bool:
        text = str(text or "").strip()
        if not text:
            return False
        for i in range(0, len(text), 3900):
            chunk = text[i:i + 3900]
            kwargs = {"chat_id": chat_id, "text": chunk,
                      "disable_web_page_preview": True}
            if reply_markup is not None:
                kwargs["reply_markup"] = reply_markup
            await self._api("sendMessage", **kwargs)
            self._last_sent = time.strftime("%Y-%m-%d %H:%M:%S")
        return True

    def send_text_sync(self, chat_id: int, text: str) -> None:
        if not self._loop or not self._running:
            return
        async def _send():
            try:
                await self._send_text(int(chat_id), str(text))
            except Exception as e:
                self._set_error(f"send failed: {type(e).__name__}: {e}")
        self._loop.call_soon_threadsafe(asyncio.create_task, _send())

    def send_document_sync(self, chat_id: int, path: str, caption: str = "") -> None:
        if not self._loop or not self._running:
            return
        async def _send():
            await self.send_document(int(chat_id), str(path), str(caption))
        self._loop.call_soon_threadsafe(asyncio.create_task, _send())

    async def send_text(self, chat_id: int, text: str) -> bool:
        try:
            return await self._send_text(int(chat_id), str(text))
        except Exception as e:
            self._set_error(f"send failed: {type(e).__name__}: {e}")
            return False

    def _delivery_record(
        self,
        *,
        chat_id: int,
        source: str,
        method: str,
        media_type: str,
        file_path: str = "",
        status: str,
        error: str = "",
    ) -> dict:
        record = {
            "chat_id": int(chat_id),
            "source": str(source),
            "method": method,
            "media_type": media_type,
            "file_path": str(file_path),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "status": status,
            "error": str(error)[:500],
        }
        self._delivery_log.append(record)
        self._delivery_log[:] = self._delivery_log[-200:]
        safe_error = f" error={record['error']}" if record["error"] else ""
        self.log(
            f"[Telegram delivery] method={method} chat_id={chat_id} "
            f"media={media_type} status={status}{safe_error}"
        )
        return record

    def _authorized_destination(self, chat_id: int) -> bool:
        allowed = self._authorized_chat_ids()
        return not allowed or int(chat_id) in allowed

    async def send_file(
        self,
        chat_id: int,
        path: str,
        caption: str = "",
        source: str = "generated",
    ) -> bool:
        """Unified file/media delivery path for Telegram Bot API output."""
        p = Path(path)
        if not p.is_file():
            self._delivery_record(
                chat_id=chat_id, source=source, method="sendDocument",
                media_type="file", file_path=str(p), status="failed",
                error="file does not exist",
            )
            return False
        try:
            if p.stat().st_size == 0:
                raise ValueError("file is empty")
            if p.stat().st_size > 50 * 1024 * 1024:
                raise ValueError("Telegram send limit is 50 MB")
            if not self._authorized_destination(int(chat_id)):
                raise PermissionError("chat ID is not in the authorized chat allowlist")
        except Exception as e:
            self._set_error(f"delivery failed: {type(e).__name__}: {e}")
            self._delivery_record(
                chat_id=chat_id, source=source, method="sendDocument",
                media_type=p.suffix.lower().lstrip(".") or "file",
                file_path=str(p), status="failed", error=f"{type(e).__name__}: {e}",
            )
            return False

        suffix = p.suffix.lower()
        if suffix in (".jpg", ".jpeg", ".png", ".webp"):
            return await self.send_photo(int(chat_id), str(p), caption, source)
        if suffix in (".mp4", ".mov", ".mkv", ".avi"):
            return await self.send_video(int(chat_id), str(p), caption, source)
        if suffix in (".ogg", ".oga"):
            return await self.send_voice(int(chat_id), str(p), caption, source)
        if suffix in (".mp3", ".m4a", ".aac", ".wav", ".flac"):
            return await self.send_audio(int(chat_id), str(p), caption, source)
        return await self.send_document(int(chat_id), str(p), caption, source)

    async def send_photo(
        self, chat_id: int, path: str, caption: str = "", source: str = "camera"
    ) -> bool:
        try:
            p = Path(path)
            if not p.is_file():
                return False
            return await self.send_photo_bytes(
                chat_id, p.read_bytes(), p.name, caption, source
            )
        except Exception as e:
            self._set_error(f"photo send failed: {type(e).__name__}: {e}")
            return False

    async def send_photo_bytes(
        self, chat_id: int, data: bytes, filename: str = "camera.jpg",
        caption: str = "", source: str = "camera", reply_markup: dict | None = None,
    ) -> bool:
        try:
            if not data:
                raise ValueError("photo is empty")
            if len(data) > 10 * 1024 * 1024:
                raise ValueError("Telegram sendPhoto limit is 10 MB")
            if not self._authorized_destination(int(chat_id)):
                raise PermissionError("chat ID is not in the authorized chat allowlist")
            media_type = mimetypes.guess_type(filename)[0] or "image/jpeg"
            digest = hashlib.sha256(data).hexdigest()
            key = f"{chat_id}:photo:{digest}"
            if key in self._sent_hashes and reply_markup is None:
                self._delivery_record(
                    chat_id=chat_id, source=source, method="sendPhoto",
                    media_type=media_type, status="duplicate-suppressed",
                )
                return True
            token = self._token()
            url = f"https://api.telegram.org/bot{token}/sendPhoto"
            form_data = {"chat_id": str(chat_id), "caption": str(caption)[:1024]}
            if reply_markup is not None:
                form_data["reply_markup"] = json.dumps(reply_markup)
            last_error = ""
            for attempt in range(3):
                try:
                    async with httpx.AsyncClient(timeout=httpx.Timeout(60.0)) as client:
                        response = await client.post(
                            url,
                            data=form_data,
                            files={
                                "photo": (
                                    Path(filename).name,
                                    data,
                                    media_type,
                                )
                            },
                        )
                        response.raise_for_status()
                        body = response.json()
                        if not body.get("ok"):
                            raise RuntimeError(str(body.get("description") or "sendPhoto failed"))
                    self._sent_hashes.add(key)
                    self._last_sent = time.strftime("%Y-%m-%d %H:%M:%S")
                    self._delivery_record(
                        chat_id=chat_id, source=source, method="sendPhoto",
                        media_type=media_type, status="delivered",
                    )
                    return True
                except httpx.HTTPStatusError as e:
                    code = e.response.status_code
                    last_error = f"HTTP {code}: {e}"
                    if code in (400, 401, 403, 413):
                        break
                except Exception as e:
                    last_error = f"{type(e).__name__}: {e}"
                if attempt < 2:
                    await asyncio.sleep(1.0 * (attempt + 1))
            raise RuntimeError(last_error or "sendPhoto failed")
        except Exception as e:
            self._set_error(f"photo send failed: {type(e).__name__}: {e}")
            self._delivery_record(
                chat_id=chat_id, source=source, method="sendPhoto",
                media_type="image/jpeg", status="failed",
                error=f"{type(e).__name__}: {e}",
            )
            return False

    async def send_document(self, chat_id: int, path: str, caption: str = "", source: str = "generated") -> bool:
        try:
            p = Path(path)
            if not p.is_file():
                return False
            if p.stat().st_size > 50 * 1024 * 1024:
                raise ValueError("Telegram sendDocument limit is 50 MB")
            if not self._authorized_destination(int(chat_id)):
                raise PermissionError("chat ID is not in the authorized chat allowlist")
            token = self._token()
            url = f"https://api.telegram.org/bot{token}/sendDocument"
            async with httpx.AsyncClient(timeout=httpx.Timeout(60.0)) as client:
                with p.open("rb") as fh:
                    response = await client.post(
                        url,
                        data={"chat_id": str(chat_id), "caption": str(caption)[:1024]},
                        files={"document": (p.name, fh, "application/octet-stream")},
                    )
                response.raise_for_status()
                if not response.json().get("ok"):
                    raise RuntimeError(str(response.json().get("description") or "sendDocument failed"))
            self._last_sent = time.strftime("%Y-%m-%d %H:%M:%S")
            self._delivery_record(
                chat_id=chat_id, source=source, method="sendDocument",
                media_type=p.suffix.lower().lstrip(".") or "file",
                file_path=str(p), status="delivered",
            )
            return True
        except Exception as e:
            self._set_error(f"document send failed: {type(e).__name__}: {e}")
            self._delivery_record(
                chat_id=chat_id, source=source, method="sendDocument",
                media_type=Path(path).suffix.lower().lstrip(".") or "file",
                file_path=str(path), status="failed", error=f"{type(e).__name__}: {e}",
            )
            return False

    async def _send_media_upload(
        self,
        chat_id: int,
        path: str,
        method: str,
        field: str,
        mime_type: str,
        caption: str = "",
        source: str = "generated",
    ) -> bool:
        p = Path(path)
        if not p.is_file():
            self._delivery_record(
                chat_id=chat_id, source=source, method=method,
                media_type=field, file_path=str(p), status="failed",
                error="file does not exist",
            )
            return False
        try:
            if p.stat().st_size == 0:
                raise ValueError("file is empty")
            if p.stat().st_size > 50 * 1024 * 1024:
                raise ValueError("Telegram media upload limit is 50 MB")
            if not self._authorized_destination(int(chat_id)):
                raise PermissionError("chat ID is not in the authorized chat allowlist")
            token = self._token()
            url = f"https://api.telegram.org/bot{token}/{method}"
            for attempt in range(3):
                try:
                    with p.open("rb") as fh:
                        async with httpx.AsyncClient(timeout=httpx.Timeout(60.0)) as client:
                            response = await client.post(
                                url,
                                data={"chat_id": str(chat_id), "caption": str(caption)[:1024]},
                                files={field: (p.name, fh, mime_type)},
                            )
                    response.raise_for_status()
                    body = response.json()
                    if not body.get("ok"):
                        raise RuntimeError(str(body.get("description") or f"{method} failed"))
                    self._last_sent = time.strftime("%Y-%m-%d %H:%M:%S")
                    self._delivery_record(
                        chat_id=chat_id, source=source, method=method,
                        media_type=mime_type, file_path=str(p), status="delivered",
                    )
                    return True
                except httpx.HTTPStatusError as e:
                    code = e.response.status_code
                    error = f"HTTP {code}: {e}"
                    if code in (400, 401, 403, 413):
                        raise RuntimeError(error)
                except RuntimeError:
                    raise
                except Exception as e:
                    error = f"{type(e).__name__}: {e}"
                if attempt < 2:
                    await asyncio.sleep(1.0 * (attempt + 1))
            raise RuntimeError(error)
        except Exception as e:
            self._set_error(f"{field} send failed: {type(e).__name__}: {e}")
            self._delivery_record(
                chat_id=chat_id, source=source, method=method,
                media_type=mime_type, file_path=str(p),
                status="failed", error=f"{type(e).__name__}: {e}",
            )
            return False

    async def send_video(self, chat_id: int, path: str, caption: str = "", source: str = "generated") -> bool:
        return await self._send_media_upload(
            chat_id, path, "sendVideo", "video", "video/mp4", caption, source
        )

    async def send_audio(self, chat_id: int, path: str, caption: str = "", source: str = "generated") -> bool:
        return await self._send_media_upload(
            chat_id, path, "sendAudio", "audio", "audio/mpeg", caption, source
        )

    async def send_voice(self, chat_id: int, path: str, caption: str = "", source: str = "generated") -> bool:
        return await self._send_media_upload(
            chat_id, path, "sendVoice", "voice", "audio/ogg", caption, source
        )

    def file_context(self, chat_id: int) -> list[str]:
        return list(self._files.get(str(chat_id), []))

    def _remember_file(self, chat_id: int, path: Path) -> None:
        key = str(chat_id)
        paths = self._files.setdefault(key, [])
        value = str(path)
        if value not in paths:
            paths.append(value)
        self._files[key] = paths[-20:]
        state = _read_state()
        state["last_update"] = self._last_update
        state["file_context"] = self._files
        _write_state(state)

    async def _download_file(self, file_id: str, original_name: str, chat_id: int) -> Optional[Path]:
        try:
            info = await self._api("getFile", file_id=file_id)
            rel = str(info.get("file_path") or "")
            if not rel:
                return None
            token = self._token()
            url = f"https://api.telegram.org/file/bot{token}/{rel}"
            async with httpx.AsyncClient(timeout=httpx.Timeout(90.0)) as client:
                response = await client.get(url)
                response.raise_for_status()
            if len(response.content) > 50 * 1024 * 1024:
                await self._send_text(chat_id, "That file is over my 50 MB download limit.")
                return None
            chat_dir = UPLOADS_DIR / str(chat_id)
            chat_dir.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S")
            suffix = Path(rel).suffix or Path(original_name).suffix
            name = _safe_name(original_name or f"telegram-{stamp}{suffix}")
            path = chat_dir / f"{stamp}-{name}"
            path.write_bytes(response.content)
            self._remember_file(chat_id, path)
            return path
        except Exception as e:
            self._set_error(f"download failed: {type(e).__name__}: {e}")
            await self._send_text(chat_id, f"Could not download that attachment: {type(e).__name__}.")
            return None

    async def _handle_command(self, message: dict, text: str) -> bool:
        chat_id = int(message["chat"]["id"])
        command = text.strip().split(maxsplit=1)[0].lower().split("@", 1)[0]
        if command == "/start":
            await self._send_text(
                chat_id,
                "MARK LVII remote interface connected.\n"
                "Use the quick bar below, /deck for Mission Control, or /help for all commands.",
                reply_markup=self._quick_bar_markup(),
            )
            return True
        if command == "/bar":
            await self._send_text(chat_id, "Quick Control Bar enabled.", reply_markup=self._quick_bar_markup())
            return True
        if command == "/top":
            await self._send_top_processes(chat_id)
            return True
        if command == "/help":
            await self._send_text(
                chat_id,
                "/deck - interactive Mission Control button deck\n"
                "/remote - remote media, volume, brightness & mode deck\n"
                "/apps - list & switch/close running apps\n"
                "/top - top RAM/CPU processes with 1-tap kill\n"
                "/bar - show persistent quick-control bar\n"
                "/watch [sec] - live-updating screen preview\n"
                "/clip [text] - set laptop clipboard | /getclip - read it\n"
                "/grab <name> - find & beam file (auto-PDF if requested)\n"
                "/macro [name] - list or run saved macros\n"
                "/mode <coding|study|research|media> - switch workspace\n"
                "/panic - instant mute, pause, minimize, lock & arm sentry\n"
                "/voice <text> - speak & send voice note reply\n"
                "/screen - screenshot | /snap - webcam | /beam [path] - send file\n"
                "/say <text> - speak | /lock - lock PC | /alarm - alarm\n"
                "/status | /tasks | /cancel | /files | /new | /confirm | /stop",
            )
            return True
        if command == "/status":
            status = self.status()
            await self._send_text(
                chat_id,
                "MARK LVII Telegram status:\n"
                f"- running: {'yes' if status['running'] else 'no'}\n"
                f"- configured: {'yes' if status['configured'] else 'no'}\n"
                f"- last received: {status['last_received'] or 'none'}\n"
                f"- last sent: {status['last_sent'] or 'none'}\n"
                f"- error: {status['last_error'] or 'none'}",
            )
            return True
        if command == "/say":
            spoken = text.strip()[len("/say"):].strip()
            if not spoken:
                await self._send_text(chat_id, "Usage: /say <message to speak on laptop>")
                return True
            from core import intercom
            ok, detail = await asyncio.to_thread(intercom.speak_aloud, spoken)
            await self._send_text(
                chat_id,
                f"Spoken on laptop: \"{spoken}\"" if ok else f"Could not speak: {detail}",
            )
            return True
        if command == "/snap":
            try:
                from actions.screen_processor import _capture_camera
                img_b, _mime = await asyncio.to_thread(_capture_camera)
                ok = await self.send_photo_bytes(
                    chat_id, img_b, filename="sentry-snap.jpg", caption="Live webcam snapshot."
                )
                if not ok:
                    await self._send_text(chat_id, "Captured webcam photo but failed to upload it.")
            except Exception as e:
                await self._send_text(chat_id, f"Webcam snapshot failed: {e}")
            return True
        if command in ("/lockdown", "/threat", "/intruders", "/sec_check", "/away_lock") and not get_plugin_enabled("face_lock"):
            await self._send_text(chat_id, "Face Lock is disabled.")
            return True
        if command in ("/lockdown", "/threat", "/intruders", "/sec_check"):
            try:
                from plugins import face_lock as fl
                action_map = {
                    "/lockdown": "lockdown",
                    "/threat": "threat_report",
                    "/intruders": "intruders",
                    "/sec_check": "security_check",
                }
                res = await asyncio.to_thread(fl.run, {"action": action_map[command]})
                await self._send_text(chat_id, str(res)[:3500])
            except Exception as e:
                await self._send_text(chat_id, f"Security command failed: {e}")
            return True
        if command == "/away_lock":
            try:
                from plugins import face_lock as fl
                arg = text.strip()[len("/away_lock"):].strip().lower()
                if arg in ("off", "disarm", "stop"):
                    res = await asyncio.to_thread(fl.run, {"action": "disarm_away"})
                elif not arg or arg.isdigit():
                    secs = int(arg) if arg.isdigit() else 25
                    res = await asyncio.to_thread(fl.run, {"action": "arm_away", "away_seconds": secs})
                else:
                    await self._send_text(chat_id, "Usage: /away_lock [seconds|off]")
                    return True
                await self._send_text(chat_id, str(res)[:3500])
            except Exception as e:
                await self._send_text(chat_id, f"Away-lock command failed: {e}")
            return True
        if command == "/fast":
            arg = text.strip()[len("/fast"):].strip()
            if not arg:
                await self._send_text(chat_id, "Usage: /fast <lock|lockdown|security check|threat report|who is here|ownership status|switch voice to Orus>")
                return True
            from core import fast_commands
            res = await asyncio.to_thread(fast_commands.try_fast_command, arg)
            await self._send_text(chat_id, str(res) if res is not None else f"No local fast command matched '{arg}'.")
            return True
        if command == "/screen":
            try:
                from actions.screen_processor import _capture_screen
                img_b, _mime = await asyncio.to_thread(_capture_screen)
                ok = await self.send_photo_bytes(
                    chat_id, img_b, filename="laptop-screen.jpg", caption="Live laptop screen mirror."
                )
                if not ok:
                    await self._send_text(chat_id, "Captured screen but failed to upload it.")
            except Exception as e:
                await self._send_text(chat_id, f"Screen capture failed: {e}")
            return True
        if command == "/beam":
            target_path = text.strip()[len("/beam"):].strip().strip('"')
            if not target_path:
                try:
                    from plugins import laptop_rewind
                    rows = laptop_rewind._query_timeline("file_copy file_paste", minutes_ago=60 * 24, limit=5)
                    for r in rows:
                        snip = str(r.get("snippet") or "")
                        if "Copied file(s):" in snip:
                            cand = snip.split("Copied file(s):", 1)[1].split("|")[0].strip()
                            if Path(cand).is_file():
                                target_path = cand
                                break
                except Exception:
                    pass
            if not target_path or not Path(target_path).is_file():
                await self._send_text(
                    chat_id,
                    "No file specified or found in recent Rewind copies. Usage: /beam <file_path>",
                )
                return True
            ok = await self.send_document(chat_id, target_path, caption=f"Beamed: {Path(target_path).name}")
            if not ok:
                await self._send_text(chat_id, f"Failed to beam '{Path(target_path).name}'.")
            return True
        if command == "/alarm":
            from core import intercom
            ok, detail = await asyncio.to_thread(intercom.play_alarm, 2.5)
            await self._send_text(chat_id, "Laptop alarm sounded." if ok else detail)
            return True
        if command == "/lock":
            try:
                if sys.platform == "win32":
                    import ctypes
                    accepted = ctypes.windll.user32.LockWorkStation()
                    await self._send_text(chat_id, "Windows accepted the lock request." if accepted
                                          else "Windows rejected the lock request.")
                else:
                    from core import inputlock
                    if not inputlock.fallback_available():
                        await self._send_text(chat_id, "Set an unlock PIN on the desktop first.")
                        return True
                    inputlock.hold(
                        "telegram",
                        title="Locked",
                        line="Locked remotely via Telegram.",
                        fallback=True,
                    )
                    await self._send_text(chat_id, "Assistant input lock engaged." if inputlock.holds("telegram")
                                          else "Assistant input lock could not be verified.")
            except Exception as e:
                await self._send_text(chat_id, f"Lock failed: {e}")
            return True
        if command == "/tasks":
            try:
                from core.tasks import desktop
                engine = desktop.ensure()
                rows = []
                for task in engine.list(10):
                    rows.append(
                        f"{task['id']} [{task['status']}] {task['title'][:60]}"
                    )
                await self._send_text(chat_id, "\n".join(rows) if rows else "No background tasks.")
            except Exception as e:
                await self._send_text(chat_id, f"Could not read tasks: {type(e).__name__}.")
            return True
        if command == "/cancel":
            try:
                from core.tasks import desktop
                engine = desktop.ensure()
                active = [t for t in engine.list(20) if t["status"] in ("queued", "scheduled", "running", "waiting_quota")]
                if active and engine.cancel(active[0]["id"]):
                    await self._send_text(chat_id, f"Cancelled task {active[0]['id']}.")
                else:
                    await self._send_text(chat_id, "There is no running task to cancel.")
            except Exception as e:
                await self._send_text(chat_id, f"Could not cancel task: {type(e).__name__}.")
            return True
        if command == "/new":
            self._files[str(chat_id)] = []
            await self._send_text(chat_id, "Started a new Telegram file context.")
            return True
        if command == "/files":
            files = self.file_context(chat_id)
            await self._send_text(
                chat_id,
                "Recent received files:\n" + "\n".join(files[-10:])
                if files else "No received files in this conversation.",
            )
            return True
        if command == "/memory":
            await self._send_text(
                chat_id,
                "Memory can be managed naturally. Say 'remember that...' or "
                "'forget my saved preference about ...'.",
            )
            return True
        if command == "/settings":
            await self._send_text(
                chat_id,
                "Open MARK LVII, choose ⚙ PLUGIN SETTINGS, and configure Telegram.",
            )
            return True
        if command == "/confirm":
            try:
                from core.confirm import pending_title, resolve
                if not pending_title():
                    await self._send_text(chat_id, "There is no pending confirmation.")
                else:
                    resolve(True)
                    await self._send_text(chat_id, "Confirmation accepted.")
            except Exception as e:
                await self._send_text(chat_id, f"Could not confirm: {type(e).__name__}.")
            return True
        if command == "/cancelconfirm":
            try:
                from core.confirm import pending_title, resolve
                if not pending_title():
                    await self._send_text(chat_id, "There is no pending confirmation.")
                else:
                    resolve(False)
                    await self._send_text(chat_id, "Confirmation cancelled.")
            except Exception as e:
                await self._send_text(chat_id, f"Could not cancel confirmation: {type(e).__name__}.")
            return True
        if command == "/deck":
            await self._send_text(chat_id, "MARK LVII Mission Control:", reply_markup=self._deck_markup())
            return True
        if command == "/remote":
            await self._send_text(chat_id, "MARK LVII Remote Deck:", reply_markup=self._remote_markup())
            return True
        if command == "/apps":
            await self._send_apps_deck(chat_id)
            return True
        if command == "/mode":
            arg = text.split(maxsplit=1)[1].strip().lower() if len(text.split(maxsplit=1)) > 1 else "coding"
            res = await asyncio.to_thread(self._run_workspace_mode, arg)
            await self._send_text(chat_id, res)
            return True
        if command == "/watch":
            arg = text.split(maxsplit=1)[1].strip() if len(text.split(maxsplit=1)) > 1 else "15"
            try:
                secs = max(5, min(30, int(arg)))
            except ValueError:
                secs = 15
            asyncio.create_task(self._watch_screen_task(chat_id, secs))
            return True
        if command == "/clip":
            arg = text.split(maxsplit=1)[1] if len(text.split(maxsplit=1)) > 1 else ""
            res = await asyncio.to_thread(self._clipboard_op, "set", arg)
            await self._send_text(chat_id, res)
            return True
        if command == "/getclip":
            res = await asyncio.to_thread(self._clipboard_op, "get", "")
            await self._send_text(chat_id, res)
            return True
        if command == "/panic":
            res = await asyncio.to_thread(self._panic_mode)
            await self._send_text(chat_id, res)
            return True
        if command == "/grab":
            arg = text.split(maxsplit=1)[1].strip() if len(text.split(maxsplit=1)) > 1 else ""
            if not arg:
                await self._send_text(chat_id, "Usage: /grab <filename or keyword> (add 'pdf' to convert)")
            else:
                await self._grab_and_beam(chat_id, arg)
            return True
        if command == "/macro":
            arg = text.split(maxsplit=1)[1].strip() if len(text.split(maxsplit=1)) > 1 else ""
            await self._handle_macro_cmd(chat_id, arg)
            return True
        if command == "/voice":
            arg = text.split(maxsplit=1)[1].strip() if len(text.split(maxsplit=1)) > 1 else ""
            if not arg:
                await self._send_text(chat_id, "Usage: /voice <text>")
            else:
                await self._send_tts_voice(chat_id, arg)
            return True
        if command == "/stop":
            try:
                from memory.config_manager import save_plugin_enabled
                save_plugin_enabled("telegram_remote", False)
                self.stop()
                await self._send_text(chat_id, "Telegram remote access disabled.")
            except Exception as e:
                await self._send_text(chat_id, f"Could not disable Telegram: {type(e).__name__}.")
            return True
        return False

    async def _maybe_alert_battery(self) -> None:
        now = time.monotonic()
        if (now - getattr(self, "_last_bat_check", 0.0)) < 300.0:
            return
        self._last_bat_check = now
        try:
            import psutil
            bat = psutil.sensors_battery()
            if bat and not bat.power_plugged and bat.percent <= 15:
                if not getattr(self, "_low_bat_sent", False):
                    self._low_bat_sent = True
                    cid = self._last_chat_id or next(iter(self._authorized_chat_ids() or self._authorized_ids()), 0)
                    if cid:
                        await self._send_text(int(cid), f"🪫 Low Laptop Battery Alert: {bat.percent}% remaining (unplugged).")
            elif bat and bat.power_plugged:
                self._low_bat_sent = False
        except Exception:
            pass

    @staticmethod
    def _quick_bar_markup() -> dict:
        return {
            "keyboard": [
                [{"text": "🖥️ Screen"}, {"text": "🎛️ Deck"}, {"text": "📊 Health"}],
                [{"text": "📱 Apps"}, {"text": "🔥 Top"}, {"text": "🔒 Lock"}],
            ],
            "resize_keyboard": True,
            "is_persistent": True,
        }

    async def _sync_bot_commands(self) -> None:
        cmds = [
            {"command": "deck", "description": "Open Mission Control button deck"},
            {"command": "remote", "description": "Remote media, volume & workspace deck"},
            {"command": "watch", "description": "Live-updating 15s screen preview"},
            {"command": "apps", "description": "Switch or close running apps"},
            {"command": "top", "description": "Top CPU/RAM processes with kill buttons"},
            {"command": "grab", "description": "Find & beam a file (add 'pdf' to convert)"},
            {"command": "clip", "description": "Set laptop clipboard"},
            {"command": "getclip", "description": "Read laptop clipboard"},
            {"command": "macro", "description": "List or run saved macros"},
            {"command": "mode", "description": "Switch workspace (coding/study/research)"},
            {"command": "voice", "description": "Speak & reply with a voice note"},
            {"command": "screen", "description": "Capture laptop screenshot"},
            {"command": "snap", "description": "Capture webcam photo"},
            {"command": "panic", "description": "Mute, minimize, lock & arm Sentry"},
            {"command": "bar", "description": "Show persistent quick-control bar"},
            {"command": "status", "description": "Bot & laptop status"},
            {"command": "help", "description": "Show all commands"},
        ]
        try:
            await self._api("setMyCommands", commands=cmds)
        except Exception:
            pass

    def send_confirm_card(self, title: str, detail: str = "") -> None:
        if not self._loop or not self._running:
            return
        chat_id = self._last_chat_id
        if not chat_id:
            ids = self._authorized_chat_ids() or self._authorized_ids()
            chat_id = next(iter(ids), 0)
        if not chat_id:
            return
        markup = {
            "inline_keyboard": [[
                {"text": "✅ Approve", "callback_data": "cb:confirm_yes"},
                {"text": "❌ Cancel", "callback_data": "cb:confirm_no"},
            ]]
        }
        msg = f"⚠️ Confirmation Required:\n{title}\n{detail[:400]}".strip()
        async def _send():
            try:
                await self._send_text(int(chat_id), msg, reply_markup=markup)
            except Exception:
                pass
        self._loop.call_soon_threadsafe(asyncio.create_task, _send())

    async def _send_top_processes(self, chat_id: int) -> None:
        def _top():
            import os
            import psutil
            my_pid = os.getpid()
            procs = []
            for p in psutil.process_iter(["pid", "name", "memory_info"]):
                try:
                    pid = int(p.info["pid"])
                    name = str(p.info["name"] or "")
                    mem_mb = int((p.info["memory_info"].rss if p.info["memory_info"] else 0) / (1024 * 1024))
                    if pid <= 4 or pid == my_pid or not name:
                        continue
                    if name.lower() in ("system", "registry", "csrss.exe", "smss.exe", "wininit.exe", "services.exe", "lsass.exe", "explorer.exe"):
                        continue
                    procs.append((mem_mb, pid, name))
                except Exception:
                    continue
            procs.sort(reverse=True)
            return procs[:5]

        top = await asyncio.to_thread(_top)
        if not top:
            await self._send_text(chat_id, "Could not inspect running processes.")
            return
        lines = ["Top Memory Processes:"] + [f"- {name} ({mem} MB, PID {pid})" for mem, pid, name in top]
        rows = [[{"text": f"💀 Kill {name[:18]} ({mem}MB)", "callback_data": f"cb:kill:{pid}"}] for mem, pid, name in top]
        rows.append([{"text": "⬅️ Deck", "callback_data": "cb:deck"}])
        await self._send_text(chat_id, "\n".join(lines), reply_markup={"inline_keyboard": rows})

    @staticmethod
    def _deck_markup() -> dict:
        return {
            "inline_keyboard": [
                [
                    {"text": "🖥️ Screen", "callback_data": "cb:screen"},
                    {"text": "📷 Webcam", "callback_data": "cb:snap"},
                    {"text": "📊 PC Health", "callback_data": "cb:health"},
                ],
                [
                    {"text": "🔊 Laptop Spk", "callback_data": "cb:audio_laptop"},
                    {"text": "🎧 Bluetooth", "callback_data": "cb:audio_bt"},
                    {"text": "⏯️ Play/Pause", "callback_data": "cb:play_pause"},
                ],
                [
                    {"text": "🛡️ Arm Sentry", "callback_data": "cb:sentry_arm"},
                    {"text": "🔒 Lock PC", "callback_data": "cb:lock"},
                    {"text": "👻 Panic", "callback_data": "cb:panic"},
                ],
                [
                    {"text": "📱 Apps", "callback_data": "cb:apps"},
                    {"text": "🎛️ Remote", "callback_data": "cb:remote"},
                    {"text": "🎥 Watch 15s", "callback_data": "cb:watch"},
                ],
            ]
        }

    @staticmethod
    def _remote_markup() -> dict:
        return {
            "inline_keyboard": [
                [
                    {"text": "🔉 Vol -", "callback_data": "cb:vol_down"},
                    {"text": "🔇 Mute", "callback_data": "cb:mute"},
                    {"text": "🔊 Vol +", "callback_data": "cb:vol_up"},
                ],
                [
                    {"text": "🔆 Bright -", "callback_data": "cb:bright_down"},
                    {"text": "🌙 Sleep", "callback_data": "cb:sleep"},
                    {"text": "☀️ Bright +", "callback_data": "cb:bright_up"},
                ],
                [
                    {"text": "⏮️ Prev", "callback_data": "cb:media_prev"},
                    {"text": "⏯️ Play/Pause", "callback_data": "cb:play_pause"},
                    {"text": "⏭️ Next", "callback_data": "cb:media_next"},
                ],
                [
                    {"text": "💻 Coding", "callback_data": "cb:mode_coding"},
                    {"text": "📚 Study", "callback_data": "cb:mode_study"},
                    {"text": "⬅️ Deck", "callback_data": "cb:deck"},
                ],
            ]
        }

    @staticmethod
    def _pc_health_text() -> str:
        try:
            import psutil
            cpu = psutil.cpu_percent(interval=0.2)
            ram = psutil.virtual_memory()
            disk = psutil.disk_usage("C:/")
            bat = psutil.sensors_battery()
            bat_str = f"{bat.percent}% ({'charging' if bat.power_plugged else 'battery'})" if bat else "N/A"
            return (
                f"PC Health:\n"
                f"- CPU: {cpu:.0f}%\n"
                f"- RAM: {ram.percent:.0f}% ({ram.used // (1024**3)}/{ram.total // (1024**3)} GB)\n"
                f"- Disk C: {disk.percent:.0f}% used\n"
                f"- Battery: {bat_str}"
            )
        except Exception as e:
            return f"PC Health unavailable: {e}"

    @staticmethod
    def _run_workspace_mode(mode: str) -> str:
        try:
            from plugins import workspace_director
            return str(workspace_director.run({"action": "mode", "mode": mode}))
        except Exception as e:
            return f"Mode switch failed: {e}"

    @staticmethod
    def _clipboard_op(op: str, text: str) -> str:
        try:
            import pyperclip
            if op == "set":
                if not text:
                    cur = str(pyperclip.paste() or "").strip()
                    return f"Current clipboard:\n{cur[:1500] or '(empty)'}"
                pyperclip.copy(text)
                return f"Copied to laptop clipboard ({len(text)} chars)."
            cur = str(pyperclip.paste() or "").strip()
            return f"Laptop clipboard:\n{cur[:1500] or '(empty)'}"
        except Exception as e:
            return f"Clipboard error: {e}"

    @staticmethod
    def _panic_mode() -> str:
        try:
            from actions import computer_settings
            computer_settings.mute()
            computer_settings.media_stop()
            computer_settings.show_desktop()
            computer_settings.lock_screen()
            try:
                from plugins import sentry_mode
                sentry_mode.run({"action": "arm"})
            except Exception:
                pass
            return "Ghost/Panic Mode executed: muted, media stopped, desktop minimized, PC locked, Sentry armed."
        except Exception as e:
            return f"Panic Mode partial error: {e}"

    @staticmethod
    def _capture_screen_jpeg() -> bytes:
        import io
        from core import screenview
        img, _mon, _ppu = screenview.capture()
        if img is None:
            return b""
        if getattr(img, "mode", "") != "RGB":
            img = img.convert("RGB")
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=85)
        return buf.getvalue()

    async def _send_apps_deck(self, chat_id: int) -> None:
        def _list():
            try:
                from core import screenview
                wins = screenview.all_windows()
                seen: list[str] = []
                for app, title in wins:
                    name = str(app or title or "").strip()
                    if name and name not in seen and len(name) <= 24:
                        seen.append(name)
                    if len(seen) >= 6:
                        break
                return seen
            except Exception:
                return []
        apps = await asyncio.to_thread(_list)
        if not apps:
            await self._send_text(chat_id, "No foreground apps found.")
            return
        rows = [
            [
                {"text": f"🔍 {a[:18]}", "callback_data": f"cb:focus:{a[:20]}"},
                {"text": f"❌ Close", "callback_data": f"cb:close:{a[:20]}"},
            ]
            for a in apps
        ]
        rows.append([{"text": "⬅️ Deck", "callback_data": "cb:deck"}])
        await self._send_text(chat_id, "Running Apps:", reply_markup={"inline_keyboard": rows})

    async def _watch_screen_task(self, chat_id: int, seconds: int = 15) -> None:
        token = self._token()
        if not token:
            return
        msg_id: int | None = None
        end_at = time.monotonic() + seconds
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as client:
                frame_num = 0
                while time.monotonic() < end_at and self._running:
                    frame_num += 1
                    img_b = await asyncio.to_thread(self._capture_screen_jpeg)
                    if not img_b:
                        await asyncio.sleep(2.0)
                        continue
                    cap = f"Live Screen Watch ({frame_num}) — {time.strftime('%H:%M:%S')}"
                    if msg_id is None:
                        r = await client.post(
                            f"https://api.telegram.org/bot{token}/sendPhoto",
                            data={"chat_id": str(chat_id), "caption": cap},
                            files={"photo": ("watch.jpg", img_b, "image/jpeg")},
                        )
                        body = r.json() if r.is_success else {}
                        msg_id = (body.get("result") or {}).get("message_id")
                    else:
                        await client.post(
                            f"https://api.telegram.org/bot{token}/editMessageMedia",
                            data={
                                "chat_id": str(chat_id),
                                "message_id": str(msg_id),
                                "media": json.dumps({"type": "photo", "media": "attach://photo", "caption": cap}),
                            },
                            files={"photo": ("watch.jpg", img_b, "image/jpeg")},
                        )
                    await asyncio.sleep(2.5)
        except Exception as e:
            self._set_error(f"watch failed: {e}")

    async def _grab_and_beam(self, chat_id: int, query: str) -> None:
        def _find():
            wants_pdf = bool(re.search(r"\bpdf\b", query, re.I))
            clean_q = re.sub(r"\b(pdf|as|to|into|convert|send|me|my|file)\b", " ", query, flags=re.I)
            tokens = [t.lower() for t in clean_q.split() if len(t) > 1]
            from core.user_dirs import user_dirs
            ud = user_dirs()
            roots = [
                Path(ud.get("desktop") or Path.home() / "Desktop") / "JARVIS_Outputs",
                Path(ud.get("desktop") or Path.home() / "Desktop"),
                Path(ud.get("downloads") or Path.home() / "Downloads"),
                Path(ud.get("documents") or Path.home() / "Documents"),
            ]
            best: Path | None = None
            best_score = 0
            for r in roots:
                if not r.is_dir():
                    continue
                for p in r.rglob("*"):
                    if not p.is_file():
                        continue
                    nl = p.name.lower()
                    score = sum(1 for t in tokens if t in nl) if tokens else 1
                    if score > best_score:
                        best_score = score
                        best = p
            if best is None:
                return None, "No matching file found in Desktop, JARVIS_Outputs, Downloads, or Documents."
            if wants_pdf and best.suffix.lower() in (".md", ".txt", ".docx"):
                try:
                    from actions.file_processor import file_processor
                    file_processor({"file_path": str(best), "action": "to_pdf"})
                    pdf_cand = best.with_suffix(".pdf")
                    if not pdf_cand.is_file():
                        pdfs = sorted(best.parent.glob(f"{best.stem}*.pdf"), key=lambda x: x.stat().st_mtime, reverse=True)
                        if pdfs:
                            pdf_cand = pdfs[0]
                    if pdf_cand.is_file():
                        best = pdf_cand
                except Exception:
                    pass
            return str(best), ""
        path_str, err = await asyncio.to_thread(_find)
        if not path_str:
            await self._send_text(chat_id, err)
            return
        ok = await self.send_document(chat_id, path_str, caption=f"Found: {Path(path_str).name}")
        if not ok:
            await self._send_text(chat_id, f"Found {path_str}, but failed to send.")

    async def _handle_macro_cmd(self, chat_id: int, name: str) -> None:
        if not name:
            def _list():
                from plugins import macro_recorder
                d = getattr(macro_recorder, "_MACROS_DIR", None)
                return [p.stem for p in sorted(d.glob("*.json"))] if d and d.is_dir() else []
            names = await asyncio.to_thread(_list)
            if not names:
                await self._send_text(chat_id, "No saved macros yet.")
                return
            rows = [[{"text": f"▶️ Run: {n}", "callback_data": f"cb:macro:{n[:30]}"}] for n in names[:8]]
            await self._send_text(chat_id, "Saved Macros:", reply_markup={"inline_keyboard": rows})
            return
        from plugins import macro_recorder
        res = await asyncio.to_thread(macro_recorder.run, {"action": "replay", "name": name})
        await self._send_text(chat_id, str(res))

    async def _send_tts_voice(self, chat_id: int, text: str) -> None:
        def _synth() -> str:
            import tempfile, shutil, subprocess
            out_ogg = Path(tempfile.gettempdir()) / f"jarvis-tg-{int(time.time())}.ogg"
            out_wav = Path(tempfile.gettempdir()) / f"jarvis-tg-{int(time.time())}.wav"
            try:
                import pyttsx3
                eng = pyttsx3.init()
                eng.save_to_file(text[:800], str(out_wav))
                eng.runAndWait()
                if out_wav.is_file() and shutil.which("ffmpeg"):
                    subprocess.run(
                        ["ffmpeg", "-y", "-i", str(out_wav), "-c:a", "libopus", str(out_ogg)],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
                    )
                    if out_ogg.is_file():
                        return str(out_ogg)
            except Exception:
                pass
            return ""
        ogg_path = await asyncio.to_thread(_synth)
        if ogg_path:
            await self.send_voice(chat_id, ogg_path, caption=text[:200])
            try:
                Path(ogg_path).unlink(missing_ok=True)
            except Exception:
                pass
        else:
            await self._send_text(chat_id, text)

    async def _handle_callback(self, cb: dict) -> None:
        cb_id = str(cb.get("id") or "")
        data = str(cb.get("data") or "")
        msg = cb.get("message") or {}
        chat_id = int((msg.get("chat") or {}).get("id") or 0)
        user_id = int((cb.get("from") or {}).get("id") or 0)
        if not chat_id or (self._authorized_ids() and user_id not in self._authorized_ids() and chat_id not in self._authorized_chat_ids()):
            return
        try:
            await self._api("answerCallbackQuery", callback_query_id=cb_id)
        except Exception:
            pass

        try:
            if data == "cb:deck":
                await self._send_text(chat_id, "MARK LVII Mission Control:", reply_markup=self._deck_markup())
            elif data == "cb:remote":
                await self._send_text(chat_id, "MARK LVII Remote Deck:", reply_markup=self._remote_markup())
            elif data == "cb:screen":
                img_b = await asyncio.to_thread(self._capture_screen_jpeg)
                if img_b:
                    await self.send_photo_bytes(chat_id, img_b, filename="screen.jpg", caption="Live laptop screen.")
                else:
                    await self._send_text(chat_id, "Could not capture screen.")
            elif data == "cb:snap":
                def _snap():
                    try:
                        from actions.screen_processor import _capture_camera
                        img_b, _ = _capture_camera()
                        if img_b:
                            return img_b
                    except Exception:
                        pass
                    from plugins.sentry_mode import _grab_webcam_bytes
                    return _grab_webcam_bytes()
                img_b = await asyncio.to_thread(_snap)
                if img_b:
                    await self.send_photo_bytes(chat_id, img_b, filename="webcam.jpg", caption="Live webcam snapshot.")
                else:
                    await self._send_text(chat_id, "Could not capture webcam (camera may be unavailable or in use).")
            elif data == "cb:health":
                await self._send_text(chat_id, await asyncio.to_thread(self._pc_health_text))
            elif data == "cb:audio_laptop":
                from actions.computer_settings import audio_output_laptop
                _ok, m = await asyncio.to_thread(audio_output_laptop)
                await self._send_text(chat_id, m)
            elif data == "cb:audio_bt":
                from actions.computer_settings import audio_output_bluetooth
                _ok, m = await asyncio.to_thread(audio_output_bluetooth)
                await self._send_text(chat_id, m)
            elif data == "cb:play_pause":
                def _pp():
                    from actions.computer_settings import computer_settings
                    return computer_settings({"action": "media_play_pause"})
                await self._send_text(chat_id, str(await asyncio.to_thread(_pp)))
            elif data in ("cb:vol_up", "cb:vol_down", "cb:mute", "cb:bright_up", "cb:bright_down", "cb:sleep", "cb:media_prev", "cb:media_next"):
                cs_map = {
                    "cb:vol_up": ("volume_up", "10"),
                    "cb:vol_down": ("volume_down", "10"),
                    "cb:mute": ("toggle_mute", None),
                    "cb:bright_up": ("brightness_up", "10"),
                    "cb:bright_down": ("brightness_down", "10"),
                    "cb:sleep": ("sleep_display", None),
                    "cb:media_prev": ("media_previous", None),
                    "cb:media_next": ("media_next", None),
                }
                act, val = cs_map[data]
                def _run_cs():
                    try:
                        import comtypes
                        comtypes.CoInitialize()
                    except Exception:
                        pass
                    from actions.computer_settings import computer_settings
                    p = {"action": act}
                    if val is not None:
                        p["value"] = val
                    return computer_settings(p)
                res_cs = await asyncio.to_thread(_run_cs)
                await self._send_text(chat_id, str(res_cs))
            elif data == "cb:sentry_arm":
                from plugins import sentry_mode
                await self._send_text(chat_id, str(await asyncio.to_thread(sentry_mode.run, {"action": "arm"})))
            elif data == "cb:sentry_speak":
                from actions.computer_settings import audio_output_laptop
                from plugins import sentry_mode
                await asyncio.to_thread(audio_output_laptop)
                await asyncio.to_thread(sentry_mode.run, {"action": "speak", "text": "Who are you? Step away from this laptop."})
                await self._send_text(chat_id, "Spoken warning via laptop speakers.")
            elif data == "cb:sentry_ignore":
                await self._send_text(chat_id, "Sentry alert acknowledged.")
            elif data == "cb:lock":
                from actions import computer_settings
                await asyncio.to_thread(computer_settings.lock_screen)
                await self._send_text(chat_id, "Workstation locked.")
            elif data == "cb:panic":
                await self._send_text(chat_id, await asyncio.to_thread(self._panic_mode))
            elif data == "cb:apps":
                await self._send_apps_deck(chat_id)
            elif data == "cb:watch":
                asyncio.create_task(self._watch_screen_task(chat_id, 15))
            elif data in ("cb:mode_coding", "cb:mode_study"):
                mode = data.split("_", 1)[1]
                await self._send_text(chat_id, await asyncio.to_thread(self._run_workspace_mode, mode))
            elif data.startswith("cb:focus:"):
                app = data.split(":", 2)[2]
                from actions.window_control import window_control
                await self._send_text(chat_id, str(await asyncio.to_thread(window_control, {"action": "focus", "app": app})))
            elif data.startswith("cb:close:"):
                app = data.split(":", 2)[2]
                from actions.window_control import window_control
                await self._send_text(chat_id, str(await asyncio.to_thread(window_control, {"action": "close", "app": app})))
            elif data.startswith("cb:macro:"):
                mname = data.split(":", 2)[2]
                from plugins import macro_recorder
                await self._send_text(chat_id, str(await asyncio.to_thread(macro_recorder.run, {"action": "replay", "name": mname})))
            elif data.startswith("cb:wa_ask:"):
                sender = data.split(":", 2)[2]
                from plugins import whatsapp
                msg = f"🤖 [J.A.R.V.I.S. • Ayush's AI]: Ayush saw your urgent alert — could you share what it's regarding so he can prioritize it?"
                res = await asyncio.to_thread(whatsapp.run, {"action": "send", "recipient": sender, "message": msg, "auto_send": True})
                await self._send_text(chat_id, f"Asked {sender} on WhatsApp: {res}")
            elif data.startswith("cb:wa_call:"):
                sender = data.split(":", 2)[2]
                from plugins import whatsapp
                msg = f"🤖 [J.A.R.V.I.S. • Ayush's AI]: Ayush received your urgent message and will call you back shortly."
                res = await asyncio.to_thread(whatsapp.run, {"action": "send", "recipient": sender, "message": msg, "auto_send": True})
                await self._send_text(chat_id, f"Replied to {sender} on WhatsApp: {res}")
            elif data == "cb:confirm_yes":
                from core.confirm import pending_title, resolve
                if pending_title():
                    resolve(True)
                    await self._send_text(chat_id, "✅ Confirmed and executed.")
                else:
                    await self._send_text(chat_id, "No pending confirmation.")
            elif data == "cb:confirm_no":
                from core.confirm import pending_title, resolve
                if pending_title():
                    resolve(False)
                    await self._send_text(chat_id, "❌ Confirmation cancelled.")
                else:
                    await self._send_text(chat_id, "No pending confirmation.")
            elif data.startswith("cb:kill:"):
                pid = int(data.split(":", 2)[2])
                def _kill():
                    import os, psutil
                    if pid <= 4 or pid == os.getpid():
                        return "Refused to kill protected process."
                    p = psutil.Process(pid)
                    pname = p.name()
                    p.terminate()
                    return f"Terminated {pname} (PID {pid})."
                await self._send_text(chat_id, await asyncio.to_thread(_kill))
        except Exception as e:
            await self._send_text(chat_id, f"Button action failed ({data}): {type(e).__name__}: {e}")

    async def _handle_update(self, update: dict) -> None:
        update_id = int(update.get("update_id") or 0)
        if update_id in self._processed:
            return
        if isinstance(update.get("callback_query"), dict):
            await self._handle_callback(update["callback_query"])
            self._processed.add(update_id)
            self._last_update = max(self._last_update, update_id)
            state = _read_state()
            state["last_update"] = self._last_update
            _write_state(state)
            return
        message = update.get("message") or update.get("edited_message")
        if not isinstance(message, dict):
            self._processed.add(update_id)
            return
        chat = message.get("chat") or {}
        chat_id = int(chat.get("id") or 0)
        user = message.get("from") or {}
        if not chat_id:
            self._processed.add(update_id)
            return
        if not self._is_authorized(message):
            user_id = int(user.get("id") or 0)
            sent = await self.send_text(
                chat_id,
                "Unauthorized Telegram account.\n"
                f"Telegram user ID: {user_id}\n"
                "Add this ID to Authorized Telegram user IDs in MARK LVII.",
            )
            if not sent:
                self._set_error("Received a message but could not reply; verify the bot token and Telegram API connection.")
            else:
                self.log(f"SYS: Rejected unauthorized Telegram user ID {user_id}.")
            self._processed.add(update_id)
            self._last_update = max(self._last_update, update_id)
            state = _read_state()
            state["last_update"] = self._last_update
            state["file_context"] = self._files
            _write_state(state)
            return

        text = str(message.get("text") or message.get("caption") or "").strip()
        self._last_chat_id = chat_id
        self._last_received = time.strftime("%Y-%m-%d %H:%M:%S")
        state = _read_state()
        state["last_chat_id"] = chat_id
        _write_state(state)
        quick_map = {
            "🖥️ Screen": "/screen",
            "🎛️ Deck": "/deck",
            "📊 Health": "/health_quick",
            "📱 Apps": "/apps",
            "🔥 Top": "/top",
            "🔒 Lock": "/lock",
        }
        if text in quick_map:
            text = quick_map[text]
        if text == "/health_quick":
            await self._send_text(chat_id, await asyncio.to_thread(self._pc_health_text))
            self._processed.add(update_id)
            self._last_update = max(self._last_update, update_id)
            return
        if text.startswith("/") and await self._handle_command(message, text):
            self._processed.add(update_id)
            self._last_update = max(self._last_update, update_id)
            state = _read_state()
            state["last_update"] = self._last_update
            state["file_context"] = self._files
            _write_state(state)
            return

        context_files = self.file_context(chat_id)
        meta = {
            "source": "Telegram",
            "chat_id": chat_id,
            "user_id": int(user.get("id") or 0),
            "message_id": int(message.get("message_id") or 0),
            "timestamp": int(message.get("date") or 0),
            "message_type": "text",
            "text": text,
            "files": context_files,
        }

        file_path: Optional[Path] = None
        original_name = ""
        file_id = ""
        if message.get("photo"):
            photos = message["photo"]
            largest = photos[-1] if photos else {}
            file_id = str(largest.get("file_id") or "")
            original_name = f"telegram-photo-{message.get('message_id') or 'image'}.jpg"
            meta["message_type"] = "photo"
        elif message.get("document"):
            doc = message["document"]
            file_id = str(doc.get("file_id") or "")
            original_name = str(doc.get("file_name") or "document")
            meta["message_type"] = "document"
        elif message.get("voice"):
            voice = message["voice"]
            file_id = str(voice.get("file_id") or "")
            original_name = f"telegram-voice-{message.get('message_id') or 'voice'}.ogg"
            meta["message_type"] = "voice"
        elif message.get("audio"):
            audio = message["audio"]
            file_id = str(audio.get("file_id") or "")
            original_name = str(audio.get("file_name") or f"telegram-audio-{message.get('message_id') or 'audio'}.mp3")
            meta["message_type"] = "audio"
        elif message.get("video"):
            video = message["video"]
            file_id = str(video.get("file_id") or "")
            original_name = str(video.get("file_name") or f"telegram-video-{message.get('message_id') or 'video'}.mp4")
            meta["message_type"] = "video"

        if file_id:
            await self._send_text(chat_id, "Received. Downloading and processing it...")
            file_path = await self._download_file(file_id, original_name, chat_id)
            if file_path is not None:
                meta["file_path"] = str(file_path)
                if self.on_file:
                    result = self.on_file(meta)
                    if asyncio.iscoroutine(result):
                        await result
        elif text and self.on_text:
            result = self.on_text(meta, context_files)
            if asyncio.iscoroutine(result):
                await result

        self._processed.add(update_id)
        self._last_update = max(self._last_update, update_id)
        state = _read_state()
        state["last_update"] = self._last_update
        state["file_context"] = self._files
        _write_state(state)

    async def _run(self) -> None:
        backoff = 1.0
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(35.0)) as client:
                self._client = client
                authenticated = False
                while not self._stop_requested:
                    try:
                        if not self.configured():
                            self._set_error("Telegram is disabled or the bot token is missing.")
                            await asyncio.sleep(5)
                            continue
                        if not authenticated:
                            me = await self._api("getMe")
                            username = str((me or {}).get("username") or "")
                            authenticated = True
                            self._clear_error()
                            self.log(f"SYS: Telegram connected as @{username}." if username
                                     else "SYS: Telegram bot authenticated.")
                            await self._sync_bot_commands()
                        params = {
                            "offset": self._last_update + 1,
                            "timeout": 25,
                            "allowed_updates": ["message", "edited_message", "callback_query"],
                        }
                        token = self._token()
                        response = await client.post(
                            f"https://api.telegram.org/bot{token}/getUpdates",
                            json=params,
                        )
                        response.raise_for_status()
                        data = response.json()
                        if not data.get("ok"):
                            raise RuntimeError(str(data.get("description") or "getUpdates failed"))
                        updates = data.get("result") or []
                        backoff = 1.0
                        self._clear_error()
                        for update in updates:
                            await self._handle_update(update)
                        await self._maybe_alert_battery()
                    except asyncio.CancelledError:
                        raise
                    except httpx.HTTPStatusError as e:
                        code = e.response.status_code
                        if code == 409:
                            self._set_error(
                                "HTTP 409 conflict: another process is polling this bot. "
                                "Close other MARK LVII instances or stop the other bot poller."
                            )
                            await asyncio.sleep(30)
                        elif code == 401:
                            self._set_error(
                                "HTTP 401: Telegram rejected the bot token. Copy the current token from @BotFather."
                            )
                            await asyncio.sleep(30)
                        else:
                            self._set_error(f"Telegram returned HTTP {code}.")
                            await asyncio.sleep(backoff)
                            backoff = min(backoff * 2, 30)
                    except Exception as e:
                        self._set_error(f"{type(e).__name__}: {e}")
                        await asyncio.sleep(backoff)
                        backoff = min(backoff * 2, 30)
        except asyncio.CancelledError:
            pass
        finally:
            self._client = None
            self._running = False


_manager: Optional[TelegramRemote] = None


def attach(manager: TelegramRemote) -> TelegramRemote:
    global _manager
    _manager = manager
    return manager


def manager() -> Optional[TelegramRemote]:
    return _manager

