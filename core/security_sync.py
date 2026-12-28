"""
core/security_sync.py — Cross-device security event bridge (Telegram + Android/Portal).

Gracefully fans out lock/unlock/tamper/lockdown notifications to connected
remote channels without ever blocking or raising on the security thread.
"""
from __future__ import annotations

import threading
import time
from typing import Optional


def emit_security_event(event: str, detail: str = "", level: str = "info",
                        jpg_bytes: Optional[bytes] = None) -> None:
    """Broadcast a security event asynchronously to Telegram (and log locally)."""
    ts = time.strftime("%H:%M:%S")
    caption = f"[{level.upper()} {ts}] {event}: {detail}".strip()

    def _dispatch() -> None:
        try:
            from core import telegram
            mgr = telegram.manager()
            if mgr is None:
                return
            status = mgr.status()
            chat_id = status.get("chat_id") or status.get("active_chat_id")
            if not chat_id:
                ids = mgr._authorized_chat_ids()
                if ids:
                    chat_id = next(iter(ids))
            if not chat_id:
                return
            loop = getattr(mgr, "_loop", None)
            if loop and loop.is_running():
                import asyncio
                if jpg_bytes:
                    asyncio.run_coroutine_threadsafe(
                        mgr.send_photo_bytes(
                            int(chat_id),
                            jpg_bytes,
                            filename=f"aura-{event}.jpg",
                            caption=caption,
                            source="security_sync",
                        ),
                        loop,
                    )
                else:
                    asyncio.run_coroutine_threadsafe(
                        mgr._send_text(int(chat_id), caption),
                        loop,
                    )
        except Exception:
            pass

    threading.Thread(target=_dispatch, daemon=True, name="aura-sec-sync").start()
