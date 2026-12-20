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
                "description": "One of: summary, ports, dns, latency",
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


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        action = str((parameters or {}).get("action") or "summary").strip().lower()
        host = str((parameters or {}).get("host") or "cloudflare.com").strip()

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
