"""
core/web_design_skills.py — Senior Frontend Engineering & Creative Direction Skill Library.

Gives AuraOS's Cloud Coder real design taste, domain-appropriate aesthetics,
verified working CDN libraries, anti-slop copy rules, and complete interactive
UX patterns (matching what top AI coding agents produce).
"""
from __future__ import annotations

import re
from typing import Any

# Strict anti-slop rules applied to every single generated project.
ANTI_SLOP_RULES = """ANTI-SLOP & PRODUCTION QUALITY CONTRACT:
1. NEVER write sci-fi gibberish buzzwords like "Quantum Core", "Hyperspace Vitality", "Reactive Glitch Heel",
   "Syntex Polymer", "VTX-GRAVITY", "Acquire Protocol", "Cybernetic Matrix", or "Metaverse Reality" unless explicitly requested!
2. Write REAL, crisp, natural, human, persuasive copy that fits the actual brand & industry.
3. EVERY visible button, tab, filter, size/color picker, quantity +/- control, and modal trigger MUST work in app.js.
   NO dead buttons, NO `<!-- placeholder -->` sections, NO empty cards!
4. NEVER use dead `https://example.com/*.jpg` URLs or missing local `.glb`/`.gltf`/`.hdr` files.
5. VERIFIED CDN LIBRARIES ONLY (zero broken URLs!):
   - Three.js classic global: `https://cdn.jsdelivr.net/npm/three@0.128.0/build/three.min.js`
     (+ `https://cdn.jsdelivr.net/npm/three@0.128.0/examples/js/controls/OrbitControls.js` works ONLY on r128!)
     OR `https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.min.js` (NO `examples/js/controls/` on r160 — write lightweight drag-orbit directly!).
   - GSAP: `https://cdnjs.cloudflare.com/ajax/libs/gsap/3.12.5/gsap.min.js`
   - Chart.js: `https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js`
   - Google Fonts: `Playfair Display`, `DM Sans`, `Space Grotesk`, `Plus Jakarta Sans`, `Inter`, `Outfit`
   - Lucide Icons: `https://unpkg.com/lucide@0.344.0/dist/umd/lucide.min.js`
6. Zero horizontal overflow (`overflow-x: hidden`), crisp spacing (`clamp()` typography, generous whitespace,
   accessible contrast >= 4.5:1), responsive mobile breakpoints (`@media (max-width: 768px)`).
7. Declare ALL helper constants/functions at the TOP of `app.js` before calling them.
   Always dismiss `#preloader` inside `try/finally` AND a 900ms safety timeout.

BOUTIQUE CRAFT COMPONENT PATTERNS (apply where relevant):
- Sticky frosted header (`backdrop-filter: blur(16px); border-bottom: 1px solid rgba(255,255,255,0.08)`).
- Hero layout with strong visual hierarchy (`clamp(2.8rem, 6.5vw, 5.5rem)` display heading, short crisp lead <= 18 words, 2 clear CTAs: primary solid + secondary ghost).
- Smooth `IntersectionObserver` scroll-reveal (`.reveal` -> `.reveal.in-view`, subtle `translateY(18px)` fade — NEVER leave elements invisible if observer doesn't fire; default fallback reveals after 700ms!).
- Cards with subtle layered depth (`1px` border highlight, soft hover lift `translateY(-4px)`, crisp aspect-ratio media/SVG frame — NEVER empty grey boxes!).
- Slide-over Cart / Bag Drawer (`transform: translateX(100%)` -> `.open { transform: translateX(0) }`) with backdrop scrim, ESC-key close, qty `+/-`, item remove, live subtotal/tax/total, and clean checkout confirmation toast.
- Toast notification system (`showToast(msg)`) so EVERY user action (Add to Cart, Colorway Switch, Reserve Table, Newsletter Signup) gives crisp instant visual feedback!
- When no custom photos exist, craft tasteful layered radial-gradient + geometric inline `<svg>` product illustrations (never crude circles/boxes or broken URLs)."""

_DOMAIN_SPECS: dict[str, dict[str, Any]] = {
    "food": {
        "match": re.compile(
            r"(?i)\b(food|restaurant|cafe|coffee|bakery|burger|pizza|sushi|biryani|dining|"
            r"kitchen|bistro|taco|pasta|dessert|ice\s*cream|juice|drink|snack|catering|menu|chef)\b"
        ),
        "label": "Editorial Food & Restaurant Commerce",
        "palette": {
            "bg": "#110d0a",
            "surface": "#1c1510",
            "accent": "#e87a2e",
            "accent2": "#f4c95d",
            "text": "#faf4ed",
            "muted": "#b7a695",
        },
        "typography": "Playfair Display (serif headlines) + Plus Jakarta Sans (clean body)",
        "mood": "Warm, appetizing, tactile editorial dining — rich espresso/terracotta/saffron tones, NEVER neon cyan cyberpunk!",
        "must_have_features": [
            "Clean sticky navbar with brand logo, section links, and live Cart button showing item count badge",
            "Warm full-bleed hero with appetizing headline, CTA ('Explore Menu' + 'Reserve a Table'), and subtle CSS/Canvas/Three.js warmth or hero image (`assets/hero.png` if provided)",
            "Interactive Menu section with working category filter tabs ('All', 'Signature', 'Starters', 'Mains', 'Drinks', 'Desserts')",
            "6-8 realistic menu items with authentic names, descriptions, prices, spice/veg badges, and working 'Add to Cart' buttons (inline styled SVG/CSS food-plate art if no photos)",
            "Slide-over Shopping Cart Drawer with quantity +/- buttons, remove item, live subtotal, tax, total, and working 'Place Order' confirmation toast/modal",
            "Working 'Reserve a Table' modal form (name, guests, date, time) with instant confirmation message",
            "Chef's Story / Reviews / Opening Hours & Location footer",
        ],
    },
    "footwear_fashion": {
        "match": re.compile(
            r"(?i)\b(shoe|shoes|sneaker|sneakers|footwear|boot|running|kicks|apparel|fashion|"
            r"clothing|hoodie|jacket|streetwear|watch|luxury\s+brand|product\s+launch)\b"
        ),
        "label": "Flagship Luxury Footwear / Product Launch",
        "palette": {
            "bg": "#090a0d",
            "surface": "#12141a",
            "accent": "#ff5722",
            "accent2": "#e6edf3",
            "text": "#f5f7fa",
            "muted": "#8f98a8",
        },
        "typography": "Outfit or Space Grotesk (bold editorial display) + Inter (clean technical body)",
        "mood": "Nike SNKRS / Apple Pro product-launch precision — sculpted studio lighting, clean architectural grid, zero neon gibberish!",
        "must_have_features": [
            "Minimal sticky navbar with brand wordmark, Collection/Craft/Specs links, and live Bag icon with count badge",
            "Full-viewport hero featuring smooth interactive 3D studio product showcase (Three.js r128 + OrbitControls OR r160 with custom drag/zoom orbit) — sculpted sneaker silhouette built cleanly from layered sole, heel, sculpted upper, collar, tongue, and laces",
            "Interactive Configurator panel: 4 tasteful real-world colorways (e.g. Obsidian/Ember, Chalk/Navy, Slate/Volt, Sand/Graphite), EU/US size selector pills, Auto-Rotate, Exploded View, Reset View controls",
            "Working 'Add to Bag' CTA opening a slide-over Bag drawer with selected colorway + size, qty +/-, subtotal, and instant checkout confirmation modal",
            "Engineering / Materials showcase grid with real footwear specs (weight in grams, midsole drop, upper knit, outsole grip)",
            "Collection carousel / comparison cards with real pricing and quick 'Select' button that switches the live 3D colorway",
            "Clean minimal footer with newsletter form (working inline validation + thank-you state)",
        ],
    },
    "saas": {
        "match": re.compile(
            r"(?i)\b(saas|dashboard|analytics|crm|startup|software|ai\s+app|platform|pricing|"
            r"tool|admin|tracker|finance|invoice|productivity|kanban|todo|timer|pomodoro)\b"
        ),
        "label": "Modern High-Trust SaaS & Interactive App",
        "palette": {
            "bg": "#0b0f19",
            "surface": "#131a2a",
            "accent": "#3b82f6",
            "accent2": "#10b981",
            "text": "#f8fafc",
            "muted": "#94a3b8",
        },
        "typography": "Plus Jakarta Sans + Inter (crisp Linear/Stripe-grade UI)",
        "mood": "Clean Bento-grid clarity, crisp hairline borders, subtle radial light, genuine working interactivity.",
        "must_have_features": [
            "Crisp navbar with logo, Features/Pricing/Demo links, and CTA button",
            "Interactive live product demo right on the page (working chart via Chart.js, live calculator, filterable table, or real task board — NOT static fake screenshots!)",
            "Bento feature cards with clear crisp benefit copy",
            "Pricing section with working Monthly / Annual billing toggle that updates prices dynamically",
            "Working 'Start Free Trial' / Demo modal with inline form validation",
            "Social proof metrics, FAQ accordion (click to expand/collapse!), and clean footer",
        ],
    },
    "portfolio": {
        "match": re.compile(
            r"(?i)\b(portfolio|agency|studio|designer|developer|photographer|resume|cv|architect|artist)\b"
        ),
        "label": "Editorial Studio / Personal Portfolio",
        "palette": {
            "bg": "#0c0c0c",
            "surface": "#161616",
            "accent": "#d4af37",
            "accent2": "#f4f1ea",
            "text": "#f5f5f2",
            "muted": "#9a9a92",
        },
        "typography": "Playfair Display + DM Sans (timeless gallery aesthetic)",
        "mood": "Quiet confidence, sharp grid rhythm, generous whitespace, smooth hover reveals.",
        "must_have_features": [
            "Minimal header with name/mark, Work/About/Contact links",
            "Bold typographic hero with clear role, value proposition, and 'View Selected Work' CTA",
            "Filterable project showcase grid ('All', 'Web', '3D', 'Brand') opening a working case-study detail modal",
            "About & Capabilities section with timeline/experience list",
            "Working Contact form with inline validation and instant success state",
        ],
    },
}

_DEFAULT_SPEC: dict[str, Any] = {
    "label": "Modern Interactive Web Experience",
    "palette": {
        "bg": "#0c0e14",
        "surface": "#151822",
        "accent": "#ff6b35",
        "accent2": "#e2e8f0",
        "text": "#f8fafc",
        "muted": "#94a3b8",
    },
    "typography": "Outfit + Inter",
    "mood": "Clean modern editorial craft, sharp contrast, smooth micro-interactions, real working controls.",
    "must_have_features": [
        "Clean sticky navbar with working navigation links",
        "Strong hero section with real headline, subtitle, and working primary CTA",
        "Interactive feature showcase with tabs/filters/modals matching the user goal",
        "Rich realistic content (zero placeholder text or sci-fi gibberish)",
        "Working contact/action modal with form validation and confirmation toast",
    ],
}


def detect_domain(description: str) -> str:
    text = str(description or "")
    for name, spec in _DOMAIN_SPECS.items():
        if spec["match"].search(text):
            return name
    return "general"


def get_design_spec(description: str) -> dict[str, Any]:
    dom = detect_domain(description)
    spec = dict(_DOMAIN_SPECS.get(dom, _DEFAULT_SPEC))
    spec["domain"] = dom
    return spec


def build_design_brief(description: str, *, include_anti_slop: bool = True) -> str:
    """Return a rich domain-matched Creative Direction & Engineering brief for prompts."""
    spec = get_design_spec(description)
    pal = spec["palette"]
    feats = "\n".join(f"  - {f}" for f in spec["must_have_features"])
    parts = [
        f"DOMAIN STYLE: {spec['label']} (domain={spec['domain']})",
        f"AESTHETIC & MOOD: {spec['mood']}",
        f"COLOR PALETTE: bg={pal['bg']}, surface={pal['surface']}, accent={pal['accent']}, accent2={pal['accent2']}, text={pal['text']}, muted={pal['muted']}",
        f"TYPOGRAPHY: {spec['typography']}",
        f"MUST-HAVE WORKING FEATURES:\n{feats}",
    ]
    if include_anti_slop:
        parts.append(ANTI_SLOP_RULES)
    return "\n\n".join(parts)
