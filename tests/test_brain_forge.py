"""Tests for plugins/jarvis_brain_forge.py and fast command wiring."""
from __future__ import annotations

import sqlite3

from core import fast_commands
from plugins import jarvis_brain_forge as bf


def test_brain_forge_brains_hardware_and_fast_commands():
    assert fast_commands.match_fast_command("brain status") == ("brain_forge", {"action": "brains"})
    assert fast_commands.match_fast_command("my hardware") == ("brain_forge", {"action": "hardware"})

    r_hw = bf.run({"action": "hardware"})
    assert r_hw.startswith("status=done action=brain_forge")
    assert "recommended_model=" in r_hw

    r_br = bf.run({"action": "brains"})
    assert r_br.startswith("status=done action=brain_forge")
    assert "ollama" in r_br


def test_brain_forge_safe_python_and_ro_sql(tmp_path):
    r_py = bf.run({"action": "safe_python", "prompt": "print(sum([12, 5, 18]) * 7 - 15)"})
    assert r_py.startswith("status=done action=brain_forge") and "230" in r_py

    r_bad = bf.run({"action": "safe_python", "prompt": "import os; print(os.getcwd())"})
    assert r_bad.startswith("status=failed action=brain_forge")

    db = tmp_path / "test.sqlite3"
    conn = sqlite3.connect(str(db))
    conn.execute("CREATE TABLE notes (id INT, title TEXT)")
    conn.execute("INSERT INTO notes VALUES (1, 'AuraOS Apex')")
    conn.commit()
    conn.close()

    r_sql = bf.run({"action": "sql", "path": str(db), "prompt": "SELECT * FROM notes"})
    assert r_sql.startswith("status=done action=brain_forge") and "AuraOS Apex" in r_sql

    r_sql_bad = bf.run({"action": "sql", "path": str(db), "prompt": "DROP TABLE notes"})
    assert r_sql_bad.startswith("status=failed action=brain_forge")
