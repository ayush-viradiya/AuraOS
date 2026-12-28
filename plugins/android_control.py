"""
plugins/android_control.py — State-aware Android mobile control & autonomous phone agent.

Fixes every common phone-automation failure:
- Checks live state (screen_awake, locked, foreground_app) BEFORE acting.
- Uses real Android UI XML (`tap_text`, `search_in_app`, `send_message`,
  `clear_box`, `close_all_recents`) instead of guessing pixel coordinates.
- Distinguishes WhatsApp (`com.whatsapp`) vs WhatsApp Business (`com.whatsapp.w4b`).
- Force-closes apps cleanly with `am force-stop` (`close_app`).
- Verifies post-action state before reporting success.
"""
from __future__ import annotations

import json
import threading
import time

from core import android_bridge, gemini, outcome

PLUGIN = {
    "name": "android_control",
    "description": (
        "Control the user's connected Android phone reliably via ADB. ALWAYS checks "
        "screen awake, lock state, and foreground app before acting, and uses real "
        "UI XML element matching instead of guessing coordinates. Distinguishes "
        "'WhatsApp' vs 'WhatsApp Business' ('WB'). "
        "Actions: status, unlock, open_app, close_app, close_all_recents, "
        "search_in_app, tap_text, send_message, clear_box, set_volume, "
        "mirror, close_mirror, beam_screen, enable_wireless, watch_notifications, "
        "stop_watch_notifications, screen, task, "
        "tap, long_press, swipe, scroll, type, key, list_apps, notifications, "
        "connect, push, pull."
    ),
    "tier": "core",
    "brief": "State-aware Android phone control (unlock, apps, search, chat send/clear, UI XML, vision, task).",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": (
                    "One of: status, unlock, open_app, close_app, close_all_recents, "
                    "search_in_app, tap_text, send_message, clear_box, set_volume, "
                    "mirror, close_mirror, beam_screen, enable_wireless, watch_notifications, "
                    "stop_watch_notifications, screen, task, "
                    "tap, long_press, swipe, scroll, type, key, list_apps, "
                    "notifications, connect, push, pull"
                ),
            },
            "app": {
                "type": "STRING",
                "description": "App name or package (e.g. 'YouTube', 'WhatsApp', 'WhatsApp Business').",
            },
            "query": {
                "type": "STRING",
                "description": "Search query for search_in_app.",
            },
            "text": {
                "type": "STRING",
                "description": "Text to type, send, or tap (for type, send_message, tap_text).",
            },
            "pin": {
                "type": "STRING",
                "description": "Optional phone PIN to unlock the device if locked.",
            },
            "level": {
                "type": "INTEGER",
                "description": "Exact volume percentage 0-100 (for set_volume).",
            },
            "stream": {
                "type": "STRING",
                "description": "Volume stream: music (default), ring, alarm, notification, system.",
            },
            "goal": {
                "type": "STRING",
                "description": "Natural-language task or question (for task or screen).",
            },
            "key": {
                "type": "STRING",
                "description": "Key: home, back, recents, enter, wake, sleep, power, volume_up, volume_down, mute.",
            },
            "direction": {"type": "STRING", "description": "Scroll direction: up, down, left, right."},
            "clear_first": {"type": "BOOLEAN", "description": "Clear focused field before typing."},
            "press_enter": {"type": "BOOLEAN", "description": "Press Enter after typing."},
            "x": {"type": "INTEGER", "description": "Screen X pixel for tap/long_press."},
            "y": {"type": "INTEGER", "description": "Screen Y pixel for tap/long_press."},
            "x1": {"type": "INTEGER", "description": "Swipe start X."},
            "y1": {"type": "INTEGER", "description": "Swipe start Y."},
            "x2": {"type": "INTEGER", "description": "Swipe end X."},
            "y2": {"type": "INTEGER", "description": "Swipe end Y."},
            "address": {"type": "STRING", "description": "Wi-Fi debugging IP:PORT for connect."},
            "local_path": {"type": "STRING", "description": "Laptop file path for push/pull."},
            "remote_path": {"type": "STRING", "description": "Phone file path for push/pull."},
            "max_steps": {"type": "INTEGER", "description": "Max autonomous steps for task (default 8, max 15)."},
        },
        "required": ["action"],
    },
}


_NOTIFY_STOP = threading.Event()
_NOTIFY_STATE = {"running": False, "app_filter": ""}


def _notification_watch_loop(app_filter: str, player=None) -> None:
    seen: set[tuple[str, str, str]] = set()
    try:
        for n in android_bridge.get_notifications(limit=20):
            seen.add((n.get("package", ""), n.get("title", ""), n.get("text", "")))
        filt = (app_filter or "").strip().lower()
        while not _NOTIFY_STOP.is_set():
            time.sleep(4.0)
            if _NOTIFY_STOP.is_set():
                break
            try:
                notes = android_bridge.get_notifications(limit=20)
            except Exception:
                continue
            for n in notes:
                key = (n.get("package", ""), n.get("title", ""), n.get("text", ""))
                if key in seen:
                    continue
                seen.add(key)
                app_name = str(n.get("app") or n.get("package") or "Phone")
                if filt and filt not in app_name.lower() and filt not in key[0].lower():
                    continue
                line = f"[Phone • {app_name}] {n.get('title', '')}: {n.get('text', '')}"
                if player:
                    try:
                        player.write_log(line)
                    except Exception:
                        pass
                if player and hasattr(player, "request_say"):
                    try:
                        player.request_say(
                            f"Announce briefly in one sentence: new notification on {app_name} from {n.get('title', '')}: {n.get('text', '')}"
                        )
                    except Exception:
                        pass
    finally:
        _NOTIFY_STATE["running"] = False
        _NOTIFY_STATE["app_filter"] = ""


def _to_px(val, extent: int) -> int:
    try:
        n = float(val)
    except Exception:
        return extent // 2
    n = max(0.0, min(1000.0, n))
    return int(round((n / 1000.0) * extent))


def _run_phone_task(goal: str, pin: str, max_steps: int, player=None) -> None:
    """State-aware closed-loop autonomous Android operator."""
    history: list[str] = []
    try:
        if player:
            player.write_log(f"Android Operator started: {goal}")

        for step in range(1, max_steps + 1):
            # ALWAYS check awake/lock state before EVERY step (handles auto-lock & retries).
            if not android_bridge.is_screen_awake() or android_bridge.is_locked():
                ok_u, msg_u = android_bridge.ensure_awake_and_unlocked(pin=pin)
                history.append(f"[{step}] ensure_awake -> {msg_u}")
                if player:
                    player.write_log(f"Android [{step}/{max_steps}]: {msg_u}")
                if not ok_u:
                    return

            fg = android_bridge.get_foreground_package()
            w, h = android_bridge.screen_size()
            img = android_bridge.screenshot_pil()
            elements = android_bridge.ui_elements(max_items=60)
            compact_ui = [
                {
                    "text": e.get("text") or e.get("desc"),
                    "id": e.get("res_id"),
                    "cls": e.get("cls"),
                    "x": e["x"],
                    "y": e["y"],
                }
                for e in elements
                if (e.get("text") or e.get("desc") or "EditText" in (e.get("cls") or ""))
            ][:35]
            hist_block = "\n".join(history[-6:]) if history else "(none yet)"
            prompt = (
                "You are Aura, a state-aware autonomous Android operator.\n"
                f"PHONE RESOLUTION: {w}x{h} | FOREGROUND: {fg}\n"
                f"GOAL: {goal}\n"
                f"STEP: {step}/{max_steps}\n"
                f"UI ELEMENTS: {json.dumps(compact_ui, ensure_ascii=False)}\n"
                f"RECENT ACTIONS:\n{hist_block}\n\n"
                "Prefer semantic actions (open_app, search_in_app, tap_text, send_message, clear_box, "
                "close_app, close_all_recents) over raw coordinates whenever possible.\n"
                "Return JSON ONLY:\n"
                '{"action":"open_app","app":"WhatsApp Business","reason":"..."}\n'
                '{"action":"search_in_app","app":"WhatsApp","query":"Smit Vekariya","reason":"..."}\n'
                '{"action":"tap_text","text":"Smit Vekariya","reason":"..."}\n'
                '{"action":"send_message","text":"Hello!","reason":"..."}\n'
                '{"action":"clear_box","reason":"..."}\n'
                '{"action":"close_app","app":"YouTube","reason":"..."}\n'
                '{"action":"close_all_recents","reason":"..."}\n'
                '{"action":"tap","x":500,"y":500,"reason":"..."}\n'
                '{"action":"type","text":"hello","clear_first":true,"press_enter":false,"reason":"..."}\n'
                '{"action":"scroll","direction":"down","reason":"..."}\n'
                '{"action":"key","key":"back","reason":"..."}\n'
                '{"action":"wait","seconds":1.0}\n'
                '{"action":"done","summary":"..."}\n'
            )
            plan = gemini.as_json([img, prompt], tier=gemini.SMART)
            if not isinstance(plan, dict):
                if player:
                    player.write_log(f"Android Operator [{step}]: no valid plan.")
                break

            act = str(plan.get("action") or "").strip().lower()
            reason = str(plan.get("reason") or act)

            if act == "done":
                summary = str(plan.get("summary") or "Phone task finished.")
                if player:
                    player.write_log(f"Android Operator finished: {summary}")
                break
            if act == "open_app":
                _, msg = android_bridge.open_app(str(plan.get("app") or ""), pin=pin)
                history.append(f"[{step}] open_app -> {msg}")
            elif act == "search_in_app":
                _, msg = android_bridge.search_in_app(
                    str(plan.get("app") or ""), str(plan.get("query") or ""), pin=pin
                )
                history.append(f"[{step}] search_in_app -> {msg}")
            elif act == "tap_text":
                _, msg = android_bridge.tap_element(str(plan.get("text") or ""))
                history.append(f"[{step}] tap_text -> {msg}")
            elif act == "send_message":
                _, msg = android_bridge.send_chat_message(str(plan.get("text") or ""))
                history.append(f"[{step}] send_message -> {msg}")
            elif act == "clear_box":
                _, msg = android_bridge.clear_chat_box()
                history.append(f"[{step}] clear_box -> {msg}")
            elif act == "close_app":
                _, msg = android_bridge.close_app(str(plan.get("app") or ""))
                history.append(f"[{step}] close_app -> {msg}")
            elif act == "close_all_recents":
                _, msg = android_bridge.close_all_recents()
                history.append(f"[{step}] close_all_recents -> {msg}")
            elif act == "tap":
                px = int(plan["x"]) if plan.get("x") is not None else _to_px(plan.get("nx"), w)
                py = int(plan["y"]) if plan.get("y") is not None else _to_px(plan.get("ny"), h)
                ok = android_bridge.tap(px, py)
                history.append(f"[{step}] tap({px},{py}) '{reason}' ok={ok}")
            elif act == "type":
                ok = android_bridge.type_text(
                    str(plan.get("text") or ""),
                    press_enter=bool(plan.get("press_enter", False)),
                    clear_first=bool(plan.get("clear_first", False)),
                )
                history.append(f"[{step}] type ok={ok}")
            elif act == "scroll":
                ok = android_bridge.scroll(str(plan.get("direction") or "down"))
                history.append(f"[{step}] scroll ok={ok}")
            elif act == "key":
                ok = android_bridge.press_key(str(plan.get("key") or "home"))
                history.append(f"[{step}] key ok={ok}")
            elif act == "wait":
                time.sleep(max(0.3, min(4.0, float(plan.get("seconds") or 1.0))))
                history.append(f"[{step}] wait")
            else:
                history.append(f"[{step}] unknown action: {act}")
                break

            if player:
                player.write_log(f"Android [{step}/{max_steps}]: {history[-1]}")
            time.sleep(0.75)
        else:
            if player:
                player.write_log(f"Android Operator reached max steps ({max_steps}).")
    except Exception as e:
        if player:
            try:
                player.write_log(f"Android Operator error: {e}")
            except Exception:
                pass


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "status").strip().lower()
        pin = str(params.get("pin") or "").strip()

        if action == "status":
            st = android_bridge.get_status()
            if not st.get("connected"):
                return outcome.failed("android_control", st.get("message") or "Phone not connected")
            return outcome.done("android_control", **st)

        if action == "unlock":
            ok, msg = android_bridge.ensure_awake_and_unlocked(pin=pin)
            return outcome.done("android_control", message=msg) if ok else outcome.failed("android_control", msg)

        if action == "connect":
            msg = android_bridge.connect_wireless(str(params.get("address") or ""))
            return outcome.done("android_control", result=msg)

        if action == "open_app":
            app = str(params.get("app") or "").strip()
            if not app:
                return outcome.ask("android_control", "which app to open on your phone")
            ok, msg = android_bridge.open_app(app, pin=pin)
            return outcome.done("android_control", message=msg) if ok else outcome.failed("android_control", msg)

        if action == "close_app":
            app = str(params.get("app") or "").strip()
            if not app:
                return outcome.ask("android_control", "which app to close on your phone")
            ok, msg = android_bridge.close_app(app)
            return outcome.done("android_control", message=msg) if ok else outcome.failed("android_control", msg)

        if action == "close_all_recents":
            ok, msg = android_bridge.close_all_recents()
            return outcome.done("android_control", message=msg) if ok else outcome.failed("android_control", msg)

        if action == "search_in_app":
            app = str(params.get("app") or "").strip()
            query = str(params.get("query") or params.get("text") or "").strip()
            if not app or not query:
                return outcome.ask("android_control", "which app and what to search for")
            ok, msg = android_bridge.search_in_app(app, query, pin=pin)
            return outcome.done("android_control", message=msg) if ok else outcome.failed("android_control", msg)

        if action == "tap_text":
            target = str(params.get("text") or "").strip()
            if not target:
                return outcome.ask("android_control", "which button or text to tap on your phone")
            ok, msg = android_bridge.tap_element(target)
            return outcome.done("android_control", message=msg) if ok else outcome.failed("android_control", msg)

        if action == "send_message":
            txt = str(params.get("text") or "").strip()
            if not txt:
                return outcome.ask("android_control", "what message text to send")
            ok, msg = android_bridge.send_chat_message(txt)
            return outcome.done("android_control", message=msg) if ok else outcome.failed("android_control", msg)

        if action == "clear_box":
            ok, msg = android_bridge.clear_chat_box()
            return outcome.done("android_control", message=msg) if ok else outcome.failed("android_control", msg)

        if action == "set_volume":
            if params.get("level") is None:
                return outcome.ask("android_control", "what volume percentage (0-100) to set on your phone")
            ok, msg = android_bridge.set_volume(int(params["level"]), stream=str(params.get("stream") or "music"))
            return outcome.done("android_control", message=msg) if ok else outcome.failed("android_control", msg)

        if action == "mirror":
            ok, msg = android_bridge.start_scrcpy()
            if ok:
                return outcome.done("android_control", engine="scrcpy-60fps", message=msg)
            if player and hasattr(player, "set_phone_mirror"):
                player.set_phone_mirror(True)
                return outcome.done("android_control", engine="hud-fallback", message="Live Android phone mirror opened on your HUD.")
            return outcome.failed("android_control", msg or "Phone mirror unavailable.")

        if action == "close_mirror":
            closed_scrcpy, msg = android_bridge.stop_scrcpy()
            if player and hasattr(player, "set_phone_mirror"):
                player.set_phone_mirror(False)
            return outcome.done("android_control", message=msg if closed_scrcpy else "Phone mirror closed.")

        if action == "beam_screen":
            import tempfile
            from pathlib import Path
            from plugins import telegram_beam
            raw = android_bridge.screenshot_bytes()
            tmp = Path(tempfile.gettempdir()) / "aura_android_screen.png"
            tmp.write_bytes(raw)
            res = str(telegram_beam.run({"action": "file", "file_path": str(tmp)}, player=player))
            return outcome.done("android_control", message="Beamed Android phone screen to Telegram.") if res.startswith("status=done") else outcome.failed("android_control", res)

        if action == "enable_wireless":
            ok, msg = android_bridge.enable_wireless()
            return outcome.done("android_control", message=msg) if ok else outcome.failed("android_control", msg)

        if action == "watch_notifications":
            if _NOTIFY_STATE.get("running"):
                return outcome.done("android_control", message="Phone notification watcher is already running.")
            app_filter = str(params.get("app") or "").strip()
            _NOTIFY_STOP.clear()
            _NOTIFY_STATE["running"] = True
            _NOTIFY_STATE["app_filter"] = app_filter
            threading.Thread(
                target=_notification_watch_loop,
                args=(app_filter, player),
                daemon=True,
                name="aura-phone-notify-watch",
            ).start()
            scope = f" for {app_filter}" if app_filter else ""
            return outcome.done("android_control", message=f"Watching phone notifications{scope} in the background.")

        if action == "stop_watch_notifications":
            _NOTIFY_STOP.set()
            _NOTIFY_STATE["running"] = False
            return outcome.done("android_control", message="Stopped watching phone notifications.")

        if action == "tap":
            if params.get("x") is None or params.get("y") is None:
                return outcome.failed("android_control", "x and y coordinates are required")
            ok = android_bridge.tap(int(params["x"]), int(params["y"]))
            return outcome.done("android_control", tapped=[int(params["x"]), int(params["y"])]) if ok else outcome.failed("android_control", "tap failed")

        if action == "long_press":
            if params.get("x") is None or params.get("y") is None:
                return outcome.failed("android_control", "x and y coordinates are required")
            ok = android_bridge.long_press(int(params["x"]), int(params["y"]))
            return outcome.done("android_control", long_pressed=[int(params["x"]), int(params["y"])]) if ok else outcome.failed("android_control", "long_press failed")

        if action == "swipe":
            ok = android_bridge.swipe(
                int(params.get("x1", 500)),
                int(params.get("y1", 1500)),
                int(params.get("x2", 500)),
                int(params.get("y2", 500)),
            )
            return outcome.done("android_control", swiped=True) if ok else outcome.failed("android_control", "swipe failed")

        if action == "scroll":
            d = str(params.get("direction") or "down")
            ok = android_bridge.scroll(d)
            return outcome.done("android_control", scrolled=d) if ok else outcome.failed("android_control", "scroll failed")

        if action == "type":
            txt = str(params.get("text") or "")
            if not txt:
                return outcome.ask("android_control", "what text to type on the phone")
            ok = android_bridge.type_text(
                txt,
                press_enter=bool(params.get("press_enter", False)),
                clear_first=bool(params.get("clear_first", False)),
            )
            return outcome.done("android_control", typed=True) if ok else outcome.failed("android_control", "type failed")

        if action == "key":
            k = str(params.get("key") or "home")
            ok = android_bridge.press_key(k)
            return outcome.done("android_control", key=k) if ok else outcome.failed("android_control", f"unknown or failed key: {k}")

        if action == "list_apps":
            pkgs = android_bridge.list_packages(third_party_only=True)
            return outcome.done("android_control", count=len(pkgs), apps=pkgs)

        if action == "notifications":
            notes = android_bridge.get_notifications(limit=15)
            if not notes:
                return outcome.done("android_control", count=0, message="No readable notifications right now.")
            return outcome.done("android_control", count=len(notes), notifications=notes)

        if action == "push":
            local_p = str(params.get("local_path") or "").strip()
            remote_p = str(params.get("remote_path") or "/sdcard/Download/").strip()
            if not local_p:
                return outcome.failed("android_control", "local_path is required")
            ok, msg = android_bridge.push_file(local_p, remote_p)
            return outcome.done("android_control", result=msg) if ok else outcome.failed("android_control", msg)

        if action == "pull":
            remote_p = str(params.get("remote_path") or "").strip()
            local_p = str(params.get("local_path") or ".").strip()
            if not remote_p:
                return outcome.failed("android_control", "remote_path is required")
            ok, msg = android_bridge.pull_file(remote_p, local_p)
            return outcome.done("android_control", result=msg) if ok else outcome.failed("android_control", msg)

        if action == "screen":
            st = android_bridge.get_status()
            if not st.get("connected"):
                return outcome.failed("android_control", st.get("message") or "Phone not connected")
            if not st.get("screen_awake"):
                return outcome.done("android_control", screen_awake=False, locked=st.get("locked"), message="The phone screen is currently OFF.")
            goal = str(params.get("goal") or "Describe clearly what is on the Android phone screen right now.")
            img = android_bridge.screenshot_pil()
            ans = gemini.text([img, goal], tier=gemini.SMART)
            return outcome.done(
                "android_control",
                foreground_app=st.get("foreground_app"),
                locked=st.get("locked"),
                screen_analysis=str(ans or "Could not analyze screen."),
            )

        if action == "task":
            goal = str(params.get("goal") or "").strip()
            if not goal:
                return outcome.ask("android_control", "what task to perform on your Android phone")
            max_steps = max(1, min(15, int(params.get("max_steps") or 8)))
            threading.Thread(
                target=_run_phone_task,
                args=(goal, pin, max_steps, player),
                daemon=True,
                name="aura-android-operator",
            ).start()
            return outcome.started("android_control", goal=goal, max_steps=max_steps)

        return outcome.failed("android_control", f"Unknown action: {action}")
    except Exception as e:
        return outcome.failed("android_control", str(e))
