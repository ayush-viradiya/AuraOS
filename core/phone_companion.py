"""
core/phone_companion.py — Tailscale-ready mobile companion pairing & auth contract.

Complements AuraOS's PC->Phone ADB/scrcpy bridge by providing a strict,
reusable security contract for an independent phone client (Tailscale HTTPS
or local loopback only, constant-time pairing token verification, QR payload,
and shared `core.fast_commands` instant routing).
"""
from __future__ import annotations

import secrets
from typing import Any
from urllib.parse import urlparse

from core import fast_commands

PAIR_HEADER = "X-Aura-Phone"


def make_pairing_token(nbytes: int = 24) -> str:
    """Generate a high-entropy URL-safe pairing secret."""
    return secrets.token_urlsafe(max(16, int(nbytes)))


def verify_pairing_token(expected: str, given: str) -> bool:
    """Constant-time token verification to prevent timing side-channels."""
    exp = str(expected or "")
    giv = str(given or "")
    if len(exp) < 16 or not giv:
        return False
    return secrets.compare_digest(exp.encode("utf-8"), giv.encode("utf-8"))


def is_tailnet_url(url: str) -> bool:
    """Allow only HTTPS Tailscale MagicDNS URLs (`*.ts.net`) or localhost loopback."""
    try:
        parsed = urlparse(str(url or "").strip())
    except Exception:
        return False
    host = (parsed.hostname or "").lower()
    if parsed.scheme == "https" and host.endswith(".ts.net"):
        return True
    if parsed.scheme in ("http", "https") and host in ("127.0.0.1", "localhost", "::1"):
        return True
    return False


def build_pairing_payload(host_url: str, token: str, device_name: str = "AuraOS PC") -> dict[str, Any]:
    """Build a QR-encodable pairing payload after verifying URL safety."""
    if not is_tailnet_url(host_url):
        raise ValueError("host_url must be an https://*.ts.net Tailscale address or localhost loopback.")
    if len(str(token or "")) < 16:
        raise ValueError("pairing token must be at least 16 characters.")
    return {
        "v": 1,
        "type": "aura_pair",
        "device": str(device_name or "AuraOS PC"),
        "url": str(host_url).rstrip("/"),
        "header": PAIR_HEADER,
        "token": str(token),
    }


def match_instant_command(text: str) -> tuple[str, dict[str, Any]] | None:
    """Reuse AuraOS's zero-AI local fast-command matcher for companion requests."""
    return fast_commands.match_fast_command(text)
