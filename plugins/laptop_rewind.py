"""
plugins/laptop_rewind.py — "Rewind My Laptop" Local Context Time-Machine.

Records a lightweight, 100% local timeline of:
- Active foreground windows & File Explorer folder paths
- Copied text snippets (filtering out likely secrets/tokens)
- Copied files (Windows CF_HDROP) & pasted file destinations
so you can ask "what did I copy from File Explorer and where did I paste it?"
or "what was I looking at 20 minutes ago?".
"""
from __future__ import annotations

import hashlib
import re
import sqlite3
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urlparse

from core import outcome, redaction, screenview

_BASE_DIR = Path(__file__).resolve().parent.parent
_DB_PATH = _BASE_DIR / "memory" / "rewind_timeline.sqlite3"
_MAX_ROWS = 1500
_POLL_S = 2.5

PLUGIN = {
    "name": "laptop_rewind",
    "description": (
        "Local 'Rewind My Laptop' time-machine that remembers your recent active "
        "windows, File Explorer folders, copied text, copied files, and where "
        "you pasted them. Actions: start, stop, search, recent, status, clear."
    ),
    "tier": "core",
    "brief": "Recall recent apps, File Explorer file copies/pastes, and clipboard history.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: start, stop, search, recent, status, clear",
            },
            "query": {
                "type": "STRING",
                "description": "Keyword, filename, folder, app name, or topic (for action='search').",
            },
            "minutes_ago": {
                "type": "INTEGER",
                "description": "Optional time window in minutes to look back (default 1440 = 24h).",
            },
        },
        "required": ["action"],
    },
}

_LOCK = threading.Lock()
_STATE: dict = {
    "running": False,
    "stop_event": None,
    "thread": None,
}


def _connect() -> sqlite3.Connection:
    _DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(_DB_PATH), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS timeline (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts REAL NOT NULL,
            when_str TEXT NOT NULL,
            kind TEXT NOT NULL,
            app TEXT NOT NULL,
            title TEXT NOT NULL,
            snippet TEXT NOT NULL,
            digest TEXT NOT NULL
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_timeline_ts ON timeline(ts DESC)")
    return conn


def _record_entry(kind: str, app: str, title: str, snippet: str, digest: str) -> None:
    now = time.time()
    when_str = datetime.fromtimestamp(now).strftime("%Y-%m-%d %H:%M:%S")
    with _LOCK:
        with _connect() as conn:
            conn.execute(
                "INSERT INTO timeline (ts, when_str, kind, app, title, snippet, digest) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (now, when_str, kind, app[:120], title[:240], snippet[:1500], digest),
            )
            conn.execute(
                "DELETE FROM timeline WHERE id NOT IN "
                "(SELECT id FROM timeline ORDER BY ts DESC LIMIT ?)",
                (_MAX_ROWS,),
            )


def _read_clipboard_safe() -> str:
    try:
        import pyperclip
        from core import redaction
        txt = str(pyperclip.paste() or "").strip()
        if not txt or len(txt) < 4 or redaction.contains_secret(txt):
            return ""
        return txt[:1500]
    except Exception:
        return ""


def _read_clipboard_files() -> list[str]:
    """Return copied file paths from Windows CF_HDROP clipboard, if any."""
    if sys.platform != "win32":
        return []
    try:
        import win32clipboard
        if not win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_HDROP):
            return []
        win32clipboard.OpenClipboard()
        try:
            data = win32clipboard.GetClipboardData(win32clipboard.CF_HDROP)
            if isinstance(data, (tuple, list)):
                return [str(p) for p in data if p]
        finally:
            win32clipboard.CloseClipboard()
    except Exception:
        pass
    return []


def _foreground_window_info() -> tuple[int, str, str]:
    """Fast (hwnd, app_name, window_title) lookup."""
    if sys.platform == "win32":
        try:
            import ctypes
            import psutil
            user32 = ctypes.WinDLL("user32")
            hwnd = int(user32.GetForegroundWindow() or 0)
            if hwnd:
                buf = ctypes.create_unicode_buffer(512)
                user32.GetWindowTextW(hwnd, buf, 512)
                title = buf.value.strip()
                pid = ctypes.c_ulong(0)
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                app = ""
                if pid.value:
                    try:
                        app = psutil.Process(int(pid.value)).name()
                    except Exception:
                        pass
                return hwnd, app, title
        except Exception:
            pass
    try:
        view = screenview.look(budget_s=0.3, allow_ocr=False)
        return 0, str(getattr(view, "app", "") or "").strip(), str(getattr(view, "window_title", "") or "").strip()
    except Exception:
        return 0, "", ""


def _explorer_folder_for_hwnd(hwnd: int) -> str:
    """Resolve the full folder path of an open Windows File Explorer window."""
    if sys.platform != "win32" or not hwnd:
        return ""
    try:
        import pythoncom
        import win32com.client
        pythoncom.CoInitialize()
        try:
            shell = win32com.client.Dispatch("Shell.Application")
            for win in shell.Windows():
                try:
                    if int(win.HWND) == int(hwnd):
                        url = str(win.LocationURL or "")
                        if url.lower().startswith("file:///"):
                            parsed = urlparse(url)
                            path = unquote(parsed.path or "")
                            if len(path) >= 3 and path[0] == "/" and path[2] == ":":
                                path = path[1:]
                            return str(Path(path))
                except Exception:
                    continue
        finally:
            pythoncom.CoUninitialize()
    except Exception:
        pass
    return ""


def _detect_pastes(
    copied_files: list[tuple[Path, float]],
    folder_path: str,
    seen_pastes: set[str],
    now: float | None = None,
) -> list[tuple[Path, Path]]:
    """Check if any recently copied file now exists in `folder_path`."""
    if not folder_path or not copied_files:
        return []
    dest_dir = Path(folder_path)
    if not dest_dir.is_dir():
        return []
    cur = time.time() if now is None else now
    found: list[tuple[Path, Path]] = []
    for src, copied_at in copied_files:
        if (cur - copied_at) > 600.0:
            continue
        candidate = dest_dir / src.name
        try:
            if candidate.resolve() == src.resolve():
                continue
        except Exception:
            if str(candidate) == str(src):
                continue
        if candidate.exists():
            key = hashlib.blake2b(f"{src}->{candidate}".encode("utf-8", "replace"), digest_size=10).hexdigest()
            if key not in seen_pastes:
                seen_pastes.add(key)
                found.append((src, candidate))
                _record_entry(
                    "file_paste",
                    "File Explorer",
                    str(dest_dir),
                    f"Pasted '{src.name}' from '{src.parent}' into '{dest_dir}'",
                    key,
                )
    return found


def _scan_user_dirs(since_ts: float, seen_files: dict[str, float]) -> float:
    """Record newly created/modified files in Desktop, Downloads, and Documents."""
    newest = since_ts
    try:
        from core.user_dirs import user_dirs
        dirs = [user_dirs().get(k) for k in ("desktop", "downloads", "documents")]
    except Exception:
        home = Path.home()
        dirs = [home / "Desktop", home / "Downloads", home / "Documents"]

    for d in dirs:
        if not d or not Path(d).is_dir():
            continue
        try:
            for p in Path(d).iterdir():
                if p.name.startswith(".") or p.name.startswith("~$"):
                    continue
                try:
                    st = p.stat()
                except OSError:
                    continue
                mtime = max(st.st_mtime, st.st_ctime)
                if mtime <= since_ts:
                    continue
                key = str(p)
                if seen_files.get(key, 0.0) >= mtime:
                    continue
                seen_files[key] = mtime
                if mtime > newest:
                    newest = mtime
                dig = hashlib.blake2b(f"{key}|{mtime:.1f}".encode("utf-8", "replace"), digest_size=10).hexdigest()
                _record_entry("file_event", "File System", str(p.parent), f"Saved/modified: {p}", dig)
        except Exception:
            continue
    return newest


def _rewind_loop(stop_event: threading.Event) -> None:
    last_win_digest = ""
    last_clip_digest = ""
    last_files_digest = ""
    recent_copied_files: list[tuple[Path, float]] = []
    seen_pastes: set[str] = set()
    recent_explorer_dirs: dict[str, float] = {}
    last_fs_scan = 0.0
    fs_since = time.time()
    seen_fs: dict[str, float] = {}

    try:
        while not stop_event.is_set():
            now = time.time()
            hwnd, app, title = _foreground_window_info()
            explorer_dir = ""
            if app.lower() == "explorer.exe" and hwnd:
                explorer_dir = _explorer_folder_for_hwnd(hwnd)
                if explorer_dir:
                    recent_explorer_dirs[explorer_dir] = now

            if app or title or explorer_dir:
                shown_title = explorer_dir or title or app
                wd = hashlib.blake2b(f"{app}|{shown_title}".encode("utf-8", "replace"), digest_size=10).hexdigest()
                if wd != last_win_digest:
                    last_win_digest = wd
                    _record_entry("window", app or "unknown", shown_title, "", wd)

            files = _read_clipboard_files()
            if files:
                joined = " | ".join(files)
                fd = hashlib.blake2b(joined.encode("utf-8", "replace"), digest_size=10).hexdigest()
                if fd != last_files_digest:
                    last_files_digest = fd
                    for p in files:
                        recent_copied_files.append((Path(p), now))
                    recent_copied_files = recent_copied_files[-12:]
                    _record_entry(
                        "file_copy",
                        "File Explorer",
                        str(Path(files[0]).parent),
                        f"Copied file(s): {joined}",
                        fd,
                    )
            else:
                clip = _read_clipboard_safe()
                if clip:
                    cd = hashlib.blake2b(clip.encode("utf-8", "replace"), digest_size=10).hexdigest()
                    if cd != last_clip_digest:
                        last_clip_digest = cd
                        _record_entry("clipboard", "clipboard", "Copied text", clip, cd)

            # Check active and recently visited Explorer folders for pasted copies
            if explorer_dir:
                _detect_pastes(recent_copied_files, explorer_dir, seen_pastes, now=now)
            for d, ts in list(recent_explorer_dirs.items()):
                if (now - ts) > 180.0:
                    recent_explorer_dirs.pop(d, None)
                elif d != explorer_dir:
                    _detect_pastes(recent_copied_files, d, seen_pastes, now=now)

            if (now - last_fs_scan) >= 6.0:
                last_fs_scan = now
                fs_since = _scan_user_dirs(fs_since, seen_fs)

            if stop_event.wait(_POLL_S):
                break
    finally:
        with _LOCK:
            if _STATE.get("stop_event") is stop_event:
                _STATE["running"] = False
                _STATE["stop_event"] = None
                _STATE["thread"] = None


_STOP_WORDS = {"what", "did", "where", "when", "who", "how", "the", "this", "that", "from", "into", "with", "and", "for", "was", "were"}


def _query_timeline(query: str = "", minutes_ago: int = 1440, limit: int = 15) -> list[dict]:
    cutoff = time.time() - max(1, int(minutes_ago)) * 60
    raw_words = [w for w in query.strip().split() if w]
    words = [w for w in raw_words if w.lower() not in _STOP_WORDS] or raw_words
    with _LOCK:
        with _connect() as conn:
            if words:
                # Match rows containing any keyword (ordered newest first) so multi-word
                # natural questions like "file explorer copy paste" find file_copy/file_paste.
                clauses = " OR ".join(
                    "(app LIKE ? OR title LIKE ? OR snippet LIKE ? OR kind LIKE ?)"
                    for _ in words
                )
                params: list = [cutoff]
                for w in words:
                    pat = f"%{w}%"
                    params.extend([pat, pat, pat, pat])
                params.append(limit)
                rows = conn.execute(
                    f"SELECT when_str, kind, app, title, snippet FROM timeline "
                    f"WHERE ts >= ? AND ({clauses}) ORDER BY ts DESC LIMIT ?",
                    params,
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT when_str, kind, app, title, snippet FROM timeline "
                    "WHERE ts >= ? ORDER BY ts DESC LIMIT ?",
                    (cutoff, limit),
                ).fetchall()
    return [dict(r) for r in rows]


def _format_rows(rows: list[dict]) -> str:
    if not rows:
        return "No matching activity found in your local Rewind timeline."
    lines = []
    for r in rows:
        head = f"[{r['when_str']}] ({r['kind']}) {r['app']}"
        if r["title"] and r["title"] != r["app"]:
            head += f" — {r['title']}"
        if r["snippet"]:
            snip = " ".join(r["snippet"].split())[:220]
            head += f": {snip}"
        lines.append(head)
    return "\n".join(lines)


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "status").strip().lower()

        if action == "status":
            with _LOCK:
                running = _STATE["running"]
            count = len(_query_timeline("", minutes_ago=60 * 24 * 7, limit=_MAX_ROWS))
            return f"Laptop Rewind is {'recording' if running else 'stopped'} ({count} local entries stored)."

        if action == "start":
            with _LOCK:
                old = _STATE.get("stop_event")
                if old is not None:
                    old.set()
                ev = threading.Event()
                t = threading.Thread(target=_rewind_loop, args=(ev,), daemon=True, name="laptop-rewind")
                _STATE.update({"running": True, "stop_event": ev, "thread": t})
            t.start()
            return outcome.started(
                "Laptop Rewind started—recording active windows, File Explorer paths, "
                "copied text, and file copy/paste actions locally."
            )

        if action == "stop":
            with _LOCK:
                ev = _STATE.get("stop_event")
                _STATE["running"] = False
                _STATE["stop_event"] = None
            if ev is not None:
                ev.set()
            return outcome.done("Laptop Rewind stopped.")

        if action == "clear":
            with _LOCK:
                with _connect() as conn:
                    conn.execute("DELETE FROM timeline")
            return outcome.done("Cleared all local Laptop Rewind history.")

        try:
            mins = int(params.get("minutes_ago") or 1440)
        except (TypeError, ValueError):
            mins = 1440

        if action == "recent":
            rows = _query_timeline("", minutes_ago=mins, limit=12)
            return outcome.done(_format_rows(rows))

        if action == "recap":
            from core import session_compress
            rows = _query_timeline("", minutes_ago=mins if mins else 120, limit=40)
            turns = [
                {"role": str(r.get("app") or "app"), "text": redaction.redact(str(r.get("title") or ""))}
                for r in rows
            ]
            if not turns:
                return outcome.done("No recent timeline activity to recap.")
            compressed = session_compress.rule_based_precompress(turns)
            recap = "\n".join(f"- {t['role']}: {t['text']}" for t in compressed)
            if player:
                try:
                    player.show_content(f"Activity Recap (last {mins or 120}m)", recap)
                except Exception:
                    pass
            return outcome.done(recap[:1200])

        if action == "search":
            q = str(params.get("query") or "").strip()
            rows = _query_timeline(q, minutes_ago=mins, limit=12)
            return outcome.done(_format_rows(rows))

        return outcome.failed("laptop_rewind", f"unknown action '{action}'")
    except Exception as e:
        return outcome.failed("laptop_rewind", f"{type(e).__name__}: {e}")
