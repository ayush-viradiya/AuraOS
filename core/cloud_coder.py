"""
core/cloud_coder.py — Frontier Cloud AI Architect -> Engineer Coding Pipeline.

Replaces tiny local-GPU boilerplate with a real two-stage cloud workflow:
  1. Ask the best available cloud AI (Gemini SMART -> NVIDIA NIM -> OpenRouter -> Groq)
     to design a complete engineering & visual BLUEPRINT / WORKFLOW JSON first.
  2. Hand that exact blueprint + already-written sibling files back to the cloud AI
     to write cohesive, high-craft, production-ready source files (up to 6000 tokens each).
  3. JARVIS simply places those verified files cleanly into the project folder,
     opens VS Code, and serves web previews locally over http://127.0.0.1:<port>.

Local Ollama is used ONLY as an absolute last resort when zero cloud providers respond.
"""
from __future__ import annotations

import json
import re
from typing import Any

from core import gemini, multi_brain

_PLACEHOLDER_NAMES = frozenset({
    "snake_case_name", "project_name", "my_project", "new_project",
    "jarvis_project", "example_project", "app_name",
})


def strip_fences(text: str) -> str:
    """Remove <think> blocks and outer markdown code fences cleanly."""
    clean = re.sub(r"(?is)<think(?:ing)?>.*?</think(?:ing)?>", "", text or "").strip()
    clean = re.sub(r"^```[a-zA-Z0-9_+-]*\r?\n?", "", clean)
    clean = re.sub(r"\r?\n?```\s*$", "", clean)
    return clean.strip()


def _extract_json(text: str) -> dict[str, Any] | None:
    clean = strip_fences(text)
    try:
        obj = json.loads(clean)
        return obj if isinstance(obj, dict) else None
    except Exception:
        pass
    m = re.search(r"\{[\s\S]*\}", clean)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _slug(text: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", str(text or ""))
    stop = {"a", "an", "the", "create", "build", "make", "in", "for", "with", "using", "new", "folder", "project", "and", "or", "to", "of"}
    picked = [w for w in words if w.lower() not in stop][:4]
    return re.sub(r"[^\w\-]", "_", "_".join(picked) or "web_project")[:48]


_SLOP_PHRASES = (
    "quantum core", "hyperspace vitality", "reactive glitch heel",
    "syntex polymer", "vtx-gravity", "acquire protocol",
    "gallery placeholder", "example.com/", "skypack.dev",
    "three@0.160.0/examples/js/controls/",
)


def _rank_coding_spec(spec: multi_brain.BrainSpec) -> tuple[int, int, str]:
    """Prefer strongest coding/design models (70B/72B) over tiny fast models for code generation."""
    m = spec.model.lower()
    if "llama-3.3-70b" in m or "qwen-2.5-72b" in m or "coder" in m:
        tier = 0
    elif "nemotron" in m:
        tier = 1
    elif "deepseek" in m:
        tier = 2
    else:
        tier = 3
    prov_rank = {"nvidia": 0, "openrouter": 1, "groq": 2, "omniroute": 0}.get(spec.name, 4)
    return (tier, prov_rank, spec.model)


def _ask_cloud(
    prompt: str,
    *,
    system: str = "",
    max_tokens: int = 6000,
    timeout_s: float = 75.0,
    temperature: float = 0.35,
) -> tuple[str, str]:
    """Ask the best connected cloud AI (Gemini SMART -> 70B/72B NVIDIA/OpenRouter -> Groq).

    Returns `(provider_label, response_text)`.
    """
    full_prompt = f"{system}\n\n{prompt}" if system else prompt

    # 1. Try Gemini SMART first (unless currently cooled down / out of quota)
    try:
        resp = gemini.call(full_prompt, tier=gemini.SMART, timeout_ms=int(timeout_s * 1000), provider="")
        txt = str(getattr(resp, "text", "") or "").strip() if resp is not None else ""
        if txt:
            return "gemini:smart", txt
    except Exception:
        pass

    # 2. Try connected cloud models ranked specifically for CODING (70B/72B first!)
    if multi_brain.has_cloud_key():
        specs = sorted(multi_brain.configured_specs(include_local=False), key=_rank_coding_spec)
        for spec in specs:
            try:
                txt = multi_brain._call_brain(
                    spec,
                    prompt,
                    system=system,
                    timeout_s=timeout_s,
                    max_tokens=max_tokens,
                    temperature=temperature,
                )
                if txt and txt.strip():
                    return spec.slot_id, txt.strip()
            except Exception:
                continue

    # 3. Last resort only: include local Ollama if every cloud API is offline
    slot, txt = multi_brain.ask_sequential(
        prompt,
        system=system,
        include_local=True,
        timeout_s=timeout_s,
        max_tokens=min(max_tokens, 3000),
        temperature=temperature,
    )
    if not txt or not txt.strip():
        raise RuntimeError("No cloud or local AI provider returned a response.")
    return slot, txt.strip()


def audit_dom_contract(files: dict[str, str]) -> list[str]:
    """Deterministic zero-LLM static audit catching broken IDs, dead CDN URLs & AI slop."""
    issues: list[str] = []
    html = str(files.get("index.html") or "")
    js = str(files.get("app.js") or "")
    css = str(files.get("styles.css") or "")

    # 1. Banned slop / broken CDN URLs
    for fname, body in (("index.html", html), ("app.js", js), ("styles.css", css)):
        low = body.lower()
        for phrase in _SLOP_PHRASES:
            if phrase in low:
                issues.append(f"SLOP_OR_BAD_CDN in {fname}: found banned pattern '{phrase}'")

    # 2. Cross-file ID contract: JS getElementById('foo') must exist in HTML or be created in JS
    if html and js:
        html_ids = set(re.findall(r'\bid\s*=\s*["\']([^"\']+)["\']', html))
        created_ids = set(re.findall(r'\.id\s*=\s*["\']([^"\']+)["\']', js))
        known_ids = html_ids | created_ids
        referenced_ids = set(re.findall(r'getElementById\s*\(\s*["\']([^"\']+)["\']\s*\)', js))
        missing = sorted(i for i in referenced_ids if i not in known_ids)
        if missing:
            issues.append(f"MISSING_DOM_IDS: app.js references IDs not found in index.html: {missing[:10]}")

        # 3. Ensure local relative script/link assets exist in bundle
        for ref in re.findall(r'(?:src|href)\s*=\s*["\']([^"\':?#]+)["\']', html, flags=re.I):
            clean = ref.lstrip("./")
            if re.search(r"\.(?:js|css)$", clean, re.I) and clean not in files:
                issues.append(f"MISSING_ASSET: index.html references '{ref}' which is not in project files.")

        # 4. Check preloader safety
        if 'id="preloader"' in html or "id='preloader'" in html:
            if "preloader" not in js.lower():
                issues.append("PRELOADER_NO_HIDE: index.html has #preloader but app.js never hides it!")

        # 5. Detect classic var hoisting trap (calling X.foo() before `var X = {`)
        for m in re.finditer(r"^\s*var\s+([A-Za-z_]\w*)\s*=\s*\{", js, flags=re.M):
            name = m.group(1)
            pos = m.start()
            if re.search(rf"\b{re.escape(name)}\s*\.", js[:pos]):
                issues.append(f"HOISTING_BUG: app.js uses '{name}.*' before 'var {name} = {{...}}' declaration!")

    return issues


def design_workflow(
    description: str,
    *,
    language: str = "html",
    is_web: bool = True,
) -> tuple[str, dict[str, Any]]:
    """Stage 1: Ask a frontier cloud AI to design the complete blueprint & workflow JSON."""
    slug_hint = _slug(description)
    system = (
        "You are a Principal Software Architect and Award-Winning Creative Director "
        "(Apple / Nike / Stripe / Michelin Restaurant editorial craft). Respond with strict JSON ONLY."
    )
    if is_web:
        from core import web_design_skills
        design_brief = web_design_skills.build_design_brief(description)
        spec = web_design_skills.get_design_spec(description)
        pal = spec["palette"]
        prompt = f"""Design an extraordinary, REAL, fully workable, cohesive web application blueprint for:

GOAL: {description}

{design_brief}

Return ONLY valid JSON (no markdown, no explanation):
{{
  "project_name": "{slug_hint}",
  "domain": "{spec['domain']}",
  "brand_name": "Invent a tasteful, authentic, REAL-WORLD brand name matching the domain",
  "visual_direction": {{
    "theme": "{spec['label']}",
    "palette": {json.dumps(pal)},
    "typography": "{spec['typography']}",
    "mood": "{spec['mood']}"
  }},
  "workflow_steps": [
    "Step 1: Define CSS design system, typography, spacing, and responsive layout",
    "Step 2: Implement complete working client-side state (filters, cart/bag, modals, forms, 3D if requested)",
    "Step 3: Compose rich semantic HTML5 matching every exact DOM ID/class with zero placeholders",
    "Step 4: Run headless Chromium runtime + CDN 404 + overflow + screenshot QA",
    "Step 5: Vision Art-Director critique & auto-polish before opening final live preview"
  ],
  "dom_contract": {{
    "interactive_elements": ["List exact IDs/classes for nav, filters, cart/bag drawer, modals, forms, and 3D canvas if needed"],
    "shared_sections": ["hero", "main-showcase", "features-or-menu", "details-or-specs", "cta-modal", "footer"]
  }},
  "entry_point": "index.html",
  "files": [
    {{"path": "styles.css", "description": "Complete domain-matched stylesheet with responsive grid, modals, drawers, and smooth animations", "imports": []}},
    {{"path": "app.js", "description": "Complete working interactivity, state management, cart/filters/modals/forms, and verified 3D/Canvas visual if requested", "imports": []}},
    {{"path": "index.html", "description": "Complete semantic HTML5 page with authentic real-world copy matching every DOM ID/class", "imports": []}}
  ],
  "run_command": "",
  "dependencies": []
}}

Rules:
- NEVER include main.py, utils/helpers.py, or Python backend files.
- NEVER put pip/npm packages in "dependencies".
- NEVER reference dead placeholder image URLs like https://example.com/*.jpg or missing local .glb/.hdr files!
- Match the domain! A food site MUST feel warm & appetizing with menu + cart + reservation; a shoe site MUST feel like Nike/Apple luxury; NEVER force neon cyberpunk onto unrelated domains!"""
    else:
        prompt = f"""Design a clean, production-grade software architecture & workflow blueprint for:

Language: {language}
GOAL: {description}

Return ONLY valid JSON:
{{
  "project_name": "{slug_hint}",
  "brand_name": "{slug_hint}",
  "visual_direction": {{}},
  "workflow_steps": ["Step 1: ...", "Step 2: ...", "Step 3: ..."],
  "architecture_notes": "Exact function/module contracts and error-handling strategy",
  "entry_point": "main.py",
  "files": [
    {{"path": "utils/helpers.py", "description": "...", "imports": []}},
    {{"path": "main.py", "description": "...", "imports": ["utils.helpers"]}}
  ],
  "run_command": "python main.py",
  "dependencies": []
}}

Rules:
- Order files by dependency (leaf modules first, entry point last).
- Do NOT put stdlib modules in dependencies.
- Keep project minimal, complete, and runnable without dead external URLs."""

    brain, raw = _ask_cloud(prompt, system=system, max_tokens=2000, timeout_s=45.0, temperature=0.3)
    plan = _extract_json(raw) or {}

    if is_web:
        files = plan.get("files") if isinstance(plan.get("files"), list) else []
        if not any(str(f.get("path", "")).lower().endswith(".html") for f in files):
            files = [
                {"path": "styles.css", "description": "Complete luxury responsive CSS design system with glassmorphism and keyframe animations", "imports": []},
                {"path": "app.js", "description": "Rich procedural Three.js 3D animated scene with orbit controls, colorway switcher, particles, and offline fallback", "imports": []},
                {"path": "index.html", "description": "Complete semantic HTML5 showcase linking styles.css and app.js", "imports": []},
            ]
        plan["files"] = files
        plan["entry_point"] = "index.html"
        plan["run_command"] = ""
        plan["dependencies"] = []
    else:
        if not isinstance(plan.get("files"), list) or not plan["files"]:
            raise ValueError(f"Cloud architect returned invalid blueprint JSON: {raw[:240]}")

    pn = re.sub(r"[^\w\-]", "_", str(plan.get("project_name") or "").strip()).strip("_")
    plan["project_name"] = pn if (pn and pn.lower() not in _PLACEHOLDER_NAMES) else slug_hint
    if not isinstance(plan.get("workflow_steps"), list) or not plan["workflow_steps"]:
        plan["workflow_steps"] = [f"Create {f.get('path')}" for f in plan["files"]]
    plan["_architect_brain"] = brain
    return brain, plan


def generate_file(
    file_info: dict[str, Any],
    *,
    description: str,
    blueprint: dict[str, Any],
    already_written: dict[str, str],
    language: str = "html",
    is_web: bool = True,
) -> tuple[str, str]:
    """Stage 2: Ask a frontier cloud AI to write ONE complete, cohesive high-craft file."""
    file_path = str(file_info.get("path") or "").strip()
    file_desc = str(file_info.get("description") or "").strip()
    bp_compact = json.dumps(
        {k: v for k, v in blueprint.items() if k != "_architect_brain"},
        ensure_ascii=False,
        indent=2,
    )[:3000]

    sibling_ctx = ""
    for sp, code in already_written.items():
        if sp != file_path and code:
            sibling_ctx += f"\n\n=== ALREADY WRITTEN: {sp} (match every ID/class/import exactly!) ===\n{code[:12000]}"

    if is_web:
        from core import web_design_skills
        design_brief = web_design_skills.build_design_brief(description)
        ext = file_path.lower().rsplit(".", 1)[-1] if "." in file_path else ""
        if ext == "js":
            craft_rules = f"""{design_brief}

JAVASCRIPT & INTERACTIVITY RULES:
- Implement EVERY interactive feature from the blueprint completely (filters, search, live Cart/Bag drawer with add/remove/qty +/-/subtotal, modals, forms with validation & confirmation toast, tabs, accordions). ZERO dead buttons!
- If the project uses 3D/Three.js: load `three@0.128.0` (with matching `r128` OrbitControls) OR `three@0.160.0` with lightweight mouse-drag + wheel zoom orbit (NEVER load `three@0.160.0/examples/js/controls/OrbitControls.js` — that 404s!). Build refined, tasteful geometry fitting the actual product — NOT random boxes/cylinders or neon clutter! Add a clean WebGL fallback if offline.
- Declare ALL helpers/constants at the TOP of `app.js` before calling them.
- Always hide `#preloader` inside `try/finally` AND a 900ms safety timeout so it can NEVER block the screen.
- Target rich, clean, bug-free production code (~260-450 lines)."""
        elif ext == "css":
            craft_rules = f"""{design_brief}

CSS ART-DIRECTION RULES:
- Match the EXACT domain palette & typography from the blueprint (e.g. warm editorial ivory/espresso/terracotta for food; clean architectural Nike/Apple studio for shoes; crisp Linear/Stripe Bento for SaaS).
- Include CSS custom properties, generous breathing room, crisp readable contrast, smooth hover/focus micro-interactions, responsive grid cards, sleek slide-over drawers & modals, toast notifications, `@media (max-width: 768px)` mobile polish, and `#preloader.fade-out {{ opacity: 0; pointer-events: none; }}`.
- ZERO horizontal overflow (`overflow-x: hidden`). ZERO dead external image URLs. Target ~260-380 lines of cohesive CSS."""
        else:
            craft_rules = f"""{design_brief}

HTML5 STRUCTURE RULES:
- Complete valid semantic HTML5 (`<!DOCTYPE html>`, viewport meta, Google Fonts matching blueprint typography, `<link rel="stylesheet" href="styles.css">`).
- Match EVERY DOM ID and class used in `styles.css` and `app.js` EXACTLY.
- If `app.js` uses `THREE`, include ONLY verified global CDN script (`three@0.128.0/build/three.min.js` + `three@0.128.0/examples/js/controls/OrbitControls.js` OR `three@0.160.0/build/three.min.js` alone without r160 OrbitControls!). Do NOT use `skypack.dev` or `type="module"`.
- If `assets/hero.png` is mentioned in the goal, include it cleanly with `object-fit: cover`.
- Every button, filter, nav link, card action, and form must be REAL and wired in `app.js`. Zero placeholder comment blocks, zero sci-fi gibberish!"""
    else:
        craft_rules = (
            f"Write complete, clean, production-grade {language} code with type hints/docstrings, "
            "proper error handling, and exact matching imports across project files."
        )

    system = (
        "You are a Staff Full-Stack & Creative Frontend Engineer. "
        "Output ONLY raw file source code — zero markdown fences, zero commentary, zero TODOs."
    )
    prompt = f"""PROJECT GOAL: {description}

ARCHITECT BLUEPRINT & WORKFLOW CONTRACT:
{bp_compact}
{sibling_ctx}

NOW WRITE THE COMPLETE FILE: {file_path}
FILE RESPONSIBILITY: {file_desc}

{craft_rules}

Output ONLY the raw, complete source code for `{file_path}`:"""

    brain, raw = _ask_cloud(prompt, system=system, max_tokens=6000, timeout_s=90.0, temperature=0.35)
    return brain, strip_fences(raw)


def verify_web_runtime(
    url: str,
    *,
    wait_ms: int = 2400,
    timeout_ms: int = 12000,
    screenshot_path: str | None = None,
    mid_screenshot_path: str | None = None,
    mobile_screenshot_path: str | None = None,
    test_interactions: bool = True,
) -> dict[str, Any]:
    """Open `url` in headless Chromium (Playwright) and run a full senior QA pass:
      - JS pageerrors & console errors
      - Local AND CDN script/stylesheet 404s
      - Stuck preloader / blank body / horizontal overflow (desktop + mobile!)
      - Real interactive button/tab click smoke test
      - Multi-viewport PNG captures (hero, mid-scroll, mobile 390x844)
    """
    result: dict[str, Any] = {
        "checked": False,
        "ok": True,
        "errors": [],
        "has_canvas": False,
        "canvas_size": (0, 0),
        "preloader_stuck": False,
        "horizontal_overflow": False,
        "mobile_overflow": False,
        "button_count": 0,
        "interactions_tested": 0,
        "screenshot": "",
        "mid_screenshot": "",
        "mobile_screenshot": "",
    }
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:
        result["note"] = f"playwright unavailable: {e}"
        return result

    errors: list[str] = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                page = browser.new_page(viewport={"width": 1280, "height": 800})
                page.on("pageerror", lambda err: errors.append(f"PAGEERROR: {err}"))
                page.on(
                    "console",
                    lambda msg: errors.append(f"CONSOLE_ERROR: {msg.text}")
                    if msg.type == "error" and "favicon.ico" not in msg.text.lower()
                    else None,
                )
                page.on(
                    "response",
                    lambda resp: errors.append(f"HTTP_{resp.status}: {resp.url}")
                    if resp.status >= 400
                    and "favicon" not in resp.url.lower()
                    and (
                        "127.0.0.1" in resp.url
                        or any(resp.url.lower().endswith(e) for e in (".js", ".mjs", ".css", ".png", ".jpg", ".svg"))
                        or resp.request.resource_type in ("script", "stylesheet")
                    )
                    else None,
                )
                page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                page.wait_for_timeout(wait_ms)
                probe = page.evaluate(
                    """() => {
                        const c = document.querySelector('canvas');
                        const pl = document.getElementById('preloader') || document.querySelector('.preloader');
                        let stuck = false;
                        if (pl) {
                            const st = window.getComputedStyle(pl);
                            const op = parseFloat(st.opacity || '1');
                            stuck = st.display !== 'none' && st.visibility !== 'hidden' && op > 0.5 && st.pointerEvents !== 'none';
                        }
                        const overflow = document.documentElement.scrollWidth > window.innerWidth + 2;
                        const btnCount = document.querySelectorAll('button, a[href]').length;
                        return {
                            hasCanvas: !!c,
                            cw: c ? Math.round(c.getBoundingClientRect().width) : 0,
                            ch: c ? Math.round(c.getBoundingClientRect().height) : 0,
                            preloaderStuck: stuck,
                            overflow,
                            btnCount,
                            scrollHeight: document.documentElement.scrollHeight,
                            bodyTextLen: (document.body?.innerText || '').trim().length
                        };
                    }"""
                )
                result["checked"] = True
                result["has_canvas"] = bool(probe.get("hasCanvas"))
                result["canvas_size"] = (int(probe.get("cw") or 0), int(probe.get("ch") or 0))
                result["preloader_stuck"] = bool(probe.get("preloaderStuck"))
                result["horizontal_overflow"] = bool(probe.get("overflow"))
                result["button_count"] = int(probe.get("btnCount") or 0)
                if result["preloader_stuck"]:
                    errors.append("PRELOADER_STUCK: #preloader is still opaque and blocking the screen after load.")
                if result["horizontal_overflow"]:
                    errors.append("LAYOUT_OVERFLOW: horizontal scrollbar detected at 1280px desktop width.")
                if int(probe.get("bodyTextLen") or 0) < 40:
                    errors.append("BLANK_PAGE: body text is nearly empty after render.")

                # Desktop hero screenshot
                if screenshot_path:
                    try:
                        page.screenshot(path=str(screenshot_path), full_page=False)
                        result["screenshot"] = str(screenshot_path)
                    except Exception:
                        pass

                # Desktop mid-scroll screenshot (menu / features / specs)
                if mid_screenshot_path and int(probe.get("scrollHeight") or 0) > 1000:
                    try:
                        page.evaluate("window.scrollTo(0, Math.round(document.documentElement.scrollHeight * 0.42))")
                        page.wait_for_timeout(650)
                        page.screenshot(path=str(mid_screenshot_path), full_page=False)
                        result["mid_screenshot"] = str(mid_screenshot_path)
                        page.evaluate("window.scrollTo(0, 0)")
                        page.wait_for_timeout(200)
                    except Exception:
                        pass

                # Interactive click smoke test (up to 4 visible non-submit buttons)
                if test_interactions:
                    clicked = 0
                    try:
                        btns = page.locator("button:visible")
                        count = min(btns.count(), 4)
                        for i in range(count):
                            try:
                                btn = btns.nth(i)
                                btype = str(btn.get_attribute("type") or "").lower()
                                if btype == "submit":
                                    continue
                                btn.click(timeout=1500)
                                page.wait_for_timeout(180)
                                clicked += 1
                            except Exception:
                                continue
                    except Exception:
                        pass
                    result["interactions_tested"] = clicked

                # Mobile viewport check (390x844)
                if mobile_screenshot_path:
                    try:
                        page.set_viewport_size({"width": 390, "height": 844})
                        page.wait_for_timeout(450)
                        m_overflow = bool(page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2"))
                        result["mobile_overflow"] = m_overflow
                        if m_overflow:
                            errors.append("MOBILE_OVERFLOW: horizontal overflow detected at 390px mobile width.")
                        page.screenshot(path=str(mobile_screenshot_path), full_page=False)
                        result["mobile_screenshot"] = str(mobile_screenshot_path)
                    except Exception:
                        pass

                result["errors"] = errors
                result["ok"] = len(errors) == 0
            finally:
                browser.close()
    except Exception as e:
        result["checked"] = False
        result["ok"] = False
        result["errors"] = [f"VERIFY_EXCEPTION: {type(e).__name__}: {e}"]
    return result


def critique_screenshots(
    screenshot_paths: list[str],
    goal: str,
    blueprint: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Stage 4: Multi-viewport Vision Art-Director critique (hero + mid + mobile!)."""
    from pathlib import Path
    from PIL import Image

    imgs = []
    labels = []
    for sp in screenshot_paths:
        p = Path(str(sp or ""))
        if not p.is_file():
            continue
        try:
            img = Image.open(p).convert("RGB")
            if img.width > 960:
                nh = int(round(img.height * (960.0 / img.width)))
                img = img.resize((960, max(1, nh)), Image.Resampling.BILINEAR)
            imgs.append(img)
            labels.append(p.name)
        except Exception:
            continue
    if not imgs:
        return {"score": 8, "issues": [], "target_file": "", "fix_instructions": ""}

    prompt = (
        f"You are a ruthless Awwwards Design Director reviewing {len(imgs)} live viewport screenshots ({', '.join(labels)}) of a generated website.\n"
        f"USER GOAL: {goal}\n"
        f"EXPECTED DOMAIN/BRAND: {(blueprint or {}).get('domain', '')} / {(blueprint or {}).get('brand_name', '')}\n\n"
        "Judge strictly on craft (9-10 = Apple/Nike/Stripe/Michelin agency grade; 6-7 = needs polish; <=5 = broken/ugly):\n"
        "1. Does the aesthetic authentically fit the domain (warm appetizing for food; crisp studio for shoes; Bento for SaaS)?\n"
        "2. Is typography hierarchy crisp, readable, well-spaced, and zero overlap/clipping on desktop AND mobile?\n"
        "3. Are hero visuals, cards, buttons, and mid-scroll sections rich, balanced, and complete (not empty boxes or crude primitives)?\n"
        "4. Are there any awkward margins, low-contrast text, or broken alignments?\n\n"
        "Return ONLY valid JSON:\n"
        '{"score": 7, "issues": ["specific issue 1", "specific issue 2"], "target_file": "styles.css", "fix_instructions": "exact concrete CSS/JS/HTML improvements to reach 9+"}'
    )
    data = gemini.as_json(imgs + [prompt], tier=gemini.SMART, timeout_ms=35_000)
    if not isinstance(data, dict):
        return {"score": 8, "issues": [], "target_file": "", "fix_instructions": ""}
    try:
        score = int(data.get("score") or 8)
    except Exception:
        score = 8
    target = str(data.get("target_file") or "styles.css").strip()
    if target not in ("styles.css", "app.js", "index.html"):
        target = "styles.css"
    return {
        "score": max(1, min(10, score)),
        "issues": [str(i)[:160] for i in (data.get("issues") or [])[:5]],
        "target_file": target,
        "fix_instructions": str(data.get("fix_instructions") or "").strip()[:1000],
    }


def critique_screenshot(
    screenshot_path: str,
    goal: str,
    blueprint: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Backwards-compatible single-screenshot wrapper around critique_screenshots()."""
    return critique_screenshots([screenshot_path], goal, blueprint)


def repair_file(
    file_path: str,
    current_code: str,
    error_report: str,
    *,
    blueprint: dict[str, Any] | None = None,
    already_written: dict[str, str] | None = None,
) -> tuple[str, str]:
    """Ask a frontier cloud AI to fix REAL browser runtime errors caught by verify_web_runtime()."""
    siblings = ""
    for sp, code in (already_written or {}).items():
        if sp != file_path and code:
            siblings += f"\n\n=== SIBLING: {sp} ===\n{code[:4500]}"
    bp_txt = json.dumps(
        {k: v for k, v in (blueprint or {}).items() if k != "_architect_brain"},
        ensure_ascii=False,
    )[:2000]
    system = (
        "You are a Principal Frontend & WebGL Debugging Engineer. "
        "Fix every runtime error completely. Output ONLY the full fixed raw source code — zero fences, zero commentary."
    )
    prompt = f"""FILE TO FIX: {file_path}

REAL CHROMIUM RUNTIME ERRORS CAUGHT LIVE:
{error_report[:2500]}

BLUEPRINT CONTEXT:
{bp_txt}
{siblings}

CURRENT BROKEN CODE:
{current_code}

CRITICAL FIX RULES:
- Fix EVERY error above (hoisting/var order, missing DOM IDs, module/global THREE mismatch, stuck preloader, broken CDN imports, etc.).
- Declare all helpers/constants at the TOP before calling them.
- Guarantee the preloader hides inside a try/finally AND a 1200ms safety timeout.
- Preserve all visual design and interactive features.
- Output ONLY raw fixed code for `{file_path}`:"""
    brain, raw = _ask_cloud(prompt, system=system, max_tokens=6000, timeout_s=90.0, temperature=0.2)
    return brain, strip_fences(raw)
