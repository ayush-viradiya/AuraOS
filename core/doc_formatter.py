"""
core/doc_formatter.py — Professional Writing, Listing & Arranging Engine for Aura OS.

Transforms raw tool outputs (Android package IDs like `com.facebook.katana`,
`status=done ...` strings, unformatted lists) into crisp, categorized,
human-readable, publication-ready Markdown documents ready for PDF export.
"""
from __future__ import annotations

import ast
import re
from datetime import datetime
from typing import Iterable

_KNOWN_APP_NAMES = {
    "com.whatsapp": ("WhatsApp", "Social & Messaging"),
    "com.whatsapp.w4b": ("WhatsApp Business", "Social & Messaging"),
    "com.instagram.android": ("Instagram", "Social & Messaging"),
    "com.facebook.katana": ("Facebook", "Social & Messaging"),
    "com.facebook.adsmanager": ("Meta Ads Manager", "Social & Messaging"),
    "org.telegram.messenger": ("Telegram", "Social & Messaging"),
    "com.snapchat.android": ("Snapchat", "Social & Messaging"),
    "com.twitter.android": ("X (Twitter)", "Social & Messaging"),
    "com.linkedin.android": ("LinkedIn", "Social & Messaging"),
    "com.phonepe.app": ("PhonePe", "Finance & Shopping"),
    "net.one97.paytm": ("Paytm", "Finance & Shopping"),
    "com.picsart.studio": ("PicsArt", "Design & Creative"),
    "in.startv.hotstar": ("JioHotstar", "Media & Entertainment"),
    "com.mxtech.videoplayer.ad": ("MX Player", "Media & Entertainment"),
    "com.microsoft.office.excel": ("Microsoft Excel", "AI & Productivity"),
    "notion.id": ("Notion", "AI & Productivity"),
    "com.instagram.basel": ("Instagram Edits", "Design & Creative"),
    "com.rapido.passenger": ("Rapido", "Travel & Transport"),
    "in.redbus.android": ("redBus", "Travel & Transport"),
    "com.ubercab": ("Uber", "Travel & Transport"),
    "com.zeptoconsumerapp": ("Zepto", "Finance & Shopping"),
    "com.google.android.youtube": ("YouTube", "Media & Entertainment"),
    "com.google.android.apps.youtube.music": ("YouTube Music", "Media & Entertainment"),
    "com.google.android.apps.youtube.creator": ("YouTube Studio", "Media & Entertainment"),
    "com.spotify.music": ("Spotify", "Media & Entertainment"),
    "com.netflix.mediaclient": ("Netflix", "Media & Entertainment"),
    "com.adobe.spark.post": ("Adobe Express", "Design & Creative"),
    "com.alightcreative.motioo": ("Alight Motion", "Design & Creative"),
    "com.canva.editor": ("Canva", "Design & Creative"),
    "com.anthropic.claude": ("Claude AI", "AI & Productivity"),
    "com.openai.chatgpt": ("ChatGPT", "AI & Productivity"),
    "com.google.android.apps.labs.whisk": ("Google Whisk AI", "AI & Productivity"),
    "com.google.android.apps.docs": ("Google Drive / Docs", "AI & Productivity"),
    "com.google.android.apps.docs.editors.docs": ("Google Docs", "AI & Productivity"),
    "com.google.android.apps.docs.editors.sheets": ("Google Sheets", "AI & Productivity"),
    "com.google.android.apps.translate": ("Google Translate", "AI & Productivity"),
    "cn.wps.moffice_eng": ("WPS Office", "AI & Productivity"),
    "com.cambyte.okenscan": ("Oken Scanner", "AI & Productivity"),
    "com.coloros.note": ("Notes", "AI & Productivity"),
    "andes.oplus.documentsreader": ("Documents Reader", "AI & Productivity"),
    "com.fampay.in": ("FamPay", "Finance & Shopping"),
    "com.flipkart.android": ("Flipkart", "Finance & Shopping"),
    "com.grofers.customerapp": ("Blinkit", "Finance & Shopping"),
    "com.app.abhibus": ("AbhiBus", "Travel & Transport"),
    "com.brts.ahmedabad": ("Ahmedabad BRTS", "Travel & Transport"),
    "com.gsrtc.mobileweb": ("GSRTC Bus", "Travel & Transport"),
    "com.brave.browser": ("Brave Browser", "Utilities & System"),
    "ch.protonvpn.android": ("Proton VPN", "Utilities & System"),
    "cn.xender": ("Xender", "Utilities & System"),
    "com.digilocker.android": ("DigiLocker", "Utilities & System"),
    "com.gtuverse.app": ("GTUVerse", "Education"),
    "com.garena.game.ffi": ("Free Fire India", "Games"),
    "com.JindoBlu.TwoPlayerGamesChallenge": ("2 Player Games", "Games"),
    "com.google.android.apps.authenticator2": ("Google Authenticator", "Security & Google"),
    "com.google.android.apps.adm": ("Find My Device", "Security & Google"),
    "com.google.android.contactkeys": ("Google Contact Keys", "Security & Google"),
    "com.google.android.safetycore": ("Google Safety Core", "Security & Google"),
    "com.google.android.verifier": ("Google Verifier", "Security & Google"),
    "com.coloros.backuprestore": ("Clone Phone / Backup", "Utilities & System"),
    "com.coloros.musiclink": ("Music Link", "Media & Entertainment"),
    "com.coloros.onekeylockscreen": ("One-Key Lock Screen", "Utilities & System"),
}

_CATEGORY_RULES = [
    ("AI & Productivity", ("openai", "claude", "anthropic", "gemini", "notion", "docs", "sheet", "office", "wps", "scan", "note", "pdf", "translate")),
    ("Social & Messaging", ("whatsapp", "instagram", "facebook", "telegram", "snapchat", "twitter", "discord", "slack", "chat", "messenger")),
    ("Media & Entertainment", ("youtube", "spotify", "netflix", "music", "video", "hotstar", "prime", "jio", "player", "movie")),
    ("Design & Creative", ("canva", "adobe", "figma", "alight", "lightroom", "photoshop", "capcut", "editor", "photo")),
    ("Finance & Shopping", ("pay", "bank", "upi", "amazon", "flipkart", "myntra", "blinkit", "grofers", "swiggy", "zomato", "shop")),
    ("Travel & Transport", ("bus", "gsrtc", "brts", "uber", "ola", "rapido", "maps", "rail", "irctc", "flight", "travel")),
    ("Games", ("game", "garena", "pubg", "bgmi", "chess", "ludo", "craft", "play")),
    ("Security & Google", ("authenticator", "safetycore", "verifier", "contactkeys", "vpn", "lock", "google.android")),
    ("Education", ("edu", "gtu", "learn", "course", "study", "academy", "school", "college")),
]


def _humanize_package(pkg: str) -> tuple[str, str]:
    p = pkg.strip()
    if p in _KNOWN_APP_NAMES:
        return _KNOWN_APP_NAMES[p]

    low = p.lower()
    category = "Other Apps"
    for cat, kws in _CATEGORY_RULES:
        if any(kw in low for kw in kws):
            category = cat
            break

    # Pick the most descriptive segment instead of generic tails like "app", "android", "main", "in".
    parts = [seg for seg in re.split(r"[._-]+", p) if seg]
    noise = {"com", "org", "net", "in", "io", "app", "apps", "android", "mobile", "main", "client", "customerapp", "mobileweb", "co", "uk"}
    kept = [s for s in parts if s.lower() not in noise]
    if not kept:
        kept = parts[-2:] if len(parts) >= 2 else parts
    # Split camelCase nicely (e.g. TwoPlayerGames -> Two Player Games)
    raw_name = " ".join(kept[-2:] if len(kept) > 2 else kept)
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", raw_name).strip()
    pretty = " ".join(w.capitalize() if not w.isupper() else w for w in spaced.split())
    return (pretty or p), category


def _extract_package_list(raw_text: str) -> list[str]:
    # Case 1: `apps="[...]"` inside outcome string.
    m = re.search(r'apps="(\[.*?\])"', raw_text, re.DOTALL)
    if m:
        try:
            vals = ast.literal_eval(m.group(1))
            if isinstance(vals, list):
                return [str(v).strip() for v in vals if str(v).strip()]
        except Exception:
            pass
    # Case 2: plain list of package names (one per line or comma-separated).
    hits = re.findall(r"\b(?:[a-zA-Z0-9_]+\.){2,}[a-zA-Z0-9_]+\b", raw_text)
    if len(hits) >= 4:
        seen = set()
        uniq = []
        for h in hits:
            if h not in seen:
                seen.add(h)
                uniq.append(h)
        return uniq
    return []


def format_android_apps_markdown(pkgs: Iterable[str], title: str = "Installed Mobile Applications") -> str:
    """Arrange Android package IDs into a polished, categorized Markdown report."""
    grouped: dict[str, list[tuple[str, str]]] = {}
    unique_pkgs = list(dict.fromkeys(str(p).strip() for p in pkgs if str(p).strip()))
    for pkg in unique_pkgs:
        name, cat = _humanize_package(pkg)
        grouped.setdefault(cat, []).append((name, pkg))

    order = [
        "Social & Messaging",
        "AI & Productivity",
        "Media & Entertainment",
        "Design & Creative",
        "Finance & Shopping",
        "Travel & Transport",
        "Education",
        "Games",
        "Security & Google",
        "Utilities & System",
        "Other Apps",
    ]
    cats = [c for c in order if c in grouped] + [c for c in sorted(grouped) if c not in order]
    now_str = datetime.now().strftime("%d %B %Y, %I:%M %p")

    lines = [
        f"# {title}",
        "",
        f"**Prepared by:** Aura OS  ",
        f"**Generated:** {now_str}  ",
        f"**Total Apps Listed:** {len(unique_pkgs)}  ",
        f"**Categories:** {len(cats)}",
        "",
        "---",
        "",
        "## Quick Overview",
        "",
        "| Category | Count |",
        "| :--- | ---: |",
    ]
    for cat in cats:
        lines.append(f"| {cat} | {len(grouped[cat])} |")

    lines.extend(["", "---", ""])

    for cat in cats:
        items = sorted(grouped[cat], key=lambda x: x[0].lower())
        lines.append(f"## {cat} ({len(items)})")
        lines.append("")
        lines.append("| # | Application | Package ID |")
        lines.append("| ---: | :--- | :--- |")
        for idx, (name, pkg) in enumerate(items, 1):
            lines.append(f"| {idx} | **{name}** | `{pkg}` |")
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def prettify_document(content: str, title: str = "", goal: str = "") -> str:
    """Automatically upgrade raw tool/package output into clean, luxury Markdown."""
    raw = str(content or "").strip()
    if not raw:
        return ""
    pkgs = _extract_package_list(raw)
    if pkgs and ("status=done" in raw or "com." in raw):
        stem = re.sub(r"\.(md|txt|pdf)$", "", (title or "").strip(), flags=re.I)
        doc_title = stem.replace("_", " ").strip().title() if stem else "Installed Mobile Applications"
        if not doc_title or doc_title.lower() == "mobile apps":
            doc_title = "Installed Mobile Applications"

        # Smart category filtering when the user specifically asks for social media apps, games, etc.
        hint = f"{title} {goal}".lower()
        want_cat = ""
        if "social" in hint:
            want_cat = "Social & Messaging"
            doc_title = "Social Media Applications"
        elif "game" in hint:
            want_cat = "Games"
            doc_title = "Installed Games"
        elif "finance" in hint or "payment" in hint or "upi" in hint:
            want_cat = "Finance & Shopping"
            doc_title = "Finance & Shopping Applications"

        if want_cat:
            filtered = [p for p in pkgs if _humanize_package(p)[1] == want_cat]
            if filtered:
                return format_android_apps_markdown(filtered, title=doc_title)
        return format_android_apps_markdown(pkgs, title=doc_title)
    return raw
