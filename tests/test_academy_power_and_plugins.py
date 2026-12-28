from __future__ import annotations

from core import autonomous_academy as acad, gemini, smart_memory as sm
from plugins import autonomous_academy as acad_plugin, git_workspace, network_guard, pc_doctor


def test_academy_recall_export_and_smart_memory_bridge(monkeypatch, tmp_path):
    acad._STOP.clear()
    monkeypatch.setattr(acad, "_DB_PATH", tmp_path / "academy.sqlite3")
    monkeypatch.setattr(acad, "_PROPOSALS_DIR", tmp_path / "proposals")
    monkeypatch.setattr(sm, "_DB_PATH", tmp_path / "smart.sqlite3")
    monkeypatch.setattr(gemini, "as_json", lambda *a, **k: {
        "summary": "Always validate URLs against SSRF before fetching.",
        "key_rules": ["Block private IPs.", "Re-check redirects."],
        "playbook_md": "# SSRF Defense\n- Block RFC1918 and loopback.",
        "skill_idea": "Add redirect check.",
    })
    item = {"topic": "SSRF Defense", "url": "https://portswigger.net/web-security/ssrf", "goal": "Learn defense."}
    r = acad.study_topic("ethical_security", item, fetcher=lambda u: (True, "SSRF defensive docs.", "ok"))
    assert r["ok"] is True

    # Recall finds it instantly
    hits = acad.search_lessons("SSRF redirect")
    assert len(hits) == 1
    assert hits[0]["topic"] == "SSRF Defense"
    assert "Block private IPs" in acad.export_lessons_text(limit=2)

    # Bridged into Permanent Smart Memory!
    sm_hits = sm.search("SSRF")
    assert sm_hits and sm_hits[0]["tier"] == "permanent"

    # Plugin recall action works
    out = acad_plugin.run({"action": "recall", "query": "SSRF"})
    assert "SSRF Defense" in out


def test_network_guard_security_and_risky_ports(monkeypatch):
    monkeypatch.setattr(network_guard, "find_risky_exposed_ports", lambda: ["0.0.0.0:3306 (MySQL)"])
    res = network_guard.run({"action": "security"})
    assert "risky_exposed_ports=1" in res
    assert "status=done" in res


def test_git_workspace_audit_catches_secrets(monkeypatch, tmp_path):
    def _fake_git(cwd, *args):
        if "diff" in args:
            return "+API_TOKEN=ghp_1234567890abcdefghijklmnopqrstuvwxyz\n+x = 1"
        return ""

    monkeypatch.setattr(git_workspace, "_git", _fake_git)
    res = git_workspace.run({"action": "audit", "path": str(tmp_path)})
    assert "WARNING" in res
    assert "ghp_1234567890" not in res
    assert "[REDACTED]" in res


def test_pc_doctor_includes_lock_seal_and_runs_cleanly():
    res = pc_doctor.run({"action": "diagnose"})
    assert "status=done" in res
    assert "read_only=true" in res
