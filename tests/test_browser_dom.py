"""Unit tests for DOM-first browser control and desktop coordinate mapping."""
from __future__ import annotations

from core import browser_dom


_SAMPLE_CONTROLS = [
    {"role": "button", "name": "Save", "visible": True, "enabled": True, "in_viewport": True, "context": "header", "rect": {"x": 100, "y": 40, "width": 80, "height": 32}},
    {"role": "button", "name": "Save", "visible": True, "enabled": True, "in_viewport": True, "context": "footer", "rect": {"x": 100, "y": 600, "width": 80, "height": 32}},
    {"role": "button", "name": "Delete", "visible": True, "enabled": False, "in_viewport": True, "context": "header", "rect": {"x": 200, "y": 40, "width": 80, "height": 32}},
    {"role": "button", "name": "Hidden Action", "visible": False, "enabled": True, "in_viewport": False, "context": "modal", "rect": {"x": 0, "y": 0, "width": 0, "height": 0}},
    {"role": "link", "name": "Documentation", "visible": True, "enabled": True, "in_viewport": True, "context": "nav", "rect": {"x": 300, "y": 20, "width": 120, "height": 24}},
]


def test_match_controls_skips_hidden_and_disabled():
    assert browser_dom.match_controls(_SAMPLE_CONTROLS, "Delete").status == "none"
    assert browser_dom.match_controls(_SAMPLE_CONTROLS, "Hidden Action").status == "none"


def test_match_controls_asks_on_duplicates_and_resolves_with_context():
    amb = browser_dom.match_controls(_SAMPLE_CONTROLS, "Save")
    assert amb.status == "ambiguous"
    assert len(amb.candidates) == 2
    assert "header" in amb.reason and "footer" in amb.reason

    uniq = browser_dom.match_controls(_SAMPLE_CONTROLS, "Save", context="footer")
    assert uniq.status == "unique"
    assert uniq.target is not None and uniq.target.context == "footer"

    by_idx = browser_dom.match_controls(_SAMPLE_CONTROLS, "Save", index=1)
    assert by_idx.status == "unique" and by_idx.target is not None


def test_map_element_to_desktop_accounts_for_dpr_and_toolbar():
    vp = {
        "screen_x": 100, "screen_y": 50,
        "outer_width": 1216, "inner_width": 1200,   # border_x = 8
        "outer_height": 900, "inner_height": 800,   # toolbar_h = 92
        "dpr": 1.25,
    }
    px, py = browser_dom.map_element_to_desktop({"x": 100, "y": 40, "width": 80, "height": 32}, vp)
    assert px == int(round((100 + 8 + 140) * 1.25))
    assert py == int(round((50 + 92 + 56) * 1.25))


def test_bounds_still_current_detects_shift():
    b = {"x": 100, "y": 200, "width": 80, "height": 32}
    assert browser_dom.bounds_still_current(b, {"x": 104, "y": 202, "width": 80, "height": 32}) is True
    assert browser_dom.bounds_still_current(b, {"x": 160, "y": 202, "width": 80, "height": 32}) is False
    assert browser_dom.bounds_still_current(b, {"x": 100, "y": 200, "width": 0, "height": 0}) is False


def test_verify_state_change():
    ok, detail = browser_dom.verify_state_change(
        {"url": "https://a", "title": "A", "control_count": 5},
        {"url": "https://b", "title": "A", "control_count": 5},
    )
    assert ok is True and "url->https://b" in detail

    ok2, _ = browser_dom.verify_state_change(
        {"url": "https://a", "title": "A", "control_count": 5},
        {"url": "https://a", "title": "A", "control_count": 5},
    )
    assert ok2 is False
