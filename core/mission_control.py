"""
core/mission_control.py — Persistent Cross-Domain Mission Orchestrator for Aura OS.

Turns complex multi-step goals (spanning Laptop, Aura Pointer, Android Phone,
Telegram Bot, and Hybrid Memory) into a tracked, disk-persisted checklist that:
- Shows live progress on the HUD (`pending` -> `running` -> `done` / `failed`).
- Executes each step with explicit outcome checks.
- Survives restarts (`memory/missions/<id>.json`).
- Stops between operations and interrupts waits on cancellation.
"""
from __future__ import annotations

import json
import re
import shutil
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Optional

from core import mission_plan as plan

_BASE_DIR = Path(__file__).resolve().parent.parent
_MISSIONS_DIR = _BASE_DIR / "memory" / "missions"
_LOCK = threading.Lock()
_GATE = threading.Condition(_LOCK)
_PAUSED = False
_FILE_LOCK = threading.Lock()
_ABORT = threading.Event()  # Only one mission may own the worker at a time.
_CURRENT_ID: Optional[str] = None
_ACTIVE_PLAN: Optional[dict[str, Any]] = None


def _save(mission: dict[str, Any]) -> None:
    with _FILE_LOCK:
        _MISSIONS_DIR.mkdir(parents=True, exist_ok=True)
        path = _MISSIONS_DIR / f"{mission['id']}.json"
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(mission, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)


def load_mission(mission_id: str) -> Optional[dict[str, Any]]:
    if not re.fullmatch(r"m_[0-9a-f]{8}", mission_id):
        return None
    path = _MISSIONS_DIR / f"{mission_id}.json"
    try:
        with _FILE_LOCK:
            record = json.loads(path.read_text(encoding="utf-8"))
            active = _CURRENT_ID
        if not isinstance(record, dict) or record.get("id") != mission_id:
            return None
        steps = record.get("steps")
        if not isinstance(steps, list) or not all(isinstance(s, dict) for s in steps):
            return None
        # A saved running flag is not evidence of a live worker after restart.
        # Keep the original checkpoint intact for review.
        if record.get("status") == "running" and mission_id != active:
            record["status"] = "unconfirmed"
        if record.get("status") == "running" and _PAUSED:
            record["paused"] = True
        return record
    except (OSError, ValueError):
        return None


def recent_records(limit: int = 8):
    if not _MISSIONS_DIR.is_dir():
        return
    files = sorted(_MISSIONS_DIR.glob("m_*.json"), key=lambda p: p.stat().st_mtime_ns, reverse=True)
    for path in files[:limit]:
        record = load_mission(path.stem)
        if record:
            yield record


def list_missions(limit: int = 8) -> list[dict[str, Any]]:
    return [{"id": m["id"], "goal": m.get("goal"), "status": m.get("status"),
             "steps": len(m["steps"]), "done": sum(s.get("status") == "done" for s in m["steps"])}
            for m in recent_records(limit)]


def recovery_candidates(query: str = ""):
    """Look up unfinished work by goal or step title, without reading result text into a prompt."""
    words = set(re.findall(r"[^\W_]+", query.casefold()))
    for m in recent_records(40):
        if m.get("status") not in ("unconfirmed", "failed", "blocked", "aborted"):
            continue
        labels = [str(m.get("goal", "")), *(str(s.get("title", "")) for s in m["steps"])]
        if words.issubset(re.findall(r"[^\W_]+", " ".join(labels).casefold())):
            yield m


def recovery_review(mission):
    """Summarize saved progress without assuming a pending operation failed."""
    steps = mission["steps"]
    completed = [s for s in steps if s.get("status") == "done"]
    remaining = [s for s in steps if s.get("status") != "done"]
    lines = [f"{mission['goal']} ({mission['id']})",
             f"{len(completed)} of {len(steps)} steps recorded complete."]
    if completed:
        lines.append(f"Last completed step — {completed[-1]['title']}")
    if remaining:
        first = remaining[0]
        status = "unconfirmed" if first["status"] == "running" else first["status"]
        lines.append(f"First unresolved step — {first['title']} ({status})")
        if first["kind"] in {"telegram", "phone_op", "open_app", "write_file", "to_pdf"}:
            lines.append("Check what already happened before repeating this action.")
        elif first["kind"] == "memory_search":
            lines.append("Check the search terms and available sources.")
        if len(remaining) > 1:
            lines.append("Later steps — " + ", ".join(str(s["title"]) for s in remaining[1:6]))
    lines.append("Review only. No actions were replayed.")
    return "\n".join(lines)


def format_checklist(mission: dict[str, Any]) -> str:
    icon = {"pending": "[ ]", "running": "[~]", "done": "[x]", "failed": "[!]", "blocked": "[?]", "aborted": "[-]"}
    lines = [
        f"Mission: {mission.get('goal', '')}",
        f"ID: {mission.get('id')} | Status: {str(mission.get('status', '')).upper()}",
        "",
    ]
    steps = mission.get("steps") or []
    done = sum(s.get("status") == "done" for s in steps)
    if mission.get("budget_s"):
        lines.insert(2, f"{done}/{len(steps)} complete · {mission.get('elapsed_s', 0):g}/{mission['budget_s']:g}s")
    if mission.get("reason"):
        lines.append(str(mission["reason"]))
    if mission.get("paused"):
        lines.append("Paused before further steps. The time budget is still running.")
    for idx, step in enumerate(steps, 1):
        st = step.get("status", "pending")
        line = f"{idx}. {icon.get(st, '[ ]')} {step.get('title') or step.get('kind')}"
        if step.get("id"):
            line += f" [{step['id']}]"
        if step.get("input_from"):
            line += f" (from {', '.join(plan.names(step['input_from'], 'input_from'))})"
        if step.get("depends_on") is not None:
            deps = ", ".join(step["depends_on"])
            line += f" (after {deps})" if deps else " (independent)"
        if step.get("result"):
            result = str(step["result"])
            if st == "done" and step["kind"] == "memory_search" and step.get("args", {}).get("project_only"):
                line += "\n" + result
            else:
                line += " — " + (result if step["kind"] in plan.FILES else result[:80])
        if step.get("strategy"):
            line += f" [{step['strategy']}]"
        lines.append(line)
    return "\n".join(lines)


def _render_hud(mission: dict[str, Any], player=None) -> None:
    if player and hasattr(player, "show_content"):
        try:
            player.show_content("Aura Mission Control", format_checklist(mission))
        except Exception:
            pass


def abort_current() -> bool:
    # Only the worker writes state, so a late result cannot undo cancellation.
    with _LOCK:
        if _CURRENT_ID is None:
            return False
        _ABORT.set()
        _GATE.notify_all()
        return True


def pause_current(paused: bool, mid: str = "") -> str:
    """Set a cooperative barrier. Never start a saved mission here."""
    global _PAUSED
    with _GATE:
        if not _CURRENT_ID or (mid and mid != _CURRENT_ID) or _ABORT.is_set():
            return ""
        _PAUSED = paused
        _GATE.notify_all()
        return _CURRENT_ID


def change_pending(kind: str, old: str, new: str, mid: str = "") -> tuple[str, int]:
    """Replace one exact pending target before dispatch, keeping step IDs and dependencies."""
    old, new = old.strip(), new.strip()
    if kind not in ("open_app", "memory_search") or not old or not new:
        raise ValueError("Name an app or memory search and its replacement.")
    if len(new) > 200 or not new.isprintable() or old.casefold() == new.casefold():
        raise ValueError("Choose a different short target.")
    if kind == "open_app" and not re.fullmatch(r"[\w][\w +().-]{0,63}", new):
        raise ValueError("Use an application name without a path or arguments.")
    field = "app_name" if kind == "open_app" else "query"
    with _LOCK:
        mission = _ACTIVE_PLAN
        if not mission or _ABORT.is_set() or (mid and mid != _CURRENT_ID):
            raise ValueError("No matching active mission.")
        steps = mission["steps"]
        matches = [i for i, s in enumerate(steps) if s["kind"] == kind and s["status"] == "pending"
                   and str(s["args"].get(field) or s["args"].get("app") or "").strip().casefold() == old.casefold()]
        if len(matches) != 1:
            raise ValueError("I need one exact pending match. Check the mission status first.")
        i = matches[0]
        if kind == "memory_search" and any(s["kind"] == "telegram" for s in steps[i + 1:]):
            raise ValueError("Review a fresh plan before changing a search that precedes a message.")
        step = steps[i]
        args = dict(step["args"])
        args[field] = new
        if kind == "open_app":
            args.pop("app", None)
        title = f"Open {new}" if kind == "open_app" else f"Find {new}"
        steps[i] = dict(step, args=args, title=title[:80])
        try:
            _save(mission)
        except Exception:
            steps[i] = step
            raise
        return mission["id"], i + 1


def _can_start(deadline):
    with _GATE:
        while _PAUSED and not _ABORT.is_set():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            _GATE.wait(remaining)
        return not _ABORT.is_set() and time.monotonic() < deadline


def _execute_step(step: dict[str, Any], player=None, last_output: str = "", goal: str = "") -> tuple[bool, str]:
    kind = str(step.get("kind") or "").strip().lower()
    args = step.get("args") or {}

    if kind == "open_app":
        from actions.open_app import open_app
        app = str(args.get("app_name") or args.get("app") or "")
        res = str(open_app({"app_name": app}, player=player, wait_for_result=True))
        return res.partition(" ")[0] == "status=done", res[:160]

    if kind == "phone_op":
        from plugins import android_control
        res = str(android_control.run(dict(args), player=player))
        return res.partition(" ")[0] == "status=done", res[:4000]

    if kind == "memory_search":
        from core import hybrid_memory
        q = str(args.get("query") or "")
        source = str(args.get("source") or "")
        limit = max(1, min(6, int(args.get("limit") or 4)))
        if args.get("project_only"):
            from core import project_memory
            matches = project_memory.analyze(q, source=source, limit=limit, infer=False,
                                             include_missions=False)
            hits = [hit for hit in matches if hit["match"] == "direct"]
            if not hits and matches:
                hits = matches
                step["strategy"] = "related terms"
        else:
            hits = hybrid_memory.search(q, source=source, limit=limit)
            if args.get("require_match"):
                hits = [hit for hit in hits if hit["match"] == "all"]
        if not hits and args.get("require_match"):
            return False, "status=ask No complete memory match. Refine the query before continuing."
        if not hits:
            return True, "No matching memories found."
        return True, "\n".join(
            f"- {hit['source']} / {hit['title']} ({hit['match']}): {hit['snippet'][:300]}"
            for hit in hits
        )

    if kind == "write_file":
        from pathlib import Path
        from core import doc_formatter
        out_dir = Path.home() / "Desktop" / "JARVIS_Outputs"
        fname = str(args.get("file_path") or args.get("path") or args.get("title") or "mission_output.md").strip()
        p = Path(fname) if Path(fname).is_absolute() else (out_dir / fname)
        p.parent.mkdir(parents=True, exist_ok=True)
        template = str(args.get("content") or args.get("text") or "")
        content = re.sub(r"\{(?:last|text)\}", lambda _: last_output, template) if template else last_output
        # Upgrade raw tool output / package lists into polished, categorized Markdown.
        content = doc_formatter.prettify_document(content, title=p.name, goal=goal)
        if not content.strip():
            return False, "status=ask No document content was supplied."
        with p.open("x" if args.get("create_only") else "w", encoding="utf-8", newline="") as stream:
            stream.write(content)
        if p.read_bytes() != content.encode("utf-8"):
            return False, "status=unverified Document failed the read-back check."
        return True, str(p.resolve())

    if kind == "to_pdf":
        from pathlib import Path
        from actions.file_processor import file_processor
        from core import outcome
        fp = str(args.get("file_path") or args.get("path") or "").strip()
        if not fp or fp == "{last}":
            fp = last_output.strip()
        if fp and not Path(fp).is_file():
            alt = Path.home() / "Desktop" / "JARVIS_Outputs" / fp
            if alt.is_file():
                fp = str(alt)
        if not fp or not Path(fp).is_file():
            return False, f"source file not found for PDF conversion: {fp or '(empty)'}"
        expected = Path(fp).resolve().with_suffix(".pdf")
        if expected == Path(fp).resolve():
            return False, "PDF conversion needs a text document."
        if args.get("create_only") and expected.exists():
            return False, "status=ask The output PDF already exists. Choose a new filename."
        if args.get("create_only"):
            # Convert in isolation, then publish exclusively even if another
            # process creates the target while the converter is running.
            with tempfile.TemporaryDirectory(dir=expected.parent) as folder:
                staged = Path(folder) / Path(fp).name
                shutil.copyfile(fp, staged)
                ok, result = _execute_step({"kind": "to_pdf", "args": {"path": str(staged)}})
                if not ok:
                    return False, result
                with Path(result).open("rb") as src, expected.open("xb") as dest:
                    shutil.copyfileobj(src, dest)
                if plan.fingerprint(expected) != plan.fingerprint(result):
                    return False, "status=unverified PDF failed the read-back check."
                return True, str(expected)
        before = expected.stat() if expected.is_file() else None
        res = str(file_processor({"action": "to_pdf", "file_path": fp}, player=player))
        # Only accept a receipt for this exact output, never a path from arbitrary file text.
        receipt = outcome.unwrap(res).strip()
        if receipt == f"Converted to PDF: {expected}" and expected.is_file():
            after = expected.stat()
            if before and (before.st_mtime_ns, before.st_size) == (after.st_mtime_ns, after.st_size):
                return False, "status=unverified No change to the existing PDF was detected."
            with expected.open("rb") as stream:
                if stream.read(5) == b"%PDF-":
                    return True, str(expected)
            return False, "Invalid PDF output."
        return False, res[:160]

    if kind == "telegram":
        from pathlib import Path
        raw_fp = str(args.get("file_path") or args.get("path") or "").strip()
        want_file = (str(args.get("action") or "").lower() == "file") or bool(raw_fp)
        if want_file:
            fp = raw_fp
            if not fp or fp == "{last}":
                fp = last_output.strip()
            if fp and not Path(fp).is_file():
                alt = Path.home() / "Desktop" / "JARVIS_Outputs" / fp
                if alt.is_file():
                    fp = str(alt)
            if not fp or not Path(fp).is_file():
                return False, f"file not found to beam to Telegram: {raw_fp or '(empty)'}"
            from plugins import telegram_beam
            res = str(telegram_beam.run({
                "action": "file", "file_path": fp, "receiver": args.get("receiver")
            }, player=player))
            return res.startswith("status=done"), res[:160]

        from actions import send_message
        text = str(args.get("text") or args.get("message") or args.get("content") or last_output or "").strip()
        if last_output and ("{last}" in text or not text):
            text = text.replace("{last}", last_output) if "{last}" in text else last_output
        elif last_output and "summary" in text.lower() and len(text) < 48:
            text = f"{text}\n\n{last_output}"
        if not text:
            return False, "no message text available to send"
        recv = str(args.get("receiver") or "telegram bot")
        res = str(send_message._send_telegram_bot(recv, text))
        return res.startswith("status=done"), res[:160]

    if kind == "wait":
        secs = max(0.2, min(10.0, float(args.get("seconds") or 1.0)))
        remaining = step.get("_deadline", float("inf")) - time.monotonic()
        if _ABORT.wait(max(0, min(secs, remaining))):
            return False, "wait cancelled"
        if remaining < secs:
            return False, "status=unverified Wait interrupted by the time budget."
        return True, f"waited {secs:.1f}s"

    if kind == "note":
        return True, str(args.get("text") or "noted")[:120]

    return False, f"unsupported step kind '{kind}'"


def plan_steps(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Resolve dependency names before any action runs. Outputs are data only."""
    if not isinstance(steps, list) or len(steps) > plan.MAX_STEPS:
        raise ValueError(f"Use a list of at most {plan.MAX_STEPS} steps.")
    norm_steps = []
    producers = {}
    for s in steps:
        if not isinstance(s, dict) or not isinstance(s.get("args", {}), dict):
            raise ValueError("Each step must be an object with optional object args.")
        kind = str(s.get("kind") or "").strip().lower()
        if kind not in {"open_app", "phone_op", "memory_search", "write_file",
                        "to_pdf", "telegram", "wait", "note"}:
            raise ValueError(f"Unsupported mission step: {kind or '(missing)'}")
        step_id = str(s.get("id") or "").strip()
        refs = plan.names(s.get("input_from"), "input_from")
        dependency = refs if len(refs) > 1 else (refs[0] if refs else "")
        deps = None
        if s.get("depends_on") is not None:
            deps = plan.names(s["depends_on"], "depends_on")
            if any(d not in producers for d in deps):
                raise ValueError("depends_on must reference earlier step IDs.")
            if kind not in plan.LOCAL:
                raise ValueError("Only lookups, notes and waits may declare parallel dependencies.")
        args = dict(s.get("args") or {})
        if step_id and (not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,39}", step_id)
                        or step_id in producers):
            raise ValueError(f"Invalid or duplicate step id: {step_id}")
        if kind == "memory_search" and not str(args.get("query") or "").strip():
            raise ValueError("Memory search needs a query.")
        if len(refs) > 1 and kind != "write_file":
            raise ValueError("Only documents may combine multiple inputs.")
        for ref in refs:
            if ref not in producers:
                raise ValueError(f"input_from must name an earlier step: {ref}")
            prior = producers[ref]
            if kind == "to_pdf":
                if prior["kind"] != "write_file" or (
                    args.get("file_path") or args.get("path") or "{last}"
                ) != "{last}":
                    raise ValueError("PDF input must reference a write_file step without another path.")
            elif kind == "write_file":
                template = str(args.get("content") or args.get("text") or "")
                if template and not any(t in template for t in ("{last}", "{text}")):
                    raise ValueError("Use {last} in the document to insert the selected output.")
                if prior["kind"] == "memory_search":
                    prior["args"].setdefault("require_match", True)
            else:
                raise ValueError("input_from is supported for write_file and to_pdf only.")
        norm_steps.append(
            {
                "kind": kind,
                "title": str(s.get("title") or s.get("kind") or "step").strip()[:80],
                "id": step_id,
                "input_from": dependency,
                "depends_on": deps,
                "args": args,
                "status": "pending",
                "result": "",
                "elapsed_ms": 0.0,
            }
        )
        if step_id:
            producers[step_id] = norm_steps[-1]
    if not norm_steps:
        raise ValueError("A mission needs at least one step.")
    return norm_steps


def start_mission(goal: str, steps: list[dict[str, Any]], player=None, *, budget_s=None) -> dict[str, Any]:
    """Validate the whole plan before launching the worker."""
    mission = {
        "id": "m_" + uuid.uuid4().hex[:8],
        "goal": str(goal or "").strip(),
        "status": "running",
        "created_at": time.time(),
        "steps": plan_steps(steps),
        "budget_s": plan.budget_seconds(budget_s),
        "attempt": 1,
    }
    return _launch(mission, player)


def resume_mission(mid, player=None, *, budget_s=None):
    """Continue local work on explicit request. Never replay external or uncertain writes."""
    record = load_mission(mid)
    if not record or record.get("status") not in {"aborted", "failed", "blocked", "unconfirmed"}:
        raise ValueError("Select an unfinished mission by ID.")
    steps = plan_steps(record["steps"])
    for index, (old, step) in enumerate(zip(record["steps"], steps)):
        if old.get("status") == "done":
            step.update(status="done", result=old["result"], elapsed_ms=old.get("elapsed_ms", 0))
            for field in ("digest", "strategy"):
                if field in old:
                    step[field] = old[field]
        elif step["kind"] in plan.LOCAL:
            continue
        elif step["kind"] in plan.FILES and old.get("status") == "pending":
            if step["kind"] == "to_pdf":
                if not step["input_from"] and (not index or steps[index - 1]["kind"] != "write_file"
                        or step["args"].get("path") or step["args"].get("file_path")):
                    raise ValueError("Resume PDF conversion only from a mission document.")
            step["args"]["create_only"] = True
        else:
            raise ValueError(f"Review '{step['title']}' and request a fresh plan. It cannot be replayed.")
    if all(s["status"] == "done" for s in steps):
        raise ValueError("No unfinished steps. Use verify to check saved outputs.")
    record.update(steps=steps, budget_s=plan.budget_seconds(budget_s if budget_s is not None
                                                          else record.get("budget_s")),
                  attempt=int(record.get("attempt", 1)) + 1, elapsed_s=0,
                  status="running", reason="")
    return _launch(record, player, resume=True)


def _publish(mission, player, start):
    with _LOCK:
        mission["elapsed_s"] = round(time.monotonic() - start, 3)
        _save(mission)
    _render_hud(mission, player)


def _perform(step, player, last_output, goal, deadline):
    """Workers own private step copies. Only the coordinator publishes results."""
    step = dict(step, _deadline=deadline)
    started = time.monotonic()
    try:
        if not _can_start(deadline):
            step.update(status="pending", result="")
            return step
        ok, detail = _execute_step(step, player=player, last_output=last_output, goal=goal)
        if ok and step["kind"] in plan.FILES:
            step["digest"] = plan.fingerprint(detail)
        if ok:
            status = "done"
        elif _ABORT.is_set():
            status = "aborted"
        elif detail.startswith(("status=started ", "status=unverified ", "status=ask ")):
            status = "blocked"
        else:
            status = "failed"
        step.update(status=status, result=detail)
    except FileExistsError:
        step.update(status="blocked", result="Output exists. Choose a new filename.")
    except Exception as exc:
        step.update(status="failed", result=f"{type(exc).__name__}: {exc}"[:400])
    finally:
        step.pop("_deadline", None)
        step["elapsed_ms"] = round((time.monotonic() - started) * 1000, 1)
    return step


def _execute_plan(mission, player, start):
    steps = mission["steps"]
    deadline = start + mission["budget_s"]
    issue = plan.verify_outputs(steps)
    if issue:
        return "blocked", issue
    with ThreadPoolExecutor(max_workers=plan.MAX_WORKERS, thread_name_prefix="aura-step") as pool:
        while not _ABORT.is_set():
            batch = plan.ready(steps)
            if not batch:
                issue = plan.verify_outputs(steps)
                if issue:
                    return "blocked", issue
                if not all(s["status"] == "done" for s in steps):
                    return "blocked", "Unresolved dependencies. Review the plan."
                return "done", ""
            if steps[batch[0]]["kind"] in {"to_pdf", "telegram"}:
                issue = plan.verify_outputs(steps)
                if issue:
                    return "blocked", issue
            if not _can_start(deadline):
                return "blocked", "Time budget reached. Review the checkpoint before resuming."
            # Save a running marker BEFORE dispatch so a crash cannot turn
            # an attempted operation back into a never-started operation.
            with _LOCK:
                if _PAUSED:
                    continue
                for i in batch:
                    steps[i]["status"] = "running"
            _publish(mission, player, start)
            jobs = {pool.submit(_perform, steps[i], player, plan.step_input(steps, i),
                                mission["goal"], deadline): i for i in batch}
            for future in as_completed(jobs):
                with _LOCK:
                    steps[jobs[future]] = future.result()
                _publish(mission, player, start)
            for i in batch:
                step = steps[i]
                if step["status"] in ("failed", "blocked"):
                    return step["status"], f"{step['title']}: {step['result'][:200]}"
    return "aborted", "Cancellation requested."


def _launch(mission, player, resume=False):
    global _CURRENT_ID, _PAUSED, _ACTIVE_PLAN
    mid = mission["id"]
    with _LOCK:
        if _CURRENT_ID is not None:
            raise RuntimeError(f"Mission {_CURRENT_ID} is still active. Wait or abort it first.")
        if resume:
            latest = load_mission(mid)
            if not latest or latest.get("attempt", 1) != mission["attempt"] - 1:
                raise ValueError("Checkpoint changed. Review the latest progress first.")
        _ABORT.clear()
        _PAUSED = False
        _CURRENT_ID = mid
        _ACTIVE_PLAN = mission

    def runner():
        global _CURRENT_ID, _ACTIVE_PLAN
        start = time.monotonic()
        released = False
        try:
            try:
                status, reason = _execute_plan(mission, player, start)
            except Exception as exc:
                status, reason = "failed", f"{type(exc).__name__}: {exc}"[:400]
            with _LOCK:
                if _ABORT.is_set():
                    status, reason = "aborted", "Completed actions were not undone."
                mission.update(status=status, reason=reason, elapsed_s=round(time.monotonic() - start, 3))
                _save(mission)
                _CURRENT_ID = None
                _ACTIVE_PLAN = None
                released = True
            _render_hud(mission, player)
            done = sum(s["status"] == "done" for s in mission["steps"])
            message = f"Mission {mid} {status}. {done}/{len(mission['steps'])} steps complete."
            if reason:
                message += " Check Mission Control for details."
            if player:
                for method in ("write_log", "request_say"):
                    try:
                        getattr(player, method)(message)
                    except Exception as exc:
                        print(f"[Mission {mid}] {method} unavailable: {exc}")
        except Exception as exc:
            print(f"[Mission {mid}] Could not publish final state: {exc}")
            if player:
                player.write_log(f"Mission {mid} stopped. Could not save progress: {exc}")
        finally:
            with _LOCK:
                if not released and _CURRENT_ID == mid:
                    _CURRENT_ID = None
                    _ACTIVE_PLAN = None

    try:
        _publish(mission, player, time.monotonic())
        threading.Thread(target=runner, daemon=True, name=f"aura-mission-{mid}").start()
    except Exception:
        with _LOCK:
            _CURRENT_ID = None
            _ACTIVE_PLAN = None
        raise
    return mission
