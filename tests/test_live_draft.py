"""Offline voice edits during a simulated screen read. Never capture the desktop."""
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from actions import screen_processor
from core import chrome_bridge, gemini, live_draft
from plugins.live_draft import run


class HUD:
    def __init__(self):
        self.views = []
        self.titles = []
        self.spoken = []

    def show_content(self, title, text):
        self.titles.append(title)
        self.views.append(text)

    def request_say(self, msg):
        self.spoken.append(msg)


def wait_for_reader():
    end = time.monotonic() + 4
    while live_draft._scanning and time.monotonic() < end:
        time.sleep(.005)
    assert not live_draft._scanning


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Unrequested screen read or model call")

    monkeypatch.setattr(live_draft.user_dirs, "folder", lambda key: tmp_path)
    monkeypatch.setattr(live_draft, "_draft", None)
    monkeypatch.setattr(live_draft, "_previous", None)
    monkeypatch.setattr(screen_processor, "_capture_screen", forbidden)
    monkeypatch.setattr(chrome_bridge, "request", forbidden)
    monkeypatch.setattr(gemini, "text", forbidden)
    yield
    wait_for_reader()


def test_dictate_revise_restore_and_save_exact_preview(tmp_path):
    hud = HUD()
    assert not live_draft.active()
    assert live_draft.amend("remove task 1", hud) is None
    reply = live_draft.run({"action": "create", "items": ["One", "Two", "Three"]},
                           hud, initial_instruction="I already completed my first task")
    assert "tasks=2" in reply and "One" not in hud.views[-1]
    live_draft.amend("remove task 2", hud)
    assert "1. [ ] Three" in hud.views[-1] and "Two" not in hud.views[-1]
    live_draft.amend("add suggestions at the top", hud)
    before = hud.views[-1]
    live_draft.amend("add suggestions at the top", hud)
    assert before == hud.views[-1]
    assert before.index("## Suggestions") < before.index("## Tasks")
    assert live_draft.amend("save this file", hud) is None
    assert run({"action": "create", "items": ["wrong"]}, hud).startswith("status=ask")
    run({"action": "edit", "include": [1], "items": ["Four"], "suggestions": ["Review"]}, hud)
    assert "1. [ ] One\n2. [ ] Three\n3. [ ] Four" in hud.views[-1]
    assert "- Review" in hud.views[-1]
    assert not list(tmp_path.iterdir())
    reply = run({"action": "save", "filename": "plan.md"}, hud)
    assert reply.startswith("status=done")
    saved = tmp_path / "JARVIS_Outputs" / "plan.md"
    assert saved.read_bytes() == hud.views[-1].encode("utf-8")
    assert not live_draft.active()
    assert run({"action": "save", "filename": "plan.md"}, hud).startswith("status=failed")


def test_pending_voice_edits_and_concurrent_changes(monkeypatch, tmp_path):
    hud = HUD()
    entered = threading.Event()
    release = threading.Event()
    captured = []

    def model(contents, **kwargs):
        captured.append(contents[1]["inline_data"])
        entered.set()
        assert release.wait(3)
        return json.dumps([{"text": f"Item {i:02}", "done": i == 2} for i in range(1, 31)])

    monkeypatch.setattr(screen_processor, "_capture_screen", lambda: (b"fake", "image/jpeg"))
    monkeypatch.setattr(gemini, "text", model)
    reply = live_draft.run({"action": "screen"}, hud, initial_instruction="do not include first task")
    try:
        assert reply.startswith("status=started") and entered.wait(2)
        assert not hud.views
        assert run({"action": "save"}, hud).startswith("status=ask")
        assert run({"action": "screen"}, hud).startswith("status=ask")
        # Many duplicate and out-of-order amendments should merge with the delayed result.
        with ThreadPoolExecutor(max_workers=6) as pool:
            replies = list(pool.map(lambda n: live_draft.amend(f"exclude task {n}", hud),
                                    list(range(3, 28)) * 3))
        assert all("edits_queued=true" in r for r in replies)
        live_draft.amend("remove last task", hud)
        live_draft.amend("add suggestions at the top", hud)
        run({"action": "edit", "include": [2]}, hud)
    finally:
        release.set()
        wait_for_reader()
    assert captured == [{"data": b"fake", "mime_type": "image/jpeg"}]
    assert hud.spoken and len(hud.views) == 1
    assert "## Suggestions" in hud.views[0]
    assert hud.views[0].endswith("1. [ ] Item 02\n2. [ ] Item 28\n3. [ ] Item 29\n")
    assert not list(tmp_path.iterdir())


def test_discard_cannot_resurrect_previous_scan(monkeypatch):
    hud = HUD()
    entered = threading.Event()
    release = threading.Event()

    def delayed(_image):
        entered.set()
        assert release.wait(3)
        return ("stale",), frozenset()

    monkeypatch.setattr(screen_processor, "_capture_screen", lambda: (b"fake", "image/jpeg"))
    monkeypatch.setattr(live_draft, "_read_screen", delayed)
    run({"action": "screen"}, hud)
    try:
        assert entered.wait(2)
        run({"action": "discard"}, hud)
        run({"action": "create", "items": ["fresh"]}, hud)
    finally:
        release.set()
        wait_for_reader()
    assert "fresh" in hud.views[-1] and all("stale" not in v for v in hud.views)
    assert not hud.spoken


@pytest.mark.parametrize("raw", [None, "[]", '["not a task row"]', '[{"done": true}]', "bad json"])
def test_invalid_or_absent_vision_reply_no_empty_success(monkeypatch, raw):
    hud = HUD()
    monkeypatch.setattr(screen_processor, "_capture_screen", lambda: (b"fake", "image/jpeg"))
    monkeypatch.setattr(gemini, "text", lambda *args, **kwargs: raw)
    run({"action": "screen"}, hud)
    wait_for_reader()
    assert not live_draft.active()
    assert "couldn't read" in hud.spoken[-1]


def test_protect_existing_files_and_reject_unsafe_names(tmp_path):
    root = tmp_path / "JARVIS_Outputs"
    root.mkdir()
    target = root / "old.md"
    target.write_bytes(b"existing")
    run({"action": "create", "items": ["first"]})
    assert run({"action": "save", "filename": target.name}).startswith("status=ask")
    for name in ("..\\bad.md", "../other.md", "/plan.md", "CON.md", "foo:bar.md", "bad.exe", ".md"):
        assert run({"action": "save", "filename": name}).startswith("status=failed")
    assert target.read_bytes() == b"existing" and live_draft.active()
    assert list(root.iterdir()) == [target]


def test_headless_preview_and_atomic_validation():
    result = run({"action": "create", "items": ["first", "second\n![image](file)", "<tag>"]})
    assert "UNTRUSTED" in result and "![image]" not in result and "<tag>" not in result
    for edit in ({"items": [None]}, {"exclude": [1, 4]}, {"exclude": [False]},
                 {"suggestions": "test"}, {"suggest": "false"}):
        assert run(dict(action="edit", **edit)).startswith("status=failed")
    assert run({"action": "preview"}) == result
    assert run({"action": "save", "exclude": [1]}).startswith("status=ask")
    assert run({"action": "discard"}).startswith("status=done")


def test_initial_utterance_and_voice_negation(tmp_path):
    hud = HUD()
    turn = SimpleNamespace(text="Skip the first task and add suggestions at the top")
    run({"action": "create", "items": ["A", "B"], "include": [1]}, hud, session_memory=turn)
    assert "## Suggestions" in hud.views[-1] and "1. [ ] B" in hud.views[-1]
    live_draft.amend("restore task 1 and remove suggestions", hud)
    assert "## Suggestions" not in hud.views[-1] and "1. [ ] A" in hud.views[-1]
    turn = SimpleNamespace(text="Don't save this file")
    assert run({"action": "save"}, hud, session_memory=turn).startswith("status=ask")
    assert not list(tmp_path.iterdir())


def test_invalid_pending_ordinal_requires_preview(monkeypatch, tmp_path):
    hud = HUD()
    monkeypatch.setattr(screen_processor, "_capture_screen", lambda: (b"fake", "image/jpeg"))
    monkeypatch.setattr(live_draft, "_read_screen", lambda img: (("A", "B"), frozenset()))
    run({"action": "screen", "exclude": [1, 9]}, hud)
    wait_for_reader()
    assert "out of range" in hud.spoken[-1]
    assert "1. [ ] B" in hud.views[-1]
    assert run({"action": "save"}, hud).startswith("status=ask")
    assert not list(tmp_path.iterdir())
    run({"action": "preview"}, hud)
    assert run({"action": "save"}, hud).startswith("status=done")


def test_edit_during_save_keeps_new_revision(monkeypatch, tmp_path):
    entered = threading.Event()
    release = threading.Event()
    original = live_draft._save

    def delayed(draft, filename):
        entered.set()
        assert release.wait(3)
        return original(draft, filename)

    monkeypatch.setattr(live_draft, "_save", delayed)
    run({"action": "create", "items": ["A", "B"]})
    with ThreadPoolExecutor(max_workers=1) as pool:
        job = pool.submit(run, {"action": "save", "filename": "before.md"})
        try:
            assert entered.wait(2)
            assert run({"action": "save"}).startswith("status=failed")
            assert "1. [ ] B" in live_draft.amend("remove task 1")
        finally:
            release.set()
        assert "newer_unsaved_edits=true" in job.result()
    assert "1. [ ] A" in (tmp_path / "JARVIS_Outputs" / "before.md").read_text()
    assert "1. [ ] B" in run({"action": "preview"})


def test_manual_pages_anchor_to_original_not_renumbered_tasks(monkeypatch):
    hud = HUD()
    pages = iter([(("A", "B", "C"), frozenset({2})),
                  (("B", "C", "D", "E", "F"), frozenset({2, 4})),
                  (("B", "C", "D", "E", "F"), frozenset())])
    monkeypatch.setattr(screen_processor, "_capture_screen", lambda: (b"fake", "image/jpeg"))
    monkeypatch.setattr(live_draft, "_read_screen", lambda img: next(pages))
    run({"action": "screen"}, hud)
    wait_for_reader()
    run({"action": "edit", "include": [2], "exclude": [1]}, hud)
    result = run({"action": "more", "exclude": [4]}, hud)
    assert result.startswith("status=started")
    wait_for_reader()
    expected = "1. [ ] B\n2. [ ] C\n3. [ ] F\n"
    assert hud.views[-1].endswith(expected)
    run({"action": "more"}, hud)
    wait_for_reader()
    assert hud.views[-1].endswith(expected)
    assert "already in the draft" in hud.spoken[-1]
    run({"action": "edit", "items": ["Manual"]}, hud)
    assert run({"action": "more"}).startswith("status=failed")


@pytest.mark.parametrize("second", [("Unrelated",), ("A", "D"), ("A", "B", "A", "C"), ()])
def test_unanchored_or_ambiguous_page_preserves_draft_and_blocks_save(monkeypatch, second):
    hud = HUD()
    pages = iter([("A", "B", "A"), second])
    monkeypatch.setattr(screen_processor, "_capture_screen", lambda: (b"fake", "image/jpeg"))

    def read(_image):
        items = next(pages)
        if not items:
            raise RuntimeError("unavailable")
        return items, frozenset()

    monkeypatch.setattr(live_draft, "_read_screen", read)
    run({"action": "screen"}, hud)
    wait_for_reader()
    before = hud.views[-1]
    run({"action": "more"}, hud)
    wait_for_reader()
    assert hud.views[-1] == before
    assert run({"action": "save"}).startswith("status=ask")


@pytest.mark.parametrize("partial", [True, False])
def test_chrome_read_with_pending_edits(monkeypatch, partial, tmp_path):
    hud = HUD()
    entered = threading.Event()
    release = threading.Event()

    def bridge(action, *, timeout):
        assert action == "read_checklist" and timeout == 8
        entered.set()
        assert release.wait(3)
        return {"status": "done", "pages": 3, "partial": partial,
                "items": [{"text": "A", "completed": False}, {"text": "B", "completed": True},
                          {"text": "C <tag>", "completed": False}]}

    monkeypatch.setattr(chrome_bridge, "request", bridge)
    result = run({"action": "chrome"}, hud)
    try:
        assert result.startswith("status=started") and entered.wait(2)
        assert "reading_chrome" in live_draft.amend("exclude task 1", hud)
    finally:
        release.set()
        wait_for_reader()
    assert "Chrome" in hud.titles[-1] and "3 pages" in hud.titles[-1]
    assert ("partial list" in hud.titles[-1]) is partial
    assert hud.views[-1].endswith("1. [ ] C &lt;tag&gt;\n")
    assert "2. [ ]" not in hud.views[-1]
    assert not list(tmp_path.iterdir())
    assert run({"action": "more"}).startswith("status=failed")
    if partial:
        assert run({"action": "save"}).startswith("status=ask")
    preview = run({"action": "preview"}, hud)
    assert "pages=3" in preview and f"partial={str(partial).lower()}" in preview
    assert run({"action": "save"}).startswith("status=done")


@pytest.mark.parametrize("reply", [
    None, {"status": "failed"}, {"status": "done", "items": []},
    {"status": "done", "pages": True, "partial": False, "items": [{"text": "A", "completed": False}]},
    {"status": "done", "pages": 1, "partial": 0, "items": [{"text": "A", "completed": False}]},
    {"status": "done", "pages": 1, "partial": False, "items": [{"text": "A", "completed": "false"}]},
    {"status": "done", "pages": 6, "partial": False, "items": [{"text": "A", "completed": False}]},
])
def test_chrome_failure_never_falls_back_to_screen(monkeypatch, reply, tmp_path):
    hud = HUD()
    monkeypatch.setattr(chrome_bridge, "request", lambda *args, **kwargs: reply)
    run({"action": "chrome"}, hud)
    wait_for_reader()
    assert not live_draft.active()
    assert "couldn't read" in hud.spoken[-1]
    assert not list(tmp_path.iterdir())


def test_move_named_sections_diff_and_one_step_undo():
    hud = HUD()
    run({"action": "create", "items": ["Alpha", "Beta", "Gamma"]}, hud)
    assert run({"action": "undo"}, hud).startswith("status=failed")
    assert "changed=false" in run({"action": "diff"}, hud)

    # Exclude Beta (#2), then move Gamma (#3) to top (#1). Beta stays excluded!
    run({"action": "edit", "exclude": [2]}, hud)
    run({"action": "edit", "move": {"from": 3, "to": 1}}, hud)
    assert "1. [ ] Gamma\n2. [ ] Alpha" in hud.views[-1]
    assert "Beta" not in hud.views[-1]

    # Diff shows the before/after move.
    diff_reply = run({"action": "diff"}, hud)
    assert "changed=true" in diff_reply
    assert "diff r" in hud.titles[-1]
    assert "-1. [ ] Alpha" in hud.views[-1] or "+1. [ ] Gamma" in hud.views[-1]

    # One-step undo restores pre-move ordering, second undo fails cleanly.
    undo_reply = run({"action": "undo"}, hud)
    assert "undone=true" in undo_reply
    assert "1. [ ] Alpha\n2. [ ] Gamma" in hud.views[-1]
    assert run({"action": "undo"}, hud).startswith("status=failed")

    # Named section add, replace, remove, and guard on save.
    run({"action": "edit", "section": "Blockers", "section_items": ["Wait for review"]}, hud)
    assert "## Blockers" in hud.views[-1] and "- Wait for review" in hud.views[-1]
    run({"action": "edit", "section": "Blockers", "section_items": ["Resolved"]}, hud)
    assert "- Resolved" in hud.views[-1] and "Wait for review" not in hud.views[-1]
    assert run({"action": "save", "section": "X"}, hud).startswith("status=ask")
    run({"action": "edit", "section": "Blockers", "section_items": []}, hud)
    assert "## Blockers" not in hud.views[-1]

    # Invalid move bounds fail cleanly without mutating the draft.
    assert run({"action": "edit", "move": {"from": 1, "to": 99}}, hud).startswith("status=failed")
    assert run({"action": "save", "move": {"from": 1, "to": 2}}, hud).startswith("status=ask")


def test_original_task_numbers_survive_reordering_rewording_and_voice_edits():
    hud = HUD()
    run({"action": "create", "items": ["A", "B", "C", "D"]}, hud)
    move = {"action": "edit", "move": {"from": 3, "to": 1}}
    run(move, hud)
    ordered = hud.views[-1]
    run(move, hud)
    assert hud.views[-1] == ordered
    assert "original_numbers_in_view=" in live_draft.amend("remove the first task", hud)
    assert hud.views[-1].endswith("1. [ ] C\n2. [ ] B\n3. [ ] D\n")
    run({"action": "edit", "replace": {"number": 1, "text": "A changed"}}, hud)
    assert "A changed" not in hud.views[-1]
    assert "visible_change=false" in run({"action": "diff"}, hud)
    live_draft.amend("restore the first task", hud)
    assert hud.views[-1].endswith("1. [ ] C\n2. [ ] A changed\n3. [ ] B\n4. [ ] D\n")
    run({"action": "edit", "move": {"from": 3, "to": -1}}, hud)
    live_draft.amend("remove last task", hud)
    assert hud.views[-1].endswith("1. [ ] A changed\n2. [ ] B\n3. [ ] C\n")


def test_reword_and_move_preserve_screen_overlap_and_scan_undo(monkeypatch):
    hud = HUD()
    pages = iter([(("A", "B", "C"), frozenset()),
                  (("C", "D", "E"), frozenset({2})),
                  (("C", "D", "E"), frozenset({2}))])
    monkeypatch.setattr(screen_processor, "_capture_screen", lambda: (b"fake", "image/jpeg"))
    monkeypatch.setattr(live_draft, "_read_screen", lambda img: next(pages))
    run({"action": "screen"}, hud)
    wait_for_reader()
    run({"action": "edit", "move": {"from": 3, "to": 1},
         "replace": {"number": 3, "text": "Corrected"}}, hud)
    first = hud.views[-1]
    for _ in range(2):
        run({"action": "more"}, hud)
        wait_for_reader()
        assert hud.views[-1].endswith("1. [ ] Corrected\n2. [ ] A\n3. [ ] B\n4. [ ] E\n")
    assert "changed=true" in run({"action": "diff"}, hud)
    assert "+4. [ ] E" in hud.views[-1]
    assert "undone=true" in run({"action": "undo"}, hud)
    assert hud.views[-1] == first
    assert "changed=false" in run({"action": "diff"}, hud)


def test_pending_text_and_position_edits_survive_vision_and_support_undo(monkeypatch):
    hud = HUD()
    entered = threading.Event()
    release = threading.Event()

    def delayed(image):
        entered.set()
        assert release.wait(3)
        return ("A", "B", "C"), frozenset({2})

    monkeypatch.setattr(screen_processor, "_capture_screen", lambda: (b"fake", "image/jpeg"))
    monkeypatch.setattr(live_draft, "_read_screen", delayed)
    run({"action": "screen"}, hud)
    try:
        assert entered.wait(2)
        result = run({"action": "edit", "move": {"from": -1, "to": 1},
                      "replace": {"number": 3, "text": "Corrected"}}, hud)
        assert "edits_queued=true" in result
        run({"action": "edit", "move": {"from": 5, "to": 1}}, hud)
    finally:
        release.set()
        wait_for_reader()
    assert hud.views[-1].endswith("1. [ ] Corrected\n2. [ ] A\n")
    assert "out of range" in hud.spoken[-1]
    assert "changed=true" in run({"action": "diff"})
    assert "undone=true" in run({"action": "undo"}, hud)
    assert hud.views[-1].endswith("1. [ ] A\n2. [ ] C\n")
    assert run({"action": "save"}).startswith("status=ask")


def test_replacement_validation_is_atomic_and_literal():
    original = run({"action": "create", "items": ["A", "B"]})
    for invalid in [{"number": True, "text": "oops"}, {"number": 3, "text": "oops"},
                    {"number": 1, "text": ""}, {"number": 1}, None]:
        assert run({"action": "edit", "replace": invalid, "exclude": [1]}).startswith("status=failed")
    assert run({"action": "preview"}) == original
    assert "changed=false" in run({"action": "diff"})
    assert run({"action": "save", "replace": {"number": 1, "text": "xx"}}).startswith("status=ask")
    result = run({"action": "edit", "replace": {"number": -1, "text": "changed\n![image](url)<tag>"}})
    assert "changed" in result and "![image]" not in result and "<tag>" not in result
    assert "2. [ ] B" in run({"action": "undo"})
