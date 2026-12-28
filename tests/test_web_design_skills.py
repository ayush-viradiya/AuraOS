"""Tests for core/web_design_skills.py domain aesthetics & anti-slop engineering rules."""
from __future__ import annotations

from core import cloud_coder, web_design_skills


def test_detect_domain_routes_food_shoes_saas_portfolio():
    assert web_design_skills.detect_domain("Create a 3D animated food brand restaurant website") == "food"
    assert web_design_skills.detect_domain("Create a luxury shoes sneaker brand launch site") == "footwear_fashion"
    assert web_design_skills.detect_domain("Build a SaaS analytics dashboard with pricing") == "saas"
    assert web_design_skills.detect_domain("Create a minimalist photographer portfolio") == "portfolio"
    assert web_design_skills.detect_domain("Make a random utility page") == "general"


def test_food_design_brief_is_warm_not_cyberpunk():
    brief = web_design_skills.build_design_brief("3D food brand restaurant website")
    assert "Editorial Food" in brief
    assert "#e87a2e" in brief  # warm terracotta/saffron
    assert "Cart" in brief and "Reserve a Table" in brief
    assert "NEVER neon cyan cyberpunk" in brief
    assert "Quantum Core" in brief  # listed as banned gibberish


def test_verified_cdn_rules_warn_against_r160_orbitcontrols():
    assert "three@0.128.0" in web_design_skills.ANTI_SLOP_RULES
    assert "NO `examples/js/controls/` on r160" in web_design_skills.ANTI_SLOP_RULES


def test_critique_screenshot_handles_missing_file_gracefully():
    out = cloud_coder.critique_screenshot("C:/nonexistent/nope.png", "food site")
    assert 1 <= out["score"] <= 10
    assert out["issues"] == []
