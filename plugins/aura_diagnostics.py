"""
plugins/aura_diagnostics.py — Live health & performance diagnostics for Aura OS.

Reports in one call:
- Live tool latency & error metrics (`core.tool_router`)
- Actual runtime backend readiness (onnxruntime, faster-whisper, pyaudiowpatch/WASAPI, Chrome Bridge)
- Connected Android phone, ADB, and 60fps scrcpy availability (vs ADB polling fallback)
- Hybrid FTS5 memory index entry counts
- Installed desktop app count
- Optional formatted summary shown in the HUD panel
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

from core import android_bridge, hybrid_memory, installed_apps, mcp_client, outcome, tool_router

_ROOT = Path(__file__).resolve().parent.parent


def _has_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False


def _runtime_readiness() -> dict[str, object]:
    has_onnx = _has_module("onnxruntime")
    has_whisper = _has_module("faster_whisper")
    has_wasapi = _has_module("pyaudiowpatch")
    has_scrcpy = bool(android_bridge.find_scrcpy())
    has_adb = bool(android_bridge.find_adb())
    try:
        from core import chrome_bridge
        cb_installed = bool(chrome_bridge.host_installed())
    except Exception:
        cb_installed = False
    try:
        from core import voice_id
        voice_filter = str(voice_id.filter_mode()) if hasattr(voice_id, "filter_mode") else "unknown"
    except Exception:
        voice_filter = "unknown"
    try:
        from core import redaction
        rstats = redaction.stats()
    except Exception:
        rstats = {"scans": 0, "redactions": 0}
    try:
        from core import skill_loader
        skill_count = len(skill_loader.list_skills())
    except Exception:
        skill_count = 0
    try:
        from core import knowledge_graph as kg
        kg_stats = kg.stats()
    except Exception:
        kg_stats = {"entities": 0, "relations": 0}
    try:
        from core import lock_seal
        seal_st = lock_seal.status_summary()
    except Exception:
        seal_st = {"sealed_locked": False, "tampered": False, "code_integrity_ok": True}
    try:
        from core import live_location as ll
        loc_snap = ll._load_cached_snapshot()
        loc_ok = bool(loc_snap.get("ok"))
        loc_badge = str(loc_snap.get("source_badge") or "none") if loc_ok else "unavailable"
        loc_city = str(loc_snap.get("short_place") or loc_snap.get("city") or "") if loc_ok else ""
        w = loc_snap.get("weather") or {}
        loc_weather = f"{w.get('temp_c')}C/{w.get('aqi_label','--')}" if w.get("temp_c") is not None else "unavailable"
    except Exception:
        loc_ok, loc_badge, loc_city, loc_weather = False, "unavailable", "", "unavailable"
    try:
        from core import dream_engine as de
        d_rep = de.dream_report()
        dream_insights = len(d_rep.get("recent_insights") or [])
    except Exception:
        dream_insights = 0
    return {
        "onnxruntime": has_onnx,
        "faster_whisper": has_whisper,
        "audio_capture_mode": "wasapi_loopback" if has_wasapi else "microphone_fallback",
        "phone_mirror_mode": "scrcpy_max60fps" if has_scrcpy else ("adb_screenshot_fallback" if has_adb else "unavailable"),
        "chrome_bridge_installed": cb_installed,
        "speaker_filter_mode": voice_filter,
        "biometric_observation_auth": False,
        "redaction_scans": rstats.get("scans", 0),
        "redaction_hits": rstats.get("redactions", 0),
        "skill_packs_loaded": skill_count,
        "kg_entities": kg_stats.get("entities", 0),
        "kg_relations": kg_stats.get("relations", 0),
        "lock_seal_locked": bool(seal_st.get("sealed_locked")),
        "lock_seal_tampered": bool(seal_st.get("tampered")),
        "lock_code_integrity_ok": bool(seal_st.get("code_integrity_ok", True)),
        "live_location_ready": loc_ok,
        "live_location_source": loc_badge,
        "live_location_place": loc_city,
        "live_weather_aqi": loc_weather,
        "dream_insights": dream_insights,
    }


PLUGIN = {
    "name": "aura_diagnostics",
    "description": (
        "Run a live health and performance diagnostic across Aura OS: slowest/most-used "
        "tools, error counts, actual active fallback backends (WASAPI vs mic, scrcpy vs ADB, "
        "onnxruntime/Whisper readiness), Android phone status, hybrid memory index stats, "
        "and installed software catalog count. Actions: report (default), tools, mcp, readiness."
    ),
    "tier": "extra",
    "brief": "Check Aura OS live health, tool latency, active fallbacks, ADB/scrcpy, phone, and memory stats.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: report (default), tools, mcp, readiness",
            },
        },
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        action = str((parameters or {}).get("action") or "report").strip().lower()
        pool = mcp_client.pool_stats()
        if action == "mcp":
            return outcome.done("aura_diagnostics", **pool)
        readiness = _runtime_readiness()
        if action == "readiness":
            return outcome.done("aura_diagnostics", **readiness)
        top_tools = tool_router.metrics_summary(top_n=10)

        if action == "tools":
            if not top_tools:
                return outcome.done("aura_diagnostics", message="No tool calls recorded yet in this session.")
            return outcome.done("aura_diagnostics", top_tools=top_tools)

        adb_path = android_bridge.find_adb()
        scrcpy_path = android_bridge.find_scrcpy()
        phone = android_bridge.get_status() if adb_path else {"connected": False}
        mem = hybrid_memory.stats()
        apps_count = len(installed_apps.catalog() or [])

        lines = [
            f"MCP: {pool['active']} active, {pool['starts']} starts, {pool['reuses']} reuses",
            f"ADB: {'OK' if adb_path else 'MISSING'} | scrcpy 60fps: {'OK' if scrcpy_path else 'MISSING'} | Mirror: {readiness['phone_mirror_mode']}",
            f"Audio Ears: {readiness['audio_capture_mode']} | Whisper: {'OK' if readiness['faster_whisper'] else 'MISSING'} | ONNX Runtime: {'OK' if readiness['onnxruntime'] else 'MISSING'}",
            f"Chrome Bridge Host: {'OK' if readiness['chrome_bridge_installed'] else 'NOT INSTALLED'} | Speaker Filter: {readiness['speaker_filter_mode']} (observation verified=false)",
            f"Android Phone: {phone.get('model') + ' (Android ' + str(phone.get('android')) + ', ' + str(phone.get('battery')) + '%)' if phone.get('connected') else 'Disconnected'}",
            f"Hybrid Memory Index: {mem.get('total_entries', 0)} entries ({mem.get('by_source', {})})",
            f"Installed Software Catalog: {apps_count} apps indexed",
        ]
        if top_tools:
            lines.append("Top Tools:")
            for r in top_tools[:5]:
                lines.append(f"  - {r['name']}: {r['calls']} calls, avg {r['avg_ms']} ms, {r['errors']} errors")

        summary = "\n".join(lines)
        if player and hasattr(player, "show_content"):
            try:
                player.show_content("Aura OS Diagnostics", summary)
            except Exception:
                pass

        return outcome.done(
            "aura_diagnostics",
            adb_ready=bool(adb_path),
            scrcpy_ready=bool(scrcpy_path),
            phone_connected=bool(phone.get("connected")),
            phone_model=phone.get("model") or "",
            memory_entries=mem.get("total_entries", 0),
            installed_apps=apps_count,
            mcp=pool,
            readiness=readiness,
            top_tools=top_tools[:5],
        )
    except Exception as e:
        return outcome.failed("aura_diagnostics", str(e))
