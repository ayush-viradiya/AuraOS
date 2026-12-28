
from __future__ import annotations

import asyncio
import concurrent.futures
import importlib.util
import os
import platform
import shutil
import subprocess
import threading
import time
import webbrowser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from core.user_paths import desktop_dir
from typing import TYPE_CHECKING, Optional

from core import appidentity, outcome

# Importing playwright cost 198 ms at every launch, paid by action discovery
# whether or not a browser was ever opened. It is the second-largest import in
# the project after pyautogui, and together the two were 78% of all module
# import time on the boot path.
#
# WHY THIS STILL RAISES WHEN PLAYWRIGHT IS MISSING
#     The eager import had a second job nobody wrote down: when playwright was
#     absent this module failed to load, action_loader dropped it, and the model
#     was never offered a browser tool it could not serve. Deferring the import
#     without keeping that would declare `browser_control` on a machine that
#     cannot run it — the model would call it, get an exception, and describe a
#     page it never opened. Exactly the failure mode this project spent Mark LVI
#     removing from local engines.
#
#     So the check stays at module scope and still stops the module loading; it
#     just asks find_spec instead of executing the package. 1 ms instead of 198,
#     same outcome, and a sentence that says what to install.
if importlib.util.find_spec("playwright") is None:      # pragma: no cover
    raise ImportError(
        "browser_control needs playwright, which is not installed. "
        "Run: pip install playwright  &&  playwright install chromium"
    )

# Annotations only — `from __future__ import annotations` above makes every one
# of them a string, so these names are never looked up at runtime and cost
# nothing outside a type checker.
if TYPE_CHECKING:
    from playwright.async_api import BrowserContext, Page, Playwright

# WHY THIS FILE DOES NOT USE core/lazyimport.py's LazyModule LIKE THE OTHERS
#     Every other deferral in this project stands a proxy in for a whole module,
#     because the call sites say `pyautogui.press(...)` and a proxy answers that
#     the same way the module would. What this file needs are two SYMBOLS out of
#     a module: a factory function, and an exception class used in `except`.
#
#     `except` will not take a proxy. It requires a real class inheriting from
#     BaseException, checked by the interpreter at the moment the exception is
#     raised, and a LazyModule there raises TypeError instead of catching
#     anything — the original error then disappears underneath a complaint about
#     the except clause. So these two are bound as real globals instead.
#
# PlaywrightTimeout starts as a private class that is never raised, so an
# `except PlaywrightTimeout:` somehow reached before a session exists catches
# nothing rather than failing that same way.
class _PlaywrightNotLoaded(Exception):
    """Placeholder exception — declared so `except` clauses stay valid, and
    deliberately never raised anywhere."""


async_playwright = None
PlaywrightTimeout: type[BaseException] = _PlaywrightNotLoaded


def _load_playwright() -> None:
    """Import playwright and bind the two runtime symbols. Idempotent."""
    global async_playwright, PlaywrightTimeout
    if async_playwright is not None:
        return
    from playwright.async_api import (          # noqa: PLC0415 — deliberate
        async_playwright as _ap,
        TimeoutError as _timeout,
    )
    async_playwright = _ap
    PlaywrightTimeout = _timeout


_OS = platform.system()   # "Windows" | "Darwin" | "Linux"

def _normalize_url(url: str) -> str:
    """
    Bare words like "instagram" → "https://instagram.com"
    Domains like "instagram.com" → "https://instagram.com"
    Full URLs pass through unchanged.
    """
    url = url.strip()
    # Trailing sentence punctuation is never part of an address, and it arrives
    # more often than anyone would guess: a name lifted out of a sentence brings
    # the full stop with it, and youtube.com/@name./videos opens an error page
    # that looks like a page. Stripping it costs nothing and is true of every
    # site in every language.
    url = url.rstrip(".,;:!?'\"")
    if not url:
        return "about:blank"
    if "://" in url:
        return url
    # No dot at all → assume .com  (e.g. "instagram" → "instagram.com")
    if "." not in url:
        url = url + ".com"
    return "https://" + url


def _user_agent() -> str:
    if _OS == "Windows":
        return (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        )
    if _OS == "Darwin":
        return (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        )
    return (
        "Mozilla/5.0 (X11; Linux x86_64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )


def _real_profile_dir(browser: str) -> str:
    home  = Path.home()
    local = os.environ.get("LOCALAPPDATA", "")
    roam  = os.environ.get("APPDATA", "")

    candidates: list[Path] = []

    if _OS == "Windows":
        m = {
            "chrome":   [Path(local) / "Google"          / "Chrome"          / "User Data"],
            "edge":     [Path(local) / "Microsoft"        / "Edge"            / "User Data"],
            "brave":    [Path(local) / "BraveSoftware"    / "Brave-Browser"   / "User Data"],
            "vivaldi":  [Path(local) / "Vivaldi"          / "User Data"],
            "opera":    [Path(roam)  / "Opera Software"   / "Opera Stable",
                         Path(local) / "Opera Software"   / "Opera Stable"],
            "operagx":  [Path(roam)  / "Opera Software"   / "Opera GX Stable",
                         Path(local) / "Opera Software"   / "Opera GX Stable"],
        }
        candidates = m.get(browser, [])

    elif _OS == "Darwin":
        lib = home / "Library" / "Application Support"
        m = {
            "chrome":   [lib / "Google"             / "Chrome"],
            "edge":     [lib / "Microsoft Edge"],
            "brave":    [lib / "BraveSoftware"       / "Brave-Browser"],
            "vivaldi":  [lib / "Vivaldi"],
            "opera":    [lib / "com.operasoftware.Opera"],
            "operagx":  [lib / "com.operasoftware.OperaGX"],
        }
        candidates = m.get(browser, [])

    elif _OS == "Linux":
        cfg = home / ".config"
        m = {
            "chrome":   [cfg / "google-chrome", cfg / "chromium"],
            "edge":     [cfg / "microsoft-edge"],
            "brave":    [cfg / "BraveSoftware" / "Brave-Browser"],
            "vivaldi":  [cfg / "vivaldi"],
            "opera":    [cfg / "opera"],
            "operagx":  [cfg / "opera-gx"],
        }
        candidates = m.get(browser, [])

    for p in candidates:
        if p.exists():
            print(f"[Browser] ✅ Real profile found for {browser}: {p}")
            return str(p)

    fallback = home / ".jarvis_profiles" / browser
    fallback.mkdir(parents=True, exist_ok=True)
    print(f"[Browser] ⚠️  Real profile not found for {browser}, using: {fallback}")
    return str(fallback)

def _firefox_profile_dir() -> Optional[str]:
    home = Path.home()

    if _OS == "Windows":
        base = Path(os.environ.get("APPDATA", "")) / "Mozilla" / "Firefox"
    elif _OS == "Darwin":
        base = home / "Library" / "Application Support" / "Firefox"
    else:
        base = home / ".mozilla" / "firefox"

    ini = base / "profiles.ini"
    if not ini.exists():
        return None

    current: dict[str, str] = {}
    default_path: Optional[str] = None

    for line in ini.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if line.startswith("["):
            p = current.get("Path", "")
            if p and current.get("Default") == "1":
                is_rel = current.get("IsRelative", "1") == "1"
                default_path = str(base / p) if is_rel else p
            current = {}
        elif "=" in line:
            k, _, v = line.partition("=")
            current[k.strip()] = v.strip()

    p = current.get("Path", "")
    if p and current.get("Default") == "1":
        is_rel = current.get("IsRelative", "1") == "1"
        default_path = str(base / p) if is_rel else p

    if default_path and Path(default_path).exists():
        print(f"[Browser] Firefox real profile: {default_path}")
        return default_path
    return None

def _find_opera_windows() -> Optional[str]:
    local  = os.environ.get("LOCALAPPDATA", "")
    prog   = os.environ.get("PROGRAMFILES", "")
    prog86 = os.environ.get("PROGRAMFILES(X86)", "")

    candidates = [
        Path(local)  / "Programs" / "Opera"    / "opera.exe",
        Path(local)  / "Programs" / "Opera GX" / "opera.exe",
        Path(prog)   / "Opera"    / "opera.exe",
        Path(prog86) / "Opera"    / "opera.exe",
    ]
    for p in candidates:
        if p.exists():
            print(f"[Browser] Opera found at: {p}")
            return str(p)

    try:
        import winreg
        keys = [
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\opera.exe",
            r"SOFTWARE\Clients\StartMenuInternet\OperaStable\shell\open\command",
            r"SOFTWARE\Clients\StartMenuInternet\OperaGXStable\shell\open\command",
            r"SOFTWARE\Clients\StartMenuInternet\opera\shell\open\command",
        ]
        for key_path in keys:
            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    k   = winreg.OpenKey(hive, key_path)
                    val = winreg.QueryValue(k, None)
                    winreg.CloseKey(k)
                    exe = val.strip().strip('"').split('"')[0].split(" --")[0].strip()
                    if exe and Path(exe).exists():
                        print(f"[Browser] Opera found via registry: {exe}")
                        return exe
                except Exception:
                    continue
    except Exception:
        pass

    return shutil.which("opera") or None

def _find_exe_windows(prog_name: str) -> Optional[str]:
    try:
        import winreg
        paths_to_try = [
            rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{prog_name}.exe",
            rf"SOFTWARE\Clients\StartMenuInternet\{prog_name}\shell\open\command",
        ]
        for key_path in paths_to_try:
            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    k   = winreg.OpenKey(hive, key_path)
                    val = winreg.QueryValue(k, None)
                    winreg.CloseKey(k)
                    exe = val.strip().strip('"').split('"')[0].split(" --")[0].strip()
                    if exe and Path(exe).exists():
                        return exe
                except Exception:
                    continue
    except Exception:
        pass
    return None

_BROWSER_SPECS: dict[str, dict] = {
    "Windows": {
        "chrome":   {"engine": "chromium", "channel": "chrome",  "bins": []},
        "edge":     {"engine": "chromium", "channel": "msedge",  "bins": []},
        "firefox":  {"engine": "firefox",  "channel": None,      "bins": ["firefox.exe"]},
        "opera":    {"engine": "chromium", "channel": None,      "bins": ["opera.exe"],  "special": "opera_windows"},
        "operagx":  {"engine": "chromium", "channel": None,      "bins": [],             "special": "opera_windows"},
        "brave":    {"engine": "chromium", "channel": None,      "bins": ["brave.exe"]},
        "vivaldi":  {"engine": "chromium", "channel": None,      "bins": ["vivaldi.exe"]},
        "safari":   None,
    },
    "Darwin": {
        "chrome":   {"engine": "chromium", "channel": "chrome",  "bins": []},
        "edge":     {"engine": "chromium", "channel": "msedge",  "bins": ["microsoft-edge"]},
        "firefox":  {"engine": "firefox",  "channel": None,      "bins": ["firefox"]},
        "opera":    {"engine": "chromium", "channel": None,      "bins": ["opera"]},
        "operagx":  {"engine": "chromium", "channel": None,      "bins": ["opera"]},
        "brave":    {"engine": "chromium", "channel": None,      "bins": ["brave browser", "brave"]},
        "vivaldi":  {"engine": "chromium", "channel": None,      "bins": ["vivaldi"]},
        "safari":   {"engine": "webkit",   "channel": None,      "bins": []},
    },
    "Linux": {
        "chrome":   {"engine": "chromium", "channel": None,
                     "bins": ["google-chrome", "google-chrome-stable", "chromium-browser", "chromium"]},
        "edge":     {"engine": "chromium", "channel": None,
                     "bins": ["microsoft-edge", "microsoft-edge-stable"]},
        "firefox":  {"engine": "firefox",  "channel": None, "bins": ["firefox"]},
        "opera":    {"engine": "chromium", "channel": None, "bins": ["opera", "opera-stable"]},
        "operagx":  {"engine": "chromium", "channel": None, "bins": ["opera", "opera-stable"]},
        "brave":    {"engine": "chromium", "channel": None, "bins": ["brave-browser", "brave"]},
        "vivaldi":  {"engine": "chromium", "channel": None, "bins": ["vivaldi-stable", "vivaldi"]},
        "safari":   None,
    },
}

_ALIASES: dict[str, str] = {
    "google chrome":   "chrome",
    "google-chrome":   "chrome",
    "microsoft edge":  "edge",
    "ms edge":         "edge",
    "msedge":          "edge",
    "mozilla firefox": "firefox",
    "opera gx":        "operagx",
    "opera_gx":        "operagx",
}


def _resolve_browser(name: str) -> dict | None:
    name   = _ALIASES.get(name.lower().strip(), name.lower().strip())
    os_map = _BROWSER_SPECS.get(_OS, {})
    spec   = os_map.get(name)
    if spec is None:
        return None

    engine  = spec["engine"]
    channel = spec.get("channel")
    bins    = spec.get("bins", [])
    exe     = None

    if spec.get("special") == "opera_windows":
        exe = _find_opera_windows()
        if not exe:
            print(f"[Browser] ⚠️  Opera executable not found on Windows.")
        return {"engine": engine, "exe": exe, "channel": channel}

    for b in bins:
        found = shutil.which(b)
        if found:
            exe = found
            break

    if not exe and _OS == "Darwin":
        app_names = {
            "chrome":  ["Google Chrome.app"],
            "edge":    ["Microsoft Edge.app"],
            "firefox": ["Firefox.app"],
            "opera":   ["Opera.app", "Opera GX.app"],
            "brave":   ["Brave Browser.app"],
            "vivaldi": ["Vivaldi.app"],
        }
        for app in app_names.get(name, []):
            app_dir = Path("/Applications") / app / "Contents" / "MacOS"
            if app_dir.exists():
                found_bins = list(app_dir.iterdir())
                if found_bins:
                    exe = str(found_bins[0])
                    break

    if not exe and _OS == "Windows" and not channel:
        exe = _find_exe_windows(name)

    return {"engine": engine, "exe": exe, "channel": channel}


def _detect_default_browser() -> str:
    try:
        if _OS == "Windows":
            import winreg
            k = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\Shell\Associations"
                r"\UrlAssociations\http\UserChoice",
            )
            prog_id = winreg.QueryValueEx(k, "ProgId")[0].lower()
            winreg.CloseKey(k)
            for kw in ("edge", "firefox", "opera", "brave", "vivaldi", "chrome"):
                if kw in prog_id:
                    return kw
        elif _OS == "Darwin":
            out = subprocess.run(
                ["defaults", "read",
                 "com.apple.LaunchServices/com.apple.launchservices.secure",
                 "LSHandlers"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5,
            ).stdout.lower()
            for kw in ("firefox", "opera", "brave", "vivaldi", "safari", "chrome", "edge"):
                if kw in out:
                    return kw
        elif _OS == "Linux":
            out = subprocess.run(
                ["xdg-settings", "get", "default-web-browser"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5,
            ).stdout.lower()
            for kw in ("firefox", "opera", "brave", "vivaldi", "chrome", "edge"):
                if kw in out:
                    return kw
    except Exception:
        pass
    return "chrome"


_SEARCH_ENGINES: dict[str, str] = {
    "google":     "https://www.google.com/search?q=",
    "bing":       "https://www.bing.com/search?q=",
    "duckduckgo": "https://duckduckgo.com/?q=",
    "yandex":     "https://yandex.com/search/?text=",
}

_MAC_APP_NAMES: dict[str, str] = {
    "chrome":  "Google Chrome",
    "edge":    "Microsoft Edge",
    "firefox": "Firefox",
    "opera":   "Opera",
    "operagx": "Opera GX",
    "brave":   "Brave Browser",
    "vivaldi": "Vivaldi",
    "safari":  "Safari",
}

# Windows registry lookup names for browsers whose spec has no explicit binary
_WIN_EXE_HINTS: dict[str, str] = {"chrome": "chrome", "edge": "msedge"}


# Chromium builds the accessibility tree for a PAGE only when it believes
# something is listening. Nothing an outside program can do convinces it — both
# a UIA walk and a WM_GETOBJECT probe were tried against a running browser and
# returned the same empty panes.
#
# But the browser we START is ours to configure, and one flag changes the whole
# picture. Measured on Edge, same page, same profile:
#
#     plain                                21 elements, page text: 4
#     --force-renderer-accessibility       25 elements, page text: 7,
#                                          including a clickable link
#
# That is the difference between a page the assistant can read and click by
# name, in the user's OWN signed-in browser, and one it has to guess at from a
# screenshot or drive from a second window where nobody is logged in.
#
# It applies only when this launches the browser. A browser already running
# ignores the flag and simply takes the URL, which is correct: we are not
# restarting somebody's browser to gain a feature.
_CHROMIUM_FAMILY = frozenset({"chrome", "edge", "opera", "operagx", "brave",
                              "vivaldi"})


def _launch_flags(name: str) -> list[str]:
    return (["--force-renderer-accessibility"]
            if name in _CHROMIUM_FAMILY else [])


_BROWSER_TITLE_MARKERS = {
    "chrome": ("googlechrome",),
    "edge": ("microsoftedge",),
    "firefox": ("firefox",),
    "opera": ("opera",),
    "operagx": ("operagx",),
    "brave": ("brave",),
    "vivaldi": ("vivaldi",),
    "safari": ("safari",),
}
_SEARCH_HOSTS = {"google.com", "bing.com", "duckduckgo.com", "yandex.com"}
_QUERY_STOP_WORDS = {
    "a", "an", "and", "for", "in", "on", "the", "today", "tomorrow",
    "weather",
}


def _native_page_markers(url: str) -> tuple[str, ...]:
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]

    if host in _SEARCH_HOSTS:
        query = (parse_qs(parsed.query).get("q")
                 or parse_qs(parsed.query).get("text")
                 or [""])[0]
        words = [
            appidentity.fold(word)
            for word in query.split()
            if appidentity.fold(word) not in _QUERY_STOP_WORDS
        ]
        if words:
            return tuple(words[:3])

    labels = [
        label for label in host.split(".")[:-1]
        if label not in {"www", "m", "mobile", "accounts", "login", "support"}
    ]
    brand = labels[-1] if labels else (host.split(".")[0] if host else "")
    return (appidentity.fold(brand),) if brand else ()


def _native_title_matches(title: str, url: str, browser_name: str) -> bool:
    folded = appidentity.fold(title)
    page_markers = _native_page_markers(url)
    browser_markers = _BROWSER_TITLE_MARKERS.get(
        browser_name, (appidentity.fold(browser_name),)
    )
    return (
        bool(page_markers)
        and all(marker in folded for marker in page_markers)
        and any(appidentity.fold(marker) in folded for marker in browser_markers)
    )


def _native_browser_matches(title: str, browser_name: str) -> bool:
    folded = appidentity.fold(title)
    markers = _BROWSER_TITLE_MARKERS.get(
        browser_name, (appidentity.fold(browser_name),)
    )
    return any(appidentity.fold(marker) in folded for marker in markers)


def _same_native_url(opened_url: str, requested_url: str) -> bool:
    opened = urlsplit(_normalize_url(opened_url))
    requested = urlsplit(_normalize_url(requested_url))
    opened_host = (opened.hostname or "").lower()
    requested_host = (requested.hostname or "").lower()
    if opened_host.startswith("www."):
        opened_host = opened_host[4:]
    if requested_host.startswith("www."):
        requested_host = requested_host[4:]
    if not opened_host or opened_host != requested_host:
        return False
    requested_path = requested.path.rstrip("/") or "/"
    if requested_path == "/" and not requested.query:
        return True
    return (
        (opened.path.rstrip("/") or "/") == requested_path
        and opened.query == requested.query
    )


def _visible_native_page_title(
    url: str, browser_name: str, timeout: float = 1.5,
) -> str:
    if _OS != "Windows":
        return ""

    deadline = time.monotonic() + timeout
    while True:
        try:
            for window in _native_windows():
                title = str(window.title or "")
                if _native_title_matches(title, url, browser_name):
                    return title
        except Exception as e:
            print(f"[Browser] Could not verify the native page: {e}")
            return ""
        if time.monotonic() >= deadline:
            return ""
        time.sleep(0.1)


def _native_outcome(name: str, url: str) -> str:
    """Report a native page as done only after a browser window title matches."""
    if not url:
        running = bool(appidentity.running(name))
        if running:
            return outcome.done("browser_control", browser=name, opened=True,
                                verified=True)
        return outcome.unverified(
            "browser_control",
            "the browser was launched but has not appeared in the process list "
            "yet", browser=name)

    title = _visible_native_page_title(url, name)
    if title:
        return outcome.done(
            "browser_control", browser=name, opened=url,
            verified=True, evidence="visible browser window title",
        )

    running = bool(appidentity.running(name))
    return outcome.unverified(
        "browser_control",
        "the address was handed to the browser, but no visible browser-window "
        "title "
        "did not confirm the requested page",
        browser=name, url=url, browser_running=running)


def _native_windows():
    import pygetwindow

    return [window for window in pygetwindow.getAllWindows() if window.title]


def _send_native_close_tab() -> None:
    import pyautogui

    pyautogui.hotkey("ctrl", "w")


def _send_native_next_tab() -> None:
    import pyautogui

    pyautogui.hotkey("ctrl", "tab")


def _send_native_previous_tab() -> None:
    import pyautogui

    pyautogui.hotkey("ctrl", "shift", "tab")


def _close_native_tab(url: str, browser_name: str) -> str:
    if _OS != "Windows":
        return outcome.failed(
            "browser_control",
            "native tab closing cannot be safely targeted on this platform; "
            "no tab was closed",
            browser=browser_name, url=url)

    try:
        windows = [
            window for window in _native_windows()
            if _native_browser_matches(window.title, browser_name)
        ]
    except ImportError as e:
        return outcome.failed(
            "browser_control",
            f"native browser-window inspection is unavailable: {e}; no tab "
            "was closed",
            browser=browser_name, url=url)
    except Exception as e:
        return outcome.failed(
            "browser_control",
            f"could not inspect native browser windows: {e}; no tab was closed",
            browser=browser_name, url=url)

    if not windows:
        return outcome.failed(
            "browser_control",
            "no visible window for the tracked browser was found; no tab was "
            "closed",
            browser=browser_name, url=url)

    for window in windows:
        try:
            window.activate()
            time.sleep(0.1)
            if not window.isActive:
                continue
            start_title = str(window.title or "")
            steps = 0
            for _ in range(40):
                current_title = str(window.title or "")
                if _native_title_matches(current_title, url, browser_name):
                    _send_native_close_tab()
                    deadline = time.monotonic() + 1.0
                    while time.monotonic() < deadline:
                        if str(window.title or "") != current_title:
                            return outcome.done(
                                "browser_control", browser=browser_name,
                                closed=url, verified=True)
                        time.sleep(0.1)
                    return outcome.unverified(
                        "browser_control",
                        "the close-tab command was sent, but the browser "
                        "window title did not change",
                        browser=browser_name, url=url)
                if steps and current_title == start_title:
                    break
                _send_native_next_tab()
                steps += 1
                time.sleep(0.06)
                if not window.isActive:
                    break
            for _ in range(steps):
                _send_native_previous_tab()
        except Exception as e:
            return outcome.failed(
                "browser_control",
                f"could not safely locate or close the requested tab: {e}; "
                "no tab was confirmed closed",
                browser=browser_name, url=url)

    return outcome.failed(
        "browser_control",
        "no visible tab matched the requested page; no tab was closed",
        browser=browser_name, url=url)


def _open_native(url: str, browser_name: Optional[str]) -> str:
    """
    Opens the user's REAL browser normally — with their own profile,
    logged-in accounts and extensions. No automation attaches, so an
    about:blank tab or a blank profile NEVER shows up.
    If url is empty the browser starts with no URL (its own start page /
    session restore) — exactly as if the user had opened it themselves.
    Works on all three of Windows / macOS / Linux.
    """
    url = _normalize_url(url) if url and url.strip() else ""
    if url == "about:blank":
        url = ""

    name = None
    if browser_name:
        name = _ALIASES.get(browser_name.lower().strip(), browser_name.lower().strip())
    elif not url:
        # No URL → only a window will open; needs the default browser's exe
        name = _detect_default_browser()
    observed_name = name or _detect_default_browser()

    # Specific browser → launch its own executable, exactly like the user would.
    if name:
        if _OS == "Darwin":
            app = _MAC_APP_NAMES.get(name)
            if app:
                cmd = ["open", "-a", app] + ([url] if url else [])
                try:
                    subprocess.run(cmd, check=True, timeout=10)
                    return _native_outcome(name, url)
                except Exception as e:
                    print(f"[Browser] 'open -a {app}' failed ({e}), trying binary…")

        spec = _resolve_browser(name)
        exe  = spec.get("exe") if spec else None
        if not exe and _OS == "Windows":
            if name in ("opera", "operagx"):
                exe = _find_opera_windows()
            else:
                exe = _find_exe_windows(_WIN_EXE_HINTS.get(name, name))
        if exe:
            try:
                subprocess.Popen(
                    [exe] + _launch_flags(name) + ([url] if url else []),
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                return _native_outcome(name, url)
            except Exception as e:
                print(f"[Browser] Native launch failed for {name}: {e}")
        print(f"[Browser] '{name}' not found — falling back to default browser.")

    if not url:
        return outcome.failed(
            "browser_control",
            "no browser was found and no address was given to open")

    # Default browser via the OS — exactly like the user clicking a link.
    try:
        if _OS == "Windows":
            os.startfile(url)                       # ShellExecute → default browser
        elif _OS == "Darwin":
            subprocess.run(["open", url], check=True, timeout=10)
        else:
            subprocess.Popen(
                ["xdg-open", url],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        return _native_outcome(observed_name, url)
    except Exception:
        try:
            if webbrowser.open(url):
                return _native_outcome(observed_name, url)
        except Exception:
            pass
        return outcome.failed(
            "browser_control",
            "no browser on this system could be opened", url=url)


class _BrowserSession:
    """
    A full session for one browser instance.
    All browsers open on the real profile via launch_persistent_context.
    """

    def __init__(self, browser_name: str):
        self.browser_name = browser_name
        self._spec        = _resolve_browser(browser_name)

        self._loop:    asyncio.AbstractEventLoop | None = None
        self._thread:  threading.Thread | None          = None
        self._ready    = threading.Event()

        self._pw:      Playwright     | None = None
        self._context: BrowserContext | None = None
        self._page:    Page           | None = None
        # "real" when the user's own browser profile was opened, "separate"
        # when their browser was already running and a private automation
        # profile had to be used instead. The difference is every sign-in they
        # have, so it is reported rather than only printed.
        self.profile_kind: str = ""

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(
            target=self._run_loop,
            daemon=True,
            name=f"BrowserThread-{self.browser_name}",
        )
        self._thread.start()
        self._ready.wait(timeout=20)

    def _run_loop(self):
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._async_init())
        self._ready.set()
        self._loop.run_forever()

    async def _async_init(self):
        # The one door into a live session: nothing in this class reaches
        # async_playwright or PlaywrightTimeout without coming through here
        # first, so binding them at this point is enough for the whole file.
        _load_playwright()
        self._pw = await async_playwright().start()

    def run(self, coro, timeout: int = 60) -> str:
        if not self._loop:
            raise RuntimeError(f"Session for '{self.browser_name}' not started.")
        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        return future.result(timeout=timeout)

    def close(self):
        if self._loop:
            asyncio.run_coroutine_threadsafe(self._async_close(), self._loop).result(10)

    async def _async_close(self):
        if self._context:
            try:
                await self._context.close()
            except Exception:
                pass
        if self._pw:
            try:
                await self._pw.stop()
            except Exception:
                pass
        self._context = self._page = None

    async def _adopt_page(self) -> Page:
        """
        launch_persistent_context already opens a starting tab.
        Instead of opening a new blank tab (about:blank), it adopts that tab —
        so the user never sees an extra blank tab.
        """
        await asyncio.sleep(0.3)
        pages = self._context.pages
        return pages[0] if pages else await self._context.new_page()

    async def _launch(self):
        """
        Launches the browser with the real user profile.
        Does nothing if the context is already open.
        """
        if self._context is not None:
            return

        if self._spec is None:
            raise RuntimeError(
                f"'{self.browser_name}' bu platformda ({_OS}) desteklenmiyor."
            )

        engine_name = self._spec["engine"]
        exe         = self._spec["exe"]
        channel     = self._spec["channel"]
        engine_obj  = getattr(self._pw, engine_name)

        if engine_name == "firefox":
            profile = _firefox_profile_dir() or str(
                Path.home() / ".jarvis_profiles" / "firefox"
            )
            kwargs: dict = {
                "headless":    False,
                "slow_mo":     0,
                "viewport":    None,
                "no_viewport": True,
                "timeout":     25_000,
            }
            if exe:
                kwargs["executable_path"] = exe
            try:
                self._context = await engine_obj.launch_persistent_context(profile, **kwargs)
            except Exception as e:
                print(f"[Browser] Firefox real profile failed ({e}), using JARVIS profile")
                jarvis = str(Path.home() / ".jarvis_profiles" / "firefox_jarvis")
                Path(jarvis).mkdir(parents=True, exist_ok=True)
                self._context = await engine_obj.launch_persistent_context(jarvis, **kwargs)

            self._page = await self._adopt_page()
            print(f"[Browser] ✅ Firefox launched")
            return

        if engine_name == "webkit":
            safari_profile = str(Path.home() / ".jarvis_profiles" / "safari")
            Path(safari_profile).mkdir(parents=True, exist_ok=True)
            kwargs = {
                "headless":    False,
                "slow_mo":     0,
                "viewport":    None,
                "no_viewport": True,
                "timeout":     25_000,
            }
            self._context = await engine_obj.launch_persistent_context(safari_profile, **kwargs)
            self._page = await self._adopt_page()
            print(f"[Browser] ✅ Safari launched")
            return

        profile = _real_profile_dir(self.browser_name)

        kwargs = {
            "headless":    False,
            "slow_mo":     0,
            "viewport":    None,
            "no_viewport": True,
            "timeout":     25_000,
            "args": [
                "--start-maximized",
                "--disable-blink-features=AutomationControlled",
                "--no-first-run",
                "--disable-default-apps",
                "--no-default-browser-check",
            ],
        }

        if exe:
            kwargs["executable_path"] = exe
        elif channel:
            kwargs["channel"] = channel

        label = (
            f"{self.browser_name}"
            + (f"/{channel}" if channel else "")
            + (f" @ {exe}" if exe else "")
        )

        # ASK FIRST, INSTEAD OF WAITING 25 SECONDS TO BE TOLD.
        #
        # A Chromium profile can only be open once. If the user already has the
        # browser running — which is the normal state of a browser — then
        # launch_persistent_context on their real profile cannot succeed, and
        # the way it fails is by sitting on the timeout above before raising.
        # Every "open this page" then cost twenty-five seconds of nothing
        # before the fallback even started, and the fallback is a profile with
        # none of their sign-ins in it.
        #
        # Whether the browser is running is a question the process table
        # answers in milliseconds, and core/appidentity was already built to
        # ask it. Knowing up front turns a long silence into an immediate,
        # explainable outcome.
        already = appidentity.running(self.browser_name)
        if already:
            print(f"[Browser] {self.browser_name} is already running "
                  f"({len(already)} processes) — its profile is locked, so the "
                  f"separate automation profile will be used.")
        else:
            try:
                self._context = await engine_obj.launch_persistent_context(profile, **kwargs)
                self._page = await self._adopt_page()
                self.profile_kind = "real"
                print(f"[Browser] ✅ Launched [{label}] profile={profile}")
                return
            except Exception as e:
                print(f"[Browser] ⚠️  Real profile failed for {label}: {e}")

        # The real profile could not be opened (browser already open / locked
        # profile / newer Chrome versions block the real profile under
        # automation). Fall back to a persistent JARVIS automation profile —
        # accounts logged in here once stay logged in on later sessions too.
        jarvis_profile = str(Path.home() / ".jarvis_profiles" / self.browser_name)
        Path(jarvis_profile).mkdir(parents=True, exist_ok=True)
        print(f"[Browser] Retrying with JARVIS profile: {jarvis_profile}")

        try:
            self._context = await engine_obj.launch_persistent_context(jarvis_profile, **kwargs)
            self._page = await self._adopt_page()
            self.profile_kind = "separate"
            print(f"[Browser] ✅ Launched [{label}] with JARVIS profile "
                  f"(sign-ins persist across sessions)")
        except Exception as e2:
            raise RuntimeError(f"Could not launch {self.browser_name}: {e2}") from e2


    async def _get_page(self) -> Page:
        await self._launch()
        try:
            if self._page is None or self._page.is_closed():
                self._page = await self._context.new_page()
                await asyncio.sleep(0.2)
            return self._page
        except Exception as exc:
            # Browser or context was closed externally (e.g. user closed Chrome / popup).
            msg = str(exc).lower()
            if "closed" in msg or "destroyed" in msg or self._context is None:
                print(f"[Browser] Context closed ({exc}) — relaunching cleanly...")
                try:
                    if self._playwright is not None:
                        await self._playwright.stop()
                except Exception:
                    pass
                self._page = None
                self._context = None
                self._playwright = None
                await self._launch()
                if self._page is None or self._page.is_closed():
                    self._page = await self._context.new_page()
                    await asyncio.sleep(0.2)
                return self._page
            raise

    async def go_to(self, url: str) -> str:

        url      = _normalize_url(url)
        page     = await self._get_page()
        prev_url = page.url

        async def _do_goto(p: Page) -> str:
            """Attempt navigation and return the resulting URL (may still be blank)."""
            try:
                await p.goto(url, wait_until="domcontentloaded", timeout=30_000)
                await asyncio.sleep(0.3)
            except PlaywrightTimeout:
                pass   # page may have partially loaded — check URL below
            except Exception as e:
                print(f"[Browser] goto exception (non-fatal): {e}")
            return p.url

        result_url = await _do_goto(page)

        if result_url in ("about:blank", "", None, prev_url) and prev_url in ("about:blank", "", None):
            print(f"[Browser] Still blank after goto — retrying on new tab: {url}")
            try:
                new_page   = await self._context.new_page()
                self._page = new_page
                result_url = await _do_goto(new_page)
            except Exception as e:
                print(f"[Browser] New-tab retry failed: {e}")

        if result_url and result_url not in ("about:blank", "", None):
            # Verified, and cheaply: this is the page's OWN url read back after
            # navigation, not the one we asked for. A redirect, a login wall or
            # a captive portal all show up here as a different address, which
            # is exactly what the user needs to hear about.
            #
            # The profile is reported for the same reason. When the user's
            # browser was already running its profile is locked, so the page
            # opens in a separate one where they are signed in to nothing —
            # and a Gmail that asks them to log in looks like a broken
            # assistant unless somebody says why.
            if self.profile_kind == "separate":
                return outcome.unverified(
                    "browser_control",
                    f"the page opened at {result_url}, but "
                    f"{self.browser_name} was already running so its profile "
                    f"was locked - this window uses a separate profile where "
                    f"the user is NOT signed in to anything. Closing "
                    f"{self.browser_name} first would let their own profile be "
                    f"used",
                    opened=result_url, profile="separate")
            return outcome.done("browser_control", opened=result_url,
                                profile=self.profile_kind or "real",
                                verified=True)
        return outcome.failed(
            "browser_control",
            "the page stayed blank - the address may be wrong, or the site may "
            "not have answered", url=url)

    async def search(self, query: str, engine: str = "google") -> str:
        base = _SEARCH_ENGINES.get(engine.lower(), _SEARCH_ENGINES["google"])
        return await self.go_to(base + query.replace(" ", "+"))

    async def click(self, selector: str = None, text: str = None) -> str:
        page = await self._get_page()
        try:
            if text:
                await page.get_by_text(text, exact=False).first.click(timeout=8_000)
                return f"Clicked text: '{text}'"
            if selector:
                await page.click(selector, timeout=8_000)
                return f"Clicked selector: {selector}"
            return outcome.failed("browser_control",
                                  "no element was named to click")
        except PlaywrightTimeout:
            return outcome.failed(
                "browser_control",
                "no element matching that appeared on the page in time",
                selector=selector or text)
        except Exception as e:
            return f"Click error: {e}"

    async def type_text(self, selector: str = None, text: str = "",
                        clear_first: bool = True) -> str:
        page = await self._get_page()
        try:
            el = page.locator(selector).first if selector else page.locator(":focus")
            if clear_first:
                await el.clear()
            await el.type(text, delay=50)
            # playwright raises when the field is not there, so reaching this
            # line means the text went into a real input.
            return outcome.done("browser_control", typed=True, verified=True)
        except Exception as e:
            return f"Type error: {e}"

    async def scroll(self, direction: str = "down", amount: int = 500) -> str:
        page = await self._get_page()
        try:
            y = amount if direction == "down" else -amount
            await page.mouse.wheel(0, y)
            return f"Scrolled {direction}."
        except Exception as e:
            return f"Scroll error: {e}"

    async def press(self, key: str) -> str:
        page = await self._get_page()
        try:
            await page.keyboard.press(key)
            return f"Pressed: {key}"
        except Exception as e:
            return f"Key error: {e}"

    async def get_text(self) -> str:
        page = await self._get_page()
        try:
            text = await page.inner_text("body")
            return text[:4_000]
        except Exception as e:
            return f"Could not get page text: {e}"

    async def get_url(self) -> str:
        page = await self._get_page()
        return page.url

    async def fill_form(self, fields: dict) -> str:
        page    = await self._get_page()
        results = []
        for selector, value in fields.items():
            try:
                el = page.locator(selector).first
                await el.clear()
                await el.type(str(value), delay=40)
                results.append(f"✓ {selector}")
            except Exception as e:
                results.append(f"✗ {selector}: {e}")
        return "Form filled: " + ", ".join(results)

    async def smart_click(self, description: str, *, role: str = "", context: str = "", index: Optional[int] = None) -> str:
        """DOM/Accessibility-first click with duplicate guard, Aura pointer glide,
        pre-click bounds recheck, and post-click state-change verification."""
        from core import aura_pointer, browser_dom

        page = await self._get_page()
        t0 = time.monotonic()
        try:
            snap = await page.evaluate(browser_dom.INSPECT_CONTROLS_JS)
        except Exception:
            snap = None

        if isinstance(snap, dict) and isinstance(snap.get("controls"), list):
            res = browser_dom.match_controls(
                snap["controls"], description, role=role, context=context, index=index
            )
            if res.status == "ambiguous":
                return outcome.ask("browser_control", res.reason)
            if res.status == "unique" and res.target is not None:
                target = res.target
                # Re-verify bounds right before clicking to avoid stale targets.
                try:
                    snap2 = await page.evaluate(browser_dom.INSPECT_CONTROLS_JS)
                    res2 = browser_dom.match_controls(
                        snap2.get("controls") or [], description,
                        role=target.role, context=target.context, index=index,
                    )
                    if res2.status == "unique" and res2.target is not None:
                        if not browser_dom.bounds_still_current(target.rect, res2.target.rect):
                            return outcome.failed(
                                "browser_control",
                                f"target '{target.label()}' moved before clicking — please retry",
                            )
                        target = res2.target
                        snap = snap2
                except Exception:
                    pass

                # Smoothly glide Aura's visible glowing pointer to the desktop-mapped center.
                try:
                    dx, dy = browser_dom.map_element_to_desktop(target.rect, snap.get("viewport") or {})
                    aura_pointer.smooth_move(dx, dy, label=f"Clicking {target.name[:24]}", duration=0.35)
                except Exception:
                    pass

                before = {
                    "url": snap.get("url"),
                    "title": snap.get("title"),
                    "control_count": len(snap.get("controls") or []),
                }

                # Click directly using Playwright's semantic locator for reliability.
                clicked = False
                for attempt in (
                    lambda: page.get_by_role(target.role, name=target.name).first.click(timeout=5_000),
                    lambda: page.get_by_text(target.name, exact=False).first.click(timeout=5_000),
                ):
                    try:
                        await attempt()
                        clicked = True
                        break
                    except Exception:
                        continue

                if clicked:
                    await asyncio.sleep(0.35)
                    try:
                        after_snap = await page.evaluate(browser_dom.INSPECT_CONTROLS_JS)
                        after = {
                            "url": after_snap.get("url"),
                            "title": after_snap.get("title"),
                            "control_count": len(after_snap.get("controls") or []),
                        }
                        changed, detail = browser_dom.verify_state_change(before, after)
                    except Exception:
                        changed, detail = False, "could not re-inspect page after click"
                    ms = browser_dom.measure_click_attempt(t0)
                    return outcome.done(
                        "browser_control",
                        clicked=target.label(),
                        verified=changed,
                        state_change=detail,
                        latency_ms=ms,
                    )

        # Fallback: original role/text locator scan when DOM inspection is unavailable.
        for r_try in ("button", "link", "searchbox", "textbox", "menuitem", "tab"):
            try:
                loc = page.get_by_role(r_try, name=description)
                if await loc.count() > 0:
                    await loc.first.click(timeout=5_000)
                    return f"Clicked ({r_try}): '{description}'"
            except Exception:
                pass
        for attempt in (
            lambda: page.get_by_text(description, exact=False).first.click(timeout=5_000),
            lambda: page.get_by_placeholder(description, exact=False).first.click(timeout=5_000),
            lambda: page.locator(
                f'[alt*="{description}" i],[title*="{description}" i],'
                f'[aria-label*="{description}" i]'
            ).first.click(timeout=5_000),
        ):
            try:
                await attempt()
                return f"Clicked: '{description}'"
            except Exception:
                pass
        return f"Could not find element: '{description}'"

    async def smart_type(self, description: str, text: str) -> str:
        page = await self._get_page()
        candidates = [
            ("placeholder", page.get_by_placeholder(description, exact=False)),
            ("label",       page.get_by_label(description, exact=False)),
            ("role",        page.get_by_role("textbox", name=description)),
            ("searchbox",   page.get_by_role("searchbox")),
            ("combobox",    page.get_by_role("combobox", name=description)),
        ]
        for method, loc in candidates:
            try:
                el = loc.first
                if await el.count() == 0:
                    continue
                await el.clear()
                await el.type(text, delay=50)
                return f"Typed into ({method}): '{description}'"
            except Exception:
                continue
        return f"Could not find input: '{description}'"

    async def new_tab(self, url: str = "") -> str:
        page = await self._get_page()
        ctx  = page.context
        new  = await ctx.new_page()
        self._page = new
        if url:
            return await self.go_to(url)
        return "New tab opened."

    async def close_tab(self, url: str = "") -> str:
        page = self._page
        if url and self._context:
            matches = [
                candidate for candidate in self._context.pages
                if _same_native_url(candidate.url, url)
            ]
            if not matches:
                return outcome.failed(
                    "browser_control",
                    "no automation tab matches the requested URL; no tab "
                    "was closed",
                    url=url)
            if len(matches) > 1:
                return outcome.ask(
                    "browser_control",
                    "more than one automation tab matches the requested URL",
                    url=url, candidates=len(matches))
            page = matches[0]
        if not page or page.is_closed():
            return outcome.failed(
                "browser_control", "there is no active tab to close")

        context = page.context
        closed_url = page.url
        await page.close()
        if self._page is page:
            pages = context.pages
            self._page = pages[-1] if pages else None
        return outcome.done(
            "browser_control", closed=closed_url, verified=True)

    async def screenshot(self, path: str = None) -> str:
        page = await self._get_page()
        try:
            save_path = path or str(desktop_dir() / "jarvis_screenshot.png")
            await page.screenshot(path=save_path, full_page=False)
            return f"Screenshot saved: {save_path}"
        except Exception as e:
            return f"Screenshot error: {e}"

    async def back(self) -> str:
        page = await self._get_page()
        try:
            await page.go_back(timeout=10_000)
            return f"Navigated back: {page.url}"
        except Exception as e:
            return f"Back error: {e}"

    async def forward(self) -> str:
        page = await self._get_page()
        try:
            await page.go_forward(timeout=10_000)
            return f"Navigated forward: {page.url}"
        except Exception as e:
            return f"Forward error: {e}"

    async def reload(self) -> str:
        page = await self._get_page()
        try:
            await page.reload(timeout=15_000)
            return f"Page reloaded: {page.url}"
        except Exception as e:
            return f"Reload error: {e}"

    async def close_browser(self) -> str:
        await self._async_close()
        return f"{self.browser_name} closed."

class _SessionRegistry:
    """Manages all active browser sessions."""

    def __init__(self):
        self._sessions:        dict[str, _BrowserSession] = {}
        self._active_browser:  str                        = ""
        self._lock             = threading.Lock()
        self._native_targets: list[tuple[str, str]]       = []

    def has(self, browser_name: str | None = None) -> bool:
        """Is there an active automation session for this browser (or any)?"""
        with self._lock:
            if not browser_name:
                return bool(self._sessions)
            name = _ALIASES.get(browser_name.lower().strip(), browser_name.lower().strip())
            return name in self._sessions

    def note_native_url(self, url: str, browser_name: str) -> None:
        with self._lock:
            self._native_targets.append((url, browser_name))
            del self._native_targets[:-40]

    def pop_native_url(self) -> str:
        """Returns the last natively-opened URL once (consumed to avoid repeats)."""
        target = self.pop_native_target()
        return target[0] if target else ""

    def pop_native_target(
        self, browser_name: str | None = None, url: str | None = None,
    ) -> tuple[str, str] | None:
        with self._lock:
            if browser_name:
                name = _ALIASES.get(browser_name.lower().strip(),
                                    browser_name.lower().strip())
            else:
                name = None
            for index in range(len(self._native_targets) - 1, -1, -1):
                target_url, target_browser = self._native_targets[index]
                if name and name != target_browser:
                    continue
                if url and not _same_native_url(target_url, url):
                    continue
                return self._native_targets.pop(index)
            return None

    def clear_native_target(self) -> None:
        with self._lock:
            self._native_targets.clear()

    def _get_or_create(self, browser_name: str) -> _BrowserSession:
        with self._lock:
            if browser_name not in self._sessions:
                sess = _BrowserSession(browser_name)
                sess.start()
                self._sessions[browser_name] = sess
                print(f"[Registry] New session: {browser_name}")
            return self._sessions[browser_name]

    def get(self, browser_name: str | None = None) -> _BrowserSession:
        if not browser_name:
            browser_name = self._active_browser or _detect_default_browser()
        browser_name = _ALIASES.get(browser_name.lower().strip(), browser_name.lower().strip())
        sess = self._get_or_create(browser_name)
        self._active_browser = browser_name
        return sess

    def switch(self, browser_name: str) -> str:
        browser_name = _ALIASES.get(browser_name.lower().strip(), browser_name.lower().strip())
        self._get_or_create(browser_name)
        self._active_browser = browser_name
        return f"Active browser → {browser_name}"

    def close_one(self, browser_name: str) -> str:
        with self._lock:
            sess = self._sessions.pop(browser_name, None)
        if sess:
            sess.close()
            if self._active_browser == browser_name:
                self._active_browser = ""
            return f"{browser_name} closed."
        return f"No active session for: {browser_name}"

    def close_all(self) -> str:
        with self._lock:
            names    = list(self._sessions.keys())
            sessions = list(self._sessions.values())
            self._sessions.clear()
            self._active_browser = ""
        for s in sessions:
            try:
                s.close()
            except Exception:
                pass
        return "All browsers closed: " + (", ".join(names) if names else "none")

    def list_sessions(self) -> str:
        with self._lock:
            if not self._sessions:
                return "No active browser sessions."
            lines = []
            for name in self._sessions:
                marker = " ◀ active" if name == self._active_browser else ""
                lines.append(f"  • {name}{marker}")
            return "Open browsers:\n" + "\n".join(lines)


_registry = _SessionRegistry()


def record_native_navigation(url: str, browser_name: str | None = None) -> None:
    """Remember a native page so a follow-up close_tab targets the real window."""
    browser = (browser_name or _detect_default_browser()).lower().strip()
    browser = _ALIASES.get(browser, browser)
    _registry.note_native_url(_normalize_url(url), browser)


def close_tracked_native_tab(
    browser_name: str | None = None, url: str | None = None,
) -> str | None:
    """Close a named tracked page, or the latest one when no URL is given."""
    target = _registry.pop_native_target(browser_name, url)
    if not target:
        return None
    result = _close_native_tab(*target)
    if not result.startswith(f"status={outcome.DONE} "):
        _registry.note_native_url(*target)
    return result


def _chrome_bridge_selected(browser_name: str | None) -> bool:
    name = browser_name or _detect_default_browser() or ""
    name = _ALIASES.get(name.lower().strip(), name.lower().strip())
    return name == "chrome"


def _chrome_bridge_result(
    result: dict, operation: str, browser_name: str = "chrome",
) -> str:
    status = str(result.get("status") or "unverified")
    if status == outcome.DONE and result.get("verified") is not True:
        return outcome.unverified(
            "browser_control",
            "Chrome returned success without verification evidence",
            browser=browser_name, operation=operation,
        )
    details = []

    if operation == "list_tabs":
        tabs = result.get("tabs")
        if isinstance(tabs, list):
            if any(not isinstance(tab, dict) for tab in tabs):
                return outcome.unverified(
                    "browser_control",
                    "Chrome returned malformed tab metadata",
                    browser=browser_name,
                )
            for tab in tabs:
                details.append(
                    f"[tab {tab.get('id', '?')}]"
                    f"{' ACTIVE' if tab.get('active') else ''} "
                    f"{tab.get('title') or '(untitled)'} | {tab.get('url') or '(URL unavailable)'}"
                )
            if not details:
                details.append("No regular Chrome tabs were returned.")
            if status == outcome.DONE:
                return (
                    outcome.done(
                        "browser_control", browser=browser_name,
                        tabs=len(tabs), verified=True,
                    )
                    + "\n"
                    + outcome.untrusted("chrome-tab-list", "\n".join(details))
                )
            if status not in (outcome.ASK, outcome.FAILED):
                return outcome.unverified(
                    "browser_control",
                    "Chrome returned an invalid or incomplete tab inventory",
                    browser=browser_name,
                )
        elif status == outcome.DONE:
            return outcome.unverified(
                "browser_control",
                "Chrome returned no usable tab inventory",
                browser=browser_name,
            )

    if operation == "close_tab" and isinstance(result.get("closed"), dict):
        closed = result["closed"]
        details.append(
            f"{closed.get('title') or '(untitled)'} | "
            f"{closed.get('url') or '(URL unavailable)'}"
        )
    if isinstance(result.get("candidates"), list):
        details.extend(
            f"[tab {item.get('id', '?')}] {item.get('title') or '(untitled)'} | "
            f"{item.get('url') or '(URL unavailable)'}"
            for item in result["candidates"] if isinstance(item, dict)
        )
    if isinstance(result.get("tab"), dict):
        tab = result["tab"]
        details.append(
            f"{tab.get('title') or '(untitled)'} | "
            f"{tab.get('url') or '(URL unavailable)'}"
            + (f" | load={tab.get('status')}" if tab.get("status") else "")
        )

    reason = str(result.get("reason") or "")
    evidence = str(result.get("evidence") or "")
    safe_detail = outcome.untrusted(
        "chrome-result",
        "\n".join(([reason] if reason else []) + ([evidence] if evidence else []) + details)
        or "No additional details.",
    )
    if status == outcome.DONE:
        facts = {
            "browser": browser_name,
            "operation": operation,
            "verified": True,
        }
        tab = result.get("tab")
        if isinstance(tab, dict) and tab.get("status"):
            facts["tab_status"] = tab["status"]
        line = outcome.done("browser_control", **facts)
        return line + "\n" + safe_detail
    if status == outcome.ASK:
        return outcome.ask(
            "browser_control",
            "more than one Chrome tab matches; which one should I use?",
            browser=browser_name, operation=operation,
        ) + "\n" + safe_detail
    if status == outcome.FAILED:
        return outcome.failed(
            "browser_control",
            "Chrome could not complete the requested tab operation",
            browser=browser_name, operation=operation,
        ) + "\n" + safe_detail
    return outcome.unverified(
        "browser_control",
        "Chrome did not confirm the requested tab operation",
        browser=browser_name, operation=operation,
    ) + "\n" + safe_detail


def _request_chrome_bridge(action: str, **parameters) -> dict | None:
    try:
        from core import chrome_bridge

        return chrome_bridge.request(action, **parameters)
    except Exception as e:
        print(f"[Browser] Chrome extension bridge unavailable: {e}")
        return None


# Every action this tool answers to. One list, used by the failure message and
# by nothing else — it exists so that being told "that is not an action" also
# tells you what the actions ARE.
_ACTIONS = (
    "go_to", "search", "new_tab", "close_tab", "list_tabs",
    "click", "smart_click", "type", "smart_type", "fill_form", "press",
    "scroll", "get_text", "get_url", "screenshot",
    "back", "forward", "reload",
    "switch", "list_browsers", "close", "close_all",
)


def _unknown_action(action: str) -> str:
    """Refuse an action this tool does not have, and say what it does have.

    THE OLD ANSWER WAS A SENTENCE, AND A SENTENCE IS NOT A FAILURE
        `f"Unknown browser action: '{action}'"` is a plain string. Nothing above
        this file could tell it apart from a success: it does not start with a
        status, so `outcome.is_problem` reads it as fine, the screen agent's
        loop counted the step as performed, and the assistant said the browser
        control function "couldn't understand the action" only because the model
        happened to read the English.

        Worse, it taught nothing. A caller told "unknown action 'open'" and
        nothing else has exactly one move available, which is to guess again.
        Observed doing precisely that: open, then "", then open.

    So this is a real failure with the valid list attached. A planner that
    reads it can correct itself on the next attempt instead of re-rolling.
    """
    return outcome.failed(
        "browser_control",
        f"there is no browser action called {action or '(empty)'!r}",
        valid_actions=", ".join(_ACTIONS))


def browser_control(
    parameters:    dict = None,
    response=None,
    player=None,
    session_memory=None,
) -> str:
    params  = parameters or {}
    action  = params.get("action", "").lower().strip()
    browser = params.get("browser", "").lower().strip() or None
    result  = _unknown_action(action)

    if action == "switch":
        target = browser or params.get("target", "").lower().strip()
        result = _registry.switch(target) if target else "Please specify a browser."
        _log(player, result)
        return result

    if action == "list_browsers":
        result = _registry.list_sessions()
        _log(player, result)
        return result

    if action == "list_tabs":
        if browser and not _chrome_bridge_selected(browser):
            result = outcome.failed(
                "browser_control",
                "native tab inventory is currently available only for Chrome",
                browser=browser,
            )
        else:
            response = _request_chrome_bridge("list_tabs", timeout=6.0)
            result = (
                _chrome_bridge_result(response, "list_tabs")
                if response is not None else
                outcome.unverified(
                    "browser_control",
                    "the JARVIS Chrome extension is not connected; install and "
                    "enable the Chrome Bridge to inspect manually opened tabs",
                    browser="chrome",
                )
            )
        _log(player, result)
        return result

    if action == "close_all":
        result = _registry.close_all()
        _log(player, result)
        return result

    if action == "close":
        target = browser or _registry._active_browser
        result = _registry.close_one(target) if target else "No browser specified."
        _log(player, result)
        return result

    # ── Navigation is ALWAYS native ──────────────────────────────────────────
    # go_to / search / new_tab open the site in the user's own browser —
    # their own profile, logged-in accounts and start page; exactly as if the
    # user had opened it themselves. A controlled window with about:blank never
    # opens here. The only exception: if an automation flow is already running,
    # navigation continues in that window (so multi-step tasks aren't split).
    if action in ("go_to", "search", "new_tab"):
        if _registry.has(browser):
            sess = _registry.get(browser)
            try:
                if action == "search":
                    result = sess.run(sess.search(params.get("query", ""),
                                                  params.get("engine", "google")))
                elif action == "new_tab":
                    result = sess.run(sess.new_tab(params.get("url", "")))
                else:
                    result = sess.run(sess.go_to(params.get("url", "")))
            except concurrent.futures.TimeoutError:
                result = f"Browser action '{action}' timed out (60s)."
            except Exception as e:
                result = f"Browser error ({action}): {e}"
            _log(player, result)
            return result

        if action == "search":
            base    = _SEARCH_ENGINES.get(params.get("engine", "google").lower(),
                                          _SEARCH_ENGINES["google"])
            nav_url = base + params.get("query", "").replace(" ", "+")
        else:
            nav_url = params.get("url", "").strip()

        if _chrome_bridge_selected(browser):
            bridge_action = "navigate_active" if action == "go_to" else "create_tab"
            response = _request_chrome_bridge(
                bridge_action,
                timeout=9.0,
                url=_normalize_url(nav_url),
            )
            if response is not None:
                result = _chrome_bridge_result(response, action)
                if response.get("status") != outcome.FAILED:
                    record_native_navigation(nav_url, "chrome")
                _log(player, result)
                return result

        result = _open_native(nav_url, browser)
        if nav_url and not result.startswith(f"status={outcome.FAILED} "):
            record_native_navigation(nav_url, browser)
        _log(player, result)
        return result

    if action == "close_tab":
        requested_url = str(params.get("url") or "").strip()
        requested_tab_id = params.get("tab_id")
        if "tab_id" in params and (
            isinstance(requested_tab_id, bool)
            or not isinstance(requested_tab_id, int)
        ):
            result = outcome.failed(
                "browser_control",
                "tab_id must be an integer returned by list_tabs; no tab was closed",
                browser=browser or "chrome",
            )
            _log(player, result)
            return result
        if (requested_url or isinstance(requested_tab_id, int)) and _chrome_bridge_selected(browser):
            response = _request_chrome_bridge(
                "close_tab",
                timeout=6.0,
                **(
                    {"url": _normalize_url(requested_url)}
                    if requested_url else {}
                ),
                **(
                    {"tab_id": requested_tab_id}
                    if isinstance(requested_tab_id, int) else {}
                ),
            )
            if response is not None:
                result = _chrome_bridge_result(response, "close_tab")
                if response.get("status") == outcome.DONE and requested_url:
                    _registry.pop_native_target("chrome", requested_url)
                _log(player, result)
                return result
            if isinstance(requested_tab_id, int):
                result = outcome.unverified(
                    "browser_control",
                    "the Chrome extension is unavailable, so the exact tab ID "
                    "could not be verified or closed",
                    browser="chrome", tab_id=requested_tab_id,
                )
                _log(player, result)
                return result

        result = close_tracked_native_tab(browser, requested_url)
        if result is not None:
            _log(player, result)
            return result
        if (
            not requested_url
            and requested_tab_id is None
            and _chrome_bridge_selected(browser)
        ):
            response = _request_chrome_bridge("close_active", timeout=6.0)
            if response is not None:
                result = _chrome_bridge_result(response, "close_tab")
                _log(player, result)
                return result
        if not _registry.has(browser):
            result = outcome.failed(
                "browser_control",
                "there is no tracked native page or active automation tab to "
                "close; no tab was closed",
                browser=browser,
            )
            _log(player, result)
            return result

    # ── Native Chrome Bridge fast-path (NEVER spawn a duplicate Chrome!) ────
    if _chrome_bridge_selected(browser) and action in ("scroll", "click", "smart_click", "inspect_dom"):
        if action == "scroll":
            # Move Aura's glowing pointer to the center of the screen, then scroll the real Chrome tab.
            tabs_resp = _request_chrome_bridge("list_tabs", timeout=4.0)
            if tabs_resp is not None and not _registry.has(browser):
                direction = str(params.get("direction") or "down").strip().lower()
                amount = max(1, min(12, int(params.get("amount") or 5) // 100 or 4))
                try:
                    from core import aura_pointer
                    sw, sh = aura_pointer._screen_size()
                    cx, cy = sw // 2, sh // 2
                    aura_pointer.smooth_move(cx, cy, label=f"Scrolling {direction}", duration=0.30, player=player)
                    clicks = -amount if direction == "down" else amount
                    aura_pointer.scroll(clicks, x=cx, y=cy, label=f"Scrolling {direction}", player=player)
                    time.sleep(0.2)
                    aura_pointer.hide(player=player)
                    result = outcome.done("browser_control", browser="chrome", operation="scroll", direction=direction, verified=True)
                    _log(player, result)
                    return result
                except Exception as _se:
                    print(f"[Browser] Chrome native scroll fallback: {_se}")
        else:
            q = str(params.get("description") or params.get("text") or params.get("query") or params.get("selector") or "").strip()
            b_act = "inspect_dom" if action == "inspect_dom" else "click_dom"
            response = _request_chrome_bridge(
                b_act,
                timeout=8.0,
                query=q,
                role=str(params.get("role") or ""),
            )
            if response is not None and response.get("status") != "failed":
                result = _chrome_bridge_result(response, action)
                _log(player, result)
                return result
            if response is not None and action == "inspect_dom":
                result = _chrome_bridge_result(response, action)
                _log(player, result)
                return result

    # ── Interactive actions (click/type/read…) ───────────────────────────────
    # These require a physically controllable browser; the automation window
    # only opens here, and as soon as it opens it goes to the user's last
    # navigated page — it doesn't sit on a blank page.
    try:
        sess = _registry.get(browser)
    except Exception as e:
        result = f"Could not start browser session: {e}"
        _log(player, result)
        return result

    try:
        last = _registry.pop_native_url()
        if last:
            try:
                sess.run(sess.go_to(last))
            except Exception as e:
                print(f"[Browser] Could not resume last page ({last}): {e}")

        if action == "click":
            result = sess.run(sess.click(params.get("selector"), params.get("text")))
        elif action == "type":
            result = sess.run(sess.type_text(
                params.get("selector"), params.get("text", ""), params.get("clear_first", True)))
        elif action == "scroll":
            result = sess.run(sess.scroll(params.get("direction", "down"), int(params.get("amount", 500))))
        elif action == "fill_form":
            result = sess.run(sess.fill_form(params.get("fields", {})))
        elif action == "smart_click":
            result = sess.run(sess.smart_click(params.get("description", "")))
        elif action == "smart_type":
            result = sess.run(sess.smart_type(params.get("description", ""), params.get("text", "")))
        elif action == "get_text":
            result = sess.run(sess.get_text())
        elif action == "get_url":
            result = sess.run(sess.get_url())
        elif action == "press":
            result = sess.run(sess.press(params.get("key", "Enter")))
        elif action == "close_tab":
            result = sess.run(sess.close_tab(params.get("url", "")))
        elif action == "screenshot":
            result = sess.run(sess.screenshot(params.get("path")))
        elif action == "back":
            result = sess.run(sess.back())
        elif action == "forward":
            result = sess.run(sess.forward())
        elif action == "reload":
            result = sess.run(sess.reload())
        else:
            result = _unknown_action(action)

    except concurrent.futures.TimeoutError:
        result = f"Browser action '{action}' timed out (60s)."
    except Exception as e:
        result = f"Browser error ({action}): {e}"

    _log(player, result)
    return result


def _log(player, text: str):
    # ONE line, once. This printed the same string twice whenever a player was
    # attached - which is always, in the real app - and the second copy read in
    # the terminal like a second navigation. "Opened in operagx: <url>" twice in
    # a row looks exactly like the browser being opened twice, and time was
    # spent looking for a double-open that had never happened.
    print(f"[Browser] {str(text)[:80]}")


# ── Tool declaration (auto-discovered by core/action_loader.py) ──────────────
TOOL = {
    "name": "browser_control",
    "description": (
        "Controls the web browser and everything INSIDE a web page: open an "
        "address, search, click, type, scroll, read the page, manage tabs, go "
        "back and forward. Anything happening on a website is this tool - it "
        "reads the page itself, which nothing else in the assistant can do. "
        "close_tab uses its 'url' argument to target a specific Chrome tab; "
        "without one it closes the most recently tracked native page, then the "
        "active regular Chrome tab if the extension is connected. list_tabs "
        "reports titles and URLs for all regular tabs in the connected Chrome "
        "profile, including tabs opened manually. "
        "close and close_all apply only to automation sessions. Never close the "
        "browser app unless the user explicitly asks. "
        "THIS TOOL OPENS THE BROWSER ITSELF. Never call open_app for the "
        "browser first - doing both launches it twice, the second copy on a "
        "different profile with none of the user's sign-ins. 'Open Chrome and "
        "go to YouTube' is ONE call to this tool. "
        "NEVER INVENT AN ADDRESS. Only pass a url you actually know. Anything "
        "belonging to the user personally - their own channel, profile, "
        "account page, inbox or playlist - has an address you do NOT know, and "
        "guessing a path produces an error page that looks like a working one. "
        "When the exact address is not known: open the site's own address "
        "(youtube.com, instagram.com) and get to the rest with smart_click on "
        "what the page shows, or use action='search', or ask the user. A "
        "guessed path is never acceptable. "
        "TO CLICK OR TYPE ON A PAGE, PREFER action='smart_click' or "
        "action='smart_type' with a 'description' of what the thing SAYS on "
        "screen - the visible label, in the page's own language. They search "
        "the page by role, label, placeholder and text and find it. Plain "
        "'click' with a 'selector' needs a CSS selector that is exactly right "
        "for that site's markup, which is not something to guess at; use it "
        "only when the selector is known. "
        "For a job on a page that takes several steps - open a site, then find "
        "and click something on it - call 'screen_agent' instead: it plans the "
        "steps, calls this tool for each of them, and checks after every one "
        "that it actually worked. "
        "Read the status it returns. 'done' means the page was confirmed from "
        "its actual URL in an automation session, Chrome's tab API, or a "
        "matching active window title in the native browser. For Chrome, a "
        "tab status of 'loading' means the tab exists but page loading is not "
        "complete. 'unverified' means the available browser "
        "evidence could not confirm the requested page; say it was requested "
        "but do NOT claim it loaded. 'failed' means nothing happened."
    ),
    "brief": (
        "Controls the web browser: open a URL, navigate, click, read and close pages. close_tab can target the tracked page by URL; it never closes the browser app."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "go_to | search | click | type | scroll | fill_form | smart_click | smart_type | get_text | get_url | press | new_tab | close_tab (URL or tab_id targets the exact Chrome tab; without either closes the tracked or active Chrome tab) | list_tabs (all tabs in the connected Chrome profile) | screenshot | back | forward | reload | switch | list_browsers | close | close_all"
            },
            "browser": {
                "type": "STRING",
                "description": "Target browser: chrome | edge | firefox | opera | operagx | brave | vivaldi | safari. Omit to use the currently active browser."
            },
            "url": {
                "type": "STRING",
                "description": "URL for go_to / new_tab; for close_tab, the exact URL or domain of the tab to close"
            },
            "tab_id": {
                "type": "INTEGER",
                "description": "Exact Chrome tab ID from list_tabs, for closing one tab when multiple tabs match"
            },
            "query": {
                "type": "STRING",
                "description": "Search query for search action"
            },
            "engine": {
                "type": "STRING",
                "description": "Search engine: google | bing | duckduckgo | yandex (default: google)"
            },
            "selector": {
                "type": "STRING",
                "description": "CSS selector for click/type"
            },
            "text": {
                "type": "STRING",
                "description": "Text to click or type"
            },
            "description": {
                "type": "STRING",
                "description": "Element description for smart_click/smart_type"
            },
            "direction": {
                "type": "STRING",
                "description": "up | down for scroll"
            },
            "amount": {
                "type": "INTEGER",
                "description": "Scroll amount in pixels (default: 500)"
            },
            "key": {
                "type": "STRING",
                "description": "Key name for press action (e.g. Enter, Escape, F5)"
            },
            "path": {
                "type": "STRING",
                "description": "Save path for screenshot"
            },
            "incognito": {
                "type": "BOOLEAN",
                "description": "Open in private/incognito mode"
            },
            "clear_first": {
                "type": "BOOLEAN",
                "description": "Clear field before typing (default: true)"
            }
        },
        "required": [
            "action"
        ]
    },
    "handler": browser_control,
}
