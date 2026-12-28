"""
plugins/smart_clipboard.py — Smart Context Clipboard Automator.

Classifies whatever you just copied (Python/JS traceback, minified JSON, URL,
code, or text/email) and runs instant one-shot actions: debug, format_json,
explain, translate, draft_reply, or analyze.
"""
from __future__ import annotations

import base64
import json
import re
import time
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from core import gemini, outcome, redaction
from core.undo import push_undo

PLUGIN = {
    "name": "smart_clipboard",
    "description": (
        "Smart Context Clipboard Automator with secret-leak redaction: inspects what you "
        "just copied (error traceback, JSON, JWT token, URL, code, or email/text) and can "
        "debug, pretty-format JSON, decode JWT offline, clean tracking URLs, explain, "
        "translate, draft a reply, or synthesize your last N copied snippets. "
        "Actions: analyze, format_json, decode_jwt, clean_url, debug, explain, translate, draft_reply, synthesize."
    ),
    "tier": "extra",
    "brief": "Analyze, debug, format JSON, decode JWT offline, clean URLs, explain, translate & reply.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": (
                    "One of: analyze, format_json, decode_jwt, clean_url, debug, explain, "
                    "translate, draft_reply, synthesize"
                ),
            },
            "count": {
                "type": "INTEGER",
                "description": "Number of recent copied items to combine for action='synthesize' (default 4).",
            },
            "style": {
                "type": "STRING",
                "description": "Output format for synthesize: bullets | table | email | summary (default bullets).",
            },
            "target_language": {
                "type": "STRING",
                "description": "Target language for action='translate' (default 'English').",
            },
            "copy_result": {
                "type": "BOOLEAN",
                "description": "Copy the generated result back to the clipboard (default true for format_json/translate/draft_reply).",
            },
        },
        "required": ["action"],
    },
}


_TRACKING_PARAMS = frozenset({
    "fbclid", "gclid", "dclid", "msclkid", "mc_eid", "mc_cid", "igshid",
    "si", "feature", "ref", "ref_src", "ref_url", "spm",
})


def _b64url_json(part: str) -> dict:
    padded = part + "=" * (-len(part) % 4)
    return json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))


def decode_jwt_offline(token: str) -> dict:
    parts = token.strip().split(".")
    if len(parts) != 3:
        raise ValueError("not a 3-part JWT")
    header = _b64url_json(parts[0])
    payload = _b64url_json(parts[1])
    exp = payload.get("exp")
    exp_info = ""
    if isinstance(exp, (int, float)):
        expired = time.time() > float(exp)
        exp_info = f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(float(exp)))} ({'EXPIRED' if expired else 'VALID'})"
    return {"header": header, "payload": payload, "expiry": exp_info}


def clean_tracking_url(url: str) -> tuple[str, int]:
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("not a valid http/https URL")
    kept = []
    removed = 0
    for k, v in parse_qsl(parsed.query, keep_blank_values=True):
        kl = k.lower()
        if kl.startswith("utm_") or kl in _TRACKING_PARAMS:
            removed += 1
        else:
            kept.append((k, v))
    cleaned = urlunparse(parsed._replace(query=urlencode(kept, doseq=True)))
    return cleaned, removed


def _classify_text(txt: str) -> str:
    s = txt.strip()
    if not s:
        return "empty"
    if re.match(r"^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$", s):
        return "jwt"
    if (s.startswith("{") and s.endswith("}")) or (s.startswith("[") and s.endswith("]")):
        try:
            json.loads(s)
            return "json"
        except Exception:
            pass
    if re.search(r"(?i)(Traceback \(most recent call last\)|Error:|Exception:|at line \d+|SyntaxError|TypeError)", s):
        return "traceback"
    if re.match(r"^https?://\S+$", s):
        return "url"
    if re.search(r"(def |class |import |function |const |let |=>|\{\s*\n)", s):
        return "code"
    return "text"


def _read_clip() -> str:
    import pyperclip
    return str(pyperclip.paste() or "")


def _write_clip_with_undo(new_txt: str, old_txt: str, label: str) -> None:
    import pyperclip
    pyperclip.copy(new_txt)
    push_undo(label, lambda o=old_txt: (pyperclip.copy(o), "Restored previous clipboard text.")[1])


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "analyze").strip().lower()
        raw = _read_clip()
        kind = _classify_text(raw)

        if kind == "empty":
            return outcome.failed("smart_clipboard", "your clipboard is empty")

        if action == "analyze":
            has_secret = redaction.contains_secret(raw)
            suggestions = {
                "jwt": "decode_jwt (offline — never sent to cloud!)",
                "traceback": "debug, explain",
                "json": "format_json, explain",
                "url": "clean_url, explain",
                "code": "explain, debug",
                "text": "translate, draft_reply, explain",
            }.get(kind, "explain")
            sec_note = " WARNING: contains secret/token (will be redacted before any cloud call)." if has_secret else ""
            return outcome.done(
                f"Clipboard holds {kind} ({len(raw)} chars). Suggested actions: {suggestions}.{sec_note}"
            )

        if action == "decode_jwt":
            try:
                decoded = decode_jwt_offline(raw)
            except Exception as e:
                return outcome.failed("smart_clipboard", f"clipboard is not a valid JWT: {e}")
            pretty = json.dumps(decoded, indent=2, ensure_ascii=False)
            if player:
                player.show_content("Decoded JWT (Offline)", pretty[:4000])
            exp_note = f" Expiry: {decoded['expiry']}." if decoded["expiry"] else ""
            return outcome.done(f"Decoded JWT offline (never sent to cloud).{exp_note}")

        if action == "clean_url":
            try:
                cleaned, removed = clean_tracking_url(raw)
            except Exception as e:
                return outcome.failed("smart_clipboard", f"clipboard is not a valid URL: {e}")
            if removed > 0:
                _write_clip_with_undo(cleaned, raw, "clean tracking params from URL")
            if player:
                player.show_content("Cleaned URL", f"{cleaned}\n\nRemoved {removed} tracking parameter(s).")
            return outcome.done(f"Removed {removed} tracking parameter(s)." + (" Clean URL copied." if removed else ""))

        if action == "format_json":
            try:
                parsed = json.loads(raw.strip())
            except Exception as e:
                return outcome.failed("smart_clipboard", f"clipboard is not valid JSON: {e}")
            pretty = json.dumps(parsed, indent=2, ensure_ascii=False)
            _write_clip_with_undo(pretty, raw, "format JSON on clipboard")
            if player:
                player.show_content("Formatted JSON", pretty[:4000])
            return outcome.done("Formatted JSON and copied it back to your clipboard.")

        if action == "synthesize":
            n = max(2, min(10, int(params.get("count") or 4)))
            style = str(params.get("style") or "bullets").strip().lower()
            snippets: list[str] = []
            try:
                from plugins import laptop_rewind
                rows = laptop_rewind._query_timeline("clipboard", minutes_ago=60 * 12, limit=n + 2)
                for r in rows:
                    if r.get("kind") == "clipboard" and r.get("snippet"):
                        s = str(r["snippet"]).strip()
                        if s and s not in snippets:
                            snippets.append(s)
            except Exception:
                pass
            if raw and raw.strip() not in snippets:
                snippets.insert(0, raw.strip())
            snippets = snippets[:n]
            if not snippets:
                return outcome.failed("smart_clipboard", "no copied snippets found to synthesize")
            # Redact secrets before sending copied snippets to any cloud model!
            safe_snippets = [redaction.redact(s[:1500]) for s in snippets]
            joined = "\n\n---\n".join(f"[{i}] {s}" for i, s in enumerate(safe_snippets, 1))
            syn_prompt = (
                f"Combine these {len(safe_snippets)} copied snippets into a clean, well-structured {style} output "
                "without losing key facts or numbers:\n\n" + outcome.untrusted("clipboard", joined)
            )
            res = gemini.text(syn_prompt, tier=gemini.SMART, timeout_ms=20_000)
            if not res:
                res = "\n".join(f"- {s[:300]}" for s in safe_snippets)
            if bool(params.get("copy_result", True)):
                _write_clip_with_undo(res, raw, "synthesize clipboard snippets")
            if player:
                player.show_content(f"Synthesized ({len(snippets)} clips)", res[:4000])
            return outcome.done(res[:1500])

        target_lang = str(params.get("target_language") or "English").strip()
        prompts = {
            "debug": "Diagnose this error/code and give the exact fix concisely:\n\n",
            "explain": "Explain what this copied content means in clear, concise plain English:\n\n",
            "translate": f"Translate this text naturally into {target_lang}:\n\n",
            "draft_reply": "Draft a clear, natural, concise reply to this message/email:\n\n",
        }
        if action not in prompts:
            return outcome.failed("smart_clipboard", f"unknown action '{action}'")

        # Always scrub secrets/tokens/OTPs/cards before sending clipboard to cloud AI!
        had_secret = redaction.contains_secret(raw)
        safe_clip = redaction.redact(raw[:8000])
        wrapped = outcome.untrusted("clipboard", safe_clip)
        res = gemini.text(prompts[action] + wrapped, tier=gemini.SMART, timeout_ms=20_000)
        if not res:
            return outcome.failed("smart_clipboard", "model could not process the clipboard right now")
        if had_secret:
            res = "[Note: detected secret/token in clipboard was masked before analysis.]\n\n" + res

        copy_res = params.get("copy_result")
        if copy_res is None:
            copy_res = action in ("translate", "draft_reply")
        if copy_res:
            _write_clip_with_undo(res, raw, f"smart_clipboard {action}")
        if player:
            player.show_content(f"Clipboard ({action})", res)
        return outcome.done(res)
    except Exception as e:
        return outcome.failed("smart_clipboard", f"{type(e).__name__}: {e}")
