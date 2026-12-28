"""Unit tests for read-only Intelligent PC Doctor (plugins/pc_doctor.py)."""
from __future__ import annotations

from plugins import pc_doctor


def test_pc_doctor_diagnose_read_only():
    res = pc_doctor.run({"action": "diagnose"})
    assert "status=done" in res
    assert "read_only=true" in res
    assert "cpu_pct=" in res
    assert "ram_pct=" in res


def test_pc_doctor_storage_and_startup():
    st = pc_doctor.run({"action": "storage"})
    assert "status=done" in st
    assert "disks=" in st
    su = pc_doctor.run({"action": "startup"})
    assert "status=done" in su
    assert "count=" in su
    bs = pc_doctor.run({"action": "broken_shortcuts"})
    assert "status=done" in bs
    assert "read_only=true" in bs
