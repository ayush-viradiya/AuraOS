"""Voice-loop coordination. All mutable turn state belongs to one asyncio loop."""
from __future__ import annotations

import asyncio
import json
from collections import deque
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from core import mission_control, outcome
from core.conversation import correction, user_request
from core.live_commands import choice_number, draft_edit, draft_source, named_task
from core.live_operator import (corrected_open, inline_open_change, join_open_fragment,
                                launch_prefix, open_choices, open_objection, parse_amendments,
                                selected_destination, unfinished_open)
from core.session_progress import Progress, is_progress_query


def mission_command(text):
    commands = {
        "mission roko": "pause", "mission pause karo": "pause", "mission rok do": "pause",
        "mission chalu karo": "continue", "mission resume karo": "continue",
        "mission cancel karo": "cancel", "mission cancel kar do": "cancel",
        "मिशन रोको": "pause", "मिशन चालू करो": "continue", "मिशन रद्द करो": "cancel",
    }
    command = re.sub(r"^(?:(?:hey )?(?:aura|jarvis|जार्विस)[, ]+)?(?:please )?",
                     "", text.casefold().strip()).rstrip("!।. ")
    if command in commands:
        return commands[command]
    match = re.fullmatch(
        r"(?:(?:hey )?(?:aura|jarvis)[, ]+)?(?:please )?"
        r"(pause|stop|cancel|abort|resume|continue) (?:the |my |this )?(?:current |active )?mission"
        r"(?: please)?[.!]*", text.strip(), re.I)
    return match[1].lower() if match else ""


def is_steering(text: str) -> bool:
    if (mission_command(text) or correction(text) or draft_edit(text) or named_task(text)
            or _cancelled_request(text) or inline_open_change(text)[1]):
        return True
    if re.match(r"^(?:मेरा मतलब|नहीं|सॉरी|nahi|nahin)[, ]+", text, re.I):
        return True
    changing = re.match(r"(?:actually|instead|sorry|no|i mean|mera matlab|rename)\b", text, re.I)
    if changing and re.match(r"(?:actually|instead|sorry|no[, ]+sorry|i mean|mera matlab)[, ]+"
                             r"(?:(?:open|launch) )?[\w.-]+(?: [\w.-]+){0,3}[.!]?$", text, re.I):
        return True
    return any(a.kind in {"control", "include_item", "exclude_item", "prepend_section", "remove_section"}
               or a.replaced or (a.key == "save" and a.value is False)
               or (changing and a.key in {"folder", "repo_name", "visibility"})
               for a in parse_amendments(text))


def _capture_requested(action, text):
    # Require a positive local request even if the model proposed a capture.
    text = re.sub(r"""["“][^"”]*(?:["”]|$)|(?<!\w)'[^']*(?:'|$)""", "", text)
    intent = re.sub(r"\b(?:do not|don't|dont|never) (?:include|add|save)\b", "", text.replace("’", "'"), flags=re.I)
    if re.match(r"^(?:example|suppose|imagine|if |what if|how (?:to|do|can)|tell me how|explain|"
                r"say |repeat |write the words|quote )", intent.strip(), re.I):
        return False
    if re.search(r"\b(?:do not|don't|dont|never|without|avoid|cannot|can't|cancel|stop|no|mat|nahi|nahin|"
                 r"नहीं|मत|kaise|कैसे|agar|अगर|example|suppose|how to)(?=\W|$)",
                 intent, re.I):
        return False
    if action == "screen" and draft_source(intent) == "screen":
        return True
    if action == "chrome":
        return (bool(re.search(r"\bchrome\b", text, re.I))
                and bool(re.search(r"\b(?:checklist|tasks?|to-?dos?)\b", text, re.I))
                and bool(re.search(r"\b(?:scroll|scrolling|read all|scan all)\b", text, re.I)))
    return (bool(re.search(r"\b(?:screen|display|monitor|screenshot)\b", text, re.I))
            and bool(re.search(r"\b(?:read|reading|make|create|draft|view|viewing|look|extract|"
                               r"scan|capture|check|dekho|padho)\b", text, re.I)))


def _publication(text):
    return (re.search(r"\b(?:git ?hub|repo|repository)\b", text, re.I)
            and re.search(r"\b(?:upload|publish|push|(?:make|create|prepare|set up) (?:a |the )?(?:new )?repo(?:sitory)?)\b",
                          text, re.I))


def _cancelled_request(text):
    return bool(re.fullmatch(
        r"(?:(?:hey )?(?:aura|jarvis)[, ]+)?(?:please )?"
        r"(?:stop|cancel|abort|never mind|nevermind|hold on|pause|ruk jao|bas karo|रुक जाओ|रुको|बंद करो)"
        r"(?: (?:it|that|everything|this task|the scan|scanning))?[.!।]*",
        text.strip(), re.I))


def merge_chunk(previous, chunk):
    """Handle both text deltas and recognizers that repeat a growing prefix."""
    chunk = chunk.strip()
    if not previous or not chunk:
        return previous or chunk
    before, after = previous.casefold(), chunk.casefold()
    if after.startswith(before) or (len(after) >= 6 and before.startswith(after)):
        return chunk
    if before.endswith(after) and len(after) >= 6:
        return previous
    joined = join_open_fragment(previous, chunk)
    if joined:
        return joined
    # Overlapping deltas like "Open Git" + "GitHub and ..." are common.
    last = before.split()[-1]
    if (len(last) >= 2 and after.startswith(last) and
            (after[len(last):].startswith(" ") or unfinished_open(previous))):
        return previous[:-len(last)] + chunk
    return previous + ("" if chunk[0] in ",.!?" else " ") + chunk


_SITES = {"https://github.com": "github", "https://www.youtube.com": "youtube",
          "https://mail.google.com": "gmail"}
_APPS = {"Notepad": "notepad.exe", "Calculator": "calc.exe",
         "Visual Studio Code": "vscode", "Google Chrome": "chrome"}


def _launch(target):
    """Only fixed destinations. Never type into the foreground window on partial speech."""
    if target in _SITES:
        from core import chrome_bridge
        receipt = chrome_bridge.request("create_tab", url=target, active=True, timeout=2.0)
        if receipt is not None:
            tab = receipt.get("tab") or {}
            if (receipt.get("status") == "done" and receipt.get("verified") is True
                    and str(tab.get("url") or "").rstrip("/") == target and tab.get("active") is True):
                return outcome.done("open_app", target=target, verified=True, evidence="active Chrome tab")
            # A slow or redirected tab can already exist. Never launch a second one.
            return outcome.unverified("open_app", "Could not confirm the active tab. Check Chrome before retrying.")
        import webbrowser
        if not webbrowser.open(target, new=2):
            return outcome.failed("open_app", "Browser did not accept the request.")
    elif target in _APPS and os.name == "nt":
        binary = _APPS[target]
        if binary.endswith(".exe"):
            os.startfile(str(Path(os.environ["SystemRoot"]) / "System32" / binary))
        else:
            from core import installed_apps
            app = installed_apps.find(target)
            if not app or app.name.casefold() != target.casefold() or not installed_apps.launch(app):
                return outcome.failed("open_app", f"{target} is not available for early opening.")
    else:
        return outcome.failed("open_app", "Early opening unavailable for this target.")
    return outcome.started("open_app", target=target, verified=False)


def _same_open(target, name, args):
    if target in _SITES and (name == "open_app" or
                            (name == "browser_control" and args.get("action") in ("go_to", "new_tab"))):
        url = str(args.get("app_name" if name == "open_app" else "url") or "").strip().lower().rstrip("/")
        domain = re.sub(r"^https?://", "", url).removeprefix("www.")
        if domain == target.removeprefix("https://").removeprefix("www."):
            return True
    if name == "open_app":
        value = str(args.get("app_name") or "").strip().casefold().rstrip("/")
        aliases = {"Google Chrome": {"chrome"}, "Visual Studio Code": {"vscode", "vs code"},
                   "Calculator": {"calc"}, "https://github.com": {"git hub", "github.com"}}
        return value in {target.casefold(), _SITES.get(target, target).casefold(), *aliases.get(target, ())}
    if name == "browser_control" and args.get("action") in ("go_to", "new_tab"):
        return target in _SITES and str(args.get("url") or "").rstrip("/") == target
    return False


@dataclass(frozen=True)
class AppChoices:
    targets: tuple[str, str]
    issued_target: str = ""
    issued_job: asyncio.Task | None = None


@dataclass
class Turn:
    text: str = ""
    target: str = ""
    opening: asyncio.Task | None = None
    command_result: str = ""
    review: dict = field(default_factory=dict)
    draft_result: str = ""
    draft_action: str = ""
    discarded_target: str = ""
    corrected_target: str = ""
    provider_partial: bool = False
    candidates: set = field(default_factory=set)
    launch_source: str = ""
    first_audio: float = 0.0
    review_job: asyncio.Task | None = None
    stop_after_open: bool = False
    clarification: str = ""
    selected_open: str = ""
    progress_result: str = ""
    report_job: asyncio.Task | None = None
    named_edit: bool = False


class BargeBuffer:
    """Keep the first syllables while waiting for consecutive echo-guard positives."""
    def __init__(self):
        # EchoGuard requires up to twelve consecutive blocks in a noisy room.
        self.frames = deque(maxlen=12)
        self.positive = 0
        self.triggered = False

    def reset(self):
        self.frames.clear()
        self.positive = 0
        self.triggered = False

    def feed(self, frame, speech, required):
        if self.triggered:
            return ()
        self.frames.append(frame)
        self.positive = self.positive + 1 if speech else 0
        if self.positive < max(2, required):
            return ()
        self.triggered = True
        return tuple(self.frames)[-self.positive:]


class LiveSession:
    """One per connection. The receiver keeps running while the worker awaits tools."""
    def __init__(self, player, *, early=False, barge=False, drafts=True, missions=True, auto_draft=False,
                 auto_review=False, local_reports=False,
                 can_open=lambda: True):
        self.player = player
        self.early = early
        self.barge = barge
        self.drafts = drafts
        self.missions = missions
        self.auto_draft = auto_draft
        self.auto_review = auto_review
        self.local_reports = local_reports
        self.can_open = can_open
        self.turn = Turn()
        self.revision = 0
        self._pending = None
        self._jobs = set()
        self.busy = False
        self.lookup_only = False
        self.cancelled = set()
        self._review = {}
        self._review_until = 0.0
        self._review_key = ""
        self._recent_open = ""
        self._open_until = 0.0
        self._last_hint = ""
        self.progress = Progress()
        self._choice = None
        self._choice_until = 0.0

    @property
    def launch_blocked(self):
        """A passive search can overlap a launch. Desktop actions must retain focus."""
        return self.busy and not self.lookup_only

    def _hint(self, text):
        """Display only recognized intent. Keep private transcript fragments out of the HUD."""
        if text == self._last_hint:
            return
        self._last_hint = text
        show = getattr(self.player, "show_operator_hint", None)
        if callable(show):
            show(text)

    def _spawn(self, coro):
        job = asyncio.create_task(coro)
        self._jobs.add(job)
        job.add_done_callback(self._jobs.discard)
        return job

    def _cancel_pending(self):
        if self._pending:
            self._pending.cancel()
            self._pending = None

    def local_prefix(self, text, source="Windows"):
        """Allow incomplete cloud text to corroborate, never contradict, local speech."""
        if not self.turn.provider_partial and not self.turn.text:
            match = launch_prefix(text)
            if match and (not self.turn.candidates or match["target"] in self.turn.candidates):
                self._preview(text, source)

    def partial(self, text):
        possible = unfinished_open(text)
        if possible is not None and not self.turn.provider_partial:
            self.turn.candidates = possible
            if possible and self.turn.target and self.turn.target not in possible and not self.turn.opening:
                self._cancel_pending()
                self.turn.target = ""
            return
        self.turn.provider_partial = True
        self._preview(text, "stream")

    def _preview(self, text, source):
        if not self.can_open():
            self._cancel_pending()
            self.turn.target = ""
            return
        if self.busy and not self.turn.text and is_steering(text):
            # Suppress older queued actions immediately. Never execute an edit
            # or a command from an unstable fragment.
            self.revision += 1
        if self.drafts and draft_source(text):
            self._hint("Task list · listening for edits")
        elif self.auto_review and _publication(text):
            fields = {e.key: e.value for e in parse_amendments(text) if e.kind == "set_param"}
            # Show progress during dictation without displaying arbitrary dictated values.
            details = ["Repository review"]
            if fields.get("repo_name"):
                details.append("name heard")
            if fields.get("folder"):
                details.append("folder heard")
            if fields.get("visibility"):
                details.append(fields["visibility"])
            self._hint(" · ".join(details))
        if not self.early or self.turn.opening or self.launch_blocked:
            return
        action = launch_prefix(text)
        target = action["target"] if action else ""
        if (isinstance(self._choice, AppChoices) and time.monotonic() < self._choice_until
                and self._choice.issued_job and target == self._choice.issued_target):
            self._cancel_pending()
            return
        if target == self.turn.target:
            return
        self._cancel_pending()
        self.turn.target = target
        self.turn.launch_source = source
        if target in _SITES or (os.name == "nt" and target in _APPS):
            self._hint(f"Listening · open {_SITES.get(target, target)}")
            self._pending = asyncio.get_running_loop().call_later(0.12, self._start, self.turn)
        elif not target:
            self._hint("")

    def _start(self, turn):
        self._pending = None
        if self.turn is turn and not self.launch_blocked and self.can_open() and not turn.opening:
            turn.opening = self._spawn(self._open(turn, turn.target, turn.launch_source or "final"))

    async def _open(self, turn, target, source):
        elapsed = (f" · {round(1000 * (time.monotonic() - turn.first_audio))} ms from voice onset"
                   if turn.first_audio else "")
        self.player.write_log(f"Live Operator · {source} · requesting {target}{elapsed}")
        entry = self.progress.begin("open_app", destination=_SITES.get(target, target))
        try:
            result = await asyncio.to_thread(_launch, target)
        except Exception as exc:
            result = outcome.failed("open_app", type(exc).__name__)
        entry.finish(result)
        self.player.write_log(f"Live Operator · {target} · {result.split()[0]}")
        if self.turn is turn and self.turn.target == target:
            label = {"status=started": "Launch requested", "status=done": "Tab verified",
                     "status=unverified": "Check the tab"}.get(result.split()[0], "Launch unavailable")
            self._hint(f"{label} · {_SITES.get(target, target)}")
        return result

    def interrupt(self, *, answering=False):
        self.revision += 1
        if not answering:
            self._choice = None
        if self.busy:
            from core import aura_pointer
            aura_pointer.abort()
        self.finish()

    def finish(self):
        self._cancel_pending()
        self.turn = Turn()
        self._last_hint = ""

    def close(self):
        self.interrupt()
        for job in tuple(self._jobs):
            job.cancel()

    def speech(self, text):
        """Final STT callback. A follow-up must not reuse a previous open receipt."""
        if self.turn.text:
            self.finish()
        turn = self.commit(text)
        if turn.progress_result:
            return text + "\nLocal session progress:\n" + turn.progress_result
        if turn.clarification:
            return text + "\n" + turn.clarification
        if turn.selected_open:
            return "Open " + turn.selected_open
        result = user_request(text)
        if turn.review:
            result += "\nFinal requested values for review: " + json.dumps(turn.review, ensure_ascii=False)
        if turn.corrected_target and not launch_prefix(text):
            result = "Open " + turn.corrected_target
        if turn.draft_result:
            result += "\nLocal task draft receipt: " + turn.draft_result.splitlines()[0][:350]
        return result

    def _project_review(self, text, edits):
        recent = time.monotonic() < self._review_until and bool(self._review)
        if recent and re.match(r"(?:no[, ]+sorry|actually|i mean|mera matlab)[, ]+(?:name|call) it ", text, re.I):
            edits = parse_amendments(text, prior_key="repo_name")
        elif recent and self._review_key and not edits and re.match(
                r"""(?:no[, ]+sorry|actually|i mean|mera matlab)[, ]+['"“‘]""", text, re.I):
            edits = parse_amendments(text, prior_key=self._review_key)
        fields = {a.key: a.value for a in edits if a.kind == "set_param"
                  and a.key in {"repo_name", "folder", "visibility"}}
        followup = (recent and fields
                    and re.match(r"(?:actually|instead|no|sorry|rename|change|make it|keep it|"
                                 r"upload|use|i mean|mera matlab)\b", text, re.I))
        if followup:
            self._review = {**self._review, **fields}
        elif _publication(text):
            self._review = fields
        else:
            self._review = {}
        self._review_key = next((key for key in reversed(fields)
                                 if key in ("repo_name", "folder")), self._review_key if followup else "")
        self._review_until = time.monotonic() + 90
        return dict(self._review)

    async def _show_review(self, fields, revision):
        """Show just the latest review, even when an older scan finishes last."""
        from plugins import live_operator
        pages = []
        entry = self.progress.begin("live_operator")
        result = await asyncio.to_thread(
            live_operator.review, fields, self.player, display=lambda *page: pages.append(page))
        if revision != self.revision or fields != self._review:
            entry.state = "cancelled"
            return outcome.failed("live_operator", "Review superseded by new instructions.")
        entry.finish(result)
        if pages:
            self.player.show_content(*pages[-1])
        else:
            self.player.write_log(result)
        return result

    def _resolve_open(self, text):
        """Bind a short correction only to the immediately preceding launch request."""
        now = time.monotonic()
        previous, replacement = inline_open_change(text)
        if not replacement and now < self._open_until:
            previous = self._recent_open
            replacement = corrected_open(text, previous) if previous else ""
        action = launch_prefix(text)
        target = self.turn.selected_open or replacement or (action["target"] if action else "")
        self._recent_open = "" if self.turn.review else target
        self._open_until = now + 25
        if replacement:
            self.turn.discarded_target = previous
            self.turn.corrected_target = target
            self._hint(f"New target · {_SITES.get(target, target)}")
        if self.turn.opening and target and self.turn.target != target:
            # A final provider transcript can revise the local recognition even
            # without an explicit "actually". Never reuse the wrong receipt.
            self.turn.discarded_target = self.turn.target
            self.turn.corrected_target = target
            self.turn.opening = None
            self.turn.launch_source = "correction"
        if self.turn.opening:
            # An already-issued request can never be relabeled as the new app.
            if not target and re.search(
                    r"\b(?:never mind|nevermind|cancel|stop|don't open|do not open|actually don['’]t)\b",
                    text, re.I):
                self.turn.stop_after_open = True
                self._hint("Launch already requested · stopped remaining actions")
            return
        self.turn.target = target
        if self.turn.launch_source != "correction":
            self.turn.launch_source = "final"
        if (self.early and self.can_open() and not self.launch_blocked and
                (target in _SITES or (os.name == "nt" and target in _APPS))):
            # Some STT providers emit a single final transcript. Do not wait for
            # an extra model round trip to start a confirmed, supported open.
            self._start(self.turn)

    def _draft_command(self, text, edits):
        from core import live_draft
        if _cancelled_request(text):
            if live_draft.stop_reading():
                self._hint("Stopped reading tasks")
                self.player.write_log("Live Operator · stopped the task scan")
            return
        source = draft_source(text)
        direct = draft_edit(text)
        if source and self.auto_draft and self.can_open() and _capture_requested(source, text):
            params = {"action": source}
        elif not live_draft.active() or source:
            return
        elif direct:
            params = direct
        elif (named := named_task(text)):
            result, options = live_draft.edit_named(*named, self.player)
            if options:
                self._choice = options
                self._choice_until = time.monotonic() + 40
            self._named_receipt(result, named[0])
            return
        elif any(a.kind in {"exclude_item", "include_item", "prepend_section", "remove_section"}
                 for a in edits):
            params = {"action": "edit"}
        else:
            return
        result = live_draft.run(params, self.player, initial_instruction="" if direct else text)
        self.turn.draft_action = params["action"]
        self.turn.draft_result = result
        action = next((key for key in ("move", "replace") if key in params), params["action"])
        self.progress.draft(action, result)
        if result.startswith("status=started"):
            self._hint("Reading tasks · edits welcome")
        elif result.startswith("status=done"):
            self._hint("Task draft · unsaved")
        else:
            self.player.write_log(result)

    def _named_receipt(self, result, action):
        self.turn.named_edit = True
        self.turn.draft_action = "edit"
        self.turn.draft_result = result
        self.progress.draft(action, result)
        if result.startswith("status=ask"):
            self.turn.clarification = result
            self._hint("Task draft · choose a task")
            self.player.write_log(result)
        elif result.startswith("status=done"):
            self._hint("Task draft · unsaved")
        else:
            self.player.write_log(result)

    def _clarify(self, text):
        """Consume an immediate answer once. New subjects clear the previous choice."""
        options, self._choice = self._choice, None
        pair = open_choices(text)
        if pair:
            self._recent_open = ""
            self._review = {}
            self._choice = AppChoices(pair, self.turn.target, self.turn.opening)
            self._choice_until = time.monotonic() + 40
            labels = [_SITES.get(t, t) for t in pair]
            question = f"Open 1. {labels[0]} or 2. {labels[1]}?"
            if self.turn.opening:
                previous = _SITES.get(self.turn.target, self.turn.target)
                question = f"Already requested {previous}. {question}"
                self.turn.clarification = f"status=ask action=open_app launch_requested=true {question}"
            else:
                self.turn.clarification = outcome.ask("open_app", question)
            self._hint(question)
            self.player.write_log(question)
            return True
        if not options:
            return False
        number = choice_number(text)
        if time.monotonic() >= self._choice_until:
            if number is None:
                return False
            self.turn.clarification = outcome.ask(
                "open_app" if isinstance(options, AppChoices) else "live_draft",
                "That choice expired. Please repeat the app name or task request.")
            self._hint("Choice expired · please repeat the request")
            return True
        if number is None and isinstance(options, AppChoices):
            number = selected_destination(text, options.targets)
        if number is None:
            return False
        self.revision += 1
        if isinstance(options, AppChoices):
            if number not in (1, 2, -1):
                self._choice = options
                self.turn.clarification = outcome.ask("open_app", "Choose the first or second option.")
                self._hint("Choose the first or second option")
                return True
            self.turn.selected_open = options.targets[0 if number == 1 else 1]
            if self.turn.selected_open == options.issued_target and options.issued_job:
                self.turn.opening = options.issued_job
                self.turn.target = options.issued_target
            self._resolve_open(text)
        else:
            from core.live_draft import choose_task
            if number != -1 and not 1 <= number <= len(options.ids):
                self._choice = options
            self._named_receipt(choose_task(options, number, self.player), options.operation)
        return True

    def commit(self, text):
        self._cancel_pending()
        text = text.strip()
        if not text or text == self.turn.text:
            return self.turn
        if self.turn.report_job:
            # An amended transcript supersedes the report. Let the worker
            # finish so a tool batch awaiting it is not cancelled with it.
            self.revision += 1
            self.turn.report_job = None
        self.turn.progress_result = ""
        self.turn.text = text
        if is_progress_query(text):
            self._choice = None
            self.turn.progress_result = self._progress_report()
            return self.turn
        if self.can_open() and self._clarify(text):
            return self.turn
        self._choice = None
        if self.local_reports and self.can_open():
            from core.fast_commands import desktop_report
            match = desktop_report(text)
            if match:
                self.turn.report_job = self._spawn(self._local_report(self.turn, *match))
                return self.turn
        edits = parse_amendments(text)
        self.turn.review = self._project_review(text, edits)
        self._resolve_open(text)
        if self.turn.review or self.turn.corrected_target or is_steering(text):
            self.revision += 1
            if self.busy and (_cancelled_request(text) or correction(text) or self.turn.corrected_target):
                from core import aura_pointer
                aura_pointer.abort()
        fields = self.turn.review
        if (self.auto_review and self.can_open() and fields.get("repo_name") and fields.get("folder")
                and not any(a.kind == "control" for a in edits)
                and not re.search(r"\b(?:cancel|stop|never mind|don't|do not|never|without|mat)\b",
                                  text.replace("’", "'"), re.I)):
            self._hint("Checking project folder · preview only")
            self.turn.review_job = self._spawn(self._show_review(fields.copy(), self.revision))
        command = mission_command(text)
        if self.missions and command:
            if command in ("stop", "cancel", "abort"):
                ok = mission_control.abort_current()
                state = "cancellation requested"
            else:
                pause = command == "pause"
                ok = mission_control.pause_current(pause)
                state = "paused before next step" if pause else "continuing"
            self.turn.command_result = (outcome.done("mission_control", state=state) if ok else
                                        outcome.failed("mission_control", "No active mission."))
            self.player.write_log("Mission · " + (state if ok else "No active mission."))
            self.progress.begin("mission_control").finish(self.turn.command_result)
            self._hint("Mission · " + (state if ok else "No active mission"))
        elif self.drafts and not self.turn.review:
            self._draft_command(text, edits)
        return self.turn

    async def _local_report(self, turn, name, params):
        from core.fast_commands import execute_match
        entry = self.progress.begin(name)
        try:
            if not self.can_open() or turn.report_job is not asyncio.current_task():
                result = outcome.failed(name, "Desktop report unavailable.")
            else:
                result = await asyncio.to_thread(execute_match, name, params, self.player)
            entry.finish(result)
            if self.can_open() and turn.report_job is asyncio.current_task():
                self.player.write_log("Live Operator · " + result)
            return result
        except asyncio.CancelledError:
            entry.state = "cancelled"
            raise
        except Exception as exc:
            entry.state = "failed"
            return outcome.failed(name, f"Local report unavailable ({type(exc).__name__}).")

    def _progress_report(self):
        if not self.can_open():
            return outcome.ask("session_status", "Use the active desktop session for a progress report.")
        return self.progress.report(self.player, drafts=self.drafts)

    async def intercept(self, turn, name, args):
        if name == "smart_desk" and args.get("action") == "speaker_gate" and (
                args.get("enabled") is False or args.get("owner_only") is False):
            from core.fast_commands import match_fast_command
            requested = match_fast_command(turn.text)
            if not requested or requested[0] != name or requested[1].get("enabled") is not False:
                return outcome.ask(name, "To disable owner filtering, explicitly say 'Voice filter band karo'.")
        if turn.report_job:
            if not self.can_open() or turn.report_job.cancelled():
                return outcome.failed(name, "Desktop report cancelled.")
            return await asyncio.shield(turn.report_job)
        if turn.progress_result:
            return turn.progress_result
        if turn.clarification:
            return turn.clarification
        if name == "session_status":
            return self._progress_report()
        if turn.selected_open and not _same_open(turn.selected_open, name, args):
            return outcome.ask(name, "Only the selected destination is authorized.", target=turn.selected_open)
        if turn.named_edit:
            return turn.draft_result
        if turn.stop_after_open:
            return outcome.failed(name, "Launch already requested. Further actions cancelled.")
        if _cancelled_request(turn.text):
            return outcome.failed(name, "User stopped the request. No further action.")
        if turn.discarded_target and _same_open(turn.discarded_target, name, args):
            return outcome.failed(name, "The user switched to " + turn.corrected_target)
        if turn.draft_result:
            if name == "live_draft" and args.get("action") == turn.draft_action:
                return turn.draft_result
            if name in {"open_app", "file_processor", "file_controller", "computer_control",
                        "screen_process", "screen_processor", "screen_agent", "screen_vision", "browser_control"}:
                return outcome.ask(name, "A draft is already active. Use live_draft to review or adjust it.")
        if name in ("open_app", "browser_control", "computer_control", "screen_agent"):
            objection = open_objection(turn.text)
            if objection:
                return outcome.ask(name, objection)
        if turn.command_result and name == "mission_control" and args.get("action") in {
                "pause", "continue", "abort", "resume"}:
            return turn.command_result
        change = correction(turn.text)
        if change and change.supersedes(name, args):
            return outcome.failed(name, "The user corrected this target. Use only the final request.")
        if turn.opening and _same_open(turn.target, name, args):
            result = await asyncio.shield(turn.opening)
            if not result.startswith("status=failed"):
                return result
        if turn.review or _publication(turn.text):
            if name == "live_operator" and turn.review_job:
                return await asyncio.shield(turn.review_job)
            if name != "live_operator" and not _same_open("https://github.com", name, args):
                return outcome.ask(name, "Use live_operator to review the project first. No publishing on this turn.")
        if name == "live_draft" and args.get("action") in {"screen", "more", "chrome"}:
            if not _capture_requested(args["action"], turn.text):
                return outcome.ask(name, "Please request a screen read or Chrome checklist scroll explicitly.")
        if name == "live_draft" and args.get("action") == "save":
            if not re.fullmatch(
                r"(?:(?:hey )?(?:aura|jarvis)[, ]+)?(?:yes[, ]+)?(?:please )?save"
                r"(?: (?:it|this|that|the|my|current|task|file|draft|checklist|now|please))*"
                r"(?: as [\w .-]+\.md)?[.!]*", turn.text, re.I):
                return outcome.ask(name, "Review the draft, then say 'save the draft' separately.")
        return None
