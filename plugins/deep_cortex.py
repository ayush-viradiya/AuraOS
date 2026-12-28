"""
plugins/deep_cortex.py — Aura Deep Cortex: Multi-Sense Context & Action Synthesizer.

Fuses ALL of Aura OS's senses in a single intelligent command:
- Laptop screen vision (`_capture_screen`) + active window + clipboard
- Connected Android phone status & foreground app (`core.android_bridge`)
- Unified Hybrid FTS5 Memory (`core.hybrid_memory`)
- Recent Mission Control runs (`core.mission_control`)

Actions:
- understand_everything : synthesize what you're doing across laptop + phone + memory & suggest best next step
- solve_screen_error    : diagnose an error on screen or clipboard with exact root cause & copy-paste fix
- executive_brief       : build a cross-device executive brief (optionally export luxury PDF & beam to Telegram)
"""
from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path

from core import android_bridge, gemini, hybrid_memory, mission_control, outcome, tool_router

PLUGIN = {
    "name": "deep_cortex",
    "description": (
        "Multi-sense intelligence engine that fuses Laptop screen, clipboard, active "
        "window, Android phone state, Hybrid Memory, and Mission Control into one "
        "deep answer or executive brief. Actions: understand_everything, "
        "solve_screen_error, executive_brief."
    ),
    "tier": "core",
    "brief": "Fuse laptop screen, phone, clipboard, and memory into deep answers or PDF briefs.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: understand_everything, solve_screen_error, executive_brief",
            },
            "question": {
                "type": "STRING",
                "description": "Optional specific question or focus.",
            },
            "send_pdf_telegram": {
                "type": "BOOLEAN",
                "description": "For executive_brief: if true, convert to luxury PDF and beam to Telegram bot.",
            },
        },
        "required": ["action"],
    },
}


def _active_window() -> str:
    try:
        import ctypes
        u32 = ctypes.windll.user32
        hwnd = u32.GetForegroundWindow()
        if not hwnd:
            return ""
        n = u32.GetWindowTextLengthW(hwnd)
        if n <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(n + 1)
        u32.GetWindowTextW(hwnd, buf, n + 1)
        return buf.value.strip()[:100]
    except Exception:
        return ""


def _clipboard() -> str:
    try:
        import pyperclip
        return str(pyperclip.paste() or "").strip()[:1500]
    except Exception:
        return ""


def _screen_pil():
    try:
        from PIL import Image
        from actions.screen_processor import _capture_screen
        raw = _capture_screen()
        if raw is None:
            return None
        if isinstance(raw, tuple):
            raw = raw[0]
        if isinstance(raw, (bytes, bytearray)):
            return Image.open(io.BytesIO(raw)).convert("RGB")
        return raw.convert("RGB")
    except Exception:
        return None


def _build_executive_brief(send_pdf: bool = False, player=None) -> str:
    import psutil

    now_str = datetime.now().strftime("%d %B %Y, %I:%M %p")
    cpu = psutil.cpu_percent(interval=0.1)
    ram = psutil.virtual_memory()
    bat = psutil.sensors_battery()
    pc_bat = f"{int(bat.percent)}% ({'Charging' if bat.power_plugged else 'On Battery'})" if bat else "AC Power"
    phone = android_bridge.get_status() if android_bridge.find_adb() else {"connected": False}
    mem = hybrid_memory.stats()
    missions = mission_control.list_missions(limit=5)
    top_tools = tool_router.metrics_summary(top_n=5)

    lines = [
        "# Aura OS Executive Briefing",
        "",
        f"**Prepared by:** Aura OS Deep Cortex  ",
        f"**Generated:** {now_str}  ",
        f"**Active Window:** {_active_window() or 'N/A'}",
        "",
        "---",
        "",
        "## System Health Overview",
        "",
        "| Metric | Value |",
        "| :--- | :--- |",
        f"| Laptop CPU / RAM | {cpu:.0f}% CPU / {ram.percent:.0f}% RAM |",
        f"| Laptop Battery | {pc_bat} |",
        f"| Android Phone | {phone.get('model') + ' • ' + str(phone.get('battery')) + '%' if phone.get('connected') else 'Disconnected'} |",
        f"| Active Phone App | {phone.get('foreground_app') or 'N/A'} |",
        f"| Hybrid Memory Index | {mem.get('total_entries', 0)} searchable entries |",
        "",
    ]

    if missions:
        lines.extend(["## Recent Missions", "", "| # | Mission | Status |", "| ---: | :--- | :--- |"])
        for i, m in enumerate(missions, 1):
            lines.append(f"| {i} | **{str(m.get('goal') or '')[:46]}** | {str(m.get('status') or '').upper()} ({m.get('done', 0)}/{m.get('steps', 0)}) |")
        lines.append("")

    if top_tools:
        lines.extend(["## Top Tool Performance", "", "| # | Tool | Calls / Avg Latency |", "| ---: | :--- | :--- |"])
        for i, t in enumerate(top_tools, 1):
            lines.append(f"| {i} | **{t['name']}** | {t['calls']} calls • {t['avg_ms']} ms |")
        lines.append("")

    md = "\n".join(lines).strip() + "\n"
    if player and hasattr(player, "show_content"):
        try:
            player.show_content("Aura Executive Briefing", md)
        except Exception:
            pass

    if send_pdf:
        out_dir = Path.home() / "Desktop" / "JARVIS_Outputs"
        out_dir.mkdir(parents=True, exist_ok=True)
        md_path = out_dir / "aura_executive_brief.md"
        md_path.write_text(md, encoding="utf-8")
        from actions.file_processor import _text_to_pdf
        _text_to_pdf(md_path, md)
        pdf_path = md_path.with_suffix(".pdf")
        if pdf_path.is_file():
            from plugins import telegram_beam
            beam_res = str(telegram_beam.run({"action": "file", "file_path": str(pdf_path)}, player=player))
            return outcome.done("deep_cortex", pdf=str(pdf_path), telegram=beam_res[:120], brief_lines=len(lines))

    return outcome.done("deep_cortex", summary=md[:1800], brief_lines=len(lines))


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "understand_everything").strip().lower()
        question = str(params.get("question") or "").strip()

        if action == "executive_brief":
            return _build_executive_brief(send_pdf=bool(params.get("send_pdf_telegram", False)), player=player)

        win = _active_window()
        clip = _clipboard()
        phone = android_bridge.get_status() if android_bridge.pick_device() else {"connected": False}
        mem_query = question or win or clip[:60] or "project"
        mem_hits = hybrid_memory.search(mem_query, limit=4)
        mem_text = "\n".join(f"- [{h['source']}] {h['snippet']}" for h in mem_hits) or "(none)"

        img = _screen_pil()
        if action == "solve_screen_error":
            prompt = (
                "You are Aura Deep Cortex, a senior engineer.\n"
                f"ACTIVE WINDOW: {win}\n"
                f"CLIPBOARD:\n{clip or '(empty)'}\n"
                f"RELEVANT MEMORY:\n{mem_text}\n"
                f"USER QUESTION: {question or 'Diagnose the error on my screen/clipboard and give the exact fix.'}\n\n"
                "Respond concisely with:\n1. Root cause\n2. Exact fix\n3. One-line command/test to verify."
            )
            payload = [img, prompt] if img is not None else prompt
            ans = str(gemini.text(payload, tier=gemini.SMART) or "Could not generate diagnosis right now.")
            if player and hasattr(player, "show_content"):
                try:
                    player.show_content("Deep Cortex • Error Fix", ans)
                except Exception:
                    pass
            return outcome.done("deep_cortex", diagnosis=ans[:1800])

        # understand_everything
        prompt = (
            "You are Aura Deep Cortex, a multi-sense personal OS operator.\n"
            f"ACTIVE WINDOW: {win}\n"
            f"ANDROID PHONE: {phone}\n"
            f"CLIPBOARD SNIPPET: {clip[:400] or '(empty)'}\n"
            f"RELEVANT MEMORY:\n{mem_text}\n"
            f"QUESTION: {question or 'Summarize what I am working on right now and give the single smartest next action.'}\n\n"
            "Be concrete, insightful, and concise (under 8 lines)."
        )
        payload = [img, prompt] if img is not None else prompt
        ans = str(gemini.text(payload, tier=gemini.SMART) or "Context captured, but model did not respond.")
        if player and hasattr(player, "show_content"):
            try:
                player.show_content("Aura Deep Cortex", ans)
            except Exception:
                pass
        return outcome.done("deep_cortex", analysis=ans[:1800])
    except Exception as e:
        return outcome.failed("deep_cortex", str(e))
