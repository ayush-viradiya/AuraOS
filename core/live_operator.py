"""Local, side-effect-free recognition for the live voice and document flows.

Partial speech is a replaceable hypothesis. Only feed() commits an utterance.
A launch candidate is never permission to log in, type, save, or publish.
"""
from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Optional


def _normalize(text: str) -> str:
    return " ".join((text or "").translate(str.maketrans("‘’“”", "''\"\"")).split())


# Keep offsets aligned so a name like "Cancel this" remains literal data.
_QUOTED = re.compile(r"""(?<!\w)(?:"[^"]*(?:"|$)|'[^']*(?:'|$))""")
_NEGATIVE = re.compile(
    r"\b(?:\w+n't|do not|dont|havent|never|not|avoid|mat|nahi|nahin|मत|नहीं|नही|how to|whether to)"
    r"(?: (?:please|just|ever|actually|really|want to|say to|have|already|yet|"
    r"(?:make|create|prepare) (?:a |the )?(?:new )?))? *$", re.I,
)
_EXAMPLE = re.compile(
    r"^(?:for example|example|suppose|imagine|how (?:to|can|do|would|should)|what if|"
    r"(?:tell|show|teach) me|explain|if|when|should i|can (?:i|we)|i (?:said|asked|heard)|"
    r"उदाहरण|अगर|मान लो|क्या होगा|जैसे|बताओ|कैसे)(?=\W|$)", re.I
)
_CORRECTION = r"(?:(?:no|wait|nahi|nahin|नहीं)[ ,]+)?(?:actually[, ]+sorry|sorry|actually|i mean|i meant|mera matlab|instead|मेरा मतलब|सॉरी)"


def _mask(text: str) -> str:
    return _QUOTED.sub(lambda m: "~" * len(m.group()), text)


# Closed allowlist. A speculative launch must never use free-form speech as
# an app name or URL. Keep exact targets in sync with the final-turn hints.
_TARGETS = {
    "github": ("open_url", "https://github.com"),
    "youtube": ("open_url", "https://www.youtube.com"),
    "gmail": ("open_url", "https://mail.google.com"),
    "notepad": ("open_app", "Notepad"),
    "vscode": ("open_app", "Visual Studio Code"),
    "chrome": ("open_app", "Google Chrome"),
    "calculator": ("open_app", "Calculator"),
}
_ALIASES = {"git hub": "github", "yt": "youtube", "mail": "gmail", "vs code": "vscode",
            "visual studio code": "vscode", "browser": "chrome", "google chrome": "chrome",
            "calc": "calculator", "you tube": "youtube",
            "गिटहब": "github", "गिट हब": "github", "यूट्यूब": "youtube", "जीमेल": "gmail",
            "नोटपैड": "notepad", "वीएस कोड": "vscode", "क्रोम": "chrome", "कैलकुलेटर": "calculator"}
_TARGET = "(?:" + "|".join((*_TARGETS, *_ALIASES)) + ")"
_LEAD = re.compile(
    r"^(?:(?:hey )?(?:aura(?: os)?|jarvis|जार्विस|ऑरा)[, ]+)?(?:please |प्लीज़ |कृपया )?"
    r"(?:(?:can|could|would) you (?:please )?)?", re.I
)
_PREFIX_VERB = r"(?:open|launch|start|ओपन|स्टार्ट|लॉन्च)"
_POSTFIX_VERB = r"(?:kholo|khol do|khol dena|open (?:karo|kar do)|खोलो|खोल दो|खोलिए|ओपन कर दो|ओपन करो|चालू करो|चलाओ)"
_OPEN = re.compile(
    rf"(?:{_PREFIX_VERB} (?P<app>{_TARGET})|(?P<hindi>{_TARGET}) {_POSTFIX_VERB})"
    r"(?=$|[.!?।](?: |$)|[,;]| (?:and|then|sign in|log in|to|for|now|please|aur|phir|एंड|और|फिर|उसमें)(?=\W|$))", re.I,
)
_MD = re.compile(r"(?:make|create|write) (?:a |an )?(?:\.?md|markdown|mark down) file\b", re.I)
_ABORT_LEAD = re.compile(
    r"\b(?:don't|dont|do not|never|not|no|mat|nahi|nahin|cancel|wait|stop|or|if|unless|"
    r"hold on|pause|instead|actually|sorry|i mean|i meant|mera matlab|example|when|"
    r"नहीं|नही|मत|या|अगर|रुको|सॉरी|मेरा मतलब|उदाहरण|जब|मोबाइल|फ़ोन|फोन|एंड्रॉइड)(?=\W|$)", re.I
)


def _action(key: str) -> dict[str, Any]:
    kind, target = _TARGETS[_ALIASES.get(key.lower(), key.lower())]
    return {"kind": kind, "target": target, "safe_reversible": True}


def unfinished_open(text):
    """Which destinations are still possible given a clipped provider prefix?"""
    value = _LEAD.sub("", _normalize(text), count=1).casefold()
    if not value or value in {"op", "ope", "open", "jarvis", "hey jarvis", "aura", "please"}:
        return set()
    if not value.startswith("open "):
        return None
    tail = value[5:]
    possible = {_action(key)["target"] for key in (*_TARGETS, *_ALIASES)
                if key.startswith(tail) and key != tail and key not in {"mail", "browser"}}
    return possible or None


def join_open_fragment(previous, chunk):
    """Recover split app tokens without guessing spacing in names or dictated text."""
    lead = _LEAD.sub("", previous, count=1).casefold()
    if not lead or lead == "open" or not ("open".startswith(lead) or lead.startswith("open ")):
        return None
    joined = lead + chunk.casefold()
    for name in (*_TARGETS, *_ALIASES):
        phrase = "open " + name
        if phrase.startswith(lead) and (phrase.startswith(joined) or
                (joined.startswith(phrase) and joined[len(phrase):][:1] in " ,.!?")):
            return previous + chunk
    return None


def open_objection(text):
    """Keep model-requested opens consistent with explicit opt-outs and questions."""
    value = _LEAD.sub("", _normalize(text), count=1)
    if _EXAMPLE.match(value) and re.search(rf"\b{_PREFIX_VERB}\b", value, re.I):
        return "The user mentioned opening in an example or question. Answer without opening."
    if re.match(rf"(?:do not|don't|dont|never|avoid|mat) {_PREFIX_VERB}\b", value, re.I):
        return "The user explicitly declined an open."
    if re.fullmatch(rf"{_PREFIX_VERB} {_TARGET} (?:or|ya|या) {_TARGET}[.!?।]*", value, re.I):
        return "Which of the two destinations should I open?"
    if re.match(rf"{_PREFIX_VERB} {_TARGET} (?:on (?:my )?(?:phone|android)|phone par)\b", value, re.I):
        return "The user requested another device. Do not open it on this desktop."
    return ""


_GLOBAL_CANCEL = re.compile(
    r"\b(?:never mind|nevermind|cancel(?: it| this| everything| that| the task)?|abort|ruk jao|"
    r"stop|pause|hold on|रुक जाओ|रोको|रद्द करो|कैंसल करो|रहने दो|"
    r"(?:मत|नहीं|नही|nahi|nahin|mat) (?:खोलो|खोलना|खोल|ओपन|चलाओ|kholo|kholna)|"
    rf"(?:don't|dont|do not|never|not|{_CORRECTION}|मेरा मतलब|नहीं|सॉरी)[, ]+{_PREFIX_VERB}|"
    rf"(?:{_CORRECTION}|नहीं|नही|सॉरी|मेरा मतलब)[, ]+{_TARGET} {_POSTFIX_VERB})(?=\W|$)",
    re.I,
)
_NEXT_CLAUSE = re.compile(
    r"(?:[,;]\s*|\s+(?:and|then|aur|phir|और|फिर|एंड)\s+)(?:sign in|log in|(?:make|create|prepare) a\b|"
    r"upload\b|push\b|publish\b|build\b|write\b|draft\b|(?:उसमें )?(?:साइन इन|लॉग इन|अपलोड))",
    re.I,
)


def launch_prefix(text: str) -> Optional[dict[str, Any]]:
    """Suggest one explicit leading open only. No implied opens for document work."""
    s = _LEAD.sub("", _normalize(text), count=1)
    command = _OPEN.match(s)
    if not command:
        return None
    masked = _mask(s)
    if _GLOBAL_CANCEL.search(masked):
        return None
    # Corrections inside a later repo/folder/task clause must not cancel an
    # already-clear opening command (e.g. "Open GitHub, make a repo 'A' no sorry 'B'").
    tail_match = _NEXT_CLAUSE.search(masked, command.end())
    launch_zone = masked[:tail_match.start()] if tail_match else masked
    if _ABORT_LEAD.search(launch_zone):
        return None
    target = command["app"] or command["hindi"]
    if target.lower() in {"mail", "browser"} or re.search(r"\b(?:on|at|using) (?:my )?(?:phone|android)\b", launch_zone, re.I):
        return None
    return _action(target)


def detect_early_start(text: str) -> list[dict[str, Any]]:
    """Recognize setup hints in a completed command, including its document intent.

    Use launch_prefix for speculation. A document hint must wait for screen capture.
    """
    s = _LEAD.sub("", _normalize(text), count=1)
    lead = _OPEN.match(s)
    if not lead and not _MD.match(s):
        return []
    masked = _mask(s)
    # A later change to a repo name or upload folder does not retract "open
    # GitHub". A correction to the launch itself does.
    if _GLOBAL_CANCEL.search(masked):
        return []
    if lead and not launch_prefix(s):
        return []
    found = []
    for clause in re.split(r"(?:[,;]\s*| (?:and|then|aur|phir) )(?:also )?", masked, flags=re.I):
        if _ABORT_LEAD.search(clause):
            continue
        match = _OPEN.match(clause)
        if match:
            act = _action(match["app"] or match["hindi"])
        elif _MD.match(clause):
            act = _action("notepad")
        else:
            continue
        if act not in found:
            found.append(act)
    return found


# A correction is a constraint on an existing open request. These additional
# destinations never participate in speculative launch_prefix matches.
_FINAL_ONLY = {"firefox": "Firefox", "mozilla firefox": "Firefox", "फ़ायरफ़ॉक्स": "Firefox",
               "फायरफॉक्स": "Firefox", "edge": "Microsoft Edge", "microsoft edge": "Microsoft Edge"}
_SITES_BY_URL = {target for kind, target in _TARGETS.values() if kind == "open_url"}
_FOLLOWUP = re.compile(
    rf"^(?:{_CORRECTION}|make that|nahin?(?:[, ]+(?:sorry|mera matlab))?|"
    r"नहीं?(?:[, ]+(?:सॉरी|मेरा मतलब))?|मेरा मतलब|सॉरी)[, :–—-]+(?:please |कृपया )?",
    re.I,
)


def _destination(value: str) -> str:
    """Map one exact known target to its display name or fixed site URL."""
    name = _LEAD.sub("", _normalize(value), count=1).casefold().rstrip(".!। ")
    if name.rstrip("/") in _SITES_BY_URL:
        return name.rstrip("/")
    name = re.sub(rf"^{_PREFIX_VERB} ", "", name)
    name = re.sub(rf" {_POSTFIX_VERB}$", "", name)
    if name in ("mail", "browser"):
        return ""
    key = _ALIASES.get(name, name)
    return _TARGETS[key][1] if key in _TARGETS else _FINAL_ONLY.get(key, "")


def open_choices(text):
    """Two explicit alternatives, never two requested launches."""
    value = _LEAD.sub("", _normalize(text), count=1).rstrip(".!?। ")
    pair = rf"({_TARGET}) (?:or|ya|या) ({_TARGET})"
    match = (re.fullmatch(rf"{_PREFIX_VERB} {pair}", value, re.I)
             or re.fullmatch(rf"{pair} {_POSTFIX_VERB}", value, re.I))
    if not match:
        return ()
    targets = tuple(_destination(word) for word in match.groups())
    return targets if all(targets) and targets[0] != targets[1] else ()


def selected_destination(text, choices):
    """A spoken name is an answer only if it matches a displayed choice."""
    target = _destination(text)
    return choices.index(target) + 1 if target and target in choices else None


def corrected_open(text: str, previous: str) -> str:
    """Resolve one explicit follow-up against a known, different previous destination."""
    prior = _destination(previous)
    if not prior:
        return ""
    value = _LEAD.sub("", _normalize(text), count=1)
    marker = _FOLLOWUP.match(value)
    if not marker:
        return ""
    tail = re.sub(r" instead(?=[.!।]*$)", "", value[marker.end():], flags=re.I)
    target = _destination(tail)
    return target if target != prior else ""


def inline_open_change(text: str) -> tuple[str, str]:
    """A single opening clause followed by a single corrected destination."""
    value = _LEAD.sub("", _normalize(text), count=1)
    for split in re.finditer(r"[,;—– ]+", value):
        original = value[:split.start()]
        if len(original) > 60:
            break
        if not _OPEN.fullmatch(original):
            continue
        new = corrected_open(value[split.end():], original)
        if new:
            return _destination(original), new
    return "", ""


@dataclass(frozen=True)
class Amendment:
    kind: str  # set_param | exclude_item | include_item | prepend_section | remove_section | control
    key: str = ""
    value: Any = None
    replaced: str = ""
    raw: str = ""


# Values are either masked quoted names or a few unquoted name tokens. Bound
# their lengths and stop at action words, even for transcripts with no commas.
_STOP = rf"(?:{_CORRECTION}|not|no|and|or|but|in|from|folder|to|aur|then|phir|upload|use|make|save|cancel|pause|stop|public|private|repo|repository|wait|keep|don't|do not|change|instead)"
_WORD = rf"(?!{_STOP}\b)[\w-]+(?:\.[\w-]+)*"
_NAME = rf"(?:~+|{_WORD}(?: {_WORD}){{0,5}})"
_REPO = r"(?:repo(?:sitory)? (?:named|called|name(?: is| to)?)|(?:name|rename) (?:the |this )?repo(?:sitory)?(?: to)?|change (?:its|the repo(?:sitory)?(?:'s)?) name to|rename it to)"
_NAMED = re.compile(
    rf"\b(?:(?P<repo>{_REPO}) |(?P<upload>(?:upload|use) (?:the |my )?(?P<folder>folder )?))(?P<name>{_NAME})"
    r"(?P<suffix> folder\b)?", re.I
)
_CHANGE = re.compile(
    rf"[ ,;.!-]*{_CORRECTION}[ ,:-]+(?!{_PREFIX_VERB} )"
    rf"(?:(?:let's |let us )?(?:call|name) it |use (?:the |my )?)?(?P<name>{_NAME})(?: folder\b)?", re.I,
)
_VISIBILITY = re.compile(
    r"\b(?:(?:make|keep|set|change) (?:it |the repo(?:sitory)? |(?:the )?visibility (?:to )?)?"
    r"|(?:actually|instead|i mean|no sorry) )(?P<value>public|private)\b"
    r"|\b(?P<direct>public|private) it\b", re.I
)
_SAVE = re.compile(
    r"\b(?P<negative>do not |don't |dont |never |not )?save(?: (?:this|the) (?:file|draft)| it)?"
    r"(?=$|[,.!?;]| (?:and|now|please|yet|for now|for me)\b)", re.I,
)
_CONTROL = re.compile(
    r"\b(?:(?P<cancel>(?:cancel|abort|stop) (?:it|everything|this(?: task| draft)?|the (?:task|draft)|task))"
    r"|(?P<pause>pause (?:it|this|the task|task)|hold on|ruk jao)"
    r"|(?P<resume>resume (?:it|this|the task|task)|continue (?:it|now)|chalu karo))"
    r"(?=$|[,.!?;]| (?:and|now|please|for now|while|until|aur)\b)", re.I,
)
_SUGGEST = re.compile(
    r"\b(?P<verb>add|put|write|include|prepend|remove|delete|drop|omit|exclude|skip) "
    r"(?:(?:the|a|some|your|my|few|own|helpful|smart|useful|top|\d+) ){0,4}suggestions?\b", re.I
)
_ORDINAL_MAP = {
    "first": 1, "one": 1, "pehla": 1, "pehli": 1,
    "second": 2, "two": 2, "dusra": 2, "doosra": 2,
    "third": 3, "three": 3, "teesra": 3,
    "fourth": 4, "four": 4, "fifth": 5, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10, "last": -1,
}
_ORD = rf"(?:{'|'.join(_ORDINAL_MAP)}|#?\d{{1,4}}(?:st|nd|rd|th)?)\b"
_ORDS = rf"{_ORD}(?:(?:, *(?:and )?| and | aur | और )(?:the |task |टास्क )?{_ORD})*"
_TASK = r"(?:tasks?|items?)"
_EDIT = re.compile(
    rf"\b(?P<verb>do not include|don't include|dont include|skip|remove|exclude|leave out|omit|"
    rf"(?:already )?(?:completed|finished|done with)|restore|put back|include|keep) "
    rf"(?:the |my )?(?:(?P<before>{_ORDS}) {_TASK}\b|{_TASK} (?:number )?(?P<after>{_ORDS}))"
    rf"|\b(?:(?P<subject>{_ORDS}) (?:{_TASK}|टास्क)|(?:{_TASK}|टास्क) (?P<number>{_ORDS})) (?:is (?:already )?(?:done|complete|completed)|"
    rf"hata do|mat (?:likho|dalo)|include mat (?:karna|karo)|skip karo|ho gaya|हटा दो|हो गया)(?=\W|$)", re.I
)
_REVISE_NUMBER = re.compile(rf"[,; ]+{_CORRECTION}[, ]+(?:task )?(?P<number>{_ORD})(?: instead)?(?=[.,!]|$| and | aur )", re.I)


def _named_changes(s: str, masked: str, prior_key: str):
    """Resolve repeated names and inline corrections without treating names as commands."""
    def value(m):
        raw = s[m.start("name"):m.end("name")]
        if raw[0] in "\"'":
            return raw[1:-1].strip() if raw.endswith(raw[0]) else ""
        return raw.strip()

    def corrected(key, start, end, name, previous):
        while (change := _CHANGE.match(masked, end)):
            if key == "repo_name" and re.search(r"\buse ", masked[end:change.start("name")], re.I):
                break
            new = value(change)
            if not new:
                break
            previous, name, end = name, new, change.end()
        return Amendment("set_param", key, name, previous, s[start:end])

    last = {}
    if prior_key in ("repo_name", "folder") and (match := _CHANGE.match(masked)):
        if value(match):
            yield 0, corrected(prior_key, 0, match.end(), value(match), "")
    for match in _NAMED.finditer(masked):
        start = match.start()
        if _NEGATIVE.search(masked[:start]) or not value(match):
            continue
        key = "repo_name" if match["repo"] else "folder"
        if key == "folder" and not (match["folder"] or match["suffix"]):
            continue
        event = corrected(key, start, match.end(), value(match), last.get(key, ""))
        last[key] = event.value
        yield start, event


def parse_amendments(text: str, *, prior_key: str = "") -> list[Amendment]:
    """Extract requested edits in spoken order. Quoted task data is never a command."""
    s = _normalize(text)
    if not s or _EXAMPLE.match(_LEAD.sub("", s, count=1)):
        return []
    masked = _mask(s)
    events = list(_named_changes(s, masked, prior_key))

    def allowed(pattern):
        for match in pattern.finditer(masked):
            if not _NEGATIVE.search(masked[:match.start()]):
                yield match

    command = _LEAD.sub("", masked, count=1).strip(" .,!?।").lower()
    command = {"रुको": "pause", "रुक जाओ": "pause", "रोको": "stop",
               "रद्द करो": "cancel", "कैंसल करो": "cancel",
               "चालू करो": "resume", "जारी रखो": "resume"}.get(command, command)
    if command in {"pause", "resume", "cancel", "stop", "abort", "continue"}:
        return [Amendment("control", value={"stop": "cancel", "abort": "cancel", "continue": "resume"}.get(command, command), raw=s)]
    for m in allowed(_CONTROL):
        events.append((m.start(), Amendment("control", value=m.lastgroup, raw=m.group())))
    for m in allowed(_VISIBILITY):
        events.append((m.start(), Amendment("set_param", "visibility", (m["value"] or m["direct"]).lower(), raw=m.group())))
    for m in allowed(_SAVE):
        events.append((m.start(), Amendment("set_param", "save", not m["negative"], raw=m.group())))
    for m in allowed(_EDIT):
        positive = (m["verb"] or "").lower() in ("restore", "put back", "include", "keep")
        ordinals = m["before"] or m["after"] or m["subject"] or m["number"]
        tokens = re.findall(_ORD, ordinals.lower())
        end = m.end()
        while (change := _REVISE_NUMBER.match(masked, end)):
            tokens[-1] = change["number"].lower()
            end = change.end()
        for token in tokens:
            idx = _ORDINAL_MAP.get(token) or int(re.search(r"\d+", token).group())
            if idx:
                events.append((m.start(), Amendment("include_item" if positive else "exclude_item", value=idx, raw=m.group())))
    for m in allowed(_SUGGEST):
        if m["verb"].lower() in ("remove", "delete", "drop", "omit", "exclude", "skip"):
            events.append((m.start(), Amendment("remove_section", "Suggestions", raw=m.group())))
        elif (m["verb"].lower() == "prepend" or re.search(r"\b(?:top|beginning|start|first)\b", masked[m.end():m.end()+100], re.I)
              or re.search(r"\bat the top[, ]+$", masked[:m.start()], re.I)):
            events.append((m.start(), Amendment("prepend_section", "Suggestions", "auto_suggestions", raw=m.group())))

    for m in allowed(re.compile(r"\b(?:sabse |सबसे )?(?:upar|top (?:pe|par)|ऊपर) (?:kuch |कुछ )?"
                                r"(?:suggestions?|सुझाव) (?:bhi |भी )?(?:add kar do|add karo|likh do|लिख दो|जोड़ दो)(?=\W|$)", re.I)):
        events.append((m.start(), Amendment("prepend_section", "Suggestions", "auto_suggestions", raw=m.group())))

    # Only expose the final value for each parameter, including same-turn flips.
    result = []
    for _, event in sorted(events, key=lambda pair: pair[0]):
        if event.kind == "set_param":
            result = [e for e in result if e.kind != "set_param" or e.key != event.key]
        result.append(event)
    return result


class LiveDoc:
    """A Markdown buffer with stable source ordinals, even before items arrive."""

    def __init__(self, title: str = "Remaining Tasks"):
        self._lock = threading.Lock()
        self.title = title
        self._items: list[str] = []
        self._excluded_indices: set[int] = set()
        self._prepended: list[tuple[str, list[str]]] = []
        self.revision = 0

    def _update_items(self, items: list[str], replace: bool) -> None:
        clean = [" ".join(str(item or "").split()) for item in items]
        with self._lock:
            updated = ([] if replace else self._items) + [item for item in clean if item]
            if updated == self._items:
                return
            self._items = updated
            if updated and -1 in self._excluded_indices:
                self._excluded_indices.remove(-1)
                self._excluded_indices.add(len(updated))
            self.revision += 1

    def add_items(self, items: list[str]) -> None:
        self._update_items(items, replace=False)

    def set_items(self, items: list[str]) -> None:
        """Replace partial recognition with the complete list in the same source order."""
        self._update_items(items, replace=True)

    def _set_excluded(self, number: int, exclude: bool) -> Optional[str]:
        with self._lock:
            idx = len(self._items) if number == -1 and self._items else number
            if idx != -1 and idx <= 0:
                return None
            if (idx in self._excluded_indices) != exclude:
                if exclude:
                    self._excluded_indices.add(idx)
                else:
                    self._excluded_indices.discard(idx)
                self.revision += 1
            return self._items[idx-1] if 1 <= idx <= len(self._items) else None

    def exclude_index(self, one_based_index: int) -> Optional[str]:
        return self._set_excluded(one_based_index, True)

    def include_index(self, one_based_index: int) -> Optional[str]:
        return self._set_excluded(one_based_index, False)

    def _active(self) -> list[str]:
        return [text for i, text in enumerate(self._items, 1) if i not in self._excluded_indices]

    def active_items(self) -> list[str]:
        with self._lock:
            return self._active()

    def prepend_section(self, heading: str, bullets: list[str]) -> None:
        with self._lock:
            updated = [(h, b) for h, b in self._prepended if h.lower() != heading.strip().lower()]
            if bullets:
                updated.insert(0, (heading.strip(), [str(x).strip() for x in bullets if str(x).strip()]))
            if updated != self._prepended:
                self._prepended = updated
                self.revision += 1

    def render(self) -> str:
        with self._lock:
            lines = [f"# {self.title}", ""]
            for heading, bullets in self._prepended:
                lines.extend([f"## {heading}", "", *(f"- {b}" for b in bullets), ""])
            lines.extend(["## Tasks", ""])
            active = self._active()
            lines.extend(f"{i}. [ ] {text}" for i, text in enumerate(active, 1))
            if not active:
                lines.append("_No remaining tasks._")
            return "\n".join(lines).strip() + "\n"


@dataclass
class LiveTaskState:
    """One in-memory task. Committed edits are serialized. Partial edits are disposable."""

    goal: str = ""
    params: dict[str, Any] = field(default_factory=dict)
    status: str = "idle"
    early_actions: list[dict[str, Any]] = field(default_factory=list)
    history: list[dict[str, Any]] = field(default_factory=list)
    doc: LiveDoc = field(default_factory=LiveDoc)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _prior_key: str = field(default="", init=False, repr=False)

    def preview(self, transcript: str) -> dict[str, Any]:
        """Inspect one cumulative ASR hypothesis. Revisions cannot leak into committed state."""
        return self._process(transcript, None, commit=False)

    def feed(self, utterance: str, suggestions: Optional[list[str]] = None) -> dict[str, Any]:
        """Commit one finalized utterance, returning only newly observed setup hints."""
        return self._process(utterance, suggestions, commit=True)

    def _process(self, text: str, suggestions: Optional[list[str]], *, commit: bool) -> dict[str, Any]:
        with self._lock:
            status = self.status
            params = dict(self.params)
            applied = []
            if status in ("cancelled", "done"):
                return {"status": status, "applied": [], "params": params, "early_actions": []}

            if commit:
                early = detect_early_start(text)
            else:
                candidate = launch_prefix(text)
                early = [candidate] if candidate else []
            early = [a for a in early if a not in self.early_actions]
            amendments = parse_amendments(text, prior_key=self._prior_key)
            if status == "idle" and (early or amendments):
                status = "running"
            for am in amendments:
                if am.kind == "control":
                    if am.value == "pause":
                        status = "paused"
                    elif am.value == "resume" and status == "paused":
                        status = "running"
                    elif am.value == "cancel":
                        status = "cancelled"
                    applied.append(f"control:{am.value}")

            if status != "running":
                early = []
            applied.extend(f"early:{act['kind']}({act['target']})" for act in early)
            prior_key = ""
            for am in amendments:
                if status == "cancelled":
                    break
                if am.kind == "set_param":
                    old = params.get(am.key)
                    params[am.key] = am.value
                    if am.key in ("repo_name", "folder"):
                        prior_key = am.key
                    if old == am.value:
                        continue
                    if am.replaced or old is not None:
                        applied.append(f"override:{am.key}={am.value} (was {am.replaced or old})")
                    else:
                        applied.append(f"set:{am.key}={am.value}")
                elif am.kind in ("exclude_item", "include_item"):
                    if commit:
                        method = self.doc.exclude_index if am.kind == "exclude_item" else self.doc.include_index
                        method(am.value)
                    applied.append(f"{am.kind.split('_')[0]}:#{am.value}")
                elif am.kind in ("prepend_section", "remove_section"):
                    if commit:
                        bullets = suggestions or ["Prioritize the highest-impact remaining task first.",
                                                  "Verify each step before marking complete."]
                        self.doc.prepend_section(am.key, bullets if am.kind == "prepend_section" else [])
                    applied.append(f"{am.kind.split('_')[0]}:{am.key}")

            if commit:
                if not self.goal:
                    self.goal = text.strip()
                self.status = status
                self.params = dict(params)
                self._prior_key = prior_key
                self.early_actions.extend(dict(a) for a in early)
                self.history.append({"at": time.time(), "utterance": text, "applied": list(applied)})
            return {"status": status, "applied": applied, "params": params, "early_actions": early}
