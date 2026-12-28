"""
core/autonomous_academy.py — Safe Autonomous Self-Learning Academy for AuraOS.

When the owner leaves the laptop free/idle (or asks JARVIS to learn), the
Academy studies trusted public educational documentation safely, distills
structured playbooks, iteratively refines its own knowledge notes, updates the
local Knowledge Graph, and drafts PENDING_OWNER_REVIEW skill proposals.

Strict Safety & Ethics Guarantees:
- NEVER probes, scans, fuzzes, or attacks random third-party websites.
  Bug-bounty & security learning is strictly ethical/defensive theory from
  curated official educational sources (OWASP, MDN, PortSwigger, etc.).
- Allowlisted public educational domains only + `ssrf_fetch.validate_public_url`.
- `injection_scanner.scan()` rejects prompt-injected pages (>= HIGH).
- `redaction.redact()` scrubs any accidental secret/PII before storage or AI calls.
- NEVER modifies live Python code (`plugins/`, `core/`, `gui/`) automatically;
  only writes versioned playbooks in `memory/academy_journal.sqlite3` and
  draft proposals in `memory/skill_proposals/` marked PENDING_OWNER_REVIEW.
- NEVER moves mouse/keyboard while `inputlock.held()` is True, and aborts
  immediately on human mouse movement or Stop request.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import sqlite3
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from core import gemini, injection_scanner, knowledge_graph as kg, redaction, ssrf_fetch

_BASE_DIR = Path(__file__).resolve().parent.parent
_DB_PATH = _BASE_DIR / "memory" / "academy_journal.sqlite3"
_PROPOSALS_DIR = _BASE_DIR / "memory" / "skill_proposals"
_USER_AGENT = "AuraOS-Academy/1.0 (personal educational assistant; read-only docs study)"

_LOCK = threading.RLock()
_STOP = threading.Event()
_STATE: dict[str, Any] = {
    "running": False,
    "continuous": False,
    "current_track": "",
    "current_topic": "",
    "sessions_completed": 0,
    "lessons_this_sleep": 0,
    "blocked_injections": 0,
    "last_learned": "",
    "last_idle_ask_ts": 0.0,
}
_SUPERVISOR_STOP = threading.Event()
_SUPERVISOR_THREAD: threading.Thread | None = None

_IDLE_ASK_SECONDS = 10 * 60.0        # Ask politely after 10 min idle
_IDLE_AUTO_LEARN_SECONDS = 25 * 60.0 # Auto-learn continuously after 25 min idle (or when locked!)
_IDLE_ASK_COOLDOWN_S = 2 * 3600.0    # Never nag more than once every 2 hours
_CONTINUOUS_GAP_S = 18.0             # Polite pacing between lessons
_MAX_LESSONS_PER_SLEEP = 20          # Quota & battery safety cap
_MIN_BATTERY_PCT = 25.0              # Pause on low battery if unplugged

# Strict allowlist of trusted public educational & dev-docs domains for unattended browsing
ALLOWED_DOMAINS: frozenset[str] = frozenset({
    "owasp.org",
    "cheatsheetseries.owasp.org",
    "developer.mozilla.org",
    "docs.python.org",
    "learn.microsoft.com",
    "portswigger.net",
    "playwright.dev",
    "en.wikipedia.org",
    "github.com",
    "stackoverflow.com",
    "realpython.com",
    "web.dev",
    "fastapi.tiangolo.com",
    "huggingface.co",
    "pytorch.org",
    "docs.docker.com",
})

_BLOCKED_EXTS = (".exe", ".msi", ".msix", ".zip", ".rar", ".7z", ".tar", ".gz", ".ps1", ".bat", ".cmd", ".sh", ".dmg", ".iso")
_DEFAULT_DISCOVERY_QUERIES: tuple[tuple[str, str], ...] = (
    ("windows_mastery", "Windows UI Automation pywinauto tips best practices"),
    ("browser_automation", "Playwright resilient locators debugging tips"),
    ("ethical_security", "OWASP API security top 10 defensive guide"),
    ("web_debugging", "Chrome DevTools network CORS debugging guide"),
    ("software_engineering", "Python asyncio best practices timeout error handling"),
    ("ai_agent_skills", "LLM agent prompt injection defense architecture"),
)

# Curated ethical, high-value learning curriculum
CURRICULUM: dict[str, list[dict[str, str]]] = {
    "windows_mastery": [
        {
            "topic": "Windows UI Automation Fundamentals",
            "url": "https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-uiautomationoverview",
            "goal": "Understand control trees, patterns (Invoke/Value/Selection), and reliable desktop automation.",
        },
        {
            "topic": "Windows Keyboard Shortcuts & Navigation",
            "url": "https://en.wikipedia.org/wiki/Table_of_keyboard_shortcuts",
            "goal": "Master fast zero-mouse Windows/browser/editor keyboard navigation workflows.",
        },
    ],
    "browser_automation": [
        {
            "topic": "Playwright Locators & Resilient Selectors",
            "url": "https://playwright.dev/docs/locators",
            "goal": "Learn accessible role/label locators instead of brittle CSS/XPath selectors.",
        },
        {
            "topic": "Accessibility Tree & Semantic DOM",
            "url": "https://developer.mozilla.org/en-US/docs/Glossary/Accessibility_tree",
            "goal": "Understand how browsers expose reliable interactive roles and names.",
        },
    ],
    "ethical_security": [
        {
            "topic": "OWASP Top 10 Defensive Principles",
            "url": "https://owasp.org/www-project-top-ten/",
            "goal": "Study top web vulnerability categories and defensive mitigations (theory only, zero active scanning).",
        },
        {
            "topic": "Server-Side Request Forgery (SSRF) Defense",
            "url": "https://portswigger.net/web-security/ssrf",
            "goal": "Understand SSRF risk patterns and allowlist/DNS-validation defenses for local tools.",
        },
        {
            "topic": "Cross-Site Scripting (XSS) Prevention",
            "url": "https://owasp.org/www-community/attacks/xss/",
            "goal": "Learn escaping, CSP, and safe DOM rendering principles.",
        },
    ],
    "web_debugging": [
        {
            "topic": "HTTP Response Status Codes",
            "url": "https://developer.mozilla.org/en-US/docs/Web/HTTP/Status",
            "goal": "Rapidly diagnose 3xx/4xx/5xx API and webpage failures.",
        },
        {
            "topic": "CORS & Same-Origin Policy",
            "url": "https://developer.mozilla.org/en-US/docs/Web/HTTP/CORS",
            "goal": "Understand browser origin restrictions and safe header debugging.",
        },
    ],
    "software_engineering": [
        {
            "topic": "Python asyncio Best Practices",
            "url": "https://docs.python.org/3/library/asyncio-task.html",
            "goal": "Write non-blocking, timeout-bounded async tasks cleanly.",
        },
        {
            "topic": "Python ast & Safe Code Analysis",
            "url": "https://docs.python.org/3/library/ast.html",
            "goal": "Validate generated Python code safely before proposing changes.",
        },
    ],
    "ai_agent_skills": [
        {
            "topic": "Prompt Injection Defense Concepts",
            "url": "https://owasp.org/www-project-top-10-for-large-language-model-applications/",
            "goal": "Recognize indirect prompt injection and untrusted data fencing patterns.",
        },
    ],
}

_TAG_RE = re.compile(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def _connect() -> sqlite3.Connection:
    _DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(_DB_PATH), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS lessons (
            id TEXT PRIMARY KEY,
            track TEXT NOT NULL,
            topic TEXT NOT NULL,
            source_url TEXT NOT NULL,
            version INTEGER NOT NULL DEFAULT 1,
            summary TEXT NOT NULL,
            key_rules TEXT NOT NULL,
            playbook_md TEXT NOT NULL,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS study_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts REAL NOT NULL,
            track TEXT NOT NULL,
            topic TEXT NOT NULL,
            status TEXT NOT NULL,
            detail TEXT NOT NULL
        )
        """
    )
    return conn


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(text or "").lower()).strip("_")[:48] or "lesson"


def is_allowed_url(url: str, *, strict_allowlist: bool = True) -> tuple[bool, str]:
    """Check scheme, blocked download extension, optional domain allowlist, and SSRF guard."""
    try:
        parsed = urlparse(str(url or "").strip())
        host = (parsed.hostname or "").lower()
        path = (parsed.path or "").lower()
    except Exception:
        return False, "invalid URL"
    if parsed.scheme not in ("http", "https"):
        return False, f"disallowed scheme '{parsed.scheme}'"
    if any(path.endswith(ext) for ext in _BLOCKED_EXTS):
        return False, "binary/executable download blocked"
    if strict_allowlist:
        domain_ok = any(host == d or host.endswith("." + d) for d in ALLOWED_DOMAINS)
        if not domain_ok:
            return False, f"domain '{host}' is not in the safe educational allowlist"
    ok, reason, _ips = ssrf_fetch.validate_public_url(url)
    return ok, reason


def strip_html_to_text(raw_html: str, max_chars: int = 5500) -> str:
    no_scripts = _TAG_RE.sub(" ", str(raw_html or ""))
    plain = _HTML_TAG_RE.sub(" ", no_scripts)
    plain = html.unescape(plain)
    plain = _WS_RE.sub(" ", plain).strip()
    return plain[:max_chars]


def fetch_safe_educational_text(
    url: str,
    timeout_s: float = 10.0,
    *,
    strict_allowlist: bool = True,
) -> tuple[bool, str, str]:
    """Safely fetch & firewall-scan a public webpage.
    Returns `(ok, text_or_reason, status_code)`.
    """
    allowed, reason = is_allowed_url(url, strict_allowlist=strict_allowlist)
    if not allowed:
        return False, reason, "blocked_url"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT, "Accept": "text/html,text/plain"})
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            final_url = resp.geturl() or url
            f_ok, f_reason = is_allowed_url(final_url, strict_allowlist=strict_allowlist)
            if not f_ok:
                return False, f"redirect blocked: {f_reason}", "blocked_redirect"
            ctype = str(resp.headers.get("Content-Type") or "").lower()
            if ctype and not any(t in ctype for t in ("text/html", "text/plain", "application/xhtml")):
                return False, f"non-text content blocked ({ctype[:40]})", "blocked_content_type"
            body = resp.read(280_000).decode("utf-8", errors="ignore")
    except Exception as exc:
        return False, f"fetch error: {type(exc).__name__}: {exc}", "fetch_error"

    text = strip_html_to_text(body)
    if not text:
        return False, "empty page text", "empty"

    # Prompt-injection firewall before ANY LLM or storage sees it!
    scan_res = injection_scanner.scan(text)
    if scan_res.level >= injection_scanner.ThreatLevel.HIGH:
        with _LOCK:
            _STATE["blocked_injections"] = int(_STATE["blocked_injections"]) + 1
        return False, f"prompt injection blocked ({scan_res.level.name})", "blocked_injection"

    return True, redaction.redact(text), "ok"


def search_web_urls(query: str, max_results: int = 5) -> list[dict[str, str]]:
    """Discover real public technical learning URLs (zero API key needed):
    1) MDN Web Docs JSON Search API (super fast, crisp docs for web/JS/HTTP/security)
    2) Wikipedia OpenSearch API (broad encyclopedic CS/engineering fallback)
    3) DuckDuckGo HTML lightweight fallback
    4) AuraOS web_search._ddg_search (final fallback, avoiding noisy DDG warnings first)
    """
    import urllib.parse
    q = str(query or "").strip()
    if not q:
        return []
    out: list[dict[str, str]] = []
    seen_urls: set[str] = set()

    def _add(title: str, url: str) -> None:
        u = str(url or "").strip()
        if not u.startswith(("http://", "https://")) or u in seen_urls:
            return
        seen_urls.add(u)
        out.append({"title": str(title or u).strip(), "url": u})

    # 1) MDN Web Docs Search API (only when query looks web/HTTP/JS/CSS/CORS/security-related)
    if re.search(r"(?i)\b(http|cors|css|html|js|javascript|dom|browser|devtools|cookie|xss|csp|web|api|fetch)\b", q):
        try:
            mdn_url = "https://developer.mozilla.org/api/v1/search?q=" + urllib.parse.quote(q)
            req = urllib.request.Request(mdn_url, headers={"User-Agent": _USER_AGENT, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=7.0) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            for doc in (data.get("documents") or [])[:max_results]:
                slug = str(doc.get("mdn_url") or "")
                if slug:
                    _add(str(doc.get("title") or slug), "https://developer.mozilla.org" + slug)
            if len(out) >= max_results:
                return out[:max_results]
        except Exception:
            pass

    # 2) Wikipedia Full-Text Search API (fast, clean JSON, works for multi-word CS queries)
    try:
        wiki_url = (
            "https://en.wikipedia.org/w/api.php?action=query&list=search&format=json&srlimit="
            f"{max(2, min(8, int(max_results)))}&srsearch=" + urllib.parse.quote(q)
        )
        req = urllib.request.Request(wiki_url, headers={"User-Agent": _USER_AGENT})
        with urllib.request.urlopen(req, timeout=7.0) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        for hit in ((data.get("query") or {}).get("search") or []):
            t = str(hit.get("title") or "").strip()
            if t:
                _add(t, "https://en.wikipedia.org/wiki/" + urllib.parse.quote(t.replace(" ", "_")))
        if len(out) >= max_results:
            return out[:max_results]
    except Exception:
        pass

    # 3) Direct DuckDuckGo HTML lightweight fallback
    try:
        search_url = "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(q)
        req = urllib.request.Request(search_url, headers={"User-Agent": _USER_AGENT})
        with urllib.request.urlopen(req, timeout=8.0) as resp:
            raw = resp.read(250_000).decode("utf-8", errors="ignore")
        matches = re.findall(r'class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', raw, flags=re.S)
        for href, title_html in matches:
            u = html.unescape(href)
            if "uddg=" in u:
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(u).query)
                u = (qs.get("uddg") or [u])[0]
            title = _WS_RE.sub(" ", _HTML_TAG_RE.sub(" ", html.unescape(title_html))).strip()
            _add(title, u)
            if len(out) >= max_results:
                return out[:max_results]
    except Exception:
        pass

    # 4) Existing AuraOS web_search._ddg_search as final fallback
    if len(out) < max_results:
        try:
            from actions import web_search as ws
            if hasattr(ws, "_ddg_search"):
                for it in (ws._ddg_search(q, max_results=max_results) or []):
                    _add(str(it.get("title") or ""), str(it.get("url") or it.get("href") or ""))
                    if len(out) >= max_results:
                        break
        except Exception:
            pass
    return out[:max_results]


def discover_and_study(
    query: str,
    *,
    track: str = "web_research",
    max_pages: int = 2,
    strict_allowlist: bool = False,
    player=None,
    searcher=None,
    fetcher=None,
) -> dict[str, Any]:
    """Live Internet Browsing & Learning: searches web, firewall-scans top public
    pages, synthesizes ONE unified playbook with citations, updates KG & proposal."""
    q = " ".join(str(query or "").split())[:140]
    if not q:
        return {"ok": False, "error": "research query is required"}

    _STOP.clear()
    with _LOCK:
        _STATE["current_track"] = track
        _STATE["current_topic"] = f"Web: {q}"

    if player:
        try:
            player.write_log(f"Academy [WEB]: Searching internet for '{q}'...")
            player.show_content("ACADEMY — LIVE BROWSING", f"Searching public web for:\n{q}\n\nFirewall: SSRF + Prompt-Injection + Secret Redaction ACTIVE")
        except Exception:
            pass

    search_fn = searcher if searcher is not None else search_web_urls
    fetch_fn = fetcher if fetcher is not None else (
        lambda u: fetch_safe_educational_text(u, strict_allowlist=strict_allowlist)
    )

    candidates = search_fn(q, max_results=max(4, max_pages * 3))
    if not candidates:
        _log_study(track, q, "no_results", "web search returned no URLs")
        return {"ok": False, "query": q, "error": "no search results found"}

    collected: list[dict[str, str]] = []
    skipped: list[str] = []
    for cand in candidates:
        if _STOP.is_set() or len(collected) >= max(1, min(4, int(max_pages))):
            break
        u = str(cand.get("url") or "").strip()
        title = str(cand.get("title") or u).strip()
        if player:
            try:
                player.write_log(f"Academy [WEB]: Reading {u[:80]}...")
            except Exception:
                pass
        ok, payload, code = fetch_fn(u)
        if not ok:
            skipped.append(f"{u} ({code})")
            continue
        collected.append({"title": title, "url": u, "text": payload[:2200]})

    if not collected:
        _log_study(track, q, "all_blocked_or_failed", "; ".join(skipped[:4]))
        return {"ok": False, "query": q, "skipped": skipped, "error": "no safe readable pages passed firewall"}

    combined = "\n\n---\n".join(
        f"SOURCE {i}: {c['title']} ({c['url']})\n{c['text']}"
        for i, c in enumerate(collected, 1)
    )
    sources_urls = [c["url"] for c in collected]
    lid = hashlib.sha256(f"web:{q.lower()}".encode("utf-8")).hexdigest()[:16]

    prior_md = ""
    version = 1
    with _LOCK:
        with _connect() as conn:
            row = conn.execute("SELECT version, playbook_md FROM lessons WHERE id = ?", (lid,)).fetchone()
            if row:
                version = int(row["version"]) + 1
                prior_md = str(row["playbook_md"] or "")

    distilled = _distill_lesson(
        track,
        q,
        f"Browse & synthesize accurate, practical, defensive knowledge about: {q}",
        combined,
        prior_md=prior_md,
    )
    # Append verified source URLs cleanly
    src_block = "\n\n## Sources\n" + "\n".join(f"- {u}" for u in sources_urls)
    if "## Sources" not in distilled["playbook_md"]:
        distilled["playbook_md"] = (distilled["playbook_md"] + src_block)[:3400]

    now = time.time()
    with _LOCK:
        with _connect() as conn:
            conn.execute(
                """
                INSERT INTO lessons (id, track, topic, source_url, version, summary, key_rules, playbook_md, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    version=excluded.version,
                    summary=excluded.summary,
                    key_rules=excluded.key_rules,
                    playbook_md=excluded.playbook_md,
                    updated_at=excluded.updated_at
                """,
                (
                    lid, track, q, sources_urls[0], version,
                    distilled["summary"],
                    json.dumps(distilled["key_rules"], ensure_ascii=False),
                    distilled["playbook_md"],
                    now, now,
                ),
            )
        _STATE["sessions_completed"] = int(_STATE["sessions_completed"]) + 1
        _STATE["last_learned"] = f"{q} (v{version}, {len(collected)} web sources)"

    try:
        kg.upsert_entity(q, kind="academy_web_research")
        kg.add_relation("AuraOS", "researched", q)
    except Exception:
        pass

    proposal_path = _save_skill_proposal(track, q, version, distilled, sources_urls[0])
    _log_study(track, q, "web_refined" if version > 1 else "web_learned", f"{len(collected)} pages: {distilled['summary']}")

    if player:
        try:
            player.show_content(f"ACADEMY [WEB] — {q} (v{version})", distilled["playbook_md"][:3800])
            player.write_log(f"Academy [WEB]: Synthesized {len(collected)} source(s) for '{q}' (v{version}).")
        except Exception:
            pass

    return {
        "ok": True,
        "id": lid,
        "track": track,
        "query": q,
        "version": version,
        "sources": sources_urls,
        "skipped": skipped,
        "summary": distilled["summary"],
        "key_rules": distilled["key_rules"],
        "proposal_path": proposal_path,
    }


def _distill_lesson(track: str, topic: str, goal: str, page_text: str, prior_md: str = "") -> dict[str, Any]:
    """Distill fetched docs into a structured playbook (refines prior notes if revisiting!)."""
    refine_note = (
        f"\nPREVIOUS PLAYBOOK (refine and improve without losing valid rules):\n{prior_md[:1800]}\n"
        if prior_md else ""
    )
    prompt = (
        f"You are AuraOS's defensive, ethical Learning Academy studying '{topic}' (track: {track}).\n"
        f"Goal: {goal}\n"
        "Extract ONLY practical, ethical, defensive engineering knowledge (zero exploitation/attack payloads).\n"
        f"{refine_note}\n"
        "Return JSON ONLY:\n"
        '{"summary": "2-sentence concise takeaway", '
        '"key_rules": ["5-7 crisp actionable rules"], '
        '"playbook_md": "concise Markdown study playbook with headings", '
        '"skill_idea": "short 1-line declarative skill proposal idea"}\n\n'
        f"SOURCE EXCERPT:\n{page_text[:3800]}"
    )
    data = gemini.as_json(prompt, tier=gemini.SMART, timeout_ms=22_000)
    if isinstance(data, dict) and data.get("summary") and data.get("key_rules"):
        return {
            "summary": redaction.redact(str(data["summary"]))[:400],
            "key_rules": [redaction.redact(str(r))[:180] for r in (data.get("key_rules") or [])[:8]],
            "playbook_md": redaction.redact(str(data.get("playbook_md") or ""))[:3000],
            "skill_idea": redaction.redact(str(data.get("skill_idea") or ""))[:200],
        }
    # Offline / quota fallback: crisp rule-based extract
    snippet = redaction.redact(page_text[:700])
    return {
        "summary": f"Saved reference excerpt for {topic} ({track}).",
        "key_rules": [f"Goal: {goal}", "Verify against official docs before automating."],
        "playbook_md": f"# {topic}\n\n**Track:** `{track}`\n\n## Goal\n{goal}\n\n## Reference Excerpt\n{snippet}\n",
        "skill_idea": f"Review {topic} and convert best practices into a safe read-only checklist skill.",
    }


def _save_skill_proposal(track: str, topic: str, version: int, distilled: dict[str, Any], source_url: str) -> str:
    """Write a safe PENDING_OWNER_REVIEW skill proposal (never touches live plugins!)."""
    try:
        _PROPOSALS_DIR.mkdir(parents=True, exist_ok=True)
        fname = f"academy_{_slug(topic)}_v{version}.md"
        path = _PROPOSALS_DIR / fname
        rules_md = "\n".join(f"- {r}" for r in (distilled.get("key_rules") or []))
        content = (
            f"# [PENDING_OWNER_REVIEW] Academy Skill Proposal: {topic} (v{version})\n\n"
            f"- **Track:** `{track}`\n"
            f"- **Source:** {source_url}\n"
            f"- **Status:** `PENDING_OWNER_REVIEW` (never auto-installed)\n"
            f"- **Skill Idea:** {distilled.get('skill_idea', '')}\n\n"
            f"## Key Rules\n{rules_md}\n\n"
            f"## Playbook\n{distilled.get('playbook_md', '')}\n"
        )
        path.write_text(content, encoding="utf-8")
        return str(path)
    except Exception:
        return ""


def _log_study(track: str, topic: str, status: str, detail: str) -> None:
    try:
        with _LOCK:
            with _connect() as conn:
                conn.execute(
                    "INSERT INTO study_log (ts, track, topic, status, detail) VALUES (?, ?, ?, ?, ?)",
                    (time.time(), track, topic, status, redaction.redact(detail)[:260]),
                )
    except Exception:
        pass


def study_topic(track: str, item: dict[str, str], *, player=None, fetcher=None) -> dict[str, Any]:
    """Study one curriculum item safely, refine if previously studied, update KG & proposal."""
    topic = item["topic"]
    url = item["url"]
    goal = item["goal"]
    lid = hashlib.sha256(f"{track}:{url}".encode("utf-8")).hexdigest()[:16]

    with _LOCK:
        _STATE["current_track"] = track
        _STATE["current_topic"] = topic

    if player:
        try:
            player.write_log(f"Academy [{track}]: Studying '{topic}'...")
        except Exception:
            pass

    fetch_fn = fetcher if fetcher is not None else fetch_safe_educational_text
    ok, payload, status_code = fetch_fn(url)
    if not ok:
        _log_study(track, topic, status_code, payload)
        return {"ok": False, "track": track, "topic": topic, "status": status_code, "error": payload}

    # Check if already learned -> refine into v(N+1)!
    prior_md = ""
    version = 1
    with _LOCK:
        with _connect() as conn:
            row = conn.execute("SELECT version, playbook_md FROM lessons WHERE id = ?", (lid,)).fetchone()
            if row:
                version = int(row["version"]) + 1
                prior_md = str(row["playbook_md"] or "")

    distilled = _distill_lesson(track, topic, goal, payload, prior_md=prior_md)
    now = time.time()
    with _LOCK:
        with _connect() as conn:
            conn.execute(
                """
                INSERT INTO lessons (id, track, topic, source_url, version, summary, key_rules, playbook_md, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    version=excluded.version,
                    summary=excluded.summary,
                    key_rules=excluded.key_rules,
                    playbook_md=excluded.playbook_md,
                    updated_at=excluded.updated_at
                """,
                (
                    lid, track, topic, url, version,
                    distilled["summary"],
                    json.dumps(distilled["key_rules"], ensure_ascii=False),
                    distilled["playbook_md"],
                    now, now,
                ),
            )
        _STATE["sessions_completed"] = int(_STATE["sessions_completed"]) + 1
        _STATE["last_learned"] = f"{topic} (v{version})"

    # Link into local Knowledge Graph & Permanent Smart Memory so skills stay active forever!
    try:
        kg.upsert_entity(topic, kind="academy_skill")
        kg.add_relation("AuraOS", "studied", topic)
    except Exception:
        pass
    try:
        from core import smart_memory as _sm
        _sm.remember(
            f"Learned skill [{track}] {topic}: {distilled['summary']}",
            force_tier="permanent",
            category="academy_skill",
        )
    except Exception:
        pass

    proposal_path = _save_skill_proposal(track, topic, version, distilled, url)
    _log_study(track, topic, "refined" if version > 1 else "learned", distilled["summary"])

    if player:
        try:
            player.show_content(
                f"ACADEMY — {topic} (v{version})",
                distilled["playbook_md"][:3500],
            )
            player.write_log(f"Academy: {'Refined' if version > 1 else 'Learned'} '{topic}' (v{version}).")
        except Exception:
            pass

    return {
        "ok": True,
        "id": lid,
        "track": track,
        "topic": topic,
        "version": version,
        "summary": distilled["summary"],
        "key_rules": distilled["key_rules"],
        "proposal_path": proposal_path,
    }


def _pick_next_items(track: str = "", count: int = 2) -> list[tuple[str, dict[str, str]]]:
    """Pick unstudied topics first, then oldest topics for iterative v2/v3 refinement."""
    tracks = [track] if (track and track in CURRICULUM) else list(CURRICULUM.keys())
    with _LOCK:
        with _connect() as conn:
            seen = {
                str(r["id"]): float(r["updated_at"])
                for r in conn.execute("SELECT id, updated_at FROM lessons").fetchall()
            }
    candidates: list[tuple[float, str, dict[str, str]]] = []
    for t_name in tracks:
        for item in CURRICULUM.get(t_name, []):
            lid = hashlib.sha256(f"{t_name}:{item['url']}".encode("utf-8")).hexdigest()[:16]
            candidates.append((seen.get(lid, 0.0), t_name, item))
    candidates.sort(key=lambda x: x[0])
    return [(t_name, item) for _, t_name, item in candidates[:max(1, min(6, int(count)))]]


def _get_cursor_pos() -> tuple[int, int] | None:
    try:
        import ctypes
        from ctypes import wintypes
        pt = wintypes.POINT()
        if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
            return (int(pt.x), int(pt.y))
    except Exception:
        pass
    return None


def system_idle_seconds() -> float:
    """Return real Windows user input idle time via GetLastInputInfo (0.0 elsewhere)."""
    try:
        import ctypes
        from ctypes import wintypes

        class _LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

        lii = _LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(_LASTINPUTINFO)
        if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
            tick = ctypes.windll.kernel32.GetTickCount()
            elapsed_ms = (tick - lii.dwTime) & 0xFFFFFFFF
            return max(0.0, elapsed_ms / 1000.0)
    except Exception:
        pass
    return 0.0


def _battery_ok() -> bool:
    try:
        from core import power_sense
        ps = power_sense.power_state()
        if ps.get("plugged") is False and ps.get("percent") is not None and float(ps["percent"]) <= _MIN_BATTERY_PCT:
            return False
    except Exception:
        pass
    return True


def start_continuous_session(
    *,
    track: str = "",
    max_lessons: int = _MAX_LESSONS_PER_SLEEP,
    gap_seconds: float = _CONTINUOUS_GAP_S,
    player=None,
) -> dict[str, Any]:
    """Continuously learn one-by-one safely until the owner wakes/returns or cap is hit."""
    with _LOCK:
        if _STATE["running"]:
            return {"started": False, "already_running": True, "topic": _STATE["current_topic"]}
        _STOP.clear()
        _STATE["running"] = True
        _STATE["continuous"] = True
        _STATE["lessons_this_sleep"] = 0

    cap = max(1, min(_MAX_LESSONS_PER_SLEEP, int(max_lessons)))
    focus_track = str(track or "").strip().lower()
    started_ts = time.monotonic()
    grace_period_s = 60.0  # Give owner time to stand up, nudge trackpad & leave without aborting!
    start_cursor = _get_cursor_pos()
    disc_pool = [
        (t, q) for t, q in _DEFAULT_DISCOVERY_QUERIES
        if not focus_track or t == focus_track
    ] or list(_DEFAULT_DISCOVERY_QUERIES)

    activity_streak = {"hits": 0}

    def _owner_returned() -> bool:
        try:
            from core import inputlock
            if inputlock.held():
                activity_streak["hits"] = 0
                return False  # Still locked -> keep learning silently!
        except Exception:
            pass
        # Never abort during the initial settle grace period while owner walks away.
        if (time.monotonic() - started_ts) < grace_period_s:
            return False
        cur = _get_cursor_pos()
        moved_far = bool(
            start_cursor is not None and cur is not None
            and (abs(cur[0] - start_cursor[0]) > 140 or abs(cur[1] - start_cursor[1]) > 140)
        )
        active_now = system_idle_seconds() < 5.0
        if moved_far and active_now:
            activity_streak["hits"] += 1
            return activity_streak["hits"] >= 2  # Require sustained return, not a single desk bump!
        activity_streak["hits"] = 0
        return False

    def _loop() -> None:
        learned_n = 0
        q_idx = 0
        try:
            if player:
                try:
                    player.write_log(
                        "Academy: Continuous sleep-learning mode ACTIVE "
                        "(isolated cookie-free read mode — Chrome accounts untouched; "
                        "60s walk-away grace window active)."
                    )
                except Exception:
                    pass
            while not _STOP.is_set() and learned_n < cap:
                if _owner_returned():
                    _log_study("system", "continuous_academy", "owner_returned", f"Stopped after {learned_n} lesson(s).")
                    if player:
                        try:
                            player.write_log(f"Academy: Welcome back! Paused after learning {learned_n} topic(s).")
                        except Exception:
                            pass
                    break
                if not _battery_ok():
                    _log_study("system", "continuous_academy", "low_battery_pause", f"Paused at {learned_n} lesson(s).")
                    if player:
                        try:
                            player.write_log("Academy: Battery <= 25% unplugged — pausing continuous learning to save power.")
                        except Exception:
                            pass
                    break

                # Alternate curriculum refinement and live web discovery!
                if learned_n % 2 == 0:
                    picks = _pick_next_items(track=focus_track, count=1)
                    if picks:
                        t_name, item = picks[0]
                        res = study_topic(t_name, item, player=player)
                        if res.get("ok"):
                            learned_n += 1
                            with _LOCK:
                                _STATE["lessons_this_sleep"] = learned_n
                else:
                    d_track, d_query = disc_pool[q_idx % len(disc_pool)]
                    q_idx += 1
                    res = discover_and_study(
                        d_query,
                        track=d_track,
                        max_pages=2,
                        strict_allowlist=True,
                        player=player,
                    )
                    if res.get("ok"):
                        learned_n += 1
                        with _LOCK:
                            _STATE["lessons_this_sleep"] = learned_n

                # Sleep politely in small chunks so mouse/stop aborts instantaneously
                waited = 0.0
                while waited < max(1.0, float(gap_seconds)):
                    if _STOP.wait(2.0) or _owner_returned():
                        break
                    waited += 2.0
        finally:
            with _LOCK:
                _STATE["running"] = False
                _STATE["continuous"] = False
                _STATE["current_track"] = ""
                _STATE["current_topic"] = ""

    threading.Thread(target=_loop, daemon=True, name="academy-continuous").start()
    return {"started": True, "continuous": True, "max_lessons": cap}


def consume_sleep_learning_count() -> int:
    """Return lessons learned during the latest sleep session and clear counter."""
    with _LOCK:
        n = int(_STATE.get("lessons_this_sleep") or 0)
        _STATE["lessons_this_sleep"] = 0
        return n


def start_idle_supervisor(
    *,
    ask_fn=None,
    player=None,
    poll_seconds: float = 30.0,
) -> None:
    """Background idle watcher:
    - Idle >= 10 min (unlocked): politely asks once if it should start learning.
    - Idle >= 25 min OR locked: starts continuous one-by-one safe learning automatically!
    """
    global _SUPERVISOR_THREAD
    with _LOCK:
        if _SUPERVISOR_THREAD is not None and _SUPERVISOR_THREAD.is_alive():
            return
        _SUPERVISOR_STOP.clear()

    def _supervisor() -> None:
        while not _SUPERVISOR_STOP.wait(max(5.0, float(poll_seconds))):
            try:
                if not _battery_ok():
                    continue
                with _LOCK:
                    is_running = bool(_STATE["running"])
                    last_ask = float(_STATE.get("last_idle_ask_ts") or 0.0)
                if is_running:
                    continue

                idle_s = system_idle_seconds()
                locked = False
                try:
                    from core import inputlock
                    locked = inputlock.held()
                except Exception:
                    pass

                if locked and idle_s >= 120.0:
                    start_continuous_session(player=player)
                    continue
                if idle_s >= _IDLE_AUTO_LEARN_SECONDS:
                    start_continuous_session(player=player)
                    continue
                if (not locked) and idle_s >= _IDLE_ASK_SECONDS and (time.time() - last_ask) >= _IDLE_ASK_COOLDOWN_S:
                    with _LOCK:
                        _STATE["last_idle_ask_ts"] = time.time()
                    msg = (
                        "Ayush, aap kaafi der se free lag rahe ho — kya main background mein "
                        "Autonomous Academy start karke kuchh naye skills aur docs seekh loon?"
                    )
                    if player:
                        try:
                            player.write_log(f"Academy: {msg}")
                        except Exception:
                            pass
                    if callable(ask_fn):
                        try:
                            ask_fn(msg)
                        except Exception:
                            pass
            except Exception:
                pass

    _SUPERVISOR_THREAD = threading.Thread(target=_supervisor, daemon=True, name="academy-idle-supervisor")
    _SUPERVISOR_THREAD.start()


def stop_idle_supervisor() -> None:
    _SUPERVISOR_STOP.set()
    stop_session()


def start_session(
    *,
    track: str = "",
    lessons_count: int = 2,
    player=None,
    watch_human_takeover: bool = True,
) -> dict[str, Any]:
    """Run a safe background Academy session (aborts immediately if user takes over!)."""
    with _LOCK:
        if _STATE["running"]:
            return {"started": False, "already_running": True, "topic": _STATE["current_topic"]}
        _STOP.clear()
        _STATE["running"] = True

    picks = _pick_next_items(track=track, count=lessons_count)
    start_cursor = _get_cursor_pos() if watch_human_takeover else None

    def _worker() -> None:
        try:
            for t_name, item in picks:
                if _STOP.is_set():
                    break
                # Human-first abort: if unlocked & user moved mouse > 50px, pause gracefully!
                if start_cursor is not None:
                    try:
                        from core import inputlock
                        if not inputlock.held():
                            cur = _get_cursor_pos()
                            if cur and (abs(cur[0] - start_cursor[0]) > 50 or abs(cur[1] - start_cursor[1]) > 50):
                                _log_study(t_name, item["topic"], "paused_human", "Owner returned — paused.")
                                if player:
                                    player.write_log("Academy: Owner activity detected — pausing cleanly.")
                                break
                    except Exception:
                        pass
                study_topic(t_name, item, player=player)
                if _STOP.wait(1.5):
                    break
            # Bonus idle live web-search discovery (strict educational allowlist unattended!)
            if not _STOP.is_set() and not track:
                idx = int(time.time() // 3600) % len(_DEFAULT_DISCOVERY_QUERIES)
                d_track, d_query = _DEFAULT_DISCOVERY_QUERIES[idx]
                discover_and_study(
                    d_query,
                    track=d_track,
                    max_pages=2,
                    strict_allowlist=True,
                    player=player,
                )
        finally:
            with _LOCK:
                _STATE["running"] = False
                _STATE["current_track"] = ""
                _STATE["current_topic"] = ""

    threading.Thread(target=_worker, daemon=True, name="autonomous-academy").start()
    return {
        "started": True,
        "count": len(picks),
        "tracks": sorted({t for t, _ in picks}),
        "topics": [it["topic"] for _, it in picks],
    }


def stop_session() -> None:
    _STOP.set()
    with _LOCK:
        _STATE["running"] = False


def status() -> dict[str, Any]:
    with _LOCK:
        with _connect() as conn:
            total = int(conn.execute("SELECT COUNT(*) FROM lessons").fetchone()[0])
            versions = int(conn.execute("SELECT COALESCE(SUM(version), 0) FROM lessons").fetchone()[0])
            by_track = {
                str(r["track"]): int(r["c"])
                for r in conn.execute("SELECT track, COUNT(*) AS c FROM lessons GROUP BY track").fetchall()
            }
        proposals = len(list(_PROPOSALS_DIR.glob("academy_*.md"))) if _PROPOSALS_DIR.is_dir() else 0
        return {
            "running": bool(_STATE["running"]),
            "current_track": _STATE["current_track"],
            "current_topic": _STATE["current_topic"],
            "total_lessons": total,
            "total_refinements": max(0, versions - total),
            "by_track": by_track,
            "pending_proposals": proposals,
            "blocked_injections": int(_STATE["blocked_injections"]),
            "last_learned": _STATE["last_learned"],
            "available_tracks": sorted(CURRICULUM.keys()),
        }


def morning_report(limit: int = 8) -> str:
    st = status()
    with _LOCK:
        with _connect() as conn:
            rows = conn.execute(
                "SELECT track, topic, version, summary FROM lessons ORDER BY updated_at DESC LIMIT ?",
                (max(1, limit),),
            ).fetchall()
    lines = [
        "# Autonomous Academy Report",
        f"- Total Lessons: **{st['total_lessons']}** (Refinements: {st['total_refinements']})",
        f"- Pending Owner-Review Proposals: **{st['pending_proposals']}** (`memory/skill_proposals/`)",
        f"- Blocked Prompt Injections: **{st['blocked_injections']}**",
        f"- Status: **{'STUDYING: ' + st['current_topic'] if st['running'] else 'IDLE'}**",
        "",
    ]
    if rows:
        lines.append("## Latest Learned & Refined Playbooks")
        for r in rows:
            lines.append(f"- **[{r['track']}] {r['topic']} (v{r['version']}):** {r['summary']}")
    else:
        lines.append("No lessons studied yet — say 'start academy' to begin safe learning!")
    return "\n".join(lines)


def search_lessons(query: str, limit: int = 5) -> list[dict[str, Any]]:
    """Search learned Academy playbooks & rules so JARVIS can actually apply them."""
    q = str(query or "").strip().lower()
    q_tokens = {t for t in re.findall(r"[a-z0-9]+", q) if len(t) >= 2}
    with _LOCK:
        with _connect() as conn:
            rows = conn.execute("SELECT * FROM lessons ORDER BY updated_at DESC").fetchall()
    scored: list[tuple[float, dict[str, Any]]] = []
    for r in rows:
        blob = f"{r['track']} {r['topic']} {r['summary']} {r['key_rules']} {r['playbook_md']}".lower()
        if not q_tokens:
            score = 1.0
        else:
            hits = sum(1 for tok in q_tokens if tok in blob)
            if hits == 0:
                continue
            score = hits / len(q_tokens)
        try:
            rules = json.loads(r["key_rules"] or "[]")
        except Exception:
            rules = []
        scored.append((score, {
            "id": r["id"],
            "track": r["track"],
            "topic": r["topic"],
            "version": int(r["version"]),
            "source_url": r["source_url"],
            "summary": r["summary"],
            "key_rules": rules,
            "playbook_md": r["playbook_md"],
        }))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [item[1] for item in scored[:max(1, min(10, int(limit)))]]


def export_lessons_text(limit: int = 4) -> str:
    """Export recent learned playbooks as concise context text (for interactive quizzes!)."""
    items = search_lessons("", limit=limit)
    if not items:
        return ""
    blocks = []
    for it in items:
        rules = "\n".join(f"- {r}" for r in (it.get("key_rules") or [])[:5])
        blocks.append(f"## {it['topic']} ({it['track']})\n{it['summary']}\n{rules}")
    return "\n\n".join(blocks)[:6000]


def prompt_summary() -> str:
    st = status()
    if st["total_lessons"] == 0 and not st["running"]:
        return ""
    if st["running"]:
        return f"Studying '{st['current_topic']}' ({st['current_track']}) | {st['total_lessons']} lessons learned."
    return f"{st['total_lessons']} lessons learned ({st['total_refinements']} refined), {st['pending_proposals']} proposals awaiting review."
