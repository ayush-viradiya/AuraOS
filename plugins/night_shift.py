"""
plugins/night_shift.py — "Night-Shift Autopilot" Overnight Organizer & Briefing Engine.

Runs a safe, undoable overnight routine:
1. Summarizes today's work from Laptop Rewind & Self-Healer health scan
2. Safely sorts loose top-level files in Downloads into categorized folders (with Undo!)
3. Writes a structured Morning Report in reports/night-shift-YYYY-MM-DD.md
4. Displays the report on the HUD (and notifies Telegram if connected)
"""
from __future__ import annotations

import shutil
import threading
import time
from datetime import datetime
from pathlib import Path

from core import gemini, outcome
from core.undo import push_undo

_BASE_DIR = Path(__file__).resolve().parent.parent
_REPORTS_DIR = _BASE_DIR / "reports"

_FILE_GROUPS: dict[str, set[str]] = {
    "Images": {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".bmp", ".ico"},
    "Documents": {".pdf", ".docx", ".doc", ".txt", ".md", ".xlsx", ".csv", ".pptx", ".rtf"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
    "Installers": {".exe", ".msi", ".msix", ".dmg", ".deb", ".appimage"},
    "Media": {".mp4", ".mkv", ".mov", ".avi", ".mp3", ".wav", ".flac", ".m4a"},
    "Code": {".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".css", ".json", ".sql", ".sh", ".ps1"},
}
_SKIP_EXTS = {".tmp", ".part", ".crdownload", ".download", ".ini", ".lnk"}

PLUGIN = {
    "name": "night_shift",
    "description": (
        "Night-Shift Autopilot & Daily Routine: reviews today's laptop activity and system health, "
        "safely organizes loose Downloads into categorized folders (undoable), generates a morning "
        "briefing report, smart_rename generic Screenshot/IMG/document files, or launches a full "
        "morning_routine / study_routine (weather, top news, reminders, and workspace mode). "
        "Actions: start, report, status, smart_rename, morning_routine, study_routine."
    ),
    "tier": "extra",
    "brief": "Run overnight cleanup, smart rename, morning briefing, or study routine.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: start, report, status, smart_rename, morning_routine, study_routine",
            },
            "organize_downloads": {
                "type": "BOOLEAN",
                "description": "Sort loose top-level files in Downloads into subfolders (default true).",
            },
            "workspace_mode": {
                "type": "STRING",
                "description": "Optional workspace_director mode to launch ('coding', 'study', 'research').",
            },
        },
        "required": ["action"],
    },
}

_LOCK = threading.Lock()
_STATE: dict = {
    "running": False,
    "last_report": "",
    "last_summary": "",
}


def _organize_folder(folder: Path) -> list[tuple[Path, Path]]:
    """Move loose top-level files into category subfolders without overwriting."""
    if not folder.is_dir():
        return []
    moved: list[tuple[Path, Path]] = []
    for item in list(folder.iterdir()):
        if not item.is_file():
            continue
        ext = item.suffix.lower()
        if ext in _SKIP_EXTS or item.name.startswith("."):
            continue
        cat = next((k for k, exts in _FILE_GROUPS.items() if ext in exts), None)
        if not cat:
            continue
        dest_dir = folder / cat
        dest_dir.mkdir(exist_ok=True)
        dest = dest_dir / item.name
        if dest.exists():
            continue
        try:
            shutil.move(str(item), str(dest))
            moved.append((item, dest))
            push_undo(
                f"Night-Shift move {item.name} → {cat}/",
                lambda s=item, d=dest: (shutil.move(str(d), str(s)) and "") or f"Restored {s.name}",
            )
        except Exception:
            continue
    return moved


def _night_shift_worker(organize_downloads: bool, player) -> None:
    try:
        moved_count = 0
        moved_preview: list[str] = []
        if organize_downloads:
            dl = Path.home() / "Downloads"
            moved = _organize_folder(dl)
            moved_count = len(moved)
            moved_preview = [f"- `{s.name}` → `{d.parent.name}/`" for s, d in moved[:12]]

        rewind_summary = ""
        try:
            from plugins import laptop_rewind
            rows = laptop_rewind._query_timeline("", minutes_ago=60 * 16, limit=20)
            rewind_summary = laptop_rewind._format_rows(rows)
        except Exception:
            rewind_summary = "No timeline data."

        health_summary = ""
        try:
            from plugins import self_healer
            health_summary = self_healer.run({"action": "scan"})
        except Exception:
            health_summary = "Unavailable."

        chief_notes: list[str] = []
        try:
            from core import lock_seal
            st = lock_seal.status_summary()
            chief_notes.append(
                f"Lock Seal: {'TAMPER DETECTED!' if st.get('tampered') else 'CLEAN'} | "
                f"Code Integrity: {'OK' if st.get('code_integrity_ok') else 'MODIFIED'}"
            )
        except Exception:
            pass
        try:
            from core import live_location as ll
            snap = ll._load_cached_snapshot()
            if snap.get("ok"):
                w = snap.get("weather") or {}
                chief_notes.append(
                    f"Location: {snap.get('short_place')} ({snap.get('source_badge')}) | "
                    f"Weather: {w.get('temp_c', '--')}°C {w.get('condition', '')} | "
                    f"AQI: {w.get('aqi', '--')} ({w.get('aqi_label', '--')})"
                )
        except Exception:
            pass
        try:
            from core import dream_engine as de
            dres = de.consolidate()
            chief_notes.append(f"Dream Engine REM: consolidated {dres.get('insights_added', 0)} insight(s).")
        except Exception:
            pass
        try:
            from core import autonomous_academy as _acad
            ast = _acad.status()
            chief_notes.append(
                f"Autonomous Academy: {ast['total_lessons']} lessons learned "
                f"({ast['total_refinements']} refined), {ast['pending_proposals']} proposals awaiting review."
            )
        except Exception:
            pass
        chief_block = "\n".join(f"- {n}" for n in chief_notes) if chief_notes else "- All subsystems nominal."

        prompt = (
            "Write a concise, practical Morning Night-Shift Report in Markdown based on:\n"
            f"1. FILES ORGANIZED IN DOWNLOADS ({moved_count}):\n"
            + ("\n".join(moved_preview) if moved_preview else "- None")
            + f"\n\n2. SYSTEM HEALTH:\n{health_summary}\n\n"
            f"3. SECURITY, LOCATION & SUBCONSCIOUS PULSE:\n{chief_block}\n\n"
            f"4. TODAY'S ACTIVITY TIMELINE:\n{rewind_summary[:2500]}\n\n"
            "Include sections: Summary, Organized Files, Security & Weather, System Health, and Suggested Focus for Tomorrow."
        )
        body = gemini.text(prompt, tier=gemini.SMART, timeout_ms=25_000)
        if not body:
            body = (
                f"# Night-Shift Report ({datetime.now().strftime('%Y-%m-%d')})\n\n"
                f"- Organized **{moved_count}** files in Downloads.\n"
                f"- System Health: {health_summary}\n"
            )

        _REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        out_path = _REPORTS_DIR / f"night-shift-{datetime.now().strftime('%Y-%m-%d')}.md"
        out_path.write_text(body, encoding="utf-8")

        with _LOCK:
            _STATE["last_report"] = str(out_path)
            _STATE["last_summary"] = f"Organized {moved_count} files; report saved to {out_path.name}."

        if player:
            player.show_content("Night-Shift Report", body)
            player.write_log(f"NIGHT-SHIFT: Complete ({moved_count} files organized). Report: {out_path.name}")
    except Exception as e:
        if player:
            player.write_log(f"NIGHT-SHIFT error: {e}")
    finally:
        with _LOCK:
            _STATE["running"] = False


def _smart_rename_generic(folder: Path, limit: int = 8) -> list[tuple[str, str]]:
    """Rename generic Screenshot / IMG_ / document files based on their actual content."""
    import re
    from core.undo import push_undo

    generic_re = re.compile(r"^(screenshot|img_|pxl_|vid_|document|untitled|scan)", re.I)
    renamed: list[tuple[str, str]] = []
    if not folder.is_dir():
        return renamed

    for p in sorted(folder.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        if len(renamed) >= limit or not p.is_file():
            continue
        if not generic_re.match(p.stem):
            continue
        ext = p.suffix.lower()
        new_stem = ""
        try:
            if ext in (".png", ".jpg", ".jpeg", ".webp"):
                from PIL import Image
                with Image.open(p) as im:
                    im.thumbnail((800, 600))
                    if im.mode != "RGB":
                        im = im.convert("RGB")
                    new_stem = gemini.text(
                        [im, "Give a 3-to-5 word snake_case filename describing this image (no extension, letters/digits/underscores only):"],
                        tier=gemini.FAST,
                        timeout_ms=10_000,
                    )
            elif ext in (".txt", ".md", ".csv"):
                snippet = p.read_text(encoding="utf-8", errors="ignore")[:1200]
                if snippet.strip():
                    new_stem = gemini.text(
                        "Give a 3-to-5 word snake_case filename describing this document (no extension):\n\n" + snippet,
                        tier=gemini.FAST,
                        timeout_ms=10_000,
                    )
        except Exception:
            pass
        clean = re.sub(r"[^a-zA-Z0-9_-]+", "_", (new_stem or "").strip()).strip("_")[:48]
        if not clean or clean.lower() == p.stem.lower():
            continue
        dest = p.with_name(f"{clean}{ext}")
        if dest.exists():
            continue
        old_p = p
        p.rename(dest)
        push_undo(f"rename {old_p.name} -> {dest.name}", lambda d=dest, o=old_p: (d.rename(o), f"Restored {o.name}")[1] if d.exists() else "Already moved.")
        renamed.append((old_p.name, dest.name))
    return renamed


def _daily_routine_worker(kind: str, workspace_mode: str, player) -> None:
    try:
        sections: list[str] = [f"# JARVIS {kind.replace('_', ' ').title()} ({datetime.now().strftime('%Y-%m-%d %H:%M')})"]

        try:
            from core import live_location as ll, location_sense as ls
            snap = ll.get_snapshot(refresh=False)
            if snap.get("ok"):
                sections.append(f"## Live Location & Weather\n{ll.format_detail_report(snap)}")
            g = ls.assess_guard(snap)
            if g.get("ok"):
                sections.append(
                    f"## Security & Zone Guard\nRisk: {g['risk_level']} | "
                    f"Pending Geo-Reminders: {g['pending_reminders']}"
                )
        except Exception:
            try:
                from actions.weather_report import weather_report
                w = weather_report({"city": ""})
                sections.append(f"## Weather\n{w}")
            except Exception:
                pass

        try:
            from actions.web_search import _ddg_news, _format_news
            news_items = _ddg_news("top India world news", max_results=4)
            sections.append(f"## Top Headlines\n{_format_news('top news', news_items)}")
        except Exception:
            pass

        try:
            from actions.reminder import reminder
            rem = reminder({"action": "list"})
            sections.append(f"## Reminders\n{rem}")
        except Exception:
            pass

        mode = workspace_mode or ("study" if kind == "study_routine" else "coding")
        try:
            from plugins import workspace_director
            ws_res = workspace_director.run({"action": "mode", "mode": mode}, player=player)
            sections.append(f"## Workspace ({mode.title()} Mode)\n{ws_res}")
        except Exception:
            pass

        if kind == "study_routine":
            try:
                from plugins import focus_timer
                ft_res = focus_timer.run({"action": "start", "minutes": 25, "label": "Study Sprint"}, player=player)
                sections.append(f"## Focus Timer\n{ft_res}")
            except Exception:
                pass

        report = "\n\n".join(sections)
        if player:
            player.show_content(kind.replace("_", " ").title(), report)
            player.write_log(f"ROUTINE: {kind} prepared ({mode} mode).")
    except Exception as e:
        if player:
            player.write_log(f"ROUTINE error: {e}")


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "status").strip().lower()

        if action == "status":
            with _LOCK:
                if _STATE["running"]:
                    return "Night-Shift Autopilot is currently running."
                return _STATE["last_summary"] or "Night-Shift Autopilot is idle."

        if action == "report":
            reports = sorted(_REPORTS_DIR.glob("night-shift-*.md"), reverse=True) if _REPORTS_DIR.is_dir() else []
            if not reports:
                return outcome.done("No Night-Shift reports have been generated yet.")
            text = reports[0].read_text(encoding="utf-8")
            if player:
                player.show_content("Night-Shift Report", text)
            return outcome.done(text[:1200])

        if action == "start":
            with _LOCK:
                if _STATE["running"]:
                    return outcome.failed("night_shift", "Night-Shift is already running")
                _STATE["running"] = True
            organize = bool(params.get("organize_downloads", True))
            threading.Thread(
                target=_night_shift_worker,
                args=(organize, player),
                daemon=True,
                name="night-shift",
            ).start()
            return outcome.started(
                "Night-Shift Autopilot started—reviewing today's activity, organizing Downloads safely, and preparing your morning report."
            )

        if action == "smart_rename":
            dl = Path.home() / "Downloads"
            desk = Path.home() / "Desktop"
            res_list = _smart_rename_generic(dl, limit=5) + _smart_rename_generic(desk, limit=5)
            if not res_list:
                return outcome.done("No generic Screenshot/document files needed smart renaming.")
            lines = [f"{a} -> {b}" for a, b in res_list]
            if player:
                player.show_content("Smart Rename", "\n".join(lines))
            return outcome.done(f"Smart-renamed {len(res_list)} file(s): " + "; ".join(lines[:4]))

        if action in ("morning_routine", "study_routine"):
            mode = str(params.get("workspace_mode") or "").strip().lower()
            threading.Thread(
                target=_daily_routine_worker,
                args=(action, mode, player),
                daemon=True,
                name=f"jarvis-{action}",
            ).start()
            return outcome.started(
                f"Preparing your {action.replace('_', ' ')} (weather, top news, reminders, and workspace layout)."
            )

        return outcome.failed("night_shift", f"unknown action '{action}'")
    except Exception as e:
        return outcome.failed("night_shift", f"{type(e).__name__}: {e}")
