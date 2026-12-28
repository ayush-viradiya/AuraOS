"""
plugins/telegram_beam.py — Remote File Beam & Live Screen Mirror to Telegram.

Beams any local file, the latest file copied in File Explorer (via
laptop_rewind), or a live screenshot of your laptop screen directly to your
connected Telegram chat.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

from core import outcome

PLUGIN = {
    "name": "telegram_beam",
    "description": (
        "Beam a local file, the file you just copied/attached, or a live "
        "screenshot of your laptop screen straight to your Telegram chat. "
        "Actions: screen, file."
    ),
    "tier": "extra",
    "brief": "Beam a file or live laptop screenshot to Telegram (screen, file).",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: screen, file",
            },
            "receiver": {
                "type": "STRING",
                "description": "Authorized numeric Telegram chat ID when multiple destinations exist.",
            },
            "file_path": {
                "type": "STRING",
                "description": "Optional file path for action='file' (defaults to attached or recently copied file).",
            },
        },
        "required": ["action"],
    },
}


def _resolve_chat_and_loop(receiver=""):
    from core import telegram
    mgr = telegram.manager()
    if mgr is None:
        return None, None, None, "Telegram remote manager is not running"
    try:
        chat_id = mgr.resolve_tool_chat(receiver)
    except ValueError as exc:
        return None, None, None, str(exc)
    loop = getattr(mgr, "_loop", None)
    if not loop or not loop.is_running():
        return None, None, None, "Telegram event loop is not running"
    return mgr, int(chat_id), loop, ""


def _latest_copied_file() -> str:
    try:
        from plugins import laptop_rewind
        rows = laptop_rewind._query_timeline("file_copy", minutes_ago=60 * 24, limit=5)
        for r in rows:
            snip = str(r.get("snippet") or "")
            if "Copied file(s):" in snip:
                cand = snip.split("Copied file(s):", 1)[1].split("|")[0].strip()
                if Path(cand).is_file():
                    return cand
    except Exception:
        pass
    return ""


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "screen").strip().lower()

        mgr, chat_id, loop, err = _resolve_chat_and_loop(params.get("receiver"))
        if err:
            return outcome.failed("telegram_beam", err)

        if action == "screen":
            from actions.screen_processor import _capture_screen
            img_b, _mime = _capture_screen()
            fut = asyncio.run_coroutine_threadsafe(
                mgr.send_photo_bytes(chat_id, img_b, filename="laptop-screen.jpg", caption="Live laptop screen mirror."),
                loop,
            )
            ok = bool(fut.result(timeout=15.0))
            return outcome.done("Beamed live laptop screen to Telegram.") if ok else outcome.failed("telegram_beam", "failed to upload screenshot")

        if action == "file":
            fpath = str(params.get("file_path") or "").strip().strip('"')
            if not fpath and player is not None:
                cur = getattr(player, "current_file", None)
                if cur and Path(cur).is_file():
                    fpath = str(cur)
            if not fpath:
                fpath = _latest_copied_file()
            if not fpath or not Path(fpath).is_file():
                return outcome.failed("telegram_beam", "no valid file path found to beam")
            fut = asyncio.run_coroutine_threadsafe(
                mgr.send_document(chat_id, fpath, caption=f"Beamed: {Path(fpath).name}"),
                loop,
            )
            ok = bool(fut.result(timeout=20.0))
            return (
                outcome.done(f"Beamed '{Path(fpath).name}' to Telegram.")
                if ok else outcome.failed("telegram_beam", f"failed to upload '{Path(fpath).name}'")
            )

        return outcome.failed("telegram_beam", f"unknown action '{action}'")
    except TimeoutError:
        return outcome.unverified("telegram_beam", "Upload is still pending. Check before retrying.")
    except Exception as e:
        return outcome.failed("telegram_beam", f"{type(e).__name__}: {e}")
