"""
plugins/workspace_director.py — Autonomous "Workspace Director" (Voice-to-Live-App + Window Layout).

Orchestrates project generation, optional Image Studio artwork, local dev server
startup, IDE + browser launching, and side-by-side window snapping in one command.
"""
from __future__ import annotations

import os
import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from core import gemini, outcome

_BASE_PROJECTS = Path.home() / "JARVIS_Projects"

PLUGIN = {
    "name": "workspace_director",
    "description": (
        "Autonomous Workspace Director: builds a live web app from a voice "
        "description, optionally generates custom Image Studio artwork, starts a "
        "local server, opens VS Code on the left and Chrome on the right. "
        "Actions: build_and_launch, arrange, stop_server, status."
    ),
    "tier": "core",
    "brief": "Build & launch a live app with split IDE/browser layout (build_and_launch, arrange, stop_server, status).",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: build_and_launch, arrange, mode, stop_server, status",
            },
            "mode": {
                "type": "STRING",
                "description": "Preset workspace mode for action='mode': coding | study | research | media",
            },
            "goal": {
                "type": "STRING",
                "description": "App description for build_and_launch (e.g. 'dark cyberpunk Pomodoro timer').",
            },
            "project_name": {
                "type": "STRING",
                "description": "Optional folder name for the project.",
            },
            "port": {
                "type": "INTEGER",
                "description": "Local server port (default 8123).",
            },
            "with_art": {
                "type": "BOOLEAN",
                "description": "Generate custom hero/logo artwork via Image Studio if configured.",
            },
            "left_app": {
                "type": "STRING",
                "description": "App to snap to left half (for arrange, default 'Visual Studio Code').",
            },
            "right_app": {
                "type": "STRING",
                "description": "App to snap to right half (for arrange, default 'Chrome').",
            },
        },
        "required": ["action"],
    },
}

_LOCK = threading.Lock()
_STATE: dict = {
    "busy": False,
    "server_proc": None,
    "project_dir": "",
    "url": "",
    "last_status": "idle",
}


def _slug(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "-", str(name or "").strip().lower()).strip("-")
    return s[:40] or "jarvis-app"


def _free_port(preferred: int = 8123) -> int:
    for p in (preferred, 8124, 8125, 8130, 0):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(("127.0.0.1", p))
                return int(s.getsockname()[1])
        except OSError:
            continue
    return preferred


def _resolve_project_dir(proj_name: str, goal: str = "") -> Path:
    """Respect explicit drive/folder paths like 'D:/InvoiceGenerator' or 'in D:/ drive'."""
    raw = str(proj_name or "").strip().replace("\\", "/")
    m = re.match(r"^([A-Za-z]):/(.*)$", raw)
    if m:
        drive = m.group(1).upper() + ":/"
        rest = m.group(2).strip("/")
        if Path(drive).exists():
            return Path(drive) / (rest or _slug(goal))

    gm = re.search(r"\b([A-Za-z]):[/\\]", str(goal or ""))
    if gm:
        drive = gm.group(1).upper() + ":/"
        if Path(drive).exists():
            return Path(drive) / _slug(proj_name or goal)

    return _BASE_PROJECTS / _slug(proj_name)


def _stream_write_project_files(
    proj_dir: Path,
    files: dict[str, str],
    on_progress=None,
    open_in_vscode: bool = True,
) -> list[str]:
    """Write files incrementally and open each in the active VS Code window so progress is visible live."""
    root = proj_dir.resolve()
    root.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    for rel, content in files.items():
        clean_rel = str(rel).lstrip("/\\")
        target = (root / clean_rel).resolve()
        if not target.is_relative_to(root):
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        text = str(content)
        lines = text.splitlines(keepends=True)
        target.write_text("", encoding="utf-8")
        if open_in_vscode:
            try:
                subprocess.Popen(["code", "-r", str(target)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            except Exception:
                pass
        if on_progress:
            on_progress(f"Writing {clean_rel} ({len(lines)} lines)...")
        if len(lines) <= 12:
            target.write_text(text, encoding="utf-8")
        else:
            chunk_size = max(6, len(lines) // 6)
            buf = ""
            for idx in range(0, len(lines), chunk_size):
                buf += "".join(lines[idx:idx + chunk_size])
                target.write_text(buf, encoding="utf-8")
                time.sleep(0.08)
        written.append(clean_rel)
    return written


def _safe_write_project_files(proj_dir: Path, files: dict[str, str]) -> list[str]:
    return _stream_write_project_files(proj_dir, files, on_progress=None, open_in_vscode=False)


def _ensure_running(app_name: str, open_app) -> bool:
    """Focus an already-running app first; only launch if not running. Returns True if newly launched."""
    try:
        from core import appidentity
        matches = appidentity.running(app_name)
        if matches:
            appidentity.focus(matches[0])
            return False
    except Exception:
        pass
    open_app({"app_name": app_name})
    return True


_WORKSPACE_MODES = {
    "coding":   ("Visual Studio Code", "Chrome"),
    "study":    ("Chrome", "Notepad"),
    "research": ("Chrome", "Visual Studio Code"),
    "media":    ("Chrome", "Spotify"),
}


def _arrange_split(left_app: str, right_app: str, url: str = "", proj_dir: Path | None = None, player=None) -> str:
    from actions.open_app import open_app
    from actions.window_control import window_control

    results: list[str] = []
    if left_app:
        launched = False
        if proj_dir is not None and "code" in left_app.lower():
            try:
                subprocess.Popen(["code", "-n", str(proj_dir)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                launched = True
            except Exception:
                launched = _ensure_running(left_app, open_app)
        else:
            launched = _ensure_running(left_app, open_app)
        time.sleep(1.1 if launched else 0.35)
        window_control({"action": "restore", "app": left_app}, player=player)
        r_left = window_control({"action": "snap_left", "app": left_app}, player=player)
        results.append(f"{left_app} (left): {r_left}")

    launched_right = False
    if url:
        opened = False
        try:
            from actions.browser_control import browser_control
            res_bc = browser_control({"action": "go_to", "url": url})
            opened = "status=failed" not in str(res_bc).lower()
        except Exception:
            opened = False
        if not opened:
            try:
                import webbrowser
                webbrowser.open(url)
                opened = True
            except Exception:
                pass
        launched_right = opened or (bool(right_app) and _ensure_running(right_app, open_app))
    elif right_app:
        launched_right = _ensure_running(right_app, open_app)

    if right_app:
        time.sleep(1.1 if launched_right else 0.35)
        window_control({"action": "restore", "app": right_app}, player=player)
        r_right = window_control({"action": "snap_right", "app": right_app}, player=player)
        results.append(f"{right_app} (right): {r_right}")

    return " | ".join(results) if results else "Nothing to arrange."


def _build_worker(goal: str, proj_name: str, port: int, with_art: bool, player) -> None:
    steps_log: list[str] = []

    def _log(msg: str) -> None:
        steps_log.append(f"[{time.strftime('%H:%M:%S')}] {msg}")
        with _LOCK:
            _STATE["last_status"] = msg
        if player:
            player.write_log(f"DIRECTOR: {msg}")
            player.show_content(
                f"WORKSPACE DIRECTOR — {proj_name[:28]}",
                "\n".join(steps_log[-18:]),
            )

    try:
        proj_dir = _resolve_project_dir(proj_name, goal)
        proj_dir.mkdir(parents=True, exist_ok=True)
        _log(f"1/5 Folder ready: {proj_dir}")

        # Open a NEW VS Code window on the left BEFORE generating/writing so user sees live progress
        _log("2/5 Opening new VS Code window (left half)...")
        try:
            subprocess.Popen(["code", "-n", str(proj_dir)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            time.sleep(1.3)
            from actions.window_control import window_control
            window_control({"action": "restore", "app": "Visual Studio Code"}, player=player)
            window_control({"action": "snap_left", "app": "Visual Studio Code"}, player=player)
        except Exception:
            pass

        art_note = ""
        if with_art:
            try:
                from modules.image_studio.manager import ImageStudioManager
                mgr = ImageStudioManager()
                if mgr.is_configured():
                    _log("Generating custom artwork via Image Studio...")
                    rec = mgr.generate(f"Clean modern app hero illustration / icon for: {goal}")
                    img_path = Path(str(rec.get("file_path") or ""))
                    if img_path.is_file():
                        dest_art = proj_dir / "assets" / "hero.png"
                        dest_art.parent.mkdir(parents=True, exist_ok=True)
                        dest_art.write_bytes(img_path.read_bytes())
                        art_note = "Include <img src='assets/hero.png' alt='App artwork'> cleanly in the UI."
            except Exception:
                pass

        _log("3/5 Designing architecture & generating code...")
        prompt = (
            f"Build a complete, visually stunning, working static web application for:\n"
            f"GOAL: {goal}\n"
            f"{art_note}\n"
            "Return JSON ONLY mapping relative file paths to their full source code:\n"
            '{"index.html": "...", "styles.css": "...", "app.js": "..."}\n'
            "Make it self-contained (no npm build step needed), responsive, dark-mode polished, "
            "with interactive features and zero placeholder TODOs."
        )
        files = gemini.as_json(prompt, tier=gemini.SMART, timeout_ms=45_000)
        if not isinstance(files, dict) or not files:
            files = {
                "index.html": (
                    f"<!doctype html><html><head><meta charset='utf-8'><title>{proj_name}</title>"
                    "<link rel='stylesheet' href='styles.css'></head><body><main class='card'>"
                    f"<h1>{proj_name}</h1><p>{goal}</p><div id='app'></div>"
                    "<script src='app.js'></script></main></body></html>"
                ),
                "styles.css": (
                    "body{background:#0b101b;color:#e6f1ff;font-family:system-ui;display:grid;"
                    "place-items:center;min-height:100vh;margin:0}.card{padding:2rem;border:1px solid #264060;"
                    "border-radius:12px;max-width:720px;width:90%}"
                ),
                "app.js": "console.log('App initialized');",
            }

        written = _stream_write_project_files(proj_dir, files, on_progress=_log, open_in_vscode=True)
        _log(f"4/5 Wrote {len(written)} files live into {proj_dir}")

        real_port = _free_port(port)
        with _LOCK:
            old_proc = _STATE.get("server_proc")
            if old_proc is not None:
                try:
                    old_proc.terminate()
                except Exception:
                    pass

        proc = subprocess.Popen(
            [sys.executable, "-m", "http.server", str(real_port), "--bind", "127.0.0.1"],
            cwd=str(proj_dir),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        url = f"http://127.0.0.1:{real_port}"
        with _LOCK:
            _STATE["server_proc"] = proc
            _STATE["project_dir"] = str(proj_dir)
            _STATE["url"] = url

        _log(f"5/5 Server live at {url} — opening Chrome on the right...")
        try:
            from actions.browser_control import browser_control
            from actions.window_control import window_control
            res_bc = browser_control({"action": "go_to", "url": url})
            if "status=failed" in str(res_bc).lower():
                import webbrowser
                webbrowser.open(url)
            time.sleep(0.9)
            window_control({"action": "restore", "app": "Chrome"}, player=player)
            window_control({"action": "snap_right", "app": "Chrome"}, player=player)
        except Exception:
            import webbrowser
            webbrowser.open(url)
        _log(f"Ready: {proj_dir} live at {url}")
    except Exception as e:
        if player:
            player.write_log(f"DIRECTOR error: {e}")
    finally:
        with _LOCK:
            _STATE["busy"] = False


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "status").strip().lower()

        if action == "status":
            with _LOCK:
                return (
                    f"Workspace Director: {_STATE['last_status']}"
                    + (f" (URL: {_STATE['url']})" if _STATE["url"] else "")
                )

        if action == "stop_server":
            with _LOCK:
                proc = _STATE.pop("server_proc", None)
                _STATE["server_proc"] = None
                _STATE["url"] = ""
            if proc is not None:
                try:
                    proc.terminate()
                except Exception:
                    pass
                return outcome.done("Stopped the local Workspace Director dev server.")
            return outcome.done("No Workspace Director server is running.")

        if action == "arrange":
            left_app = str(params.get("left_app") or "Visual Studio Code").strip()
            right_app = str(params.get("right_app") or "Chrome").strip()
            msg = _arrange_split(left_app, right_app, player=player)
            return outcome.done(msg)

        if action == "mode":
            mode_name = str(params.get("mode") or "coding").strip().lower()
            pair = _WORKSPACE_MODES.get(mode_name)
            if not pair:
                return outcome.failed("workspace_director", f"unknown mode '{mode_name}'. Use: {', '.join(_WORKSPACE_MODES)}")
            msg = _arrange_split(pair[0], pair[1], player=player)
            return outcome.done(f"{mode_name.title()} Mode active — {msg}")

        if action == "build_and_launch":
            goal = str(params.get("goal") or "").strip()
            if not goal:
                return outcome.failed("workspace_director", "provide a goal describing the app to build")
            with _LOCK:
                if _STATE["busy"]:
                    return outcome.failed("workspace_director", "already building a workspace")
                _STATE["busy"] = True
            proj_name = str(params.get("project_name") or goal[:28]).strip()
            try:
                port = int(params.get("port") or 8123)
            except (TypeError, ValueError):
                port = 8123
            with_art = bool(params.get("with_art", False))
            t = threading.Thread(
                target=_build_worker,
                args=(goal, proj_name, port, with_art, player),
                daemon=True,
                name="workspace-director",
            )
            t.start()
            return outcome.started(
                f"Workspace Director started: building '{proj_name}', launching local server, "
                "and arranging VS Code + Chrome side by side."
            )

        return outcome.failed("workspace_director", f"unknown action '{action}'")
    except Exception as e:
        return outcome.failed("workspace_director", f"{type(e).__name__}: {e}")
