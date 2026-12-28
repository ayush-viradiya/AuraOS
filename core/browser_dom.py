"""
core/browser_dom.py — DOM/Accessibility-first browser control & desktop coordinate mapping.

Upgrades browser interaction from screenshot guessing to structured page control:
1. Locates visible, enabled interactive controls by role, accessible name, and context
   (including open shadow DOM roots).
2. Refuses to guess on duplicate/ambiguous labels — returns structured candidates so
   Aura can ask the user.
3. Maps live element bounds into desktop physical coordinates accounting for window
   position, toolbar chrome offset, viewport, scrolling, zoom, and display scaling (DPR).
4. Rechecks target bounds right before clicking and verifies page state changed afterward.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any, Optional, Tuple


# Runs inside a Playwright page (or Chrome DevTools / extension content script).
INSPECT_CONTROLS_JS = r"""
() => {
  const results = [];
  const seen = new Set();
  const selector = [
    'button', 'a[href]', 'input:not([type="hidden"])', 'select', 'textarea',
    '[role="button"]', '[role="link"]', '[role="tab"]', '[role="menuitem"]',
    '[role="checkbox"]', '[role="switch"]', '[role="searchbox"]', '[role="textbox"]',
    '[role="combobox"]'
  ].join(',');

  function collect(root, frameCtx) {
    let nodes = [];
    try { nodes = root.querySelectorAll(selector); } catch (e) { return; }
    for (const el of nodes) {
      if (seen.has(el)) continue;
      seen.add(el);
      const style = window.getComputedStyle(el);
      const rect = el.getBoundingClientRect();
      const visible = (
        style.display !== 'none' &&
        style.visibility !== 'hidden' &&
        parseFloat(style.opacity || '1') > 0.05 &&
        rect.width >= 4 && rect.height >= 4
      );
      const disabled = Boolean(el.disabled) || el.getAttribute('aria-disabled') === 'true';
      let name = (el.getAttribute('aria-label') || '').trim();
      if (!name) {
        const lid = el.getAttribute('aria-labelledby');
        if (lid) {
          name = lid.split(/\s+/).map(id => {
            const ref = root.getElementById ? root.getElementById(id) : document.getElementById(id);
            return ref ? (ref.innerText || ref.textContent || '').trim() : '';
          }).filter(Boolean).join(' ');
        }
      }
      if (!name) name = (el.innerText || el.textContent || '').trim();
      if (!name) name = (el.getAttribute('title') || el.getAttribute('placeholder') || el.getAttribute('value') || '').trim();
      name = name.replace(/\s+/g, ' ').slice(0, 120);
      const role = (el.getAttribute('role') || el.tagName.toLowerCase()).toLowerCase();
      const parentTxt = (el.closest('form,nav,header,footer,section,article,main,li,tr,[role="dialog"]') || el.parentElement);
      const ctx = parentTxt ? (parentTxt.getAttribute('aria-label') || parentTxt.tagName.toLowerCase()).slice(0, 40) : '';
      const inViewport = (
        rect.right > 0 && rect.bottom > 0 &&
        rect.left < window.innerWidth && rect.top < window.innerHeight
      );
      results.push({
        role,
        name,
        visible,
        enabled: !disabled,
        in_viewport: inViewport,
        context: ctx,
        frame: frameCtx,
        rect: {
          x: rect.left, y: rect.top, width: rect.width, height: rect.height
        }
      });
    }
    // Traverse open shadow DOM roots inside this root.
    let all = [];
    try { all = root.querySelectorAll('*'); } catch (e) { return; }
    for (const host of all) {
      if (host.shadowRoot) collect(host.shadowRoot, frameCtx + '/shadow');
    }
  }

  collect(document, 'top');
  return {
    url: location.href,
    title: document.title,
    viewport: {
      inner_width: window.innerWidth,
      inner_height: window.innerHeight,
      outer_width: window.outerWidth,
      outer_height: window.outerHeight,
      screen_x: window.screenX,
      screen_y: window.screenY,
      scroll_x: window.scrollX,
      scroll_y: window.scrollY,
      dpr: window.devicePixelRatio || 1.0
    },
    controls: results
  };
}
"""


@dataclass(frozen=True)
class ControlMatch:
    role: str
    name: str
    context: str
    rect: dict[str, float]
    score: int
    frame: str = "top"
    in_viewport: bool = True

    def label(self) -> str:
        ctx = f" [{self.context}]" if self.context else ""
        return f"{self.role} '{self.name}'{ctx}"


@dataclass
class Resolution:
    status: str  # "unique" | "ambiguous" | "none"
    target: Optional[ControlMatch] = None
    candidates: list[ControlMatch] = field(default_factory=list)
    reason: str = ""


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().casefold())


def match_controls(
    controls: list[dict[str, Any]],
    query: str,
    *,
    role: str = "",
    context: str = "",
    index: Optional[int] = None,
) -> Resolution:
    """Filter visible, enabled controls and refuse to guess on true duplicates."""
    q = _norm(query)
    if not q:
        return Resolution(status="none", reason="empty control query")
    want_role = _norm(role)
    want_ctx = _norm(context)

    scored: list[ControlMatch] = []
    for item in controls or []:
        if not item.get("visible") or not item.get("enabled"):
            continue
        name = str(item.get("name") or "")
        n_low = _norm(name)
        if not n_low:
            continue
        r_low = _norm(str(item.get("role") or ""))
        c_low = _norm(str(item.get("context") or ""))
        if want_role and want_role not in r_low:
            continue
        if want_ctx and want_ctx not in c_low:
            continue

        if n_low == q:
            score = 100
        elif n_low.startswith(q):
            score = 86
        elif q in n_low:
            score = 72
        else:
            continue
        if item.get("in_viewport", True):
            score += 4
        if r_low in ("button", "a", "link", "tab", "menuitem", "searchbox", "textbox"):
            score += 3
        scored.append(
            ControlMatch(
                role=r_low or "element",
                name=name,
                context=str(item.get("context") or ""),
                rect=dict(item.get("rect") or {}),
                score=score,
                frame=str(item.get("frame") or "top"),
                in_viewport=bool(item.get("in_viewport", True)),
            )
        )

    if not scored:
        return Resolution(status="none", reason=f"No visible, enabled control matched '{query}'.")

    scored.sort(key=lambda m: m.score, reverse=True)
    top_score = scored[0].score
    top = [m for m in scored if m.score >= top_score - 2]

    if index is not None:
        if 1 <= index <= len(scored):
            return Resolution(status="unique", target=scored[index - 1], candidates=scored[:6])
        return Resolution(status="none", reason=f"Choice {index} is out of range (1..{len(scored)}).")

    if len(top) == 1:
        return Resolution(status="unique", target=top[0], candidates=top)

    return Resolution(
        status="ambiguous",
        candidates=top[:6],
        reason=f"Found {len(top)} matching controls for '{query}': "
               + "; ".join(f"{i}. {c.label()}" for i, c in enumerate(top[:6], 1)),
    )


def map_element_to_desktop(
    rect: dict[str, float],
    viewport: dict[str, Any],
) -> Tuple[int, int]:
    """Map CSS element bounds to desktop physical pixel center inside the element.

    Accounts for window screen position, browser toolbar chrome height,
    viewport dimensions, and display scaling (devicePixelRatio).
    """
    dpr = float(viewport.get("dpr") or 1.0)
    if dpr <= 0:
        dpr = 1.0
    screen_x = float(viewport.get("screen_x") or 0.0)
    screen_y = float(viewport.get("screen_y") or 0.0)
    outer_w = float(viewport.get("outer_width") or viewport.get("inner_width") or 0.0)
    inner_w = float(viewport.get("inner_width") or outer_w)
    outer_h = float(viewport.get("outer_height") or viewport.get("inner_height") or 0.0)
    inner_h = float(viewport.get("inner_height") or outer_h)

    # Border width split evenly on left/right; chrome toolbar sits above viewport.
    border_x = max(0.0, (outer_w - inner_w) / 2.0)
    toolbar_h = max(0.0, outer_h - inner_h - border_x)

    cx_css = float(rect.get("x") or 0.0) + float(rect.get("width") or 0.0) / 2.0
    cy_css = float(rect.get("y") or 0.0) + float(rect.get("height") or 0.0) / 2.0

    # Clamp inside visible viewport bounds so we never click outside the page.
    cx_css = max(1.0, min(max(1.0, inner_w - 1.0), cx_css))
    cy_css = max(1.0, min(max(1.0, inner_h - 1.0), cy_css))

    px = int(round((screen_x + border_x + cx_css) * dpr))
    py = int(round((screen_y + toolbar_h + cy_css) * dpr))
    return px, py


def bounds_still_current(
    before: dict[str, float],
    after: dict[str, float],
    tolerance_px: float = 16.0,
) -> bool:
    """Confirm the target element did not shift or collapse right before clicking."""
    if not after or float(after.get("width") or 0.0) < 4 or float(after.get("height") or 0.0) < 4:
        return False
    dx = abs(float(after.get("x") or 0.0) - float(before.get("x") or 0.0))
    dy = abs(float(after.get("y") or 0.0) - float(before.get("y") or 0.0))
    return dx <= tolerance_px and dy <= tolerance_px


def verify_state_change(before: dict[str, Any], after: dict[str, Any]) -> Tuple[bool, str]:
    """Check whether clicking caused a real observable page state change."""
    changes = []
    if before.get("url") != after.get("url"):
        changes.append(f"url->{after.get('url')}")
    if before.get("title") != after.get("title"):
        changes.append(f"title->{after.get('title')}")
    if before.get("control_count") != after.get("control_count"):
        changes.append(f"controls:{before.get('control_count')}->{after.get('control_count')}")
    if changes:
        return True, ", ".join(changes)
    return False, "no measurable URL, title, or DOM control-count change detected"


def measure_click_attempt(started_at: float) -> float:
    return round((time.monotonic() - started_at) * 1000.0, 1)
