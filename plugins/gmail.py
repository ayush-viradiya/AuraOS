"""
plugins/gmail.py — Gmail & Email assistant plugin for JARVIS.

Supports:
- Reading recent/unread emails via IMAP (App Password) or Google Gmail API if configured
- Searching emails by sender/subject/keyword
- Sending emails via SMTP (always gated by core.confirm)
"""
from __future__ import annotations

import email
import imaplib
import smtplib
from email.header import decode_header
from email.message import EmailMessage

from core import confirm, outcome

PLUGIN = {
    "name": "gmail",
    "description": (
        "Read, search, or send emails via Gmail / IMAP-SMTP. "
        "Sending an email always requires user confirmation on screen."
    ),
    "tier": "extra",
    "brief": "Read, search, or send Gmail/email messages.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: list_unread, search, send, status",
            },
            "query": {
                "type": "STRING",
                "description": "Search keyword or sender for 'search'",
            },
            "to": {
                "type": "STRING",
                "description": "Recipient email address for 'send'",
            },
            "subject": {
                "type": "STRING",
                "description": "Email subject for 'send'",
            },
            "body": {
                "type": "STRING",
                "description": "Email body for 'send'",
            },
            "limit": {
                "type": "INTEGER",
                "description": "Max messages to return (default 5, max 15)",
            },
        },
        "required": ["action"],
    },
}

PLUGIN_SETTINGS = {
    "title": "Gmail (IMAP / SMTP)",
    "fields": [
        {"key": "email", "label": "Gmail Address", "secret": False},
        {"key": "app_password", "label": "Google App Password", "secret": True},
        {"key": "imap_host", "label": "IMAP Host (default imap.gmail.com)", "secret": False},
        {"key": "smtp_host", "label": "SMTP Host (default smtp.gmail.com)", "secret": False},
    ],
}


def _decode_hdr(val: str) -> str:
    if not val:
        return ""
    parts = decode_header(val)
    out = []
    for chunk, enc in parts:
        if isinstance(chunk, bytes):
            out.append(chunk.decode(enc or "utf-8", errors="replace"))
        else:
            out.append(str(chunk))
    return "".join(out).strip()


def _fetch_messages(addr: str, pw: str, imap_host: str, criteria: str, limit: int) -> list[dict]:
    items = []
    with imaplib.IMAP4_SSL(imap_host, timeout=15) as m:
        m.login(addr, pw)
        m.select("INBOX", readonly=True)
        status, data = m.search(None, criteria)
        if status != "OK" or not data or not data[0]:
            return []
        ids = data[0].split()[-limit:]
        for msg_id in reversed(ids):
            st, msg_data = m.fetch(msg_id, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
            if st != "OK" or not msg_data:
                continue
            raw = msg_data[0][1] if isinstance(msg_data[0], tuple) else b""
            parsed = email.message_from_bytes(raw)
            items.append({
                "from": _decode_hdr(parsed.get("From", "")),
                "subject": _decode_hdr(parsed.get("Subject", "(no subject)")),
                "date": _decode_hdr(parsed.get("Date", "")),
            })
    return items


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        from memory.config_manager import get_plugin_config

        cfg = get_plugin_config("gmail") or {}
        addr = str(cfg.get("email") or "").strip()
        pw = str(cfg.get("app_password") or "").strip()
        imap_host = str(cfg.get("imap_host") or "imap.gmail.com").strip()
        smtp_host = str(cfg.get("smtp_host") or "smtp.gmail.com").strip()

        action = str((parameters or {}).get("action") or "list_unread").strip().lower()
        limit = max(1, min(15, int((parameters or {}).get("limit") or 5)))

        if action == "status":
            configured = bool(addr and pw)
            return outcome.done("gmail", configured=configured, email=addr or "unset")

        if not addr or not pw:
            return outcome.failed(
                "gmail",
                "Gmail is not configured yet — add your email and App Password in PLUGINS -> Gmail.",
            )

        if action == "list_unread":
            msgs = _fetch_messages(addr, pw, imap_host, "UNSEEN", limit)
            if not msgs:
                return outcome.done("gmail", unread_count=0, summary="No unread emails.")
            lines = [f"- {m['subject']} (from {m['from']}, {m['date']})" for m in msgs]
            if player:
                try:
                    player.show_content("GMAIL — UNREAD", "\n".join(lines))
                except Exception:
                    pass
            return outcome.untrusted("email", "\n".join(lines))

        if action == "search":
            q = str((parameters or {}).get("query") or "").strip().replace('"', "")
            if not q:
                return outcome.ask("gmail", "what keyword or sender to search for")
            msgs = _fetch_messages(addr, pw, imap_host, f'(TEXT "{q}")', limit)
            if not msgs:
                return outcome.done("gmail", matches=0, query=q)
            lines = [f"- {m['subject']} (from {m['from']}, {m['date']})" for m in msgs]
            if player:
                try:
                    player.show_content(f"GMAIL SEARCH: {q}", "\n".join(lines))
                except Exception:
                    pass
            return outcome.untrusted("email", "\n".join(lines))

        if action == "send":
            to_addr = str((parameters or {}).get("to") or "").strip()
            subject = str((parameters or {}).get("subject") or "").strip()
            body = str((parameters or {}).get("body") or "").strip()
            if not to_addr:
                return outcome.ask("gmail", "who should receive this email")
            if not subject and not body:
                return outcome.ask("gmail", "what subject and message you want to send")

            def _do_send() -> str:
                msg = EmailMessage()
                msg["From"] = addr
                msg["To"] = to_addr
                msg["Subject"] = subject or "(no subject)"
                msg.set_content(body)
                with smtplib.SMTP_SSL(smtp_host, 465, timeout=15) as s:
                    s.login(addr, pw)
                    s.send_message(msg)
                return f"Email sent to {to_addr}."

            return confirm.request(
                key=f"gmail-send:{to_addr[:24]}",
                title=f"Send email to {to_addr}",
                detail=f"Subject: {subject or '(no subject)'}\n\n{body[:400]}",
                run=_do_send,
            )

        return outcome.failed("gmail", f"unknown action '{action}'")
    except Exception as e:
        return outcome.failed("gmail", f"Gmail error: {e}")
