"""Exhaustive Stage 1 tests for Aura Live Operator (Skydive-style streaming control)."""
from __future__ import annotations

from itertools import product
import threading

from core.live_operator import (
    LiveDoc, LiveTaskState, corrected_open, detect_early_start, launch_prefix, parse_amendments,
)


def test_example_1_github_live_corrections():
    """Exact Example 1 from user: repo name + folder override + public + early GitHub launch."""
    utterance = (
        "Open github, sign in with my email and password and make a new repo named "
        "'JARVIS' no sorry 'JARVIS v1.0' and upload 'AuraOS' folder in this repo, "
        "actually upload 'JARVIS-OS' folder not 'AuraOS' and public it"
    )
    state = LiveTaskState()
    res = state.feed(utterance)

    assert any(a["kind"] == "open_url" and "github.com" in a["target"] for a in state.early_actions)
    assert state.params["repo_name"] == "JARVIS v1.0"
    assert state.params["folder"] == "JARVIS-OS"
    assert state.params["visibility"] == "public"
    assert any("override:repo_name=JARVIS v1.0" in x for x in res["applied"])
    assert any("override:folder=JARVIS-OS" in x for x in res["applied"])


def test_example_2_retroactive_task_removal_and_top_suggestions():
    """Exact Example 2 from user: start Notepad early, remove already-written Task 1, prepend Suggestions."""
    state = LiveTaskState()

    # Chunk 1 arrives while user is still speaking -> opens Notepad early!
    r1 = state.feed("Make a .md file of my remaining task by viewing my current screen")
    assert any(a["kind"] == "open_app" and a["target"] == "Notepad" for a in r1["early_actions"])

    # Meanwhile Aura already read and wrote 3 tasks from screen.
    state.doc.add_items(["Fix Chrome Bridge __pycache__", "Test AI Professor flashcards", "Push AuraOS v2.0"])
    assert "Fix Chrome Bridge" in state.doc.render()

    # Chunk 2 arrives mid-flight: user already completed first task!
    r2 = state.feed("and yeah i already completed my first task from it so do not include it in file")
    assert any("exclude:#1" in x for x in r2["applied"])
    rendered_after_excl = state.doc.render()
    assert "Fix Chrome Bridge" not in rendered_after_excl
    assert "1. [ ] Test AI Professor flashcards" in rendered_after_excl
    assert "2. [ ] Push AuraOS v2.0" in rendered_after_excl

    # Chunk 3 arrives: add suggestions AT THE TOP!
    r3 = state.feed(
        "also add some suggestions by you for me in it at the top of all",
        suggestions=["Batch small tests before running the full suite."],
    )
    assert any("prepend:Suggestions" in x for x in r3["applied"])
    final_md = state.doc.render()
    assert final_md.index("## Suggestions") < final_md.index("## Tasks")
    assert "Batch small tests" in final_md


def test_hinglish_and_multi_step_amendments():
    ams = parse_amendments("make a new repo named 'Alpha' mera matlab 'Beta' and pause it")
    assert any(a.kind == "set_param" and a.key == "repo_name" and a.value == "Beta" for a in ams)
    assert any(a.kind == "control" and a.value == "pause" for a in ams)


def test_pause_resume_cancel_lifecycle():
    s = LiveTaskState()
    s.feed("open github")
    assert s.status == "running"
    s.feed("ruk jao")
    assert s.status == "paused"
    s.feed("chalu karo")
    assert s.status == "running"
    s.feed("cancel this task")
    assert s.status == "cancelled"


def test_prepend_does_not_duplicate_section():
    doc = LiveDoc("Tasks")
    doc.add_items(["A", "B"])
    doc.prepend_section("Suggestions", ["First tip"])
    doc.prepend_section("Suggestions", ["Updated tip"])
    md = doc.render()
    assert md.count("## Suggestions") == 1
    assert "Updated tip" in md
    assert "First tip" not in md


def test_exclude_last_and_out_of_bounds():
    doc = LiveDoc("Tasks")
    doc.add_items(["One", "Two", "Three"])
    assert doc.exclude_index(-1) == "Three"
    assert doc.exclude_index(99) is None
    md = doc.render()
    assert "One" in md and "Two" in md and "Three" not in md


def test_concurrent_steering_thread_safety():
    state = LiveTaskState()
    state.doc.add_items([f"Task {i}" for i in range(1, 21)])
    errors = []

    def worker(idx: int):
        try:
            state.feed(f"remove task {idx}")
            state.doc.render()
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(1, 15)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    assert len(state.history) == 14


def test_early_start_deduplicates():
    s = LiveTaskState()
    s.feed("open github and check repos")
    s.feed("open github again")
    assert len(s.early_actions) == 1


def test_triple_chained_repo_correction():
    """User changes mind twice in one sentence — final value must win."""
    s = LiveTaskState()
    s.feed("make a repo named 'Alpha' no sorry 'Beta'")
    s.feed("make a repo named 'Beta' actually 'Gamma v3.0'")
    assert s.params["repo_name"] == "Gamma v3.0"


def test_folder_correction_with_hyphen_and_quotes():
    s = LiveTaskState()
    s.feed("upload 'Old-App' folder actually upload 'New_App-2026' folder not 'Old-App' and private it")
    assert s.params["folder"] == "New_App-2026"
    assert s.params["visibility"] == "private"


def test_visibility_flip_and_save_flip_mid_flight():
    s = LiveTaskState()
    s.feed("make it public and don't save")
    assert s.params["visibility"] == "public"
    assert s.params["save"] is False
    s.feed("actually make it private and save this file")
    assert s.params["visibility"] == "private"
    assert s.params["save"] is True


def test_multiple_sequential_exclusions_and_renumbering():
    s = LiveTaskState()
    s.doc.add_items(["Task A", "Task B", "Task C", "Task D", "Task E"])
    s.feed("already completed my first task so do not include it")
    s.feed("remove task 3")
    s.feed("skip last task")
    md = s.doc.render()
    assert "Task A" not in md
    assert "Task C" not in md
    assert "Task E" not in md
    assert "1. [ ] Task B" in md
    assert "2. [ ] Task D" in md


def test_false_positive_ordinary_speech_is_safe():
    """Normal conversational sentences must NOT trigger destructive overrides or early launches."""
    for phrase in (
        "how is the weather today",
        "tell me about python decorators",
        "I finished my lunch earlier",
        "what is on my calendar tomorrow",
        "",
        "   ",
        "a" * 5000,
    ):
        assert detect_early_start(phrase) == []
        ams = parse_amendments(phrase)
        assert not any(a.kind in ("control", "exclude_item", "set_param") for a in ams)


def test_multiple_early_starts_in_one_stream():
    s = LiveTaskState()
    s.feed("open github and also open vs code to check repo")
    kinds_targets = {(a["kind"], a["target"]) for a in s.early_actions}
    assert ("open_url", "https://github.com") in kinds_targets
    assert ("open_app", "Visual Studio Code") in kinds_targets


def test_heavy_concurrency_30_threads():
    s = LiveTaskState()
    s.doc.add_items([f"Item {i}" for i in range(1, 51)])
    errs = []

    def worker(i: int):
        try:
            s.feed(f"remove task {i}")
            if i % 3 == 0:
                s.feed("add some suggestions at the top", suggestions=[f"Tip {i}"])
            if i % 5 == 0:
                s.feed("make it public")
            s.doc.render()
        except Exception as exc:
            errs.append(exc)

    ts = [threading.Thread(target=worker, args=(i,)) for i in range(1, 31)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()

    assert not errs
    md = s.doc.render()
    assert md.count("## Suggestions") == 1
    assert md.index("## Suggestions") < md.index("## Tasks")


def test_exclude_before_items_arrive():
    """If user says 'do not include first task' BEFORE screen reading populates items!"""
    s = LiveTaskState()
    s.feed("make a .md file and do not include first task")
    # Now screen reader arrives with 3 tasks after the user already spoke!
    s.doc.add_items(["Already Done Task", "Real Task 1", "Real Task 2"])
    md = s.doc.render()
    assert "Already Done Task" not in md
    assert "1. [ ] Real Task 1" in md
    assert "2. [ ] Real Task 2" in md


def test_launch_prefix_requires_an_explicit_approved_destination():
    for sentence, target in (
        ("Open GitHub, sign in and create a repo", "https://github.com"),
        ("Aura, please open git hub", "https://github.com"),
        ("Jarvis, could you open Notepad please?", "Notepad"),
        ("Calculator kholo", "Calculator"),
        ("Open VS code", "Visual Studio Code"),
        ("please launch gmail", "https://mail.google.com"),
    ):
        candidate = launch_prefix(sentence)
        assert candidate["target"] == target and candidate["safe_reversible"]
    for sentence in (
        "Make a .md file", "I said open GitHub", "Do not open GitHub",
        "Tell me how to open GitHub", "If I say open Notepad, what happens?",
        "Open GitHub Desktop", "Open GitHub.exe", "Open GitHub.example",
        "Open GitHub and actually open Gmail instead", "Open GitHub, wait",
        "Open GitHub or Gmail", "Open Github on my phone", "Open GitHub if installed",
        "Open Calculator, no sorry Notepad", "Open the link", "Open notes.txt",
        "Don't open GitHub and open YouTube", "‘Open GitHub’", "Open GitHub — no, don't",
    ):
        assert launch_prefix(sentence) is None, sentence
    assert detect_early_start("Open GitHub, no sorry GitLab") == []


def test_replayed_hypotheses_are_disposable_and_only_final_edits_apply():
    state = LiveTaskState()
    state.doc.add_items(["one", "two", "three"])
    original = state.doc.revision
    for _ in range(10):
        assert state.preview("open github")["early_actions"]
        assert state.preview("open GitHub, no sorry Notepad")["early_actions"] == []
        assert state.preview("remove task 1")["applied"] == ["exclude:#1"]
        assert state.preview("cancel it")["status"] == "cancelled"
        assert state.preview("make a repo named 'wrong'")["params"]["repo_name"] == "wrong"
    assert state.status == "idle" and not state.history and not state.params
    assert state.doc.revision == original
    assert not state.preview("make a .md file from the current screen")["early_actions"]
    state.feed("remove task 2")
    assert state.doc.active_items() == ["one", "three"]
    state.feed("remove task 2")
    assert state.doc.revision == original + 1
    action = state.feed("open Notepad")["early_actions"][0]
    action["target"] = "changed"
    assert state.feed("open notepad")["early_actions"] == []
    assert state.early_actions[0]["target"] == "Notepad"


def test_spoken_names_without_quotes_and_chained_rewrites():
    text = (
        "Open GitHub and make a new repo named JARVIS no sorry JARVIS v1.0 "
        "and upload AuraOS folder in this repo actually upload JARVIS-OS folder "
        "not AuraOS and public it"
    )
    fields = {a.key: a.value for a in parse_amendments(text)}
    assert fields == {"repo_name": "JARVIS v1.0", "folder": "JARVIS-OS", "visibility": "public"}
    state = LiveTaskState()
    state.feed("repository called ‘First’ no, sorry ‘Second’ mera matlab ‘Third’")
    assert state.params["repo_name"] == "Third"
    state.feed("actually 'Third revision'")
    assert state.params["repo_name"] == "Third revision"
    state.feed("upload the 'Project Files' folder")
    state.feed("no sorry 'Project Files v2'")
    assert state.params["folder"] == "Project Files v2"
    state.feed("actually private")
    assert state.params["folder"] == "Project Files v2"
    assert state.params["visibility"] == "private"


def test_quoted_names_are_never_commands():
    state = LiveTaskState()
    state.feed('create a repo named "cancel this task" and upload "skip task 1" folder')
    state.doc.add_items(["release"])
    assert state.status == "running" and state.doc.active_items() == ["release"]
    assert state.params == {"repo_name": "cancel this task", "folder": "skip task 1"}
    assert not parse_amendments('repository named "unfinished')
    assert not parse_amendments('the note says "remove the first task and save this file"')


def test_no_implicit_edits_from_examples_and_negations():
    for text in (
        "I haven't completed my first task", "don't remove the second task",
        "do not add suggestions at the top", "do not make it public",
        "never upload 'card' folder", "please don't cancel this task",
        "can you explain how to skip task 1", "What if I remove the first task?",
        "Aura, tell me how to remove task 1", "please cancel this meeting",
        "I wrote my resume", "the private folder is public", "make a note of my resume",
        "task 1 is not done", "do not pause it", "please don't restore task 2",
    ):
        assert parse_amendments(text) == [], text


def test_mixed_edit_order_and_late_source_items():
    state = LiveTaskState()
    state.feed("exclude the first and third tasks, then include task 1 and skip last task")
    state.doc.set_items(["alpha", "bravo", "charlie", "delta"])
    assert state.doc.active_items() == ["alpha", "bravo"]
    state.feed("task 2 is already done and restore task 3")
    assert state.doc.active_items() == ["alpha", "charlie"]
    state.feed("pehla task hata do and restore the last task")
    assert state.doc.active_items() == ["charlie", "delta"]
    state.feed("remove tasks #3 and #4")
    assert state.doc.active_items() == []
    state.feed("restore tasks 1, 2, and 4")
    assert state.doc.active_items() == ["alpha", "bravo", "delta"]
    state.feed("prepend suggestions", suggestions=["Start with alpha."])
    assert "Start with alpha" in state.doc.render()
    state.feed("remove suggestions")
    assert "Suggestions" not in state.doc.render()


def test_final_parameter_wins_and_cancellation_is_terminal():
    state = LiveTaskState()
    state.feed("make it public, actually make it private and save this file, no don't save")
    assert state.params == {"visibility": "private", "save": False}
    state.feed("pause")
    assert state.feed("Open Notepad")["early_actions"] == []
    state.feed("resume")
    assert state.feed("Open Notepad")["early_actions"]
    state.feed("cancel it and make it public")
    assert state.params["visibility"] == "private"
    assert state.feed("open GitHub and resume it")["early_actions"] == []
    assert state.status == "cancelled"


def test_repeated_compound_request_variants():
    variants = product(
        ("repo named", "repository named", "repository called"),
        ("no sorry", "no, sorry", "actually", "I mean", "mera matlab"),
        ("'", "", '"'), ("A", "Aura OS", "JARVIS-OS"), ("private", "public"),
    )
    for repo, correction, q, name, visibility in variants:
        sentence = (
            f"Open Github, make a {repo} {q}Alpha{q} {correction} {q}{name} v1.0{q} "
            f"and upload {q}Old-app{q} folder, {correction} upload {q}New app beta{q} "
            f"folder not Old-app and make it {visibility}"
        )
        params = {a.key: a.value for a in parse_amendments(sentence)}
        assert params == {"repo_name": name + " v1.0", "folder": "New app beta",
                          "visibility": visibility}, sentence


def test_negated_action_variants_are_inert():
    for prefix, action in product(
        ("do not", "never", "don't", "not", "dont", "please don't", "do not actually", "never ever"),
        ("open github", "pause it", "resume it", "cancel it", "remove task 1",
         "keep the second task", "prepend suggestions", "drop suggestions",
         "upload new folder", "make it public"),
    ):
        text = f"{prefix} {action}"
        assert launch_prefix(text) is None, text
        assert parse_amendments(text) == [], text


def test_project_review_scans_files_ignores_and_sensitive_warnings(tmp_path, monkeypatch):
    from plugins import live_operator as op

    proj = tmp_path / "SampleRepo"
    proj.mkdir()
    (proj / "app.py").write_text("print('hi')\n", encoding="utf-8")
    (proj / ".gitignore").write_text("*.log\nsecret_notes.txt\n", encoding="utf-8")
    (proj / "debug.log").write_text("noise\n", encoding="utf-8")
    (proj / "secret_notes.txt").write_text("ignored\n", encoding="utf-8")
    (proj / ".env").write_text("API_KEY=DO_NOT_READ_OR_ECHO\n", encoding="utf-8")
    (proj / "api_keys.json").write_text("{\"k\": \"SECRET_VALUE\"}\n", encoding="utf-8")
    cache = proj / "__pycache__"
    cache.mkdir()
    (cache / "app.cpython-311.pyc").write_bytes(b"pyc")

    monkeypatch.setattr(op, "_roots", lambda _player: iter([tmp_path]))
    shown = {}

    class DummyHUD:
        def show_content(self, title, text):
            shown["title"] = title
            shown["text"] = text

    res = op.run(
        {"repo_name": "SampleRepo", "folder": "SampleRepo", "visibility": "private"},
        player=DummyHUD(),
    )
    assert "preview_only=true" in res
    assert "uploaded=false" in res
    assert "requires_review=true" in res
    assert "file_count=4" in res  # .env, .gitignore, api_keys.json, app.py
    assert "ignored_count=3" in res  # __pycache__/, debug.log, secret_notes.txt
    assert "sensitive_count=2" in res  # .env, api_keys.json
    assert "+ app.py" in shown["text"]
    assert "- __pycache__/" in shown["text"]
    assert "! .env" in shown["text"]
    assert "! api_keys.json" in shown["text"]
    assert "DO_NOT_READ_OR_ECHO" not in shown["text"]
    assert "SECRET_VALUE" not in shown["text"]


def test_launch_prefix_survives_later_repo_and_folder_corrections():
    """Streaming word-by-word prefixes of Example 1 must keep launching GitHub early."""
    full = (
        "Open github, sign in with my email and password and make a new repo named "
        "'JARVIS' no sorry 'JARVIS v1.0' and upload 'AuraOS' folder in this repo, "
        "actually upload 'JARVIS-OS' folder not 'AuraOS' and public it"
    )
    words = full.split()
    for i in range(2, len(words) + 1):
        prefix = " ".join(words[:i])
        hit = launch_prefix(prefix)
        assert hit is not None and hit["target"] == "https://github.com", prefix

    # Corrections aimed at the open itself must still fail closed.
    for blocked in (
        "Open github, no sorry gitlab",
        "Open github, sign in, never mind",
        "Open github, make a repo and actually open youtube instead",
        "Open github, wait",
        "Open chrome and don't open vscode",
    ):
        assert launch_prefix(blocked) is None, blocked


def test_devanagari_hindi_early_launch_matches_real_transcript():
    for phrase, expected in (
        ("GitHub खोलो एंड उसमें साइन इन करो। मुझे उसमें एक न्यू रेपो अपलोड करनी है तो।", "https://github.com"),
        ("GitHub खोलो", "https://github.com"),
        ("गिटहब खोल दो और साइन इन करो", "https://github.com"),
        ("जार्विस नोटपैड खोलो", "Notepad"),
        ("कैलकुलेटर ओपन करो", "Calculator"),
        ("क्रोम खोलो", "Google Chrome"),
    ):
        hit = launch_prefix(phrase)
        assert hit is not None and hit["target"] == expected, phrase


def test_hindi_cancel_and_correction_guards():
    for phrase in (
        "खोलो मत GitHub", "नहीं, नोटपैड खोलो", "क्रोम खोलो, नहीं, नोटपैड खोलो",
        "गिटहब खोलो और फिर रुक जाओ", "क्रोम खोलो, मत खोलना", "गिट हब खोलो, फोन पर",
        "GitHub खोलो, साइन इन करो, रद्द करो", "गिटहब खोलो, साइन इन करो फिर नहीं, क्रोम खोलो",
        "open GitHub, sign in and write a note, cancel", "open github, create a repo, hold on",
        "उदाहरण के लिए गिटहब खोलो", "Open GitHub, actually open Calculator",
    ):
        assert launch_prefix(phrase) is None, phrase
        assert detect_early_start(phrase) == [], phrase
    for phrase in ("मत remove task 1", "नहीं cancel it", "अगर remove task 1", "रोको मत"):
        assert not parse_amendments(phrase), phrase
    for phrase, state in (("रुको।", "pause"), ("जारी रखो", "resume"), ("रद्द करो", "cancel")):
        edits = parse_amendments(phrase)
        assert [(a.kind, a.value) for a in edits] == [("control", state)]


def test_follow_up_requires_known_changed_destination():
    for prior, phrase, target in (
        ("Google Chrome", "no sorry Firefox", "Firefox"),
        ("open Firefox", "actually open Notepad", "Notepad"),
        ("calculator", "Aura, I meant VS Code.", "Visual Studio Code"),
        ("chrome", "मेरा मतलब नोटपैड खोलो।", "Notepad"),
        ("https://github.com/", "नहीं, क्रोम खोलो।", "Google Chrome"),
        ("notepad", "nahi, mera matlab GitHub kholo", "https://github.com"),
        ("notepad", "no, sorry, open Edge!", "Microsoft Edge"),
    ):
        assert corrected_open(phrase, prior) == target, (phrase, prior)
        assert launch_prefix(phrase) is None
    for phrase in (
        "don't open Firefox", "actually don't open Firefox", "actually open Firefox?",
        "actually Firefox or Chrome", "actually open Firefox and open Calculator",
        "example: actually open Firefox", "Open Firefox", "actually open the other one",
        "no sorry chrome", "actually 'Firefox'", "actually open Firefox.exe",
        "actually open Firefox at work", "actually open GitHub.example", "sorry, browser",
        "नहीं, खोलो मत", "नहीं, क्रोम मत खोलो", "मेरा मतलब नोटपैड खोलो या GitHub खोलो",
    ):
        assert corrected_open(phrase, "Google Chrome") == "", phrase
    for prior in ("", "anything", "create repo named chrome", "chrome or firefox", "browser"):
        assert not corrected_open("actually open Notepad", prior)
    assert not parse_amendments("actually open Notepad", prior_key="repo_name")
    assert parse_amendments("repo named Open Source Tools")[0].value == "Open Source Tools"

