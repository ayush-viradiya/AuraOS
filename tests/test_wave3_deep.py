"""Tests for Wave 3 Deep Forensic discoveries: win_ocr, code_sandbox, patch_apply, readonly_sql, ssrf_fetch, hardware_advisor."""
from __future__ import annotations

import sqlite3

import pytest

from core import code_sandbox, hardware_advisor, patch_apply, readonly_sql, ssrf_fetch, win_ocr


def test_win_ocr_secret_guard_and_word_finder():
    assert win_ocr.asks_for_secret("Please enter your password")
    assert win_ocr.asks_for_secret("अपना पासवर्ड दर्ज करें")
    assert win_ocr.asks_for_secret("Enter OTP code")
    assert not win_ocr.asks_for_secret("Welcome to Settings")

    lines = [{"line": "Save Changes Button", "words": [
        {"text": "Save", "x": 100, "y": 50, "w": 40, "h": 20},
        {"text": "Changes", "x": 145, "y": 50, "w": 60, "h": 20},
    ]}]
    cx, cy, txt = win_ocr.find_text(lines, "Save Changes button")
    assert (cx, cy) == (152, 60) and "Save Changes" in txt


def test_code_sandbox_blocks_escapes_and_runs_safe_math():
    ok, _ = code_sandbox.validate_ast("import os\nprint(os.listdir())")
    assert not ok
    ok2, _ = code_sandbox.validate_ast("x = ''.__class__.__mro__")
    assert not ok2
    res = code_sandbox.run_python("import math\nprint(int(math.sqrt(144)))")
    assert res.ok and res.output == "12"


def test_patch_apply_strict_and_preserves_crlf(tmp_path):
    f = tmp_path / "demo.txt"
    f.write_bytes(b"line1\r\nline2\r\nline3\r\n")
    diff = "--- a/demo.txt\n+++ b/demo.txt\n@@ -1,3 +1,3 @@\n line1\n-line2\n+LINE_TWO\n line3\n"
    res = patch_apply.apply_unified_diff(f, diff, backup=True)
    assert res["eol"] == "CRLF"
    assert f.read_bytes() == b"line1\r\nLINE_TWO\r\nline3\r\n"
    assert f.with_suffix(".txt.bak").is_file()

    nf = tmp_path / "brand_new.txt"
    ndiff = "--- /dev/null\n+++ b/brand_new.txt\n@@ -0,0 +1,1 @@\n+hello\n"
    assert patch_apply.apply_unified_diff(nf, ndiff)["created"] is True
    assert nf.read_text(encoding="utf-8") == "hello\n"


def test_readonly_sql_dual_layer_guard(tmp_path):
    db = tmp_path / "ro.sqlite3"
    conn = sqlite3.connect(str(db))
    conn.execute("CREATE TABLE items (id INT, name TEXT)")
    conn.execute("INSERT INTO items VALUES (1, 'alpha'), (2, 'beta')")
    conn.commit()
    conn.close()

    out = readonly_sql.query_sqlite_ro(db, "SELECT id, name FROM items ORDER BY id")
    assert len(out["rows"]) == 2 and "alpha" in out["table"]

    with pytest.raises(ValueError):
        readonly_sql.query_sqlite_ro(db, "DELETE FROM items")
    with pytest.raises(ValueError):
        readonly_sql.query_sqlite_ro(db, "SELECT 1; DROP TABLE items")


def test_ssrf_fetch_blocks_private_and_loopback():
    assert not ssrf_fetch.validate_public_url("http://127.0.0.1:8000")[0]
    assert not ssrf_fetch.validate_public_url("http://169.254.169.254/latest/meta-data/")[0]
    assert not ssrf_fetch.validate_public_url("http://192.168.1.1")[0]
    assert not ssrf_fetch.validate_public_url("file:///etc/passwd")[0]
    assert ssrf_fetch.validate_public_url("https://8.8.8.8")[0]


def test_hardware_advisor_sizing():
    r6 = hardware_advisor.recommend_model(vram_gb=6.0, ram_gb=16.0)
    assert r6["recommended_model"] == "qwen2.5:7b"
    r4 = hardware_advisor.recommend_model(vram_gb=4.0, ram_gb=16.0)
    assert r4["recommended_model"] == "qwen2.5:3b"
    r0 = hardware_advisor.recommend_model(vram_gb=0.0, ram_gb=8.0)
    assert r0["recommended_model"] == "qwen2.5:1.5b"
    live = hardware_advisor.recommend_model()
    assert live["recommended_model"]
