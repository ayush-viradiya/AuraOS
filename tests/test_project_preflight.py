"""Read-only project preview tests confined to disposable folders."""
import stat
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from plugins import live_operator as op


def test_exact_folder_match_and_ambiguous_results_do_not_scan(tmp_path, monkeypatch):
    monkeypatch.setattr(op, "_roots", lambda player: [tmp_path, tmp_path / "elsewhere", tmp_path])
    inspect = Mock(side_effect=AssertionError("unexpected scan"))
    monkeypatch.setattr(op, "_inspect_folder", inspect)
    args = dict(folder="Atlas", repo_name="Atlas")
    (tmp_path / "Atlas 2").mkdir()
    assert "matches=0" in op.run(args)
    (tmp_path / "Atlas").mkdir()
    (tmp_path / "elsewhere" / "Atlas").mkdir(parents=True)
    reply = op.run(args)
    assert reply.startswith("status=ask") and "matches=2" in reply
    inspect.assert_not_called()


def test_only_rule_file_is_opened(tmp_path, monkeypatch):
    project = tmp_path / "Rover"
    project.mkdir()
    (project / "src").mkdir()
    (project / ".gitignore").write_text("/root.log\n*.tmp\n!keep.tmp\ncache/\n", encoding="utf8")
    for name in ("root.log", "src/root.log", "omit.tmp", "keep.tmp", "cache", "private.pem"):
        (project / name).write_text("SYNTHETIC_PRIVATE_CONTENT", encoding="utf8")
    old_open = Path.open

    def guarded_open(path, mode="r", *args, **kwargs):
        assert path == project / ".gitignore" and mode == "rb"
        return old_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded_open)
    monkeypatch.setattr(op, "_roots", lambda player: [tmp_path])
    player = Mock()
    reply = op.run(dict(folder="Rover", repo_name="Rover"), player)
    report = player.show_content.call_args.args[1]
    assert "ignored_count=2" in reply and "sensitive_count=1" in reply
    assert "private.pem" not in reply and "! private.pem" in report
    assert "SYNTHETIC_PRIVATE_CONTENT" not in report
    assert "+ cache" in report and "+ src/root.log" in report and "+ keep.tmp" in report
    assert "Files to include" not in report


def test_limited_scan_counts_directories_too(tmp_path, monkeypatch):
    for i in range(5):
        (tmp_path / str(i)).mkdir()
    monkeypatch.setattr(op, "_MAX_SCAN_ENTRIES", 3)
    scan = op._inspect_folder(tmp_path)
    assert scan["truncated"] and "scan limit" in scan["limits"]


@pytest.mark.parametrize("case", ["depth", "unreadable", "large", "nested", "complex", "timeout"])
def test_incomplete_scan_is_explicit(case, tmp_path, monkeypatch):
    root = tmp_path / "Atlas"
    root.mkdir()
    child = root / "sub"
    child.mkdir()
    if case == "depth":
        monkeypatch.setattr(op, "_MAX_DEPTH", 0)
    elif case == "unreadable":
        original = op.os.scandir

        def guarded_scandir(path):
            if path == child:
                raise PermissionError()
            return original(path)

        monkeypatch.setattr(op.os, "scandir", guarded_scandir)
    elif case == "timeout":
        monkeypatch.setattr(op, "_SCAN_SECONDS", 0)
    elif case == "large":
        (root / ".gitignore").write_bytes(b"x" * (op._MAX_RULE_BYTES + 1))
    elif case == "nested":
        (child / ".gitignore").touch()
    elif case == "complex":
        (root / ".gitignore").write_text("**/*.log", encoding="utf8")
    monkeypatch.setattr(op, "_roots", lambda player: [tmp_path])
    player = Mock()
    reply = op.run(dict(folder="Atlas", repo_name="Atlas"), player)
    assert "truncated=true" in reply and "uploaded=false" in reply
    assert "Partial preview" in player.show_content.call_args.args[1]


def test_junctions_and_symbolic_links_are_not_read(tmp_path, monkeypatch):
    mocked_parent = SimpleNamespace(st_mode=stat.S_IFDIR,
                                    st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
    assert op._linked(mocked_parent)
    assert op._linked(SimpleNamespace(st_mode=stat.S_IFLNK))
    hidden = tmp_path / "outside"
    hidden.mkdir()
    (hidden / "skipped.txt").touch()
    project = tmp_path / "Project"
    project.mkdir()
    old_lstat = Path.lstat
    monkeypatch.setattr(Path, "lstat", lambda p: mocked_parent if p == hidden else old_lstat(p))
    monkeypatch.setattr(op, "_roots", lambda player: [tmp_path])
    assert not op._candidate_folders("outside", None)
    assert not op._inspect_folder(hidden)["included"]
    # Simulate a nested Windows junction without requiring link creation rights.
    entry = SimpleNamespace(name="via_link", stat=lambda follow_symlinks: mocked_parent)
    scan_dir = Mock()
    scan_dir.return_value = nullcontext([entry])
    monkeypatch.setattr(op.os, "scandir", scan_dir)
    result = op._inspect_folder(project)
    assert result["truncated"] and not result["included"]
    scan_dir.assert_called_once_with(project)
