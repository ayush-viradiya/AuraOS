"""Planning and checkpoint rules shared by previews, runs and resumptions."""
from __future__ import annotations

import hashlib
import math
from pathlib import Path

MAX_STEPS = 32
MAX_WORKERS = 3
LOCAL = {"note", "wait", "memory_search"}
FILES = {"write_file", "to_pdf"}


def budget_seconds(value):
    seconds = float(120 if value is None else value)
    if not math.isfinite(seconds) or not 1 <= seconds <= 900:
        raise ValueError("Choose a time budget between 1 and 900 seconds.")
    return seconds


def topic_plan(topics, output="screen", filename=""):
    """Expand conversation-supplied topics into independent lookups and a join."""
    if not isinstance(topics, list) or not 1 <= len(topics) <= 8:
        raise ValueError("Supply one to eight memory topics.")
    if output not in ("screen", "markdown", "pdf"):
        raise ValueError("Choose screen, markdown or pdf.")
    steps = []
    seen = set()
    for item in topics:
        if not isinstance(item, str) or not item.strip() or len(item) > 200:
            raise ValueError("Each topic needs 1 to 200 characters.")
        topic = item.strip()
        if topic.casefold() in seen:
            continue
        seen.add(topic.casefold())
        steps.append({"kind": "memory_search", "title": topic, "id": f"topic{len(steps)+1}",
                      "depends_on": [], "args": {"query": topic, "require_match": True,
                                                  "project_only": True, "limit": 4}})
    if output != "screen":
        name = str(filename or "mission_notes.md").strip()
        if not name or Path(name).name != name or Path(name).suffix.lower() != ".md" or any(c in name for c in ":/\\"):
            raise ValueError("Use a Markdown filename without folders, such as notes.md.")
        steps.append({"kind": "write_file", "id": "document", "title": f"Create {name}",
                      "input_from": [s["id"] for s in steps],
                      "args": {"path": name, "create_only": True}})
        if output == "pdf":
            steps.append({"kind": "to_pdf", "title": f"Create {Path(name).stem}.pdf",
                          "input_from": "document", "args": {"create_only": True}})
    return steps


def names(value, field):
    if value is None or value == "":
        return []
    values = [value] if isinstance(value, str) else value
    if not isinstance(values, list) or any(not isinstance(v, str) or not v.strip() for v in values):
        raise ValueError(f"{field} expects a step ID or list of IDs.")
    result = [v.strip() for v in values]
    if len(set(result)) != len(result):
        raise ValueError(f"Duplicate step ID in {field}.")
    return result


def ready(steps):
    """Only explicitly independent local steps may pass an earlier local step."""
    done = {s["id"] for s in steps if s["id"] and s["status"] == "done"}
    indices = []
    for i, step in enumerate(steps):
        if step["status"] == "done":
            continue
        dependencies = step.get("depends_on")
        if dependencies is None or step["kind"] not in LOCAL:
            return indices or [i]
        if done.issuperset(dependencies):
            indices.append(i)
        if len(indices) == MAX_WORKERS:
            break
    return indices


def step_input(steps, index):
    refs = names(steps[index].get("input_from"), "input_from")
    if refs:
        by_id = {s["id"]: s for s in steps[:index] if s["id"]}
        if len(refs) == 1:
            return by_id[refs[0]]["result"]
        return "\n\n".join(f"## {by_id[key]['title']}\n\n{by_id[key]['result']}" for key in refs)
    return steps[index - 1]["result"] if index else ""


def fingerprint(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_outputs(steps):
    """Check file contents, not just paths. External actions retain their original receipt."""
    for step in steps:
        if step["status"] != "done" or step["kind"] not in FILES:
            continue
        path = Path(step["result"])
        if not step.get("digest"):
            return f"No saved fingerprint for {path.name}. Review the file before continuing."
        try:
            if not path.is_file() or fingerprint(path) != step["digest"]:
                return f"Missing or changed output: {path.name}"
        except OSError as exc:
            return f"Could not verify {path.name}: {exc}"
    return ""
