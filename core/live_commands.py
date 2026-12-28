"""Narrow local shortcuts for finalized speech. Never save, delete or publish here."""
from __future__ import annotations

import re


_LEAD = re.compile(r"^(?:(?:hey )?(?:aura|jarvis|जार्विस|ऑरा)[, ]+)?(?:please |प्लीज़ )?", re.I)
_NUMBERS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "last": -1,
            "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10,
            "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
            "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_NUMBER = "(?:" + "|".join(_NUMBERS) + r"|[1-9]\d?|100)"
_MOVE = re.compile(
    rf"move (?:the )?(?:task (?P<a>{_NUMBER})|(?P<b>{_NUMBER}) task) "
    rf"to (?:the )?(?:position |slot )?(?P<dest>{_NUMBER})(?: place| position)?", re.I)
_REPLACE = re.compile(rf'(?:replace|rename|change) task ({_NUMBER}) (?:with|to) '
                      r'(?:[“"]([^”"\n]{1,280})[”"]|([\w][^";\n]{0,279}))', re.I)
_SCREEN_HI = re.compile(
    r"^(?:meri |mere |मेरी |मेरे )?(?:current |करंट )?(?:screen|स्क्रीन) "
    r"(?:pe|par|se|dekh kar|dekh ke|dekhkar|पर|से|देखकर|देख कर) "
    r".{0,100}?(?:\btasks?\b|checklist|टास्क|चेकलिस्ट).{0,100}?"
    r"(?:bana do|banao|likh do|padho|scan karo|बना दो|बनाओ|लिख दो|पढ़ो|स्कैन करो)(?=\W|$)", re.I)


def _number(word):
    return _NUMBERS[word.lower()] if word.lower() in _NUMBERS else int(word)


_CHOICES = {
    "first": 1, "one": 1, "pehla": 1, "pehli": 1, "पहला": 1, "पहली": 1,
    "second": 2, "two": 2, "dusra": 2, "doosra": 2, "dusri": 2, "दूसरा": 2, "दूसरी": 2,
    "third": 3, "three": 3, "teesra": 3, "तीसरा": 3, "last": -1, "aakhri": -1,
}


def choice_number(text):
    """Only interpret these answers while a local clarification is outstanding."""
    cmd = _LEAD.sub("", text.strip(), count=1).casefold().rstrip(".!। ")
    match = re.fullmatch(r"(?:(?:choose|select|pick|the|option|number) ){0,2}"
                         r"([^\s]+)(?: one| wala| wali| वाला| वाली)?(?: please)?", cmd)
    if not match:
        return None
    word = match[1]
    return int(word) if re.fullmatch(r"[1-9]\d?", word) else _CHOICES.get(word)


def named_task(text):
    """Match a complete command about one checklist item, never a file or reminder."""
    cmd = _LEAD.sub("", text.strip(), count=1).casefold().rstrip(".!। ")
    for pattern, operation in (
        (r"(?:remove|skip|exclude) (?:the )?(.+?) task", "exclude"),
        (r"(?:remove|skip|exclude) (?:the )?task (?:about|containing) (.+)", "exclude"),
        (r"(?:restore|bring back) (?:the )?(.+?) task", "include"),
        (r"move (?:the )?(.+?) task to (?:the )?(?:top|first)", "first"),
        (r"move (?:the )?(.+?) task to (?:the )?(?:bottom|end|last)", "last"),
        (r"(.+?) (?:wala|wali) task (?:hata do|remove kar do|ho gaya)", "exclude"),
        (r"(.+?) (?:wala|wali) task (?:wapas lao|restore karo)", "include"),
        (r"(.+?) (?:wala|wali) task (?:sabse )?upar (?:karo|kar do)", "first"),
    ):
        match = re.fullmatch(pattern, cmd)
        if not match:
            continue
        key = match[1].strip(' "“”')
        if (not re.fullmatch(r"[\w.+-]+(?: [\w.+-]+){0,6}", key)
                or re.fullmatch(_NUMBER + r"|\d+(?:st|nd|rd|th)", key) or key in _CHOICES
                or re.search(r"\b(?:and|aur|or|except|not|actually|instead|all|every|any|other|same|"
                             r"this|that|task|tasks|nahi|mat|wala|wali|pehla|dusra|teesra)\b", key)):
            return None
        return operation, key
    return None


def draft_edit(text):
    """Pure, complete draft commands only. Free-form edits still go to the model."""
    cmd = _LEAD.sub("", text.strip(), count=1).rstrip(".! ")
    if re.fullmatch(r"undo (?:the |my )?(?:last )?draft (?:edit|change)", cmd, re.I):
        return {"action": "undo"}
    if re.fullmatch(r"(?:show|compare) (?:the |my )?(?:last )?draft (?:edits|changes|diff)", cmd, re.I):
        return {"action": "diff"}
    if re.fullmatch(r"(?:preview|show) (?:the |my )?(?:task )?draft", cmd, re.I):
        return {"action": "preview"}
    match = _MOVE.fullmatch(cmd)
    if match:
        return {"action": "edit", "move": {"from": _number(match["a"] or match["b"]),
                                            "to": _number(match["dest"])}}
    match = _REPLACE.fullmatch(cmd)
    if match:
        if match[3] and re.search(r"\b(?:and then|actually|instead|sorry|cancel|undo|remove|save|restore)\b",
                                  match[3], re.I):
            return None
        return {"action": "edit", "replace": {"number": _number(match[1]), "text": match[2] or match[3]}}
    return None


def draft_source(text):
    """Require an explicit command for tasks AND a source before starting a read."""
    cmd = _LEAD.sub("", text.strip(), count=1).rstrip(".! ")
    if re.fullmatch(r"(?:read|scan) (?:the )?next screen", cmd, re.I):
        return "more"
    if _SCREEN_HI.match(cmd):
        return "screen"
    if not re.match(r"(?:make|create|draft|write|extract|scan|read|scroll)\b", cmd, re.I):
        return ""
    if not re.search(r"\b(?:tasks?|checklist|to-?dos?)\b", cmd, re.I):
        return ""
    if re.search(r"\b(?:scroll|scrolling|read all|scan all)\b", cmd, re.I) and re.search(
            r"\bchrome\b", cmd, re.I):
        return "chrome"
    if re.search(r"\b(?:on|from|read|reading|view|viewing|scan|look at|looking at) (?:my |the )?"
                 r"(?:current |visible )?screen\b", cmd, re.I):
        return "screen"
    return ""
