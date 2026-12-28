"""
core/a2a_card.py — Minimal authenticated Google A2A JSON-RPC 2.0 helper.

Allows AuraOS specialist agents (`researcher`, `analyst`, `dev_agent`) to
advertise `/.well-known/agent.json` and accept authenticated `tasks/send`,
`tasks/get`, and `tasks/cancel` calls cleanly.
"""
from __future__ import annotations

import secrets
import uuid
from typing import Any, Callable


def build_agent_card(
    name: str,
    url: str,
    skills: list[str],
    *,
    description: str = "AuraOS personal AI assistant agent",
) -> dict[str, Any]:
    return {
        "name": str(name),
        "description": str(description),
        "url": str(url).rstrip("/"),
        "version": "1.0.0",
        "capabilities": {"streaming": False, "pushNotifications": False},
        "skills": [{"id": s, "name": s} for s in skills],
    }


def verify_bearer(expected_token: str, auth_header: str) -> bool:
    """Constant-time Bearer token check."""
    exp = str(expected_token or "")
    hdr = str(auth_header or "").strip()
    if len(exp) < 16 or not hdr.lower().startswith("bearer "):
        return False
    given = hdr[7:].strip()
    return secrets.compare_digest(exp.encode("utf-8"), given.encode("utf-8"))


class A2ATaskStore:
    """In-memory JSON-RPC 2.0 task dispatcher for `tasks/send`, `get`, `cancel`."""

    def __init__(self) -> None:
        self._tasks: dict[str, dict[str, Any]] = {}

    def handle_jsonrpc(
        self,
        payload: dict[str, Any],
        handler: Callable[[str], str],
    ) -> dict[str, Any]:
        req_id = payload.get("id")
        method = str(payload.get("method") or "")
        params = payload.get("params") or {}

        if method == "tasks/send":
            tid = str(params.get("id") or f"t_{uuid.uuid4().hex[:10]}")
            text = str(params.get("message") or "")
            output = str(handler(text) or "")
            task = {"id": tid, "state": "completed", "output": output}
            self._tasks[tid] = task
            return {"jsonrpc": "2.0", "id": req_id, "result": task}

        if method == "tasks/get":
            tid = str(params.get("id") or "")
            task = self._tasks.get(tid)
            if not task:
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32004, "message": "Task not found"}}
            return {"jsonrpc": "2.0", "id": req_id, "result": task}

        if method == "tasks/cancel":
            tid = str(params.get("id") or "")
            task = self._tasks.get(tid)
            if not task:
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32004, "message": "Task not found"}}
            task["state"] = "canceled"
            return {"jsonrpc": "2.0", "id": req_id, "result": task}

        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}
