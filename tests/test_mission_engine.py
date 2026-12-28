import threading
import time
from pathlib import Path

import pytest

from core import hybrid_memory, mission_control as mc, mission_plan
from plugins.mission_control import run


@pytest.fixture(autouse=True)
def archive(tmp_path, monkeypatch):
    monkeypatch.setattr(mc, "_MISSIONS_DIR", tmp_path / "missions")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(hybrid_memory, "_BASE_DIR", tmp_path)
    monkeypatch.setattr(hybrid_memory, "_DB_PATH", tmp_path / "index.db")
    root = tmp_path / "memory"
    root.mkdir()
    (root / "long_term.json").write_text(
        '{"projects":{"atlas":{"value":"mobile synchronization"},"demo":{"value":"voice test"}}}',
        encoding="utf8")


def finished(mid):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        record = mc.load_mission(mid)
        if record and record["status"] != "running" and mc._CURRENT_ID is None:
            return record
        time.sleep(.01)
    pytest.fail("mission timed out")


def test_digest_preview_export_and_verification(tmp_path):
    params = dict(goal="Atlas", topics=["phone sync", "voice", "Voice"], output="pdf",
                  filename="atlas.md")
    preview = run(dict(params, action="preview"))
    assert "independent" in preview and "topic3" not in preview and not mc.list_missions()
    assert not (tmp_path / "Desktop").exists()
    assert run(dict(params, action="start")).startswith("status=started")
    mid = mc.list_missions()[0]["id"]
    m = finished(mid)
    assert m["status"] == "done", m.get("reason")
    a, b, doc, pdf = m["steps"]
    assert a["strategy"] == "related terms" and "voice test" in b["result"]
    assert Path(pdf["result"]).read_bytes().startswith(b"%PDF-")
    verify = dict(action="verify", mission_id=mid)
    assert "files_checked=2" in run(verify)
    path = Path(doc["result"])
    assert "mobile synchronization" in path.read_text(encoding="utf8")
    path.write_text("edited", encoding="utf8")
    assert run(verify).startswith("status=unverified")
    second = mc.start_mission("Atlas", mission_plan.topic_plan(["voice"], "markdown", "atlas.md"))
    assert finished(second["id"])["status"] == "blocked"
    assert path.read_text(encoding="utf8") == "edited"


def test_missing_topic_cannot_match_own_goal():
    m = mc.start_mission("quasar", mission_plan.topic_plan(["quasar"], "markdown"))
    record = finished(m["id"])
    assert record["status"] == "blocked"
    assert record["steps"][-1]["status"] == "pending"


def test_parallel_join_and_checkpoint(monkeypatch):
    barrier = threading.Barrier(2, timeout=3)
    calls = []
    original = mc._execute_step
    def execute(step, **kwargs):
        key = step["id"]
        calls.append(key)
        if key in ("a", "b") and len(calls) <= 2:
            barrier.wait()
            if key == "a":
                return False, "temporary failure"
        if key == "c":
            assert calls == ["a", "b", "a", "c"] or calls == ["b", "a", "a", "c"]
        return original(step, **kwargs)
    monkeypatch.setattr(mc, "_execute_step", execute)
    steps = [{"kind": "note", "id": k, "depends_on": [], "args": {"text": k * 4}}
             for k in ("a", "b")]
    steps += [{"kind": "note", "id": "c", "depends_on": ["a", "b"]},
              {"kind": "write_file", "input_from": ["b", "a"]}]
    mid = mc.start_mission("join", steps)["id"]
    first = finished(mid)
    assert [s["status"] for s in first["steps"]] == ["failed", "done", "pending", "pending"]
    assert run(dict(action="resume", mission_id=mid)).startswith("status=started")
    second = finished(mid)
    assert second["attempt"] == 2 and second["status"] == "done"
    text = Path(second["steps"][-1]["result"]).read_text(encoding="utf8")
    assert text.index("bbbb") < text.index("aaaa")
    with pytest.raises(ValueError):
        mc.resume_mission(mid)


@pytest.mark.parametrize("kind,state", [("telegram", "running"), ("phone_op", "pending"),
                                       ("open_app", "failed"), ("write_file", "running"),
                                       ("to_pdf", "blocked")])
def test_restart_never_replays_uncertain_actions(kind, state):
    steps = mc.plan_steps([{"kind": kind}])
    steps[0]["status"] = state
    mid = "m_12345678"
    mc._save(dict(id=mid, goal="review", status="running", steps=steps))
    assert mc.load_mission(mid)["status"] == "unconfirmed"
    assert "cannot be replayed" in run(dict(action="resume", mission_id=mid))
    assert mc.load_mission(mid)["steps"] == steps


def test_budget_stops_wait_and_resume_checks_document(tmp_path):
    mid = mc.start_mission("budget", [{"kind": "write_file", "args": {"content": "original"}},
                                      {"kind": "wait", "args": {"seconds": 8}},
                                      {"kind": "note"}], budget_s=1)["id"]
    record = finished(mid)
    assert record["status"] == "blocked" and "budget" in record["reason"]
    assert record["steps"][-1]["status"] == "pending"
    Path(record["steps"][0]["result"]).write_text("changed", encoding="utf8")
    mc.resume_mission(mid)
    assert "changed output" in finished(mid)["reason"]


def test_validation_and_concurrency_limit():
    for steps in [[{"kind": "note", "depends_on": ["later"]}],
                  [{"kind": "telegram", "depends_on": []}], [{"kind": "note"}] * 33]:
        with pytest.raises(ValueError):
            mc.plan_steps(steps)
    with pytest.raises(ValueError):
        mission_plan.topic_plan(["voice"], "pdf", "../escape.md")
    assert run(dict(action="preview", goal="test", topics=["voice"], budget_s=0)).startswith("status=failed")
    steps = mc.plan_steps([{"kind": "note", "depends_on": []}] * 5)
    assert mission_plan.ready(steps) == [0, 1, 2]


def test_changed_file_blocks_conversion(monkeypatch, tmp_path):
    doc = tmp_path / "saved.md"
    original = mc._execute_step

    def execute(step, **kwargs):
        if step["kind"] == "note":
            doc.write_text("changed", encoding="utf8")
        return original(step, **kwargs)

    monkeypatch.setattr(mc, "_execute_step", execute)
    steps = [{"kind": "write_file", "id": "doc", "args": {"content": "initial", "path": str(doc)}},
             {"kind": "note"}, {"kind": "to_pdf", "input_from": "doc"}]
    record = finished(mc.start_mission("convert", steps)["id"])
    assert record["status"] == "blocked" and "changed output" in record["reason"]
    assert record["steps"][2]["status"] == "pending"
    assert not doc.with_suffix(".pdf").exists()


def test_reverse_completion_preserves_order(monkeypatch):
    original = mc._execute_step
    second_done = threading.Event()

    def execute(step, **kwargs):
        if step["id"] == "first":
            assert second_done.wait(3)
        if step["id"] == "second":
            second_done.set()
        return original(step, **kwargs)

    monkeypatch.setattr(mc, "_execute_step", execute)
    steps = [{"kind": "note", "id": k, "depends_on": [], "args": {"text": k}}
             for k in ("first", "second")]
    steps.append({"kind": "write_file", "input_from": ["first", "second"]})
    record = finished(mc.start_mission("ordered", steps)["id"])
    assert record["status"] == "done"
    content = Path(record["steps"][-1]["result"]).read_text(encoding="utf8")
    assert content.index("first") < content.index("second")
