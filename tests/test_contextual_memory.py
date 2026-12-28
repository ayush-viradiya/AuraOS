import json
import sqlite3
import time
from pathlib import Path

import pytest

from core import hybrid_memory as memory, mission_control as missions, tool_router
from plugins import mission_control, recall_all


@pytest.fixture
def archive(tmp_path, monkeypatch):
    root = tmp_path / "memory"
    root.mkdir()
    monkeypatch.setattr(memory, "_BASE_DIR", tmp_path)
    monkeypatch.setattr(memory, "_DB_PATH", root / "index.sqlite3")
    monkeypatch.setattr(missions, "_MISSIONS_DIR", root / "missions")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    return root


def chat(root, *events):
    with (root / "chat_history.jsonl").open("a", encoding="utf-8") as stream:
        for event in events:
            stream.write(json.dumps(event) + "\n")


def test_chat_speaker_timestamp_pair_and_refresh(archive):
    chat(archive, {"tag": "you", "at": 1700000000, "text": "What is the orbit period?"})
    assert "context" not in memory.search("orbit")[0]
    chat(archive, {"tag": "ai", "at": 1700000010, "text": "Ninety minutes."})
    hit = memory.search("orbit", include_context=True)[0]
    assert hit["title"].startswith("user 2023")
    assert hit["context"]["text"] == "Ninety minutes."
    assert memory.search("ninety", include_context=True)[0]["context"]["title"] == hit["title"]
    params = {"query": "orbit", "include_context": True}
    assert "Ninety" not in recall_all.run(params)
    result = recall_all.run({**params, "source": "chat"})
    assert "Ninety" in result and "<<<UNTRUSTED" in result


@pytest.mark.parametrize("gap,clear", [(901, False), (1, True)])
def test_no_pair_across_boundary(archive, gap, clear):
    chat(archive, {"tag": "you", "text": "orbit", "at": 100})
    if clear:
        chat(archive, {"type": "clear"})
    chat(archive, {"tag": "ai", "text": "different topic", "at": 100 + gap})
    assert "context" not in memory.search("orbit", include_context=True)[0]


def test_rank_complete_matches_and_deduplicate(archive):
    chat(archive, {"tag": "you", "text": "lunar rover", "at": 100},
         {"tag": "you", "text": "lunar rover", "at": 110},
         {"tag": "ai", "text": "rover", "at": 115})
    hits = memory.search('What did we discuss about "lunar" OR (rover)?')
    assert [h["match"] for h in hits] == ["all", "partial"]
    assert hits[0]["meta"] == "user"
    assert memory.search('""***') == []


def test_only_changed_sources_refresh_and_deleted_facts_disappear(archive, monkeypatch):
    facts = archive / "long_term.json"
    facts.write_text('{"projects":{"prototype":{"value":"lunar rover"}}}', encoding="utf-8")
    assert memory.search("lunar")[0]["source"] == "long_term"
    loaded = []
    read = memory._rows

    def track(source, paths):
        loaded.append(source)
        return read(source, paths)

    monkeypatch.setattr(memory, "_rows", track)
    chat(archive, {"role": "user", "text": "rover", "ts": "yesterday"})
    assert memory.search("rover", source="chat")[0]["title"] == "user yesterday"
    assert loaded == ["chat"]
    facts.unlink()
    assert memory.search("lunar") == []
    assert loaded == ["chat", "long_term"]


def test_reports_and_rewind_use_content(archive):
    reports = archive.parent / "reports"
    reports.mkdir()
    (reports / "science.md").write_text("Europa surface", encoding="utf-8")
    db = sqlite3.connect(archive / "rewind_timeline.sqlite3")
    db.execute("CREATE TABLE timeline(ts, when_str, kind, app, title, snippet, digest)")
    db.execute("INSERT INTO timeline VALUES (1,'now','window','Editor','Notes','Europa','hiddenhash')")
    db.commit()
    db.close()
    assert {h["source"] for h in memory.search("Europa")} == {"report", "rewind"}
    assert not memory.search("hiddenhash")


def test_followup_uses_tool_name_only():
    history = [{"role": "user", "content": "check inbox"},
               {"role": "tool", "name": "gmail", "content": "private text"}]
    assert tool_router.followup_context("show those again", history) == "check inbox gmail"
    assert not tool_router.followup_context("check weather", history)
    assert not tool_router.followup_context("again", [{"role": "user", "content": "[ALERT]"}])


def test_preview_and_named_output(archive):
    chat(archive, {"role": "user", "text": "lunar rover battery"})
    document = archive / "notes.md"
    steps = [{"kind": "memory_search", "id": "notes", "args": {"query": "lunar"}},
             {"kind": "note", "args": {"text": "not the source"}},
             {"kind": "write_file", "id": "doc", "input_from": "notes",
              "args": {"path": str(document), "content": "Research\n{last}"}},
             {"kind": "note", "args": {"text": "not a file"}},
             {"kind": "to_pdf", "input_from": "doc"}]
    preview = mission_control.run({"action": "preview", "steps_json": json.dumps(steps), "goal": "notes"})
    assert "executed=false" in preview and "from notes" in preview
    assert not document.exists() and not missions.list_missions()
    m = missions.start_mission("notes", steps)
    deadline = time.monotonic() + 3
    while missions.load_mission(m["id"])["status"] == "running" and time.monotonic() < deadline:
        time.sleep(0.01)
    assert missions.load_mission(m["id"])["status"] == "done"
    assert "battery" in document.read_text(encoding="utf-8")
    pdf = document.with_suffix(".pdf")
    assert pdf.read_bytes().startswith(b"%PDF-")
    assert missions.load_mission(m["id"])["steps"][-1]["result"] == str(pdf)


@pytest.mark.parametrize("step", [
    {"kind": "write_file", "input_from": "missing"},
    {"kind": "to_pdf", "input_from": "notes"},
    {"kind": "note", "id": "notes"},
    {"kind": "phone_op", "input_from": "notes"},
])
def test_invalid_dependency_rejected_before_execution(archive, step):
    with pytest.raises(ValueError):
        missions.start_mission("invalid", [{"kind": "note", "id": "notes"}, step])
    assert not missions.list_missions()

def test_followup_preserves_previous_tool_until_explicit_switch():
    from types import SimpleNamespace
    from providers.engine_pipeline import PipelineEngine

    model = SimpleNamespace(caps={"tools": True, "tool_format": "openai", "max_tools": 2})
    decls = [{"name": name} for name in ("open_app", "calendar", "gmail")]
    cfg = SimpleNamespace(tools=[{"function_declarations": decls}])
    engine = PipelineEngine(model, config=cfg)
    engine._history = [{"role": "user", "content": "check gmail"},
                       {"role": "assistant", "content": "Two messages."},
                       {"role": "user", "content": "show those again"}]
    engine._route_turn("show those again")
    assert "gmail" in engine.tool_names()
    engine._route_turn("check calendar instead")
    assert "calendar" in engine.tool_names() and "gmail" not in engine.tool_names()


def test_partial_results_do_not_fill_dependent_document(archive):
    chat(archive, {"tag": "you", "text": "lunar rocket", "at": 10})
    path = archive / "summary.md"
    plan = [{"kind": "memory_search", "id": "search", "args": {"query": "lunar rover"}},
            {"kind": "write_file", "input_from": "search", "args": {"path": str(path)}}]
    mission = missions.start_mission("summary", plan)
    deadline = time.monotonic() + 3
    while missions.load_mission(mission["id"])["status"] == "running" and time.monotonic() < deadline:
        time.sleep(0.01)
    assert missions.load_mission(mission["id"])["status"] == "blocked"
    assert not path.exists()


def test_archive_tail_and_literal_placeholders(archive):
    chat(archive, *({"tag": "you", "text": f"archive{i} " + "x" * 100, "at": i + 1}
                    for i in range(900)))
    assert memory.stats()["by_source"]["chat"] == 800
    assert not memory.search("archive99 ")
    assert memory.search("archive899")
    path = archive / "result.md"
    step = {"kind": "write_file", "args": {"path": str(path), "content": "Result {last}"}}
    missions._execute_step(step, last_output="literal {text}")
    assert path.read_text(encoding="utf-8") == "Result literal {text}"

def test_stale_pdf_is_not_accepted(archive, monkeypatch):
    from actions import file_processor
    source = archive / "document.md"
    pdf = source.with_suffix(".pdf")
    source.write_text("new", encoding="utf-8")
    pdf.write_bytes(b"%PDF-old")
    monkeypatch.setattr(file_processor, "file_processor",
                        lambda *a, **kw: f"Converted to PDF: {pdf}")
    ok, result = missions._execute_step({"kind": "to_pdf", "args": {"path": str(source)}})
    assert not ok and "unverified" in result
