"""
plugins/recall_all.py — Unified Hybrid Memory search across Aura OS.

Searches long-term facts, past conversations, generated reports, and the Laptop
Rewind timeline simultaneously using SQLite FTS5 (`core.hybrid_memory`).
"""
from __future__ import annotations

import json

from core import hybrid_memory, outcome, project_memory

PLUGIN = {
    "name": "recall_all",
    "description": (
        "Search across ALL of Aura OS's memory at once: long-term facts/preferences, "
        "past chat conversations, research reports, and Laptop Rewind timeline events. "
        "Actions: search (default), related (aliases and inferred links), timeline (dated project "
        "records), connections (shared topics with evidence), conflicts (possible changed facts), "
        "audit (duplicate/stale-fact scan), rebuild, stats. Use specific project keywords."
    ),
    "tier": "core",
    "brief": "Recall memories, project timelines, related topics, connections and conflicting facts.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: search, related, timeline, connections, conflicts, audit, rebuild, stats",
            },
            "query": {
                "type": "STRING",
                "description": "What to search for across Aura's memories.",
            },
            "source": {
                "type": "STRING",
                "description": "Optional filter: long_term, chat, report, rewind (search only), mission (project actions only).",
            },
            "include_context": {
                "type": "BOOLEAN",
                "description": "For chat searches, include the adjacent question or reply when needed.",
            },
            "limit": {
                "type": "INTEGER",
                "description": "Maximum results (default 6, max 20).",
            },
        },
        "required": ["action"],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "search").strip().lower()

        if action == "rebuild":
            counts = hybrid_memory.rebuild_index()
            return outcome.done("recall_all", **counts)

        if action == "stats":
            st = dict(hybrid_memory.stats())
            try:
                from core import smart_memory
                st["smart_memory"] = smart_memory.stats()
            except Exception:
                pass
            return outcome.done("recall_all", **st)

        if action == "audit":
            from core import memory_conflicts
            rep = memory_conflicts.audit_memory()
            return outcome.done("recall_all", **rep)

        query = str(params.get("query") or "").strip()
        if not query:
            return outcome.ask("recall_all", "what you want me to search for in your memory")
        source = str(params.get("source") or "").strip().lower()
        limit = max(1, min(20, int(params.get("limit") or 6)))
        if action in ("related", "timeline", "connections", "conflicts"):
            records = project_memory.analyze(query, action, source, limit)
            if player and records:
                player.show_content(f"{action.title()} · {query}", project_memory.render(action, records))
            return outcome.done("recall_all", view=action, count=len(records)) + "\n" + outcome.untrusted(
                "project-memory", json.dumps(records, ensure_ascii=False)
            )
        if action != "search":
            return outcome.failed("recall_all", "Unknown memory action.")
        hits = hybrid_memory.search(
            query, source=source, limit=limit,
            include_context=source == "chat" and params.get("include_context") is True,
        )
        # Unified Second Brain: also pull matches from Knowledge Graph, Dream Insights,
        # Location History, and Meeting Transcript when no single source filter restricts it.
        extra_hits: list[dict] = []
        if not source:
            ql = query.lower()
            try:
                from core import smart_memory
                for sm in smart_memory.search(query, limit=limit):
                    extra_hits.append({
                        "source": f"smart_memory_{sm['tier']}",
                        "text": sm["text"],
                        "category": sm.get("category", ""),
                    })
            except Exception:
                pass
            try:
                from core import knowledge_graph as kg
                for ent in (kg.query_entities(query) if hasattr(kg, "query_entities") else []):
                    extra_hits.append({"source": "knowledge_graph", "text": f"{ent.get('name')} ({ent.get('kind', '')})"})
            except Exception:
                pass
            try:
                from core import dream_engine as de
                for ins in (de.dream_report().get("recent_insights") or []):
                    summ = str(ins.get("summary") or "")
                    if ql in summ.lower():
                        extra_hits.append({"source": "dream_engine", "text": summ[:260]})
            except Exception:
                pass
            try:
                from core import live_location as ll
                for h in ll.get_history(20):
                    lbl = str(h.get("label") or "")
                    if ql in lbl.lower():
                        extra_hits.append({"source": "location_history", "text": f"{h.get('ts', '')} · {lbl}"})
            except Exception:
                pass
            try:
                from pathlib import Path as _P
                tfile = _P(__file__).resolve().parent.parent / "memory" / "meeting_transcript.txt"
                if tfile.is_file():
                    for line in reversed(tfile.read_text(encoding="utf-8", errors="ignore").splitlines()[-200:]):
                        if ql in line.lower():
                            extra_hits.append({"source": "meeting_transcript", "text": line[:260]})
                            if len(extra_hits) >= limit:
                                break
            except Exception:
                pass

        results = [{k: v for k, v in hit.items() if k not in {"meta", "score"}} for hit in hits]
        results.extend(extra_hits[:max(0, limit)])
        if not results:
            return outcome.done("recall_all", query=query, count=0, message="No matching memories found.")
        # Keep retrieved material separate from instructions, even for old chat turns.
        return outcome.done("recall_all", query=query, count=len(results)) + "\n" + outcome.untrusted(
            "recall_all", json.dumps(results, ensure_ascii=False)
        )
    except Exception as e:
        return outcome.failed("recall_all", str(e))
