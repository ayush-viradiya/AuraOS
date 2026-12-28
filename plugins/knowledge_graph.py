"""
plugins/knowledge_graph.py — Manage AuraOS's local SQLite Knowledge Graph
for multi-hop entity & relationship recall.
"""
from __future__ import annotations

from core import knowledge_graph as kg, outcome

PLUGIN = {
    "name": "knowledge_graph",
    "description": (
        "Store and query structured entities and relationships (people, projects, "
        "files, deadlines, decisions) in AuraOS's local SQLite Knowledge Graph. "
        "Actions: add_entity, link, neighbors, query, stats."
    ),
    "tier": "extra",
    "brief": "Save and query entity/relation links in the local Knowledge Graph.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: add_entity, link, neighbors, query, stats",
            },
            "entity": {
                "type": "STRING",
                "description": "Entity name (source for link, target for neighbors/query)",
            },
            "relation": {
                "type": "STRING",
                "description": "Relationship label (e.g. 'uses', 'owned_by', 'deadline')",
            },
            "target": {
                "type": "STRING",
                "description": "Destination entity name (for action='link')",
            },
            "kind": {
                "type": "STRING",
                "description": "Entity type (e.g. project, person, tool, topic)",
            },
            "note": {
                "type": "STRING",
                "description": "Optional short note about the entity",
            },
        },
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "stats").strip().lower()

        if action == "stats":
            return outcome.done("knowledge_graph", **kg.stats())

        if action == "add_entity":
            name = str(p.get("entity") or "").strip()
            if not name:
                return outcome.ask("knowledge_graph", "the entity name to save")
            row = kg.add_entity(name, kind=str(p.get("kind") or "topic"), note=str(p.get("note") or ""))
            return outcome.done("knowledge_graph", entity=row["name"], kind=row["kind"])

        if action == "link":
            src = str(p.get("entity") or "").strip()
            rel = str(p.get("relation") or "").strip()
            dst = str(p.get("target") or "").strip()
            if not (src and rel and dst):
                return outcome.ask("knowledge_graph", "source entity, relation label, and target entity")
            res = kg.add_relation(src, rel, dst)
            return outcome.done("knowledge_graph", **res)

        if action == "neighbors":
            name = str(p.get("entity") or "").strip()
            if not name:
                return outcome.ask("knowledge_graph", "which entity to inspect neighbors for")
            edges = kg.neighbors(name)
            return outcome.done("knowledge_graph", entity=name, count=len(edges), edges=edges[:15])

        if action == "query":
            rows = kg.query_pattern(
                entity=str(p.get("entity") or ""),
                relation=str(p.get("relation") or ""),
            )
            return outcome.done("knowledge_graph", count=len(rows), matches=rows[:15])

        return outcome.failed("knowledge_graph", f"Unknown action '{action}'.")
    except Exception as e:
        return outcome.failed("knowledge_graph", str(e))
