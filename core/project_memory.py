"""Read-only local project recall. Links describe co-occurrence, never causation."""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from core import hybrid_memory, mission_control


# Small, inspectable vocabulary. Also learn unambiguous acronyms from the
# selected sources, e.g. "Lunar Navigation System (LNS)".
_GROUPS = (
    ("phone", "phones", "smartphone", "mobile", "handset"),
    ("computer", "pc", "laptop"),
    ("mic", "microphone"), ("speech", "voice"), ("sound", "audio"),
    ("bug", "bugs", "defect", "error", "errors"),
    ("fix", "fixed", "repair", "repaired"), ("deadline", "due"),
    ("battery", "batteries"), ("quiz", "quizzes"), ("exam", "exams"),
    ("website", "webpage"), ("image", "images", "photo", "photos"),
    ("notification", "notifications", "alert", "alerts"), ("document", "documents"),
    ("connect", "connected", "connection", "connectivity"),
    ("sync", "syncing", "synchronization", "synchronisation"),
    ("interface", "ui"), ("configuration", "config"),
)
_CANON = {word: group[0] for group in _GROUPS for word in group}
_GENERIC = hybrid_memory._FILLER | set(
    "project projects update updates latest recent recap timeline history information "
    "related connections about please show work working has had will should this these "
    "they them using use used new also all some only been here their would could just "
    "our your its more than into then have can need want now notes report reports".split()
)
_ACRONYM = re.compile(r"\b((?:[A-Z][\w-]*[ ]+){1,5}[A-Z][\w-]*)\s*\(([A-Z]{2,6})\)")
_WORDS = re.compile(r"[^\W_]+")


def _words(text):
    text = re.sub(r"\bauraos\b", "aura os", text.casefold())
    return [w for w in _WORDS.findall(text) if w not in _GENERIC]


def _date(value):
    try:
        if isinstance(value, (float, int)):
            moment = datetime.fromtimestamp(value)
        else:
            moment = datetime.fromisoformat(str(value))
            if moment.tzinfo:
                moment = moment.astimezone().replace(tzinfo=None)
            if len(str(value)) == 10:
                return moment.date().isoformat()
        return moment.isoformat(timespec="seconds")
    except (ValueError, OSError, OverflowError, TypeError):
        return ""


@dataclass(frozen=True)
class Record:
    source: str
    title: str
    text: str
    date: str
    role: str = ""

    def evidence(self):
        return {"source": self.source, "title": self.title[:100], "date": self.date or "unknown"}

    def content(self):
        return self.text if self.source == "chat" else f"{self.title} {self.text}"


def _records(source, include_missions=True):
    if source not in ("", "long_term", "chat", "report", "mission"):
        raise ValueError("Use saved facts, chat, report or mission for project recall.")
    report_dates = {}
    if source != "mission":
        for kind, title, body, meta in hybrid_memory.project_rows():
            if source and source != kind:
                continue
            if kind == "long_term":
                yield Record(kind, title, body, _date(meta.partition("|")[2]))
            elif kind == "chat":
                role, _, date = title.partition(" ")
                yield Record(kind, role, body, _date(date), role)
            elif kind == "report":
                if title not in report_dates:
                    try:
                        report_dates[title] = _date(Path(meta).stat().st_mtime)
                    except OSError:
                        report_dates[title] = ""
                yield Record(kind, title, body, report_dates[title])
    if include_missions and source in ("", "mission"):
        for m in mission_control.recent_records(40):
            # Arguments and execution results may contain private messages or paths.
            yield Record("mission", str(m["id"]), f"{m.get('goal', '')} [{m.get('status')}]",
                         _date(m.get("created_at")))


def _aliases(records):
    candidates = defaultdict(set)
    for record in records:
        for phrase, short in _ACRONYM.findall(record.content()):
            words = phrase.split()[-len(short):]
            if "".join(w[0] for w in words) == short:
                candidates[short.casefold()].add(tuple(w.casefold() for w in words))
    return {k: next(iter(v)) for k, v in candidates.items() if len(v) == 1}


def _concepts(words, aliases):
    return {_CANON.get(w, w) for token in words for w in aliases.get(token, (token,))}


def _excerpt(text, query, size=280):
    if len(text) <= size:
        return text
    match = next((m for m in _WORDS.finditer(text) if _CANON.get(m[0].casefold(), m[0].casefold()) in query), None)
    start = max(0, match.start() - 60) if match else 0
    return ("…" if start else "") + text[start:start + size].strip() + ("…" if start + size < len(text) else "")


def _connections(matches, query, frequency, total):
    # Each distinct record votes once. Multiple chunks of one report count once.
    votes = defaultdict(dict)
    for record, concepts, _ in matches:
        key = (record.source, record.title, record.text.casefold() if record.source == "chat" else "")
        for term in concepts - query:
            if len(term) >= 3 and term.isalpha():
                votes[term].setdefault(key, record.evidence())
    links = []
    for term, evidence in votes.items():
        if len(evidence) >= 2:
            weight = len(evidence) * math.log1p(total / frequency[term])
            links.append((weight, {"term": term, "records": len(evidence),
                                   "evidence": list(evidence.values())[:3]}))
    return [link for _, link in sorted(links, key=lambda p: (-p[0], p[1]["term"]))]


# Match explicit statements, not suggestions or inferred sentiment. A different
# date can be a legitimate update, so these are review candidates only.
_CLAIM = re.compile(
    r"^(?P<subject>[\w -]{1,60}?)\s+(?P<field>deadline|due date|version|owner|status|budget)"
    r"\s*(?:is\s+|[:=]\s*)(?P<value>[^?!;\n]{1,70})$", re.I,
)


def _conflicts(matches, query, aliases):
    claims = defaultdict(dict)
    for record, _, _ in matches:
        if record.source == "mission" or (record.source == "chat" and record.role not in ("you", "user")):
            continue
        text = record.text
        if record.source == "long_term":
            key = record.title.partition(":")[2].replace("_", " ")
            if not _CLAIM.fullmatch(text):
                text = key + (": " if _CLAIM.fullmatch(key + ": value") else " ") + text
        for line in text.splitlines():
            match = _CLAIM.fullmatch(line.strip(" #*-\t."))
            if not match or not query <= _concepts(_words(line), aliases):
                continue
            subject, field, value = (" ".join(s.lower().split()) for s in match.groups())
            if not value or value.startswith(("not ", "maybe ", "possibly ")):
                continue
            subject = subject.removeprefix("project ")
            field = "deadline" if field == "due date" else field
            claims[subject, field].setdefault(value, record.evidence())
    return [{"subject": subject, "field": field, "check": "possible change",
             "values": [{"value": v, **ev} for v, ev in list(values.items())[:4]]}
            for (subject, field), values in claims.items() if len(values) > 1]


def analyze(topic, action="related", source="", limit=6, *, infer=True, include_missions=True):
    """Require full coverage for primary results. Confidence is match strength only."""
    raw = set(_words(topic[:500]))
    if not raw:
        raise ValueError("Use a specific project name or topic.")
    limit = max(1, min(20, int(limit)))
    records = list(_records(source, include_missions))
    aliases = _aliases(records)
    query = _concepts(raw, aliases)
    matches, candidates, seen = [], [], set()
    frequency = Counter()
    for record in records:
        words = set(_words(record.content()))
        concepts = _concepts(words, aliases)
        frequency.update(concepts)
        if not query <= concepts:
            if infer and action == "related":
                candidates.append((record, concepts))
            continue
        key = (record.source, record.title, record.date, record.text.casefold())
        if key in seen:
            continue
        seen.add(key)
        matches.append((record, concepts, raw <= words))
    matches.sort(key=lambda item: item[0].date, reverse=True)
    support = matches
    if action == "conflicts":
        return _conflicts(matches, query, aliases)[:limit]
    if action == "connections":
        return _connections(matches, query, frequency, len(records))[:limit]
    if action == "timeline":
        # Multiple matching passages in one file are one modification event.
        events = {}
        for item in matches:
            record = item[0]
            if record.date:
                key = (record.source, record.title, record.date,
                       record.text if record.source == "chat" else "")
                events.setdefault(key, item)
        matches = list(events.values())[:limit][::-1]
    elif action == "related":
        # Prefer literal evidence and recently dated records. Round-robin
        # sources so a long report cannot crowd out the user's own words.
        matches.sort(key=lambda item: not item[2])
        ranked, used = [], Counter()
        distinct = set()
        for item in matches:
            record, _, direct = item
            identity = (record.source, record.title, record.text.casefold() if record.source == "chat" else "")
            if identity in distinct:
                continue
            distinct.add(identity)
            ranked.append(((not direct, used[record.source]), item))
            used[record.source] += 1
        matches = [item for _, item in sorted(ranked, key=lambda p: p[0])][:limit]
    else:
        raise ValueError("Unknown project memory action")
    results = [
        {**record.evidence(), "snippet": _excerpt(record.text, query),
         "match": "direct" if direct else "alias",
         "confidence": "high" if direct else "medium"}
        for record, _, direct in matches
    ]

    if infer and action == "related" and len(results) < limit and len(matches) >= 2:
        # A second hop uses only terms supported by multiple topic records.
        # Require two shared concepts and rank by inverse document frequency.
        links = _connections(support, query, frequency, len(records))
        weights = {link["term"]: math.log1p(len(records) / frequency[link["term"]])
                   for link in links[:12]}
        neighbors = []
        for record, concepts in candidates:
            shared = concepts & weights.keys()
            if len(shared) < 2:
                continue
            score = sum(weights[t] for t in shared) / math.sqrt(len(concepts))
            neighbors.append((score, record, shared))
        neighbors.sort(key=lambda n: (n[0], n[1].date), reverse=True)
        for _, record, shared in neighbors:
            key = (record.source, record.title, record.text.casefold() if record.source == "chat" else "")
            if key in distinct:
                continue
            distinct.add(key)
            results.append({**record.evidence(), "snippet": _excerpt(record.text, shared),
                            "match": "inferred", "confidence": "low", "via": sorted(shared)[:4]})
            if len(results) >= limit:
                break
    return results


def render(action, records):
    """Readable plain text for the existing HUD content panel."""
    lines = []
    if action == "timeline":
        lines.append("Record dates · report modification dates · mission start times")
    if action == "conflicts":
        lines.append("Possible changes to review. No facts have been edited.")
    if action == "connections":
        lines.append("Shared terms across records. These links show co-occurrence.")
    for item in records:
        if action == "connections":
            titles = ", ".join(f"{e['source']} / {e['title']}" for e in item["evidence"])
            lines.append(f"{item['term']} · {item['records']} records\n{titles}")
        elif action == "conflicts":
            values = [f"  {v['date']} · {v['title']} — {v['value']}" for v in item["values"]]
            lines.append(f"{item['subject']} · {item['field']}\n" + "\n".join(values))
        else:
            reason = item["match"]
            if item.get("via"):
                reason += " via " + ", ".join(item["via"])
            lines.append(f"{item['date']} · {item['source']} / {item['title']} · {reason}\n{item['snippet']}")
    return "\n\n".join(lines)
