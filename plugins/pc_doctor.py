"""
plugins/pc_doctor.py — Read-only Intelligent PC Doctor for Aura OS.

Collects real system evidence (CPU, RAM, disk space, battery, top processes,
startup entries, temp cache size) and reports:
- Clear findings with evidence & uncertainty notes (never guesses).
- Specific, reversible fix recommendations that require user approval.
- Displays a crisp formatted report in the Aura HUD content panel.
Strictly read-only — never deletes files, kills processes, or alters settings.
"""
from __future__ import annotations

import os
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

import psutil

from core import outcome

PLUGIN = {
    "name": "pc_doctor",
    "description": (
        "Read-only PC health & diagnostics doctor. Inspects CPU, memory, disk free "
        "space, top resource-hungry processes, temp cache size, battery, and Windows "
        "startup items — explaining evidence, likely causes, uncertainty, and safe "
        "reversible fix previews (makes zero changes automatically). "
        "Actions: diagnose (default), startup, storage, broken_shortcuts."
    ),
    "tier": "core",
    "brief": "Read-only PC health diagnostics (CPU, RAM, disk, startup, temp cache, fix previews).",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: diagnose (default), startup, storage, broken_shortcuts",
            },
        },
    },
}


def _fmt_gb(num_bytes: float) -> str:
    return f"{num_bytes / (1024 ** 3):.1f} GB"


def _dir_size_bytes(path: Path, max_files: int = 1500) -> tuple[int, bool]:
    """Return (bytes_counted, truncated) without blocking on huge folders."""
    total = 0
    seen = 0
    try:
        for root, _dirs, files in os.walk(path):
            for fn in files:
                seen += 1
                if seen > max_files:
                    return total, True
                try:
                    total += os.path.getsize(os.path.join(root, fn))
                except OSError:
                    continue
    except OSError:
        pass
    return total, False


def _top_processes(limit: int = 6) -> list[dict]:
    rows = []
    for proc in psutil.process_iter(["pid", "name", "memory_info"]):
        try:
            info = proc.info
            mem = info.get("memory_info")
            rss_mb = (mem.rss / (1024 ** 2)) if mem else 0.0
            rows.append({"pid": info["pid"], "name": info.get("name") or "unknown", "ram_mb": round(rss_mb, 1)})
        except Exception:
            continue
    rows.sort(key=lambda r: r["ram_mb"], reverse=True)
    return rows[:limit]


def _startup_items() -> list[str]:
    items: list[str] = []
    if os.name != "nt":
        return items
    try:
        import winreg
        for hive, label in ((winreg.HKEY_CURRENT_USER, "HKCU"), (winreg.HKEY_LOCAL_MACHINE, "HKLM")):
            try:
                with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run") as key:
                    idx = 0
                    while True:
                        try:
                            name, _val, _typ = winreg.EnumValue(key, idx)
                            items.append(f"{name} ({label})")
                            idx += 1
                        except OSError:
                            break
            except OSError:
                continue
    except Exception:
        pass
    return items


def _storage_report() -> tuple[list[dict], dict]:
    disks = []
    for part in psutil.disk_partitions(all=False):
        try:
            usage = shutil.disk_usage(part.mountpoint)
            pct = round((usage.used / usage.total) * 100.0, 1) if usage.total else 0.0
            disks.append(
                {
                    "drive": part.mountpoint,
                    "free": _fmt_gb(usage.free),
                    "total": _fmt_gb(usage.total),
                    "used_pct": pct,
                }
            )
        except Exception:
            continue
    temp_dir = Path(tempfile.gettempdir())
    temp_bytes, truncated = _dir_size_bytes(temp_dir)
    temp_info = {
        "path": str(temp_dir),
        "size_mb": round(temp_bytes / (1024 ** 2), 1),
        "truncated": truncated,
    }
    return disks, temp_info


def _scan_broken_shortcuts(limit: int = 20) -> list[dict]:
    """Read-only scan of Desktop .lnk shortcuts pointing to missing target files."""
    if os.name != "nt":
        return []
    import subprocess
    ps = (
        "$sh = New-Object -ComObject WScript.Shell; "
        "$out = @(); "
        "foreach ($d in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('CommonDesktopDirectory'))) { "
        "  if (-not (Test-Path $d)) { continue }; "
        "  foreach ($lnk in Get-ChildItem -Path $d -Filter '*.lnk' -ErrorAction SilentlyContinue) { "
        "    try { $t = $sh.CreateShortcut($lnk.FullName).TargetPath; "
        "      if ($t -and -not (Test-Path $t)) { $out += [PSCustomObject]@{ name=$lnk.Name; target=$t; path=$lnk.FullName } } "
        "    } catch {} "
        "  } "
        "}; "
        "$out | ConvertTo-Json -Compress"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
            capture_output=True, text=True, timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        raw = (proc.stdout or "").strip()
        if not raw:
            return []
        import json
        data = json.loads(raw)
        rows = data if isinstance(data, list) else [data]
        return rows[:limit]
    except Exception:
        return []


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        action = str((parameters or {}).get("action") or "diagnose").strip().lower()

        if action == "startup":
            items = _startup_items()
            return outcome.done("pc_doctor", count=len(items), startup_items=items)

        if action == "broken_shortcuts":
            broken = _scan_broken_shortcuts()
            return outcome.done("pc_doctor", read_only=True, count=len(broken), broken_shortcuts=broken)

        disks, temp_info = _storage_report()
        if action == "storage":
            return outcome.done("pc_doctor", disks=disks, temp_cache=temp_info)

        cpu = psutil.cpu_percent(interval=0.25)
        vm = psutil.virtual_memory()
        bat = psutil.sensors_battery()
        top = _top_processes(6)
        startup = _startup_items()

        findings: list[str] = []
        recommendations: list[str] = []

        if vm.percent >= 85.0:
            findings.append(f"High RAM pressure: {vm.percent:.0f}% used ({_fmt_gb(vm.used)} / {_fmt_gb(vm.total)}). Top consumer: {top[0]['name']} ({top[0]['ram_mb']} MB)." if top else f"High RAM pressure: {vm.percent:.0f}% used.")
            recommendations.append("Preview: close unused browser tabs or background apps listed above (no apps were closed automatically).")
        if cpu >= 85.0:
            findings.append(f"High CPU snapshot: {cpu:.0f}%. Uncertainty: single 250 ms sample may reflect a brief burst rather than sustained load.")
            recommendations.append("Re-check CPU after 10 seconds before terminating any process.")
        for d in disks:
            if d["used_pct"] >= 90.0:
                findings.append(f"Low disk space on {d['drive']}: {d['free']} free of {d['total']} ({d['used_pct']}% used).")
                recommendations.append(f"Preview: review large files in Downloads/Recycle Bin on {d['drive']} before cleaning.")
        if temp_info["size_mb"] >= 500.0:
            suffix = "+" if temp_info["truncated"] else ""
            findings.append(f"Temp folder holds {temp_info['size_mb']}{suffix} MB at {temp_info['path']}.")
            recommendations.append("Preview: safe temp files older than 7 days can be reviewed for cleanup (nothing deleted).")
        if bat is not None and bat.percent <= 20 and not bat.power_plugged:
            findings.append(f"Battery low: {int(bat.percent)}% on battery power.")

        if not findings:
            findings.append("No immediate CPU, RAM, disk, or battery faults detected.")

        sec_line = ""
        try:
            from core import lock_seal
            st = lock_seal.status_summary()
            sec_line = (
                f"Lock Seal: {'LOCKED' if st.get('sealed_locked') else 'READY'} | "
                f"Tampered: {'YES' if st.get('tampered') else 'NO'} | "
                f"Code Integrity: {'OK' if st.get('code_integrity_ok') else 'MODIFIED'}"
            )
            if st.get("tampered") or not st.get("code_integrity_ok"):
                findings.append("CRITICAL: Lock seal tamper or source hash mismatch detected!")
        except Exception:
            pass

        now = datetime.now().strftime("%d %B %Y, %I:%M %p")
        lines = [
            f"=== AURA PC DOCTOR (READ-ONLY) ===",
            f"Checked: {now}",
            f"CPU: {cpu:.0f}% | RAM: {vm.percent:.0f}% ({_fmt_gb(vm.available)} free) | Startup items: {len(startup)}",
            *([sec_line] if sec_line else []),
            "",
            "Drives:",
        ]
        for d in disks:
            lines.append(f"  - {d['drive']}: {d['free']} free / {d['total']} ({d['used_pct']}% used)")
        lines.append(f"Temp cache: {temp_info['size_mb']}{' MB+' if temp_info['truncated'] else ' MB'}")
        lines.append("\nTop Memory Processes:")
        for r in top:
            lines.append(f"  - {r['name']} (PID {r['pid']}): {r['ram_mb']} MB")
        lines.append("\nFindings:")
        for f in findings:
            lines.append(f"  • {f}")
        if recommendations:
            lines.append("\nSuggested Reversible Actions (Approval Required):")
            for rec in recommendations:
                lines.append(f"  → {rec}")

        report = "\n".join(lines)
        if player and hasattr(player, "show_content"):
            try:
                player.show_content("Aura PC Doctor", report)
            except Exception:
                pass

        return outcome.done(
            "pc_doctor",
            read_only=True,
            cpu_pct=round(cpu, 1),
            ram_pct=round(vm.percent, 1),
            startup_count=len(startup),
            findings=findings,
            recommendations=recommendations,
        )
    except Exception as e:
        return outcome.failed("pc_doctor", str(e))
