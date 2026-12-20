"""
plugins/knowledge_vault.py — Personal Second Brain / Markdown Knowledge Vault.

Lets JARVIS save, search, tag, and retrieve structured notes in memory/knowledge/*.md
so long-form project docs, snippets, and personal knowledge stay searchable forever.
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from core import outcome

PLUGIN = {
    "name": "knowledge_vault",
    "description": (
        "Save, search, list, or read structured Markdown notes in your personal "
        "Knowledge Vault (Second Brain)."
    ),
    "tier": "core",
    "brief": "Save, search, or read personal Markdown knowledge notes.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: save, search, read, list, delete",
            },
            "title": {
                "type": "STRING",
                "description": "Note title (for save, read, delete)",
            },
            "content": {
                "type": "STRING",
                "description": "Markdown content to save (for save)",
            },
            "tags": {
                "type": "STRING",
                "description": "Comma-separated tags (optional, for save)",
            },
            "query": {
                "type": "STRING",
                "description": "Search query (for search)",
            },
        },
        "required": ["action"],
    },
}

_VAULT = Path(__file__).resolve().parent.parent / "memory" / "knowledge"


def _slug(title: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "-", title.strip().lower()).strip("-")
    return (s or "note")[:64]


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        _VAULT.mkdir(parents=True, exist_ok=True)
        action = str((parameters or {}).get("action") or "list").strip().lower()

        if action == "list":
            files = sorted(_VAULT.glob("*.md"))
            if not files:
                return outcome.done("knowledge_vault", count=0, summary="Knowledge Vault is empty.")
            names = [f.stem for f in files]
            if player:
                try:
                    player.show_content("KNOWLEDGE VAULT", "\n".join(f"• {n}" for n in names))
                except Exception:
                    pass
            return outcome.done("knowledge_vault", count=len(names), notes=", ".join(names))

        if action == "save":
            title = str((parameters or {}).get("title") or "").strip()
            content = str((parameters or {}).get("content") or "").strip()
            tags = str((parameters or {}).get("tags") or "").strip()
            if not title or not content:
                return outcome.ask("knowledge_vault", "the note title and content to save")
            path = _VAULT / f"{_slug(title)}.md"
            header = f"# {title}\nUpdated: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
            if tags:
                header += f"Tags: {tags}\n"
            path.write_text(f"{header}\n{content}\n", encoding="utf-8")
            if player:
                try:
                    player.write_log(f"Knowledge Vault: Saved '{title}'.")
                except Exception:
                    pass
            return outcome.done("knowledge_vault", action="save", file=path.name, title=title)

        if action == "read":
            title = str((parameters or {}).get("title") or "").strip()
            if not title:
                return outcome.ask("knowledge_vault", "which note title to read")
            path = _VAULT / f"{_slug(title)}.md"
            if not path.is_file():
                return outcome.failed("knowledge_vault", f"no note named '{title}'")
            text = path.read_text(encoding="utf-8")
            if player:
                try:
                    player.show_content(f"NOTE: {title}", text)
                except Exception:
                    pass
            return outcome.done("knowledge_vault", action="read", title=title, content=text[:3000])

        if action == "search":
            q = str((parameters or {}).get("query") or "").strip().lower()
            if not q:
                return outcome.ask("knowledge_vault", "what to search for in the Knowledge Vault")
            terms = [t for t in q.split() if t]
            hits = []
            for p in sorted(_VAULT.glob("*.md")):
                txt = p.read_text(encoding="utf-8", errors="replace")
                low = txt.lower()
                score = sum(low.count(t) for t in terms)
                if score > 0:
                    hits.append((score, p.stem, txt[:300].replace("\n", " ")))
            hits.sort(reverse=True)
            if not hits:
                return outcome.done("knowledge_vault", matches=0, query=q)
            summary = "\n".join(f"- {name} (score {sc}): {preview}..." for sc, name, preview in hits[:8])
            if player:
                try:
                    player.show_content(f"VAULT SEARCH: {q}", summary)
                except Exception:
                    pass
            return outcome.done("knowledge_vault", matches=len(hits), results=summary)

        if action == "delete":
            title = str((parameters or {}).get("title") or "").strip()
            if not title:
                return outcome.ask("knowledge_vault", "which note to delete")
            path = _VAULT / f"{_slug(title)}.md"
            if not path.is_file():
                return outcome.failed("knowledge_vault", f"no note named '{title}'")
            path.unlink()
            return outcome.done("knowledge_vault", action="delete", title=title)

        return outcome.failed("knowledge_vault", f"unknown action '{action}'")
    except Exception as e:
        return outcome.failed("knowledge_vault", f"Knowledge Vault error: {e}")
