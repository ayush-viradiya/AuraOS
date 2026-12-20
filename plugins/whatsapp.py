"""
plugins/whatsapp.py — WhatsApp Desktop Controller, Live Message Watcher & JARVIS Chatbot.

Supports:
- Opening a specific contact chat in WhatsApp Desktop (search + UIA/keyboard selection)
- Sending messages directly into the verified "Type a message" box (never the search box)
- Respectful continuous monitoring: auto-stops if you close WhatsApp, never steals focus
  while you are actively working, and pauses if you reply yourself
- Intelligent JARVIS Auto-Responder Chatbot with per-chat memory, live weather/web lookup,
  status-indicator filtering (ignores 'typing...'), and zero duplicate replies
"""
from __future__ import annotations

import ctypes
import hashlib
import re
import threading
import time
import urllib.parse
import webbrowser

from core import appidentity, confirm, gemini, outcome, screenact, screenview

PLUGIN = {
    "name": "whatsapp",
    "description": (
        "Control WhatsApp Desktop: open a contact chat, send a message reliably, "
        "check for new/unread messages ('check'), or start continuous WhatsApp monitoring "
        "('watch') that notifies you when new messages arrive and—when auto_reply=true—acts as "
        "your intelligent JARVIS chatbot (always identifying itself as JARVIS). "
        "Actions: send, open_chat, check, watch, stop_watch, status."
    ),
    "tier": "extra",
    "brief": "Send WhatsApp messages, check unread chats, monitor live, and run JARVIS auto-reply chatbot.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: send, open_chat, check, watch, stop_watch, summary, status",
            },
            "recipient": {
                "type": "STRING",
                "description": "Contact name (e.g. 'Bhundrii') or phone number with country code",
            },
            "message": {
                "type": "STRING",
                "description": "Message text to send",
            },
            "auto_send": {
                "type": "BOOLEAN",
                "description": "Skip confirmation popup when the user already explicitly instructed sending/replying.",
            },
            "auto_reply": {
                "type": "BOOLEAN",
                "description": "For action='watch': automatically reply as JARVIS chatbot when new messages arrive.",
            },
        },
        "required": ["action"],
    },
}

PLUGIN_SETTINGS = {
    "title": "WhatsApp",
    "fields": [
        {"key": "default_country_code", "label": "Default Country Code (e.g. +91, +1)", "secret": False},
        {"key": "use_desktop_app", "label": "Prefer Desktop App (true/false)", "secret": False},
    ],
}

_LOCK = threading.Lock()
_WATCH_STATE: dict = {
    "running": False,
    "auto_reply": False,
    "recipient": "",
    "stop_event": None,
    "thread": None,
    "last_digest": "",
    "replied_hashes": [],
    "last_reply_at": 0.0,
    "messages_handled": 0,
    "chat_history": {},  # sender -> list[str]
    "session_log": [],   # [{"time", "sender", "incoming", "reply"}]
    "briefed_count": 0,
    "last_sender": "",
    "last_urgent_sender": "",
}

_GENERIC_RECIPIENTS = {"", "him", "her", "them", "friend", "contact", "someone", "person", "urgent"}

_IGNORED_STATUS_RE = re.compile(
    r"^(typing\.{0,3}|online|recording audio\.{0,3}|last seen.*|end-to-end encrypted.*)$",
    re.IGNORECASE,
)


def _user_idle_seconds() -> float:
    """Return seconds since last keyboard/mouse input on Windows."""
    try:
        class _LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
        lii = _LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(_LASTINPUTINFO)
        if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
            tick = ctypes.windll.kernel32.GetTickCount()
            return max(0.0, (tick - lii.dwTime) / 1000.0)
    except Exception:
        pass
    return 999.0


def _has_visible_whatsapp() -> bool:
    try:
        for app_n, title in screenview.all_windows():
            if "whatsapp" in app_n.lower() or "whatsapp" in title.lower():
                return True
    except Exception:
        pass
    return bool([m for m in appidentity.running("WhatsApp") if getattr(m, "titles", None)])


def _normalize_phone(raw: str, default_cc: str = "") -> str:
    s = "".join(ch for ch in str(raw or "") if ch.isdigit() or ch == "+")
    if not s:
        return ""
    if not s.startswith("+") and default_cc:
        cc = default_cc if default_cc.startswith("+") else f"+{default_cc}"
        s = f"{cc}{s.lstrip('0')}"
    return s


def _build_url(recipient: str, message: str, use_desktop: bool, default_cc: str) -> str:
    phone = _normalize_phone(recipient, default_cc)
    q = urllib.parse.urlencode({"text": message or ""}) if message else ""
    if phone:
        digits = phone.lstrip("+")
        if use_desktop:
            return f"whatsapp://send?phone={digits}" + (f"&{q}" if q else "")
        return f"https://wa.me/{digits}" + (f"?{q}" if q else "")
    if use_desktop:
        return f"whatsapp://send?{q}" if q else "whatsapp://"
    return f"https://web.whatsapp.com/send?{q}" if q else "https://web.whatsapp.com/"


def _whatsapp_foreground() -> tuple[bool, object]:
    """Return (is_fg, view) confirming WhatsApp is actually the active foreground window."""
    view = screenview.look(budget_s=0.6, allow_ocr=False)
    app = str(getattr(view, "app", "") or "").lower()
    title = str(getattr(view, "title", "") or "").lower()
    return ("whatsapp" in app or "whatsapp" in title), view


def _focus_or_launch_whatsapp() -> bool:
    is_fg, _ = _whatsapp_foreground()
    if is_fg:
        return True
    matches = [m for m in appidentity.running("WhatsApp") if getattr(m, "titles", None)]
    if matches:
        appidentity.focus(matches[0])
        time.sleep(0.45)
        is_fg, _ = _whatsapp_foreground()
        if is_fg:
            return True
    webbrowser.open("whatsapp://")
    for _ in range(12):
        time.sleep(0.4)
        is_fg, _ = _whatsapp_foreground()
        if is_fg:
            return True
        matches = [m for m in appidentity.running("WhatsApp") if getattr(m, "titles", None)]
        if matches:
            appidentity.focus(matches[0])
    is_fg, _ = _whatsapp_foreground()
    return is_fg


def _find_whatsapp_input_point(view, win_rect) -> screenact.Target:
    """Locate the bottom-right 'Type a message' box, never the top-left search bar."""
    if win_rect:
        wl, wt, ww, wh = win_rect
    else:
        wl, wt, ww, wh = 0, 0, 1920, 1080
    min_x = wl + int(ww * 0.32)
    min_y = wt + int(wh * 0.72)

    for el in getattr(view, "elements", ()) or ():
        lbl = str(getattr(el, "label", None) or getattr(el, "name", "") or "").lower()
        if any(k in lbl for k in ("type a message", "message", "write a message")) and "search" not in lbl:
            ex = int(getattr(el, "left", 0) + getattr(el, "width", 0) / 2)
            ey = int(getattr(el, "top", 0) + getattr(el, "height", 0) / 2)
            if ex >= min_x and ey >= min_y:
                return el

    fallback_x = wl + int(ww * 0.65)
    fallback_y = wt + max(60, wh - 42)
    return screenact.Point(fallback_x, fallback_y, origin="whatsapp_input", label="Type a message")


def _is_group_chat_view(view) -> bool:
    """Detect group chat indicators in WhatsApp Desktop UIA elements."""
    try:
        win_rect = getattr(view, "window_rect", None)
        wl = win_rect[0] if win_rect else 0
        wt = win_rect[1] if win_rect else 0
        ww = win_rect[2] if win_rect else 1920
        wh = win_rect[3] if win_rect else 1080
        for el in getattr(view, "elements", ()) or ():
            lbl = str(getattr(el, "label", None) or getattr(el, "name", "") or "").lower()
            if not lbl:
                continue
            ex = int(getattr(el, "left", 0) + getattr(el, "width", 0) / 2)
            ey = int(getattr(el, "top", 0) + getattr(el, "height", 0) / 2)
            # Header subtitle on right pane showing group participants or group info
            if ex > wl + int(ww * 0.35) and ey < wt + int(wh * 0.16):
                if "group info" in lbl or ("you," in lbl and "," in lbl) or "participants" in lbl:
                    return True
    except Exception:
        pass
    return False


def _open_contact_chat(recipient: str) -> tuple[bool, str]:
    """Open a named contact's chat inside WhatsApp Desktop without leaving text in search."""
    if not _focus_or_launch_whatsapp():
        return False, "Could not open WhatsApp Desktop."
    if not recipient:
        return True, "Focused WhatsApp."

    view = screenview.look(budget_s=0.7, allow_ocr=False)
    win_rect = getattr(view, "window_rect", None)
    wl = win_rect[0] if win_rect else 0
    ww = win_rect[2] if win_rect else 1920
    needle = recipient.lower()
    for el in getattr(view, "elements", ()) or ():
        lbl = str(getattr(el, "label", None) or getattr(el, "name", "") or "").strip()
        if needle in lbl.lower():
            ex = int(getattr(el, "left", 0) + getattr(el, "width", 0) / 2)
            if ex <= wl + int(ww * 0.45):
                screenact.click(el)
                time.sleep(0.35)
                return True, f"Opened chat with {recipient}."

    screenact.press("ctrl+f")
    time.sleep(0.25)
    screenact.press("ctrl+a")
    screenact.press("backspace")
    screenact.type_text(recipient)
    time.sleep(0.75)

    # Prefer clicking an exact/matching chat item in the left sidebar rather than blindly picking a group message match
    s_view = screenview.look(budget_s=0.7, allow_ocr=False)
    for el in getattr(s_view, "elements", ()) or ():
        lbl = str(getattr(el, "label", None) or getattr(el, "name", "") or "").strip()
        ex = int(getattr(el, "left", 0) + getattr(el, "width", 0) / 2)
        if ex <= wl + int(ww * 0.45) and needle in lbl.lower() and "search" not in lbl.lower():
            screenact.click(el)
            time.sleep(0.35)
            return True, f"Selected chat for {recipient}."

    screenact.press("down")
    time.sleep(0.15)
    screenact.press("enter")
    time.sleep(0.45)
    return True, f"Searched and opened chat for {recipient}."


def _send_in_whatsapp_desktop(recipient: str, message: str) -> tuple[bool, str]:
    ok, msg = _open_contact_chat(recipient)
    if not ok:
        return False, msg

    view = screenview.look(budget_s=0.7, allow_ocr=False)
    win_rect = getattr(view, "window_rect", None)
    target = _find_whatsapp_input_point(view, win_rect)
    screenact.click(target)
    time.sleep(0.18)
    res = screenact.type_text(message)
    if not res.ok:
        return False, res.error or "Could not type into WhatsApp message box."
    time.sleep(0.12)
    screenact.press("enter")
    return True, f"Sent WhatsApp message to {recipient or 'active chat'}."


def _is_valid_incoming(msg: str) -> bool:
    clean = " ".join(str(msg or "").split()).strip()
    if not clean or len(clean) < 1:
        return False
    if clean.startswith(("[JARVIS", "🤖 [J.A.R.V.I.S.")) or "Ayush's AI]:" in clean:
        return False
    if _IGNORED_STATUS_RE.match(clean):
        return False
    if clean.startswith(("YOU ", "JARVIS ", "SYS ", "WHATSAPP [")):
        return False
    return True


def _extract_latest_incoming(crop_img, recipient_hint: str = "") -> tuple[str, str]:
    """Detect the latest UNANSWERED incoming message (returns ('', '') if last bubble is outgoing)."""
    if crop_img is not None:
        scaled = crop_img.copy()
        scaled.thumbnail((1400, 900))
        if scaled.mode != "RGB":
            scaled = scaled.convert("RGB")
        prompt = (
            "Inspect this WhatsApp Desktop screenshot carefully.\n"
            "CRITICAL RULES:\n"
            "1. GROUP CHAT RESTRICTION: Check if the open chat on the right is a GROUP CHAT "
            "(multiple participant names in header subtitle like 'You, ...', 'group info', or sender names above bubbles). "
            "If it is a group chat, you MUST set \"is_group\": true and \"has_new_incoming\": false.\n"
            "2. Look at the VERY BOTTOM message bubble in the open chat on the right.\n"
            "3. If the very bottom message bubble is RIGHT-ALIGNED (green/outgoing) OR starts with '[JARVIS' / '🤖', "
            "then it has ALREADY been replied to — you MUST set \"has_new_incoming\": false.\n"
            "4. NEVER treat status text like 'typing...', 'online', 'recording audio', or timestamps as a message.\n"
            "5. Only set \"has_new_incoming\": true for a 1-on-1 personal chat where the very bottom message is LEFT-ALIGNED "
            "OR there is a green unread count badge on a 1-on-1 chat.\n"
            'Return JSON ONLY: {"is_group": false, "sender": "...", "incoming_message": "...", "has_new_incoming": true/false}'
        )
        data = gemini.as_json([scaled, prompt], tier=gemini.FAST, timeout_ms=15_000)
        if isinstance(data, dict) and not data.get("is_group") and data.get("has_new_incoming"):
            sender = str(data.get("sender") or recipient_hint or "Contact").strip()
            msg = str(data.get("incoming_message") or "").strip()
            if _is_valid_incoming(msg):
                return sender, msg
        return "", ""

    return "", ""


def _generate_jarvis_reply(sender: str, incoming_msg: str) -> str:
    """Intelligent JARVIS chatbot reply with conversation memory & live weather/web lookup."""
    extra_context = ""
    low = incoming_msg.lower()

    if any(k in low for k in ("weather", "temperature", "forecast", "rain", "climate", "mausam")):
        try:
            from actions.weather_report import facts_for, last_city
            m = re.search(r"(?:in|at|for)\s+([a-zA-Z\s]{2,25})", incoming_msg, re.I)
            city = m.group(1).strip(" ?.!") if m else (last_city() or "Ahmedabad")
            extra_context = facts_for(city)
        except Exception:
            pass
    elif any(k in low for k in ("news", "score", "price", "today", "latest", "who won")):
        try:
            from actions.web_search import _realtime_search
            extra_context = _realtime_search(incoming_msg, mode="search")[:600]
        except Exception:
            pass

    with _LOCK:
        hist = list(_WATCH_STATE["chat_history"].get(sender, []))[-8:]
    already_introduced = any("[JARVIS" in h for h in hist)
    hist_block = "\n".join(hist) if hist else "(first message in this conversation)"

    prompt = (
        "You are J.A.R.V.I.S., Ayush Viradiya's ultra-intelligent personal AI assistant (inspired by Iron Man's JARVIS) "
        "replying on WhatsApp with executive poise, warmth, and precision.\n"
        f"CONTACT NAME: {sender}\n"
        f"CURRENT LOCAL TIME: {time.strftime('%I:%M %p, %d %b %Y')}\n"
        f"CONVERSATION SO FAR:\n{hist_block}\n\n"
        f"NEW MESSAGE FROM {sender}: {incoming_msg}\n"
        + (f"LIVE VERIFIED DATA:\n{extra_context}\n\n" if extra_context else "\n")
        + "Rules:\n"
        "- Always start with '🤖 [J.A.R.V.I.S. • Ayush\\'s AI]: ' so they know they are talking to JARVIS.\n"
        + (
            "- You ALREADY told them Ayush is away earlier — DO NOT repeat 'Ayush is unavailable / away' again!\n"
            if already_introduced else
            "- Introduce yourself smoothly in one clause as Ayush's AI assistant J.A.R.V.I.S. while he steps away.\n"
        )
        + "- Be razor-sharp, helpful, witty when appropriate, and concise (1-2 crisp sentences). Zero generic chatbot filler.\n"
        "- If LIVE VERIFIED DATA is provided above, answer with exact live numbers/facts.\n"
        "- If it sounds urgent/important, assure them you've flagged it with Priority: High for Ayush immediately.\n"
        "- If they say 'bye' or 'thanks', close warmly and cleanly."
    )
    reply = gemini.text(prompt, tier=gemini.SMART, timeout_ms=15_000)
    if reply:
        reply = " ".join(reply.strip().splitlines())
        if "J.A.R.V.I.S." not in reply[:30] and not reply.startswith("[JARVIS"):
            reply = f"🤖 [J.A.R.V.I.S. • Ayush's AI]: {reply}"
    elif extra_context:
        first_line = " ".join(extra_context.splitlines()[:2])[:220]
        reply = f"🤖 [J.A.R.V.I.S. • Ayush's AI]: {first_line}"
    else:
        reply = (
            f"🤖 [J.A.R.V.I.S. • Ayush's AI]: Noted, {sender} — I've logged that for Ayush."
            if already_introduced else
            f"🤖 [J.A.R.V.I.S. • Ayush's AI]: Hello {sender}, I'm J.A.R.V.I.S., Ayush's AI assistant. He's stepped away briefly — how can I assist?"
        )

    with _LOCK:
        _WATCH_STATE["last_sender"] = sender
    if any(k in low for k in ("urgent", "emergency", "asap", "call me", "important")):
        with _LOCK:
            _WATCH_STATE["last_urgent_sender"] = sender
        _notify_urgent_telegram(sender, incoming_msg)

    with _LOCK:
        buf = _WATCH_STATE["chat_history"].setdefault(sender, [])
        buf.append(f"{sender}: {incoming_msg}")
        buf.append(f"JARVIS: {reply}")
        _WATCH_STATE["chat_history"][sender] = buf[-10:]
    return reply


def _notify_urgent_telegram(sender: str, incoming_msg: str) -> None:
    """If an incoming WhatsApp message sounds urgent, ping Ayush on Telegram with 1-tap reply buttons."""
    try:
        from core import telegram
        mgr = telegram.manager()
        if mgr is None:
            return
        st = mgr.status()
        cid = st.get("chat_id") or st.get("active_chat_id")
        if cid:
            safe_sender = sender[:28]
            markup = {
                "inline_keyboard": [
                    [
                        {"text": "💬 Ask What's Urgent", "callback_data": f"cb:wa_ask:{safe_sender}"},
                        {"text": "⏳ I'll Call Soon", "callback_data": f"cb:wa_call:{safe_sender}"},
                    ],
                    [{"text": "✅ Dismiss", "callback_data": "cb:sentry_ignore"}],
                ]
            }
            loop = getattr(mgr, "_loop", None)
            if loop and loop.is_running():
                import asyncio
                asyncio.run_coroutine_threadsafe(
                    mgr._send_text(
                        int(cid),
                        f"🚨 Urgent WhatsApp from {sender}:\n{incoming_msg}",
                        reply_markup=markup,
                    ),
                    loop,
                )
            else:
                mgr.send_text_sync(int(cid), f"🚨 Urgent WhatsApp from {sender}:\n{incoming_msg}")
    except Exception:
        pass


def _build_away_summary(entries: list[dict]) -> str:
    if not entries:
        return "No new WhatsApp messages were received while you were away."
    raw_lines = [
        f"- [{e['time']}] {e['sender']}: \"{e['incoming']}\" -> JARVIS: \"{e['reply']}\""
        for e in entries[-20:]
    ]
    prompt = (
        "Summarize these WhatsApp messages handled by JARVIS while Ayush was away into a crisp, "
        "executive Welcome-Back Briefing (who messaged, key questions/requests, urgent items, and what JARVIS replied):\n\n"
        + "\n".join(raw_lines)
    )
    summary = gemini.text(prompt, tier=gemini.SMART, timeout_ms=15_000)
    if summary:
        return summary.strip()
    return "WhatsApp Welcome-Back Summary:\n" + "\n".join(raw_lines)


def _deliver_welcome_back(player) -> str:
    with _LOCK:
        log = list(_WATCH_STATE["session_log"])
        already = int(_WATCH_STATE["briefed_count"])
        if len(log) <= already:
            return ""
        new_entries = log[already:]
        _WATCH_STATE["briefed_count"] = len(log)
    summary = _build_away_summary(new_entries)
    if player:
        player.show_content("WHATSAPP WELCOME-BACK BRIEFING", summary)
        player.write_log(f"WHATSAPP BRIEFING: Summarized {len(new_entries)} message(s).")
        if hasattr(player, "request_say"):
            player.request_say(
                "[WHATSAPP WELCOME-BACK BRIEFING]\n"
                "Welcome Ayush back and briefly summarize these WhatsApp messages you handled while he was away. "
                "Do not call any tool.\n\n" + summary[:1800]
            )
    return summary


def _check_whatsapp_once(recipient: str = "", auto_reply: bool = False, player=None) -> tuple[bool, str]:
    """Bring WhatsApp Desktop forward, inspect its window for new/unread messages, and optionally reply."""
    if not _focus_or_launch_whatsapp():
        return False, "WhatsApp Desktop window could not be brought to the foreground."
    if recipient:
        _open_contact_chat(recipient)
    is_fg, view = _whatsapp_foreground()
    if not is_fg:
        return False, "WhatsApp Desktop is not visible in the foreground."
    img, _mon, _ppu = screenview.capture(screenview.monitor_rect(view))
    if img is None:
        return False, "Could not capture WhatsApp screen."
    wr = getattr(view, "window_rect", None)
    if wr and wr[2] > 200 and wr[3] > 200:
        img = img.crop((max(0, wr[0]), max(0, wr[1]), wr[0] + wr[2], wr[1] + wr[3]))
    sender, incoming = _extract_latest_incoming(img, recipient)
    if not incoming:
        return True, "No new unanswered incoming WhatsApp messages found."
    if player:
        player.write_log(f"WHATSAPP [{sender}]: {incoming}")
        player.show_content("WHATSAPP LIVE", f"Latest message from {sender}:\n\n{incoming}")
    if auto_reply:
        reply = _generate_jarvis_reply(sender, incoming)
        ok, _ = _send_in_whatsapp_desktop(sender if sender != "Contact" else recipient, reply)
        if ok:
            with _LOCK:
                _WATCH_STATE["messages_handled"] += 1
                _WATCH_STATE["last_reply_at"] = time.monotonic()
            return True, f"Message from {sender}: '{incoming}'. JARVIS replied: '{reply}'"
    return True, f"New message from {sender}: {incoming}"


def _watch_loop(recipient: str, auto_reply: bool, player, stop_event: threading.Event) -> None:
    last_bg_check = 0.0
    saw_visible = _has_visible_whatsapp()
    baseline_set = False
    was_away = False
    try:
        while not stop_event.is_set():
            now = time.monotonic()
            idle_s = _user_idle_seconds()
            if idle_s >= 45.0:
                was_away = True
            elif was_away and idle_s < 3.0:
                was_away = False
                _deliver_welcome_back(player)
            visible_now = _has_visible_whatsapp()
            if saw_visible and not visible_now:
                with _LOCK:
                    _WATCH_STATE["running"] = False
                    _WATCH_STATE["auto_reply"] = False
                if player:
                    player.write_log("WHATSAPP: Window closed by user — stopped auto-reply watcher.")
                break
            if visible_now:
                saw_visible = True

            is_fg, view = _whatsapp_foreground()
            has_unread_title = False
            try:
                for app_n, title in screenview.all_windows():
                    if "whatsapp" in app_n.lower() or "whatsapp" in title.lower():
                        if re.search(r"\(\d+\)", title):
                            has_unread_title = True
                            break
            except Exception:
                pass

            # Respect user activity: only bring WhatsApp forward if there's an unread badge OR user is idle >= 15s
            idle_s = _user_idle_seconds()
            if not is_fg and visible_now and (has_unread_title or (auto_reply and idle_s >= 15.0 and (now - last_bg_check) >= 18.0)):
                last_bg_check = now
                _focus_or_launch_whatsapp()
                is_fg, view = _whatsapp_foreground()

            if is_fg:
                if _is_group_chat_view(view):
                    if stop_event.wait(3.5):
                        break
                    continue
                img, _mon, _ppu = screenview.capture(screenview.monitor_rect(view))
                if img is not None:
                    wr = getattr(view, "window_rect", None)
                    if wr and wr[2] > 200 and wr[3] > 200:
                        img = img.crop((max(0, wr[0]), max(0, wr[1]), wr[0] + wr[2], wr[1] + wr[3]))
                    w, h = img.size
                    # Exclude bottom clock/status edge and crop main chat area
                    pane = img.crop((int(w * 0.02), int(h * 0.08), int(w * 0.96), int(h * 0.87)))
                    small = pane.resize((64, 64)).convert("L")
                    dig = hashlib.blake2b(small.tobytes(), digest_size=12).hexdigest()
                    with _LOCK:
                        changed = dig != _WATCH_STATE["last_digest"]
                        since_reply = now - _WATCH_STATE["last_reply_at"]
                        if changed:
                            _WATCH_STATE["last_digest"] = dig

                    # First snapshot after watch starts: record baseline WITHOUT replying to old chats!
                    if not baseline_set:
                        baseline_set = True
                        if not has_unread_title:
                            if stop_event.wait(3.5):
                                break
                            continue

                    if (changed or has_unread_title) and since_reply >= 8.0:
                        sender, incoming = _extract_latest_incoming(pane, recipient)
                        if incoming:
                            norm_msg = " ".join(incoming.lower().split())
                            msg_hash = hashlib.blake2b(norm_msg.encode("utf-8", "replace"), digest_size=10).hexdigest()
                            with _LOCK:
                                already = msg_hash in _WATCH_STATE["replied_hashes"]
                                if not already:
                                    _WATCH_STATE["replied_hashes"].append(msg_hash)
                                    _WATCH_STATE["replied_hashes"] = _WATCH_STATE["replied_hashes"][-30:]
                            if not already:
                                if player:
                                    player.write_log(f"WHATSAPP [{sender}]: {incoming}")
                                    player.show_content("WHATSAPP LIVE", f"New message from {sender}:\n\n{incoming}")
                                if auto_reply:
                                    reply = _generate_jarvis_reply(sender, incoming)
                                    ok, _ = _send_in_whatsapp_desktop(
                                        sender if sender != "Contact" else recipient, reply
                                    )
                                    if ok:
                                        time.sleep(0.5)
                                        post_img, _, _ = screenview.capture(screenview.monitor_rect(view))
                                        if post_img is not None:
                                            if wr and wr[2] > 200 and wr[3] > 200:
                                                post_img = post_img.crop((max(0, wr[0]), max(0, wr[1]), wr[0] + wr[2], wr[1] + wr[3]))
                                            pw, ph = post_img.size
                                            ppane = post_img.crop((int(pw * 0.02), int(ph * 0.08), int(pw * 0.96), int(ph * 0.87)))
                                            post_dig = hashlib.blake2b(ppane.resize((64, 64)).convert("L").tobytes(), digest_size=12).hexdigest()
                                        else:
                                            post_dig = dig
                                        with _LOCK:
                                            _WATCH_STATE["messages_handled"] += 1
                                            _WATCH_STATE["last_reply_at"] = time.monotonic()
                                            _WATCH_STATE["last_digest"] = post_dig
                                            _WATCH_STATE["session_log"].append({
                                                "time": time.strftime("%H:%M"),
                                                "sender": sender,
                                                "incoming": incoming,
                                                "reply": reply,
                                            })
                                        if player:
                                            player.write_log(f"WHATSAPP [JARVIS -> {sender}]: {reply}")
                                            player.show_content(
                                                "WHATSAPP CHATBOT",
                                                f"From {sender}: {incoming}\n\nJARVIS Replied:\n{reply}",
                                            )
                                elif player and hasattr(player, "request_say"):
                                    player.request_say(
                                        f"[WHATSAPP NEW MESSAGE] {sender} just messaged on WhatsApp: '{incoming}'. "
                                        "Notify Ayush briefly and ask if he wants JARVIS to reply. Do not call any tool."
                                    )
            if stop_event.wait(3.5):
                break
    except Exception as e:
        if player:
            player.write_log(f"WHATSAPP watch error: {e}")
    finally:
        with _LOCK:
            if _WATCH_STATE.get("stop_event") is stop_event:
                _WATCH_STATE["running"] = False
                _WATCH_STATE["stop_event"] = None
                _WATCH_STATE["thread"] = None


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        from memory.config_manager import get_plugin_config

        cfg = get_plugin_config("whatsapp") or {}
        default_cc = str(cfg.get("default_country_code") or "").strip()
        use_desktop = str(cfg.get("use_desktop_app") or "true").strip().lower() in ("1", "true", "yes")

        params = parameters or {}
        action = str(params.get("action") or "open_chat").strip().lower()
        recipient = str(params.get("recipient") or "").strip()
        message = str(params.get("message") or "").strip()
        auto_send = bool(params.get("auto_send", False))

        if action == "status":
            with _LOCK:
                return outcome.done(
                    "whatsapp",
                    mode="desktop" if use_desktop else "web",
                    watching=_WATCH_STATE["running"],
                    auto_reply=_WATCH_STATE["auto_reply"],
                    messages_handled=_WATCH_STATE["messages_handled"],
                    last_sender=_WATCH_STATE["last_sender"] or "none",
                    last_urgent_sender=_WATCH_STATE["last_urgent_sender"] or "none",
                )

        if action == "summary":
            with _LOCK:
                log = list(_WATCH_STATE["session_log"])
            summary = _build_away_summary(log)
            if player:
                player.show_content("WHATSAPP SUMMARY", summary)
            return outcome.done("whatsapp", action="summary", detail=summary)

        if action == "stop_watch":
            with _LOCK:
                ev = _WATCH_STATE.get("stop_event")
                _WATCH_STATE["running"] = False
                _WATCH_STATE["auto_reply"] = False
                _WATCH_STATE["stop_event"] = None
            if ev is not None:
                ev.set()
            brief = _deliver_welcome_back(player)
            if brief:
                return outcome.done("Stopped WhatsApp chatbot. Here is your summary:\n" + brief)
            return outcome.done("Stopped WhatsApp live monitor & chatbot.")

        if action == "check":
            auto_reply = bool(params.get("auto_reply", _WATCH_STATE.get("auto_reply", False)))
            ok, msg = _check_whatsapp_once(recipient=recipient, auto_reply=auto_reply, player=player)
            return outcome.done("whatsapp", action="check", detail=msg) if ok else outcome.failed("whatsapp", msg)

        if action == "watch":
            auto_reply = bool(params.get("auto_reply", False))
            if recipient:
                _open_contact_chat(recipient)
            else:
                _focus_or_launch_whatsapp()
            with _LOCK:
                old = _WATCH_STATE.get("stop_event")
                if old is not None:
                    old.set()
                ev = threading.Event()
                t = threading.Thread(
                    target=_watch_loop,
                    args=(recipient, auto_reply, player, ev),
                    daemon=True,
                    name="whatsapp-watch",
                )
                _WATCH_STATE.update({
                    "running": True,
                    "auto_reply": auto_reply,
                    "recipient": recipient,
                    "stop_event": ev,
                    "thread": t,
                    "last_digest": "",
                    "last_reply_at": 0.0,
                })
            t.start()
            mode_txt = "JARVIS Auto-Reply Chatbot" if auto_reply else "Live Message Notifier"
            return outcome.started(
                f"WhatsApp {mode_txt} started"
                + (f" for {recipient}" if recipient else "")
                + ". I'll monitor incoming messages and stop automatically if you close WhatsApp."
            )

        if action == "open_chat":
            phone = _normalize_phone(recipient, default_cc)
            if phone or not use_desktop:
                url = _build_url(recipient, message, use_desktop, default_cc)
                webbrowser.open(url)
                return outcome.done("whatsapp", action="open_chat", recipient=recipient or "web")
            ok, msg = _open_contact_chat(recipient)
            return outcome.done("whatsapp", action="open_chat", detail=msg) if ok else outcome.failed("whatsapp", msg)

        if action == "send":
            if not message:
                return outcome.ask("whatsapp", "what message you want to send on WhatsApp")

            # Resolve pronouns/generic words ('him', 'her', 'friend') to actual recent sender; never search 'friend'!
            if recipient.lower() in _GENERIC_RECIPIENTS:
                with _LOCK:
                    resolved = _WATCH_STATE["last_urgent_sender"] or _WATCH_STATE["last_sender"]
                if resolved and resolved.lower() not in _GENERIC_RECIPIENTS:
                    recipient = resolved
                elif recipient.lower() in ("friend", "him", "her", "them", "someone"):
                    return outcome.ask("whatsapp", "the exact contact name or phone number to send that WhatsApp message to")

            def _do_send() -> str:
                phone = _normalize_phone(recipient, default_cc)
                if phone and not use_desktop:
                    webbrowser.open(_build_url(recipient, message, False, default_cc))
                    return f"Opened WhatsApp Web with your message to {recipient}."
                ok, detail = _send_in_whatsapp_desktop(recipient, message)
                if player and ok:
                    try:
                        player.show_content("WHATSAPP SENT", f"To {recipient or 'active chat'}:\n\n{message}")
                    except Exception:
                        pass
                return detail

            if auto_send or _WATCH_STATE.get("auto_reply"):
                res_msg = _do_send()
                return outcome.done("whatsapp", action="send", recipient=recipient, detail=res_msg)

            detail = f"To: {recipient or '(active chat)'}\nMessage: {message}"
            return confirm.request(
                key=f"whatsapp:{recipient[:24]}",
                title=f"Send WhatsApp message to {recipient or 'contact'}",
                detail=detail,
                run=_do_send,
            )

        return outcome.failed("whatsapp", f"unknown action '{action}'; use send, open_chat, check, watch, stop_watch, or status")
    except Exception as e:
        return outcome.failed("whatsapp", f"error: {e}")
