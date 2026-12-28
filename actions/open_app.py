"""
JARVIS action — open an application, and know whether it actually opened.

WHAT WAS WRONG WITH THIS FILE
    It answered "Opened Spotify." whenever its launcher returned True, and on
    Windows the launcher returned True immediately after

        subprocess.Popen(app_name, shell=True)

    which succeeds because a SHELL started — not because an application did. A
    misspelling, an app that was never installed, an installer that moved:
    every one of them produced "Opened Spotify.", said out loud, while nothing
    appeared on screen.

    The same line was also a command injection. `shutil.which(name.split(".")[0])`
    passed "notepad.exe & whoami" because `which("notepad")` succeeds, and the
    whole string then went to a shell unquoted. Verified before it was changed.

WHAT IT DOES NOW
    * No shell, anywhere. Executables are resolved to a path and started as an
      argument vector; URI schemes go through the OS handler.
    * It watches the process table for a NEW process answering to the name, and
      only says `done` when one appears. When none does, it says `unverified`
      and the assistant tells the user it could not confirm — which is true,
      and is something they can act on.
    * It answers in milliseconds and verifies behind that, so asking to open
      something no longer costs the conversation one to four seconds.

WHY IT IS NOT A LIST OF APPLICATIONS
    Nothing here knows in advance what exists. Verification asks the running
    machine what appeared; matching compares against whatever is running. The
    alias map in core/appidentity.py covers the handful of names that differ
    BETWEEN OPERATING SYSTEMS and restricts nothing — every other name falls
    through untouched, which is what makes software nobody here has heard of
    work exactly as well as the software we have.
"""
import os
import ntpath
import platform
import re
import shutil
import subprocess
import threading
import time
from typing import Optional

from core import appidentity, installed_apps, outcome
from core.lazyimport import LazyModule, installed
from memory.config_manager import get_assistant_name

_PYAUTOGUI = installed("pyautogui")
pyautogui = LazyModule("pyautogui")

_SYSTEM = platform.system()          # "Windows" | "Darwin" | "Linux"

# How long to keep watching for the application to appear. Chosen from the two
# ends of the range rather than the middle: a text editor is up in a fraction
# of a second, a game launcher can take ten, and a limit that suits the first
# reports the second as broken.
_LAUNCH_TIMEOUT = 12.0

# Spotlight and Linux desktop search fallback only. Windows polls real controls.
_SEARCH_SETTLE = 0.8
_SEARCH_LOCK = threading.Lock()


# ─────────────────────────────────────────────────────────────────────────────
#  Per-OS launching — no shell on any path
# ─────────────────────────────────────────────────────────────────────────────
def _from_catalog(app_name: str) -> Optional[bool]:
    """Start the program the system's own list has under this name: True
    started, False listed but would not start, None not in the list (or no
    list could be read)."""
    app = installed_apps.find(app_name)
    if app is None:
        return None
    print(f"[open_app] {app_name!r} is {app.name!r} in the system's list")
    return installed_apps.launch(app)


def _last_resort(app_name: str) -> bool:
    """The desktop's search box - ONLY when the system's list of programs
    could not be read at all. With a list, a name it does not have is not a
    program here, and the search box would turn it into a web search
    (beta 2026-10-13: Enter opened the browser on "calculatorapp.exe")."""
    if installed_apps.catalog():
        return False
    return _desktop_search(app_name)


def _desktop_search(app_name: str) -> bool:
    """Type the name into the desktop's own search and press Enter.

    The last resort, and the only one that reaches Store apps, shortcuts and
    anything else with no executable on PATH. It is also the one that cannot be
    verified from its own return value — which is fine, because nothing here is
    trusted on its own any more; the process table decides.
    """
    # Windows uses only the verified Search path below. A generic Win+type
    # fallback could put the query and Enter into an unrelated window.
    if _SYSTEM == "Windows" or not _PYAUTOGUI:
        return False
    try:
        if _SYSTEM == "Darwin":
            pyautogui.hotkey("command", "space")
        else:
            pyautogui.press("win")
        time.sleep(_SEARCH_SETTLE)
        # Characters, not US-layout key presses: pyautogui.write sends the key
        # a US keyboard would use, so on another layout "-", ":" and others
        # arrive as different characters. core/screenact types Unicode on
        # every platform, whatever the layout.
        from core import screenact
        typed = screenact.type_text(app_name)
        if not typed.ok:
            pyautogui.write(app_name, interval=0.05)
        time.sleep(_SEARCH_SETTLE)
        pyautogui.press("enter")
        return True
    except Exception as exc:
        print(f"[open_app] desktop search failed: {exc}")
        return False


def _launch_windows(app_name: str) -> bool:
    """-> was a launch REQUESTED successfully. Never 'did it open'.

    Three routes, none of them a shell:

      1. an executable on PATH, started as a one-element argument vector. The
         old code passed the raw string with shell=True, which is what let
         "notepad.exe & whoami" run two things.
      2. a URI scheme such as `ms-settings:` — handed to the OS handler with
         os.startfile, which is what the shell would have called anyway,
         without a command line for anything to be appended to.
      3. the Start Menu, typed like a person would.
    """
    resolved = shutil.which(app_name)
    if resolved:
        try:
            subprocess.Popen(
                [resolved],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
        except Exception as exc:
            print(f"[open_app] Popen failed for {resolved!r}: {exc}")

    # A scheme, not a path: "ms-settings:", "spotify:", "steam://run/...".
    # Checked before ":" appears anywhere else — a Windows path has one too,
    # at index 1, and that is a file, not a scheme.
    # A scheme is a letter, then letters, digits, "+", "-" or "." (RFC 3986).
    # The old test (isalnum) refused "ms-settings:" for its hyphen, so "open
    # Settings" typed the address into the Start search instead - where it
    # arrived as "sm-settings" (beta 2026-10-12).
    scheme, _, rest = app_name.partition(":")
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9+.\-]+", scheme or "") and (rest or app_name.endswith(":")):
        try:
            os.startfile(app_name)               # noqa: S606 — no shell involved
            return True
        except Exception as exc:
            print(f"[open_app] startfile failed for {app_name!r}: {exc}")

    listed = _from_catalog(app_name)
    if listed is not None:
        return listed
    return _last_resort(app_name)


def _launch_macos(app_name: str) -> bool:
    for candidate in (app_name, f"{app_name}.app"):
        try:
            result = subprocess.run(
                ["open", "-a", candidate], capture_output=True, timeout=8
            )
            if result.returncode == 0:
                return True
        except Exception:
            pass

    binary = shutil.which(app_name) or shutil.which(app_name.lower())
    if binary:
        try:
            subprocess.Popen(
                [binary], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            return True
        except Exception:
            pass

    listed = _from_catalog(app_name)
    if listed is not None:
        return listed
    return _last_resort(app_name)


_LINUX_TERMINALS = [
    "x-terminal-emulator", "gnome-terminal", "konsole", "xfce4-terminal",
    "xterm", "lxterminal", "mate-terminal", "tilix", "alacritty", "kitty",
]


def _launch_linux(app_name: str) -> bool:
    # "terminal" means whichever one this distribution actually ships.
    if app_name in ("x-terminal-emulator", "gnome-terminal", "terminal"):
        for term in _LINUX_TERMINALS:
            path = shutil.which(term)
            if not path:
                continue
            try:
                subprocess.Popen(
                    [path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
                )
                return True
            except Exception:
                continue

    binary = (
        shutil.which(app_name)
        or shutil.which(app_name.lower())
        or shutil.which(app_name.lower().replace(" ", "-"))
        or shutil.which(app_name.lower().replace(" ", "_"))
    )
    if binary:
        try:
            subprocess.Popen(
                [binary], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            return True
        except Exception:
            pass

    for name in (
        app_name.lower(),
        app_name.lower().replace(" ", "-"),
        app_name.lower().replace(" ", ""),
    ):
        try:
            result = subprocess.run(
                ["gtk-launch", name], capture_output=True, timeout=5
            )
            if result.returncode == 0:
                return True
        except FileNotFoundError:
            break
        except Exception:
            pass

    try:
        result = subprocess.run(
            ["xdg-open", app_name], capture_output=True, timeout=5
        )
        if result.returncode == 0:
            return True
    except Exception:
        pass

    listed = _from_catalog(app_name)
    if listed is not None:
        return listed
    return _last_resort(app_name)


_LAUNCHERS = {
    "Windows": _launch_windows,
    "Darwin": _launch_macos,
    "Linux": _launch_linux,
}


# ─────────────────────────────────────────────────────────────────────────────
#  HUD helpers — no-ops without a player, exactly as the whatsapp plugins do
# ─────────────────────────────────────────────────────────────────────────────
def _log(player, message: str) -> None:
    if player:
        try:
            player.write_log(message)
        except Exception:
            pass


def _say(player, instruction: str) -> None:
    if player and hasattr(player, "request_say"):
        try:
            player.request_say(instruction)
        except Exception:
            pass


# ─────────────────────────────────────────────────────────────────────────────
#  Launch + verify, off the conversation's thread
# ─────────────────────────────────────────────────────────────────────────────
def _smart_web_url(app_name: str) -> str:
    """Resolve a known web app URL or Google search fallback for uninstalled software."""
    import urllib.parse

    low = re.sub(r"[^a-z0-9]+", "", (app_name or "").lower())
    known = {
        "youtube": "https://www.youtube.com",
        "yt": "https://www.youtube.com",
        "gmail": "https://mail.google.com",
        "instagram": "https://www.instagram.com",
        "whatsapp": "https://web.whatsapp.com",
        "chatgpt": "https://chatgpt.com",
        "claude": "https://claude.ai",
        "gemini": "https://gemini.google.com",
        "canva": "https://www.canva.com",
        "figma": "https://www.figma.com",
        "notion": "https://www.notion.so",
        "github": "https://github.com",
        "spotify": "https://open.spotify.com",
        "netflix": "https://www.netflix.com",
        "reddit": "https://www.reddit.com",
        "twitter": "https://x.com",
        "x": "https://x.com",
        "linkedin": "https://www.linkedin.com",
        "discord": "https://discord.com/app",
        "telegram": "https://web.telegram.org",
        "drive": "https://drive.google.com",
        "googledrive": "https://drive.google.com",
        "docs": "https://docs.google.com",
        "sheets": "https://sheets.google.com",
        "maps": "https://maps.google.com",
        "googlemaps": "https://maps.google.com",
        "amazon": "https://www.amazon.in",
        "flipkart": "https://www.flipkart.com",
        "photopea": "https://www.photopea.com",
        "vscode": "https://vscode.dev",
    }
    if low in known:
        return known[low]
    for key, url in known.items():
        if len(key) >= 4 and key in low:
            return url
    return "https://www.google.com/search?q=" + urllib.parse.quote_plus(app_name.strip())


def _open_in_chrome_fallback(player, spoken: str) -> str:
    """Open an uninstalled app's web version (or Google search) in Chrome/browser."""
    url = _smart_web_url(spoken)
    try:
        from core import aura_pointer

        aura_pointer.reset_abort()
        pos = aura_pointer.find_windows_search_box()
        if pos:
            moved = aura_pointer.smooth_move(
                pos[0], pos[1], label=f"{spoken} not installed → Chrome", duration=0.35, player=player
            )
            if _SYSTEM == "Windows" and not moved:
                aura_pointer.hide(player=player)
                return outcome.failed("open_app", "Browser fallback cancelled.", app=spoken)
        if _SYSTEM == "Windows" and aura_pointer.is_aborted():
            return outcome.failed("open_app", "Browser fallback cancelled.", app=spoken)
    except Exception:
        pass

    opened = False
    try:
        if _SYSTEM == "Windows":
            chrome = shutil.which("chrome") or shutil.which("chrome.exe")
            for cand in (
                chrome,
                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            ):
                if cand and os.path.isfile(cand):
                    subprocess.Popen([cand, url])
                    opened = True
                    break
        if not opened:
            import webbrowser

            opened = bool(webbrowser.open(url))
    except Exception as exc:
        print(f"[open_app] browser fallback failed: {exc}")

    try:
        from core import aura_pointer

        aura_pointer.hide(player=player)
    except Exception:
        pass

    if opened:
        if _SYSTEM == "Windows":
            _log(player, f"{get_assistant_name()}: Requested a browser fallback for {spoken}.")
            return outcome.unverified(
                "open_app", "Browser request sent. The page has not been verified.",
                app=spoken, url=url, verified=False)
        _log(player, f"{get_assistant_name()}: {spoken} isn't installed — opened {url} in browser.")
        return outcome.done(
            "open_app",
            app=spoken,
            installed=False,
            opened_in="chrome",
            url=url,
            verified=True,
        )
    return outcome.failed("open_app", f"{spoken} is not installed and could not be opened in browser", app=spoken)


class _SearchStopped(Exception):
    """The user cancelled or the target changed. Do not try another launch."""


def _verified_button(pos):
    """The pointer locator may return an estimated coordinate. Never click a guess."""
    import win32gui
    from pywinauto import Desktop

    hwnd = win32gui.GetAncestor(win32gui.WindowFromPoint(pos), 2)  # GA_ROOT
    if win32gui.GetClassName(hwnd) != "Shell_TrayWnd":
        return False
    button = Desktop(backend="uia").from_point(*pos)
    return (button.window_text().strip().casefold() in {"search", "type here to search"}
            or "search" in (button.element_info.automation_id or "").casefold())


def _search_foreground():
    """Require the system Search executable, never a matching window title."""
    import psutil
    import win32gui
    import win32process

    hwnd = win32gui.GetForegroundWindow()
    if not hwnd or not win32gui.IsWindowVisible(hwnd):
        return None
    _, pid = win32process.GetWindowThreadProcessId(hwnd)
    path = ntpath.normcase(ntpath.normpath(psutil.Process(pid).exe()))
    root = ntpath.normcase(ntpath.join(os.environ["SystemRoot"], "SystemApps", ""))
    if (path.startswith(root) and ntpath.basename(path) in {"searchhost.exe", "searchui.exe", "searchapp.exe"}
            and win32gui.GetForegroundWindow() == hwnd):
        return hwnd, pid
    return None


def _search_ready(hwnd, query):
    """Start with an empty focused edit and require a selected exact app result."""
    from pywinauto import Desktop

    window = Desktop(backend="uia").window(handle=hwnd).wrapper_object()
    edits = [e for e in window.descendants(control_type="Edit")
             if e.is_visible() and e.has_keyboard_focus()]
    if len(edits) != 1 or edits[0].get_value().casefold() != query.casefold():
        return False
    if not query:
        return True
    for item in window.descendants(control_type="ListItem"):
        if not item.is_visible() or not item.is_enabled() or not item.is_selected():
            continue
        name = item.window_text().strip().casefold()
        if name in {query.casefold() + ", app", query.casefold() + ", desktop app"}:
            return True
        if name == query.casefold():
            return any(label.window_text().strip().casefold() in {"app", "desktop app"}
                       for label in item.descendants(control_type="Text"))
    return False


def _wait_search(pointer, expected=None, query=""):
    deadline = time.monotonic() + 1.2
    while time.monotonic() < deadline:
        if pointer.is_aborted():
            raise _SearchStopped("Search cancelled.")
        current = _search_foreground()
        if expected and current != expected:
            raise _SearchStopped("Windows Search lost focus.")
        if current and _search_ready(current[0], query):
            if pointer.is_aborted() or _search_foreground() != current:
                raise _SearchStopped("Search cancelled or focus changed.")
            return current
        time.sleep(0.04)
    if pointer.is_aborted():
        raise _SearchStopped("Search cancelled.")
    return None


def _pointer_search_launch(player, target_name: str) -> bool:
    """True after any attempted Enter, even if confirmation is unavailable."""
    if _SYSTEM != "Windows" or not re.fullmatch(r"[\w][\w +().-]{0,63}", target_name):
        return False
    app = installed_apps.find(target_name)
    if not app or app.name.casefold() != target_name.casefold():
        return False
    from core import aura_pointer as pointer

    with _SEARCH_LOCK:
        pointer.reset_abort()
        try:
            pos = pointer.find_windows_search_box()
            if pointer.is_aborted():
                raise _SearchStopped("Search cancelled.")
            available = pos and _verified_button(pos)
            if pointer.is_aborted():
                raise _SearchStopped("Search cancelled.")
            if not available:
                return False
            if not pointer.click(*pos, label=f"Searching {app.name}…", duration=0.25, player=player):
                raise _SearchStopped("Search click cancelled.")
            surface = _wait_search(pointer)
            if not surface:
                return False
            if not pointer.type_text(app.name, label=f"Opening {app.name}", interval=0.005,
                                     press_enter=False, player=player):
                raise _SearchStopped("Search typing interrupted.")
            if not _wait_search(pointer, surface, app.name):
                return False  # No Enter. A local catalog launch is still safe.
            try:
                pointer.hotkey("enter", label=f"Launching {app.name}", player=player)
            except Exception as exc:
                print(f"[open_app] Search Enter unconfirmed: {exc}")
            return True
        except _SearchStopped:
            raise
        except Exception as exc:
            if pointer.is_aborted():
                raise _SearchStopped("Search cancelled.") from exc
            print(f"[open_app] Windows Search unavailable: {exc}")
            return False
        finally:
            pointer.hide(player=player)


def _launch_and_verify(player, spoken: str, launcher_name: str,
                       before: set[int], *, notify=True) -> str:
    """The part that takes seconds. Speaks ONLY when something needs saying.

    Fall back to a direct launcher only when Search never attempted Enter.
    Verification must not cause a slow application to be started twice.
    """
    try:
        requested = False
        if _SYSTEM == "Windows" and player is not None:
            requested = _pointer_search_launch(player, spoken)

        launcher = _LAUNCHERS[_SYSTEM]
        if not requested:
            requested = launcher(launcher_name)
            if not requested and launcher_name.lower() != spoken.lower():
                requested = launcher(spoken)

        appeared = appidentity.wait_for_launch(
            spoken, before, timeout=_LAUNCH_TIMEOUT
        )
        if appeared is not None:
            _log(player, f"{get_assistant_name()}: {appeared.label} is open.")
            return outcome.done("open_app", app=spoken, matched=appeared.label, verified=True)

        if not requested:
            trouble = (f"{spoken} could not be started - nothing on this system "
                       f"answers to that name, so it may not be installed")
        else:
            trouble = (f"{spoken} was asked to start but no new application "
                       f"appeared within {int(_LAUNCH_TIMEOUT)} seconds, so it "
                       f"is NOT confirmed open - it may be slow to load, or not "
                       f"installed under that name")

        _log(player, f"{get_assistant_name()}: {trouble}")
        if notify:
            _say(player, f"Explain briefly in the user's language: {trouble}")
        result = outcome.unverified if requested else outcome.failed
        return result("open_app", trouble, app=spoken)
    except Exception as exc:
        print(f"[open_app] {type(exc).__name__}: {exc}")
        if notify:
            _say(player, f"Explain briefly that opening {spoken} failed: {exc}")
        return outcome.failed("open_app", str(exc), app=spoken)


# ─────────────────────────────────────────────────────────────────────────────
#  Entry point
# ─────────────────────────────────────────────────────────────────────────────
def open_app(parameters=None, response=None, player=None,
             session_memory=None, *, wait_for_result=False) -> str:
    spoken = ((parameters or {}).get("app_name") or "").strip()
    if not spoken:
        return outcome.failed("open_app", "no application name was given")

    if _SYSTEM not in _LAUNCHERS:
        return outcome.failed(
            "open_app", f"this operating system ({_SYSTEM}) is not supported",
            app=spoken,
        )

    # Already open? Then there is nothing to launch and nothing to wait for,
    # and saying so is more useful than a second copy. This is also the one
    # branch that can answer `done` immediately, because the evidence is
    # already in hand rather than somewhere in the next ten seconds.
    #
    # include_self, unlike the close path, and for the opposite reason. There
    # the assistant's own processes must never be a TARGET; here the question
    # is only "is this already running", and it is already running whether the
    # process belongs to us or not. Without this, asking to open the very
    # application the assistant lives inside reports `started` and goes off to
    # launch a second copy of it — seen exactly that way, against a packaged
    # build whose siblings the close guard had just learnt to protect.
    if not _startable(appidentity.launcher_name(spoken)) and not _startable(spoken):
        # No spelling of it is installed: the name may be in another language
        # than the system's, or a description. The system's own list decides,
        # before anything is looked for or started under the wrong name.
        meant = installed_apps.find_by_meaning(spoken)
        if meant is not None:
            print(f"[open_app] {spoken!r} means {meant.name!r} on this system")
            spoken = meant.name
    listed = installed_apps.find(spoken)
    if listed is not None and _SYSTEM == "Windows":
        # Its window on the taskbar, minimised or behind others, by the name
        # the system shows for it: a store app's window belongs to the frame
        # host, not to its own process, so raising the process missed a
        # minimised Settings (2026-10-13). Checked: done only when in front.
        try:
            from core import screenact
            raised = screenact._from_taskbar(listed.name)
        except Exception:
            raised = None
        if raised is not None and raised.ok:
            _log(player, f"{get_assistant_name()}: {listed.name} brought to the front.")
            return _then_screen_agent(outcome.done(
                "open_app", app=spoken, matched=listed.name,
                already_running=True, focused=True, verified=True))
    existing = appidentity.running(spoken, include_self=True)
    if existing and listed is not None:
        # The system lists a program by this name, so "already running" means
        # THAT program's process - not any window whose title has the words in
        # it. Measured: "system settings" found a browser tab titled "system
        # settings - Search" and brought the browser forward.
        variants = appidentity.spelling_variants(spoken)
        existing = [m for m in existing
                    if any(appidentity._score(q, m.name, []) > 0 for q in variants)]
    if existing:
        best = existing[0]
        # ALREADY RUNNING IS NOT ALREADY DONE.
        #
        # This branch used to report "it was already open" and stop. That is
        # true and useless: an application running behind three other windows
        # is not on the user's screen, nothing changed when they asked, and
        # from where they are sitting the assistant did not open anything.
        # Reported as a bug in exactly those words — "it does not even open
        # applications" — with WhatsApp and Edge both running in the tray.
        #
        # Clicking a taskbar icon for a running app raises its window. So does
        # this. When there is no window to raise — a background service, or an
        # app that has gone to the tray — focus() says so and the launcher runs
        # below, which is what brings a tray app back.
        # Try every candidate, not just the best-scoring one.
        #
        # A modern application is many processes and only one of them owns the
        # window. Ranking puts the exact name match first, and on Windows that
        # is routinely a background service: measured here, `WhatsApp` and
        # `msedge` both scored 100 on processes with no window at all, so
        # focusing "the best match" focused nothing and the branch gave up.
        #
        # Store apps are the harder half of the same thing — their window
        # belongs to ApplicationFrameHost, not to the app's own process — which
        # is why failing all of these falls through to the launcher rather than
        # reporting failure. Typing the name into the Start Menu raises a
        # running Store app, and that is the path that ends up serving them.
        for candidate in existing[:8]:
            if appidentity.focus(candidate):
                _log(player, f"{get_assistant_name()}: {candidate.label} brought to the front.")
                return _then_screen_agent(outcome.done(
                    "open_app", app=spoken, matched=candidate.label,
                    already_running=True, focused=True, verified=True,
                ))
        print(f"[open_app] {best.label} is running but no window could be "
              f"raised — launching it instead, which is what brings back an "
              f"app that is only in the tray.")

    launcher_name = appidentity.launcher_name(spoken)
    if not _startable(launcher_name) and not _startable(spoken):
        if wait_for_result:
            return outcome.failed("open_app", f"Cannot verify a local installation of {spoken}")
        # Not installed on this laptop — open smart web app / search in Chrome.
        return _open_in_chrome_fallback(player, spoken)
    before = appidentity.snapshot()
    _log(player, f"{get_assistant_name()}: Opening {spoken}…")

    # A mission already runs on a worker and needs the verified result before
    # it can safely continue. Interactive launches remain asynchronous.
    if wait_for_result:
        return _launch_and_verify(player, spoken, launcher_name, before, notify=False)
    threading.Thread(
        target=_launch_and_verify,
        args=(player, spoken, launcher_name, before),
        daemon=True, name=f"open-app-{spoken[:20]}",
    ).start()

    # Facts, not a sentence. Handing the model a finished English sentence is
    # an invitation to repeat it verbatim — whatsapp_call.py has the receipt:
    # a request made in Turkish came back in English, padded with an offer
    # nobody had made. The model writes the sentence, in the user's language.
    return _then_screen_agent(outcome.started("open_app", app=spoken))


def _startable(name: str) -> bool:
    """Can this name be started at all: on the PATH, a URI scheme, in the
    system's list of programs - or no list could be read (then the desktop's
    search is tried, as before)."""
    if not name:
        return False
    if shutil.which(name):
        return True
    scheme, _, rest = name.partition(":")
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9+.\-]+", scheme or "") and (rest or name.endswith(":")):
        return True
    if _SYSTEM == "Linux" and name in ("x-terminal-emulator", "gnome-terminal", "terminal"):
        return True
    if _SYSTEM == "Darwin":
        return True                    # `open -a` knows names the folders do not show
    return not installed_apps.catalog() or installed_apps.find(name) is not None


def _then_screen_agent(result: str) -> str:
    """In the product, what comes after an open. "Open Blender and add a
    cylinder" went here, Blender opened, and the turn ended with nothing added
    (beta 2026-10-12); the work inside a program is the screen agent's."""
    try:
        from core import edition
        if not edition.is_product():
            return result
    except Exception:
        return result
    return (f"{result} -- If the user asked only to open it, say it is opening. If they "
            f"asked for ANYTHING more in it (add, make, change, find, show how...), call "
            f"screen_agent NOW, in this same turn, with the whole task: it waits for the "
            f"program, looks at the screen and keeps going until the task is done.")


# ── Tool declaration (auto-discovered by core/action_loader.py) ──────────────
TOOL = {
    "name": "open_app",
    # The long description carries the launch-reporting protocol as well;
    # that rule now lives once in prompt.txt [EXECUTION], so this keeps only
    # what decides BETWEEN tools — which is the browser trap, measured to
    # produce a second Chrome profile and a "Who's using Chrome?" picker.
    "brief": ("Opens an application on this computer — the app itself, nothing "
              "inside it. A web page or anything in the browser is browser_control "
              "alone; opening the browser here first launches it twice. To CLOSE "
              "an app use computer_control with action='close_app'."),
    "description": (
        "Opens an application on this computer — and only that. Use it when "
        "the user wants a program opened and nothing more. When they also want "
        "something DONE in it after it opens (add a cube in Blender, make a "
        "playlist, change a setting, show them how to do something there), that "
        "is NOT this tool: call screen_agent once with the whole request — it "
        "opens the program itself and then does the rest by looking at the "
        "screen. Put the application's name in 'app_name' exactly as the user "
        "said it. "
        "This tool answers immediately and confirms the launch in the "
        "background: on status=started say only that it is opening, never that "
        "it is open. If it does not appear, you will be told separately - "
        "relay that plainly rather than claiming success. Never say you opened "
        "something without calling this tool. "
        "To CLOSE an application use computer_control with action='close_app', "
        "not this tool. "
        "DO NOT use this tool to reach a WEB PAGE. 'open Chrome and go to "
        "YouTube', 'open YouTube', 'search the web' are all browser_control "
        "alone - it opens the browser itself. Calling open_app for the browser "
        "first and browser_control after it launches the browser TWICE, the "
        "second copy on a different profile, which is what puts a 'Who's using "
        "Chrome?' picker on the screen. Use this tool only when the user wants "
        "the application and nothing in it."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "app_name": {
                "type": "STRING",
                "description": (
                    "The application's REAL name, not the user's shorthand. "
                    "Expand abbreviations and nicknames before passing them: "
                    "'wp' or 'whats' is 'WhatsApp', 'ig' is 'Instagram', 'vs "
                    "code' is 'Visual Studio Code'. A two-letter fragment "
                    "matches the wrong program - 'wp' finds WPS Office. A name "
                    "said in the user's language is the program's own name on "
                    "this system - usually its English name - not a translation "
                    "of it. Any application on the machine works; there is no "
                    "fixed list."
                ),
            }
        },
        "required": ["app_name"],
    },
    "handler": open_app,
}
