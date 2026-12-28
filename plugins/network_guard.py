"""
plugins/network_guard.py — Network Diagnostics, IP, DNS, and Listening Port Inspector.

Gives JARVIS real-time visibility into network health, local/public IP,
DNS resolution, and open listening ports on the machine.
"""
from __future__ import annotations

import socket
import time

import psutil
import requests

from core import outcome

PLUGIN = {
    "name": "network_guard",
    "description": (
        "Inspect network health, local/public IP, DNS resolution, HTTP latency, "
        "or open listening ports on this computer."
    ),
    "tier": "extra",
    "brief": "Check network health, IP, DNS, latency, or open ports.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: summary, ports, dns, latency, wifi, security",
            },
            "host": {
                "type": "STRING",
                "description": "Hostname for 'dns' or 'latency' (default cloudflare.com)",
            },
        },
        "required": [],
    },
}


def _local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("1.1.1.1", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


_RISKY_EXPOSED_PORTS: dict[int, str] = {
    22: "SSH", 23: "Telnet", 445: "SMB", 3306: "MySQL",
    3389: "RDP", 5432: "Postgres", 6379: "Redis", 27017: "MongoDB",
}


def find_risky_exposed_ports() -> list[str]:
    """Flag sensitive DB/remote-admin ports bound on 0.0.0.0 / :: (all interfaces)."""
    risky: list[str] = []
    try:
        for c in psutil.net_connections(kind="inet"):
            if c.status == "LISTEN" and c.laddr and c.laddr.port in _RISKY_EXPOSED_PORTS:
                if c.laddr.ip in ("0.0.0.0", "::"):
                    risky.append(f"{c.laddr.ip}:{c.laddr.port} ({_RISKY_EXPOSED_PORTS[c.laddr.port]})")
    except Exception:
        pass
    return sorted(set(risky))


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        action = str((parameters or {}).get("action") or "summary").strip().lower()
        host = str((parameters or {}).get("host") or "cloudflare.com").strip()

        if action in ("wifi", "security"):
            from core import location_sense as ls
            wifi = ls.inspect_wifi_security()
            guard = ls.assess_guard()
            risky_ports = find_risky_exposed_ports()
            lines = [
                f"Wi-Fi SSID: {wifi.get('ssid') or 'Ethernet/Disconnected'} | Auth: {wifi.get('auth') or '--'}",
                f"Open/Unencrypted: {'YES (CAUTION!)' if wifi.get('is_open') else 'NO'}",
                f"Location Guard Risk: {guard.get('risk_level', 'UNKNOWN')}",
                f"Risky Exposed Ports (0.0.0.0/::): {', '.join(risky_ports) if risky_ports else 'None'}",
            ]
            if guard.get("risk_notes"):
                lines.append("Notes: " + "; ".join(guard["risk_notes"]))
            if player:
                try:
                    player.show_content("NETWORK & WI-FI SECURITY", "\n".join(lines))
                except Exception:
                    pass
            return outcome.done(
                "network_guard",
                action=action,
                ssid=wifi.get("ssid", ""),
                auth=wifi.get("auth", ""),
                is_open=bool(wifi.get("is_open")),
                guard_risk=guard.get("risk_level", "UNKNOWN"),
                risky_exposed_ports=len(risky_ports),
            )

        if action == "dns":
            ips = sorted({info[4][0] for info in socket.getaddrinfo(host, None)})
            return outcome.done("network_guard", action="dns", host=host, addresses=", ".join(ips[:8]))

        if action == "latency":
            t0 = time.perf_counter()
            r = requests.head(f"https://{host}", timeout=6)
            ms = round((time.perf_counter() - t0) * 1000, 1)
            return outcome.done("network_guard", action="latency", host=host, status=r.status_code, ms=ms)

        if action == "ports":
            conns = []
            for c in psutil.net_connections(kind="inet"):
                if c.status == "LISTEN" and c.laddr:
                    pname = ""
                    if c.pid:
                        try:
                            pname = psutil.Process(c.pid).name()
                        except Exception:
                            pass
                    conns.append(f"{c.laddr.ip}:{c.laddr.port} ({pname or c.pid or '?'})")
            conns = sorted(set(conns))[:25]
            if player:
                try:
                    player.show_content("OPEN LISTENING PORTS", "\n".join(conns) or "None found.")
                except Exception:
                    pass
            return outcome.done("network_guard", action="ports", count=len(conns), ports="; ".join(conns[:12]))

        # summary
        local_ip = _local_ip()
        pub_ip = "unavailable"
        try:
            pub_ip = requests.get("https://api.ipify.org", timeout=4).text.strip()
        except Exception:
            pass
        t0 = time.perf_counter()
        online = False
        ms = None
        try:
            requests.head("https://1.1.1.1", timeout=4)
            online = True
            ms = round((time.perf_counter() - t0) * 1000, 1)
        except Exception:
            pass
        summary = f"Online: {online}, Latency: {ms} ms, Local IP: {local_ip}, Public IP: {pub_ip}"
        if player:
            try:
                player.show_content("NETWORK GUARD", summary)
            except Exception:
                pass
        return outcome.done("network_guard", online=online, latency_ms=ms, local_ip=local_ip, public_ip=pub_ip)
    except Exception as e:
        return outcome.failed("network_guard", f"Network Guard error: {e}")
