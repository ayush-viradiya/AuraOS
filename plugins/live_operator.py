"""Live Operator preferences and a read-only preflight for project publishing."""
from __future__ import annotations

import fnmatch
import os
import re
import stat
import time
from pathlib import Path, PureWindowsPath

from core import outcome, user_dirs
from core.live_operator import parse_amendments

PLUGIN_SETTINGS = {
    "namespace": "live_operator",
    "title": "LIVE OPERATOR",
    "fields": [
        {"key": "early", "label": "Open supported apps and sites during speech",
         "type": "choice", "options": ["on", "off"], "default": "on"},
        {"key": "windows_preview", "label": "Local Windows speech preview for early opens",
         "type": "choice", "options": ["on", "off"], "default": "on"},
        {"key": "barge", "label": "Interrupt playback by voice (experimental)",
         "type": "choice", "options": ["off", "on"], "default": "off"},
    ],
}

PLUGIN = {
    "name": "live_operator",
    "tier": "core",
    "brief": "Review corrected repository, project folder and visibility before publishing.",
    "description": (
        "Read-only project preflight. For a request to upload a project folder or create a "
        "repository, supply the final corrected repo_name, folder name and visibility. "
        "No sign-in, upload, repository creation or publishing. Never supply credentials."
    ),
    "parameters": {"type": "OBJECT", "properties": {
        "repo_name": {"type": "STRING", "description": "Final repository name"},
        "folder": {"type": "STRING", "description": "Project folder name without parent directories"},
        "visibility": {"type": "STRING", "description": "public or private only if specified"},
    }},
}


def _roots(player):
    selected = getattr(player, "current_file", None)
    if isinstance(selected, (str, Path)) and selected and _local_tree(Path(selected)):
        yield Path(selected).parent
    # An AuraOS checkout can live beside the requested project on another drive.
    yield Path(__file__).absolute().parents[2]
    yield Path.home()
    for key in ("desktop", "documents", "downloads"):
        root = user_dirs.find(key)
        if root:
            yield root


_IGNORE_DIRS = frozenset({
    ".git", "__pycache__", ".venv", "venv", "node_modules", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", "dist", "build", ".next",
})
_SENSITIVE_PATTERNS = (
    ".env", ".env.*", "*.pem", "*.key", "*.pfx", "*.p12", "*.jks", "*.keystore",
    "api_keys.json", "*credentials*", "*secret*", "id_rsa", "id_ed25519", "token*.json",
)
_MAX_SCAN_ENTRIES = 500
_MAX_LISTED_FILES = 40
_MAX_DEPTH = 6
_MAX_RULE_BYTES = 32768
_MAX_RULES = 200
_SCAN_SECONDS = 1.5


def _linked(info):
    # Junctions and other Windows reparse points can appear to be directories.
    return (stat.S_ISLNK(info.st_mode) or
            bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT))


def _direct_dir(path):
    try:
        info = path.lstat()
        return stat.S_ISDIR(info.st_mode) and not _linked(info)
    except OSError:
        return False


def _local_tree(path):
    """Check each path component before descending through a selected location."""
    if not path.is_absolute() or ".." in path.parts or path.drive.startswith("\\\\"):
        return False
    return all(_direct_dir(p) for p in (*reversed(path.parents), path))


def _load_gitignore_patterns(root, limits):
    """Read a bounded root rule file for a local filename estimate."""
    gi = root / ".gitignore"
    try:
        info = gi.lstat()
        if _linked(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink > 1:
            limits.add("unsafe ignore file")
            return ()
        with gi.open("rb") as stream:
            data = stream.read(_MAX_RULE_BYTES + 1)
        if len(data) > _MAX_RULE_BYTES:
            limits.add("large ignore file")
            return ()
        lines = data.decode("utf-8-sig").splitlines()
    except FileNotFoundError:
        return ()
    except (OSError, UnicodeError):
        limits.add("unreadable ignore file")
        return ()
    patterns = []
    for raw in lines:
        raw = raw.rstrip()
        if not raw or raw.startswith("#"):
            continue
        if len(patterns) >= _MAX_RULES:
            limits.add("rule limit")
            break
        if "**" in raw or "\\" in raw or len(raw) > 256:
            limits.add("complex ignore rules")
            continue
        pat = raw.removeprefix("!").removesuffix("/")
        if pat:
            patterns.append((pat.removeprefix("/"), "/" in pat, raw.endswith("/"), not raw.startswith("!")))
    return patterns


def _ignored(relative, directory, patterns):
    # Last matching rule wins. A wildcard inside a segment cannot cross '/'.
    for pattern, anchored, dirs_only, ignore in reversed(patterns):
        if dirs_only and not directory:
            continue
        parts = relative.parts if anchored else (relative.name,)
        rule = pattern.split("/")
        if len(parts) == len(rule) and all(fnmatch.fnmatch(p, r) for p, r in zip(parts, rule)):
            return ignore
    return False


def _is_sensitive(rel_posix: str, name: str) -> bool:
    lower_name = name.lower()
    lower_rel = rel_posix.lower()
    return any(
        fnmatch.fnmatch(lower_name, pat) or fnmatch.fnmatch(lower_rel, pat)
        for pat in _SENSITIVE_PATTERNS
    )


def _inspect_folder(root: Path) -> dict:
    """List filename metadata, including warnings. Never stage files."""
    limits = set()
    deadline = time.monotonic() + _SCAN_SECONDS
    included: list[str] = []
    ignored: list[str] = []
    sensitive: list[str] = []
    scanned = 0
    if not _local_tree(root):
        return {"included": [], "ignored": [], "sensitive": [], "truncated": True,
                "limits": ["inaccessible or linked folder"]}
    patterns = _load_gitignore_patterns(root, limits)

    def visit(folder):
        nonlocal scanned
        if not _direct_dir(folder):
            limits.add("inaccessible or linked folder")
            return
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if scanned >= _MAX_SCAN_ENTRIES or time.monotonic() >= deadline:
                        limits.add("scan limit")
                        return
                    scanned += 1
                    path = folder / entry.name
                    relative = path.relative_to(root)
                    rel = relative.as_posix()
                    try:
                        info = entry.stat(follow_symlinks=False)
                    except OSError:
                        limits.add("unreadable entries")
                        continue
                    directory = stat.S_ISDIR(info.st_mode)
                    if _linked(info) or not (directory or stat.S_ISREG(info.st_mode)):
                        limits.add("links or special files")
                    elif (directory and entry.name.casefold() in _IGNORE_DIRS) or _ignored(relative, directory, patterns):
                        ignored.append(rel + "/" if directory else rel)
                    elif directory:
                        if len(relative.parts) > _MAX_DEPTH:
                            limits.add("depth limit")
                        else:
                            visit(path)
                    else:
                        if entry.name == ".gitignore" and folder != root:
                            limits.add("nested ignore rules")
                        included.append(rel)
                        if _is_sensitive(rel, entry.name):
                            sensitive.append(rel)
        except OSError:
            limits.add("unreadable folder")

    visit(root)

    return {
        "included": sorted(included),
        "ignored": sorted(ignored),
        "sensitive": sorted(sensitive),
        "truncated": bool(limits),
        "limits": sorted(limits),
    }


def _candidate_folders(name, player):
    # Only direct exact matches in known locations. No disk-wide search or file reads.
    return [root / name for root in dict.fromkeys(_roots(player))
            if _local_tree(root / name)]


def review(parameters: dict, player=None, session_memory=None, *, display=None) -> str:
    try:
        fields = dict(parameters or {})
        for edit in parse_amendments(getattr(session_memory, "text", "")):
            if edit.kind == "set_param":
                fields[edit.key] = edit.value
        fields.update(getattr(session_memory, "review", {}))
        repo = str(fields.get("repo_name") or "").strip()
        folder = str(fields.get("folder") or "").strip()
        visibility = str(fields.get("visibility") or "").strip().lower()
        if not re.fullmatch(r"[\w .-]{1,100}", repo) or not repo.strip(". "):
            return outcome.ask("live_operator", "Which repository name should I preview?")
        if (not re.fullmatch(r"[\w .()-]{1,160}", folder) or folder.endswith(".")
                or PureWindowsPath(folder).is_reserved()):
            return outcome.ask("live_operator", "Which project folder name should I check?")
        matches = _candidate_folders(folder, player)
        if visibility not in ("public", "private"):
            visibility = "undecided"
        rows = [f"Repository · {repo}", f"Visibility · {visibility}",
                f"Folder · {folder}", *[f"  {path}" for path in matches]]
        extra = {}
        if len(matches) == 1:
            scan = _inspect_folder(matches[0])
            inc, ign, sens = scan["included"], scan["ignored"], scan["sensitive"]
            extra = {
                "file_count": len(inc),
                "ignored_count": len(ign),
                "sensitive_count": len(sens),
                "truncated": scan["truncated"],
            }
            suffix = "+" if scan["truncated"] else ""
            if scan["limits"]:
                rows.append("Partial preview · " + ", ".join(scan["limits"]))
            rows.append("Local filename estimates use common exclusions and simple root .gitignore rules.")
            rows.append("Only the root .gitignore is read. Check tracked files and contents separately.")
            rows.append(f"Candidate filenames · {len(inc)}{suffix}")
            for rel in inc[:_MAX_LISTED_FILES]:
                rows.append(f"  + {rel}")
            if len(inc) > _MAX_LISTED_FILES:
                rows.append(f"  ... and {len(inc) - _MAX_LISTED_FILES} more")
            if ign:
                rows.append(f"Skipped files and directories · {len(ign)}")
                for rel in ign[:15]:
                    rows.append(f"  - {rel}")
                if len(ign) > 15:
                    rows.append(f"  ... and {len(ign) - 15} more")
            if sens:
                rows.append(f"Potentially sensitive filenames · {len(sens)}")
                for rel in sens[:20]:
                    rows.append(f"  ! {rel}")
        rows.extend([
            "Review destination, exact repository name, file list, secrets and visibility before publishing.",
            "Nothing has been created or uploaded.",
        ])
        if len(matches) != 1:
            question = ("Multiple folders match. Which location should I use?" if matches else
                        "No accessible folder matched. Can you select the project in AuraOS?")
            rows.append(question)
        if display is not None:
            display("Repository review", "\n".join(rows))
        elif player:
            player.show_content("Repository review", "\n".join(rows))
        if len(matches) != 1:
            return outcome.ask("live_operator", question, matches=len(matches), uploaded=False)
        return outcome.done("live_operator", preview_only=True, repo_name=repo, folder=folder,
                            matches=len(matches), visibility=visibility, uploaded=False,
                            requires_review=True, **extra)
    except Exception as exc:
        return outcome.failed("live_operator", f"Could not prepare review ({type(exc).__name__}).")


def run(parameters: dict, player=None, session_memory=None) -> str:
    return review(parameters, player, session_memory)
