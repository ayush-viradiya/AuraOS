"""
core/ssrf_fetch.py — DNS-rebinding-aware URL validator for safe outbound fetches.

Resolves DNS once, rejects any address that is NOT globally routable
(closing RFC1918, loopback, link-local, CGNAT, documentation, and benchmarking
ranges), and returns `(ok, reason, pinned_ips)`.
"""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse


def validate_public_url(url: str) -> tuple[bool, str, list[str]]:
    """Validate an HTTP(S) URL and verify every resolved IP is globally routable."""
    try:
        parsed = urlparse(str(url or "").strip())
    except Exception:
        return False, "invalid URL", []
    if parsed.scheme not in ("http", "https"):
        return False, f"disallowed scheme '{parsed.scheme}'", []
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False, "missing hostname", []
    if host in ("localhost", "localhost.localdomain"):
        return False, "localhost is blocked", []

    # Literal IP check (fast path, no DNS).
    try:
        ip = ipaddress.ip_address(host)
        if not ip.is_global:
            return False, f"non-global IP blocked: {ip}", []
        return True, "ok", [str(ip)]
    except ValueError:
        pass

    # IDNA-normalize and resolve once.
    try:
        ascii_host = host.encode("idna").decode("ascii")
        infos = socket.getaddrinfo(ascii_host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except Exception as exc:
        return False, f"DNS resolution failed: {exc}", []

    ips: list[str] = []
    for info in infos:
        addr_str = info[4][0]
        try:
            ip = ipaddress.ip_address(addr_str)
        except ValueError:
            return False, f"invalid resolved IP: {addr_str}", []
        if not ip.is_global:
            return False, f"non-global IP blocked: {ip}", []
        if addr_str not in ips:
            ips.append(addr_str)
    if not ips:
        return False, "no addresses resolved", []
    return True, "ok", ips
