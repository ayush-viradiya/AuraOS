"""Tests for the Pro Coding Pipeline: contract audit, coding model ranking, and multi-viewport QA."""
from __future__ import annotations

from core import cloud_coder, multi_brain


def test_audit_dom_contract_catches_slop_cdn_ids_and_hoisting():
    files = {
        "index.html": (
            '<html><head><link rel="stylesheet" href="missing.css">'
            '<script src="https://cdn.jsdelivr.net/npm/three@0.160.0/examples/js/controls/OrbitControls.js"></script>'
            '</head><body><div id="preloader"></div><h1>Quantum Core</h1></body></html>'
        ),
        "styles.css": "body { color: #fff; }",
        "app.js": (
            "document.getElementById('ghost-btn').addEventListener('click', () => {});\n"
            "if (WebGL.isWebGLAvailable()) {}\n"
            "var WebGL = { isWebGLAvailable: () => true };\n"
        ),
    }
    issues = cloud_coder.audit_dom_contract(files)
    joined = "\n".join(issues)
    assert "quantum core" in joined.lower()
    assert "three@0.160.0/examples/js/controls/" in joined.lower()
    assert "missing.css" in joined.lower()
    assert "ghost-btn" in joined.lower()
    assert "HOISTING_BUG" in joined


def test_audit_dom_contract_clean_bundle_passes():
    files = {
        "index.html": (
            '<!DOCTYPE html><html><head><link rel="stylesheet" href="styles.css"></head>'
            '<body><div id="preloader"></div><button id="cart-btn">Cart</button>'
            '<script src="app.js"></script></body></html>'
        ),
        "styles.css": "#preloader.fade-out { opacity: 0; pointer-events: none; }",
        "app.js": (
            "const btn = document.getElementById('cart-btn');\n"
            "const pl = document.getElementById('preloader');\n"
            "if (pl) pl.classList.add('fade-out');\n"
        ),
    }
    assert cloud_coder.audit_dom_contract(files) == []


def test_coding_spec_ranking_prefers_70b_and_72b_over_small_models():
    small = multi_brain.BrainSpec("nvidia", "u", "nvidia/nemotron-3.5-lightning-30b-a3b", "K")
    big_nv = multi_brain.BrainSpec("nvidia", "u", "meta/llama-3.3-70b-instruct", "K")
    big_or = multi_brain.BrainSpec("openrouter", "u", "qwen/qwen-2.5-72b-instruct:free", "K")
    ranked = sorted([small, big_or, big_nv], key=cloud_coder._rank_coding_spec)
    assert ranked[0].model == "meta/llama-3.3-70b-instruct"
    assert ranked[1].model == "qwen/qwen-2.5-72b-instruct:free"
    assert ranked[2].model == "nvidia/nemotron-3.5-lightning-30b-a3b"


def test_critique_screenshots_handles_empty_list_gracefully():
    out = cloud_coder.critique_screenshots(["C:/missing_a.png", "C:/missing_b.png"], "food site")
    assert 1 <= out["score"] <= 10
    assert out["issues"] == []
