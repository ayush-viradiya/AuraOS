"""
core/pilot_rules.py — Hardened safety, privacy & anti-hallucination rules
for AuraOS's autonomous desktop operator (`plugins/screen_agent.py`).

Pure, side-effect-free logic so every rule is fast and unit-testable:
- `is_blocked_app(name)` — blocks automation inside banking, UPI/payment,
  crypto/brokerage, password manager, authenticator, and OS permission apps.
- `is_risky_action(text)` — flags clicks/commands that buy, pay, send, post,
  delete, uninstall, subscribe, or start a free trial (English + Hindi/Hinglish).
- `is_secret_field(label)` — identifies password/PIN/OTP/CVV/card fields so
  the operator never types into or reads sensitive inputs blindly.
- `mask_screen_text(text)` — redacts secrets/OTPs/Luhn cards via `core.redaction`
  before UI-tree text ever reaches a cloud planner.
- `unproved_numbers(answer, observed_text)` — anti-hallucination check ensuring
  numbers claimed in a final `done "..."` message actually appeared on screen.
"""
from __future__ import annotations

import re

from core import redaction

# Apps that autonomous clicking/typing must refuse outright.
_BLOCKED_APP_RE = re.compile(
    r"(?i)\b(?:"
    r"1password|bitwarden|lastpass|keepass|dashlane|proton\s*pass|enpass|roboform|"
    r"authenticator|authy|yubico|"
    r"paypal|venmo|cash\s*app|revolut|wise|stripe|"
    r"paytm|phonepe|gpay|google\s*pay|bhim|cred|mobikwik|amazon\s*pay|"
    r"hdfc|icici|sbi|axis\s*bank|kotak|yes\s*bank|pnb|chase|wellsfargo|citibank|bofa|"
    r"coinbase|binance|metamask|phantom|ledger\s*live|trust\s*wallet|zerodha|kite|groww|upstox|"
    r"user\s*account\s*control|consent\.exe|keychain|credential\s*manager"
    r")\b"
)

# Risky actions requiring explicit human confirmation (EN + HI/Hinglish).
_RISKY_ACTION_RE = re.compile(
    r"(?i)\b(?:"
    r"pay\s+now|place\s+order|buy\s+now|purchase|checkout|subscribe|free\s+trial|"
    r"confirm\s+(?:purchase|payment|order|transfer|delete)|transfer\s+money|send\s+money|"
    r"delete\s+(?:[\w\s]{0,24})permanently|empty\s+recycle|format\s+(?:[\w\s]{0,12})(?:drive|disk)|factory\s+reset|"
    r"wipe\s+(?:all\s+)?(?:files|data|disk|drive)|erase\s+(?:all\s+)?(?:files|data|disk)|"
    r"uninstall|remove\s+account|close\s+account|disable\s+firewall|turn\s+off\s+defender|"
    r"post\s+comment|publish\s+now|submit\s+application|send\s+email|send\s+message|"
    r"bhej\s+do|hata\s+do|delete\s+karo|payment\s+karo|order\s+karo|kharid\s+lo"
    r")\b"
)

_SECRET_FIELD_RE = re.compile(
    r"(?i)\b(?:"
    r"password|passcode|passphrase|pwd|pin\b|otp\b|cvv\b|cvc\b|"
    r"card\s*number|credit\s*card|debit\s*card|routing\s*number|account\s*number|"
    r"security\s*code|verification\s*code|2fa|mfa|seed\s*phrase|recovery\s*key|private\s*key|api\s*key"
    r")\b"
)

_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_])(\d+(?:\.\d+)?)(?![A-Za-z0-9_])")
_TRIVIAL_NUMBERS = {"0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10"}


def is_blocked_app(app_or_title: str) -> bool:
    """Return True if the app/window title matches a protected financial/auth app."""
    return bool(_BLOCKED_APP_RE.search(str(app_or_title or "")))


def is_risky_action(text: str) -> bool:
    """Return True if a button/action label should pause for user confirmation."""
    return bool(_RISKY_ACTION_RE.search(str(text or "")))


def is_secret_field(label: str) -> bool:
    """Return True if an input field likely holds a password, OTP, PIN, or card."""
    return bool(_SECRET_FIELD_RE.search(str(label or "")))


def mask_screen_text(text: str) -> str:
    """Scrub secrets, OTPs, tokens, and Luhn-valid cards from UI-tree/OCR text."""
    return redaction.redact(str(text or ""))


def unproved_numbers(answer: str, observed_text: str) -> list[str]:
    """Return numeric claims in `answer` that do NOT appear in `observed_text`.

    Ignores trivial single-digit counts (0–10) and step/list numbers.
    """
    seen_nums = set(_NUMBER_RE.findall(str(observed_text or "")))
    missing: list[str] = []
    for num in _NUMBER_RE.findall(str(answer or "")):
        if num in _TRIVIAL_NUMBERS:
            continue
        if num not in seen_nums and num not in missing:
            missing.append(num)
    return missing


def is_question_only(text: str) -> bool:
    """Heuristic: pure questions bypass autonomous mouse/keyboard execution."""
    s = " ".join(str(text or "").strip().lower().split())
    if not s:
        return True
    if s.endswith("?") and not any(v in s for v in ("open ", "click ", "type ", "close ", "scroll ", "kholo ", "karo ")):
        return True
    starters = ("what is ", "who is ", "why is ", "when is ", "where is ", "how does ", "explain ", "define ")
    return s.startswith(starters)


def sanitize_step_for_log(detail: str) -> str:
    """Redact any accidental password/token/OTP/card before writing Pilot history logs."""
    return redaction.redact(str(detail or ""))
