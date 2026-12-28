"""Tests for core/cloud_coder.py Frontier Cloud Architect -> Engineer pipeline."""
from __future__ import annotations

import json
from types import SimpleNamespace

from core import cloud_coder, multi_brain


def test_strip_fences_removes_think_and_markdown():
    raw = "<think>planning...</think>\n```javascript\nconsole.log('hi');\n```"
    assert cloud_coder.strip_fences(raw) == "console.log('hi');"


def test_build_payload_honors_custom_max_tokens():
    spec = multi_brain.BrainSpec(
        name="nvidia",
        base_url="https://integrate.api.nvidia.com/v1",
        model="nvidia/nemotron-3.5-lightning-30b-a3b",
        env_key="NVIDIA_API_KEY",
        disable_reasoning=True,
    )
    payload = multi_brain.build_payload(spec, "write a 3d shoe site", max_tokens=6000)
    assert payload["max_tokens"] == 6000
    assert payload["reasoning_effort"] == "none"


def test_design_workflow_prefers_cloud_and_rejects_placeholder_name(monkeypatch):
    bp_json = json.dumps({
        "project_name": "snake_case_name",
        "brand_name": "VELOX",
        "workflow_steps": ["Step 1: CSS", "Step 2: Three.js 3D shoe", "Step 3: HTML"],
        "entry_point": "index.html",
        "files": [
            {"path": "styles.css", "description": "luxury dark css", "imports": []},
            {"path": "app.js", "description": "3d shoe scene", "imports": []},
            {"path": "index.html", "description": "main showcase", "imports": []},
        ],
    })
    monkeypatch.setattr(cloud_coder, "_ask_cloud", lambda *a, **k: ("nvidia:nemotron-3.5-lightning-30b-a3b", bp_json))
    brain, plan = cloud_coder.design_workflow("Create a 3D animated shoes brand website", language="html", is_web=True)
    assert brain.startswith("nvidia:")
    assert plan["brand_name"] == "VELOX"
    assert plan["project_name"] != "snake_case_name"
    assert plan["entry_point"] == "index.html"
    assert plan["dependencies"] == []
    assert len(plan["workflow_steps"]) == 3


def test_design_workflow_coerces_python_only_response_for_web(monkeypatch):
    bad = json.dumps({"project_name": "shoe_py", "entry_point": "main.py", "files": [{"path": "main.py"}]})
    monkeypatch.setattr(cloud_coder, "_ask_cloud", lambda *a, **k: ("openrouter:llama", bad))
    _, plan = cloud_coder.design_workflow("3D shoes brand website", is_web=True)
    assert any(f["path"].endswith(".html") for f in plan["files"])
    assert plan["entry_point"] == "index.html"
    assert plan["run_command"] == ""


def test_ask_cloud_prefers_gemini_then_multi_brain_cloud(monkeypatch):
    calls = []
    monkeypatch.setattr(
        cloud_coder.gemini,
        "call",
        lambda *a, **k: (calls.append("gemini"), None)[1],
    )
    monkeypatch.setattr(cloud_coder.multi_brain, "has_cloud_key", lambda: True)
    small = multi_brain.BrainSpec("nvidia", "https://example.invalid/v1", "nvidia/nemotron-3.5-lightning-30b-a3b", "K")
    big = multi_brain.BrainSpec("nvidia", "https://example.invalid/v1", "meta/llama-3.3-70b-instruct", "K")
    monkeypatch.setattr(cloud_coder.multi_brain, "configured_specs", lambda include_local=False: [small, big])
    monkeypatch.setattr(
        cloud_coder.multi_brain,
        "_call_brain",
        lambda spec, *a, **k: (calls.append(("mb", spec.model, k.get("max_tokens"))), "OK")[1],
    )
    brain, text = cloud_coder._ask_cloud("build app", max_tokens=6000)
    assert brain == "nvidia:meta/llama-3.3-70b-instruct"
    assert text == "OK"
    assert calls[0] == "gemini"
    assert calls[1] == ("mb", "meta/llama-3.3-70b-instruct", 6000)


def test_generate_file_passes_blueprint_and_siblings(monkeypatch):
    captured = {}

    def fake_ask(prompt, **kwargs):
        captured["prompt"] = prompt
        captured["max_tokens"] = kwargs.get("max_tokens")
        return "nvidia:test", "<!DOCTYPE html><html><body>VELOX</body></html>"

    monkeypatch.setattr(cloud_coder, "_ask_cloud", fake_ask)
    brain, code = cloud_coder.generate_file(
        {"path": "index.html", "description": "showcase"},
        description="3D shoes website",
        blueprint={"brand_name": "VELOX", "visual_direction": {"accent": "#00f0ff"}},
        already_written={"styles.css": ":root { --accent: #00f0ff; }"},
        is_web=True,
    )
    assert brain == "nvidia:test"
    assert "VELOX" in code
    assert "styles.css" in captured["prompt"]
    assert captured["max_tokens"] == 6000
