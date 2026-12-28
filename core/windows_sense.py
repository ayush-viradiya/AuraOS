"""
core/windows_sense.py — Comprehensive, context-aware operating intelligence for
Windows 10/11, web pages, social media, desktop software, and unknown UIs.

Instead of stuffing every possible app guide into every prompt (which slows
down planning and dilutes focus), `build_context_playbook(goal, window_title,
open_windows)` always includes the Universal UI Reasoning Playbook and
dynamically injects ONLY the deep domain playbooks relevant to the current
task and active window.
"""
from __future__ import annotations

import re
import sys

# Always included — compact, high-IQ reasoning for ANY app or random page.
UNIVERSAL_PLAYBOOK = """UNIVERSAL DESKTOP & UI REASONING PLAYBOOK:
- WINDOW & TASKBAR AWARENESS: Check `OPEN WINDOWS` and `TASKBAR APPS` FIRST. If an app is already running or minimized, use `switch_window` to restore & bring it forward — NEVER launch a duplicate copy!
- READING ANY UNKNOWN SCREEN (Layout Anatomy):
  1. Top bar / Header: window title, tabs, search bar, back/forward, profile/account menu, settings gear.
  2. Left / Right Sidebar: navigation sections, folders, chats, filters, explorer trees.
  3. Main Workspace: cards, feeds, tables, editors, canvas, forms, media players.
  4. Bottom Bar / Footer: submit/save/confirm buttons, playback bar, pagination, Taskbar, System Tray.
  5. Hidden Actions: look for `...` (More / kebab / ellipsis), gear icons, hamburger menus, or right-click context menus when the target button isn't visible.
- VISIBLE, HUMAN-LIKE CONTROL:
  * Prefer `click_names` for multi-button sequences and `click` with exact UIA `name` for single controls.
  * For text entry, click the real input/editor area first, then `type`.
  * Use only clean, standard shortcuts (`ctrl+n`, `ctrl+s`, `ctrl+l`, `ctrl+t`, `ctrl+f`, `ctrl+w`) when genuinely needed.
- POPUPS, LOADING & RECOVERY:
  * Blocking dialog / cookie banner / "Accept" / "Allow" / "Got it" / modal: inspect it carefully and dismiss/answer it BEFORE continuing the main goal.
  * Loading spinner / blank page: `wait` briefly instead of spam-clicking.
  * `NO_VISIBLE_CHANGE`: re-read the screenshot & UI list; try scrolling down/up, maximizing the window, opening `...` menu, or picking a different control name.
  * CAPTCHA / 2FA / Login / Banking / Payment: STOP and inform the user — NEVER attempt to bypass security or spend money.
- SUB-GOAL DISCIPLINE: Finish ONE part of the goal and verify the visible result in `DISPLAY / READABLE TEXT` before moving to the next app or step."""

_DOMAIN_PLAYBOOKS: dict[str, tuple[re.Pattern[str], str]] = {
    "windows_os": (
        re.compile(
            r"(?i)\b(file explorer|explorer|folder|directory|desktop|taskbar|start menu|"
            r"settings|control panel|task manager|recycle bin|downloads|documents|pictures|"
            r"wifi|wi-fi|bluetooth|volume|brightness|display|theme|dark mode|wallpaper|"
            r"terminal|powershell|cmd|command prompt|snipping|screenshot|zip|extract|rename|copy|move|delete)\b"
        ),
        """WINDOWS 10/11 OS & SYSTEM PLAYBOOK:
- File Explorer: `ctrl+l` focuses path/address bar (type exact path + Enter); `ctrl+f` searches current folder; `alt+left` / `alt+right` goes back/forward; `ctrl+shift+n` creates a new folder; double-click folders/files to open; `F2` renames.
- Open/Save File Dialogs: Use the `File name:` edit box + `Open`/`Save` button; check the left sidebar (`Desktop`, `Downloads`, `Documents`) to jump folders quickly.
- Windows Settings: Type in `Find a setting` search box (fastest path!) or navigate left sidebar (`System`, `Bluetooth & devices`, `Network & internet`, `Personalization`, `Apps`, `Privacy & security`).
- Task Manager: `Processes` tab shows CPU/RAM/GPU usage; select a process carefully before `End task` (never kill system processes).
- System Tray / Quick Settings (bottom-right): Wi-Fi, Bluetooth, Volume, Brightness, Focus, Battery, Clock/Calendar.
- Window Management: Minimized apps restore via `switch_window`; maximize if important controls are clipped off-screen.""",
    ),
    "builtin_apps": (
        re.compile(
            r"(?i)\b(calculator|calc|notepad|paint|photos|clock|alarm|timer|stopwatch|"
            r"media player|sound recorder|sticky notes|calendar|weather|mail)\b"
        ),
        """WINDOWS BUILT-IN APPS PLAYBOOK:
- Calculator: Click visible button names with `click_names` (`Zero`..`Nine`, `Plus`, `Minus`, `Multiply by`, `Divide by`, `Equals`, `Clear`, `Clear entry`, `Backspace`). Always read `DISPLAY / READABLE TEXT` (`Display is ...`) after `Equals` before chaining the next calculation!
- Notepad (Win11 tabbed): Single window with tabs! Use `ctrl+n` to open a new tab inside the existing Notepad window (never spawn a duplicate app window). Click the main editor area before typing; `ctrl+s` saves.
- Clock / Alarms / Timer: Switch left-side tabs (`Timer`, `Alarm`, `Stopwatch`, `World clock`); click `+` / `Add new` to create, fill duration/time, then click `Save` / `Start`.
- Paint / Photos: Top toolbar holds tools/shapes/colors (Paint) or zoom/rotate/crop/edit/delete (Photos).""",
    ),
    "browser_web": (
        re.compile(
            r"(?i)\b(chrome|edge|firefox|brave|browser|web|website|webpage|page|url|link|"
            r"search|google|bing|amazon|flipkart|shopping|cart|checkout|login|sign in|tab|"
            r"download|upload|form|dropdown|wikipedia|article|blog|news|github|chatgpt|gemini)\b"
        ),
        """WEB BROWSER & RANDOM WEBPAGE PLAYBOOK:
- Reuse the open browser window via `switch_window`. Use `ctrl+t` for a new tab, `ctrl+l` to focus the address bar (type URL or search query + Enter), `ctrl+w` to close a tab, `ctrl+tab` to switch tabs, `ctrl+f` to find text on the page.
- Page Navigation: Top navbar holds search/login/menus; main body holds articles, product cards, tables, or forms; scroll down progressively to reveal lazy-loaded content, pagination (`Next`, `Load more`), or submit buttons.
- Common Blocks & Popups: Cookie consent (`Accept all`, `Reject`, `Close X`), newsletter popups (`No thanks`, `X`), location/notification prompts (`Block` or `Allow` as appropriate).
- Forms & Filters: Fill text inputs cleanly, select dropdown options by clicking the dropdown first then the visible option, check checkboxes/radios explicitly, and review before clicking `Submit` / `Apply`.
- Shopping / Sensitive Web: You can browse, search, compare, and inspect products — NEVER complete payments, enter card/OTP details, or place final orders without explicit user confirmation.
- GitHub / Dev Sites: Top tabs (`Code`, `Issues`, `Pull requests`, `Actions`, `Settings`); use search box (`/` or top bar) to jump to repos/files.""",
    ),
    "social_media": (
        re.compile(
            r"(?i)\b(youtube|instagram|insta|facebook|fb|twitter|x\.com|tweet|reddit|linkedin|"
            r"pinterest|tiktok|snapchat|whatsapp|telegram|discord|slack|teams|gmail|email|mail|"
            r"post|comment|like|follow|subscribe|dm|message|chat|story|reel|video|channel|feed)\b"
        ),
        """SOCIAL MEDIA & MESSAGING PLAYBOOK:
- YouTube: Top search bar (`Search`) -> Enter -> click matching video title card; player controls include Play/Pause, Mute, Fullscreen, Captions, Skip Ad (when visible); scroll down for description/comments.
- Instagram / Facebook / X / LinkedIn / Reddit:
  * Nav bar / Left rail: `Home` (feed), `Search` / `Explore`, `Messages` / `DMs`, `Notifications`, `Profile`, `Create` / `+` / `Post`.
  * Feed cards: Author header, media/text body, action row (`Like` / `Heart` / `Upvote`, `Comment` / `Reply`, `Share` / `Repost`, `Save` / `Bookmark`).
  * Posting / Commenting / Following / Messaging: Draft text cleanly inside the real compose box, but PAUSE/CONFIRM before final irreversible `Post`, `Send`, `Publish`, or `Delete` actions!
- WhatsApp / Telegram / Discord / Slack:
  * Left pane: search bar + chat/channel list. Click the EXACT contact/channel name and verify the chat header matches BEFORE typing!
  * Bottom pane: message input box (`Type a message` / `Message #channel`) + Send button / Enter.
  * NEVER send auto-messages to the wrong person or unintended group chat.
- Gmail / Email: Left sidebar (`Inbox`, `Sent`, `Drafts`, `Compose`); top search bar filters mail; click a thread to read; `Reply` / `Forward` / `Compose` opens fields (`To`, `Subject`, Body). ALWAYS pause before clicking final `Send`!""",
    ),
    "software_pro": (
        re.compile(
            r"(?i)\b(vs\s*code|vscode|code|cursor|pycharm|intellij|word|excel|powerpoint|ppt|"
            r"pdf|acrobat|notion|obsidian|figma|canva|photoshop|blender|obs|audacity|vlc|spotify|steam|epic)\b"
        ),
        """DESKTOP SOFTWARE & PRODUCTIVITY PLAYBOOK:
- VS Code / Cursor / IDEs: Left activity bar (Explorer, Search, Source Control, Extensions); `ctrl+p` opens any file by name; `ctrl+shift+p` opens Command Palette; `ctrl+shift+n` opens a NEW window (`ctrl+n` opens an untitled tab inside the focused window); `ctrl+s` saves; bottom panel holds Terminal/Problems/Output. For building multi-file websites or code projects, create files directly via coding/file tools (`dev_agent`/`file_controller`) rather than typing code via GUI steps!
- Word / Docs / Notion / Obsidian: Click document body before typing; top ribbon/toolbar has formatting (Heading, Bold, Bullet list, Table, Export/PDF); `ctrl+s` saves.
- Excel / Sheets: Click exact cell/formula bar; Enter commits cell, Tab moves right; top ribbon holds Sort/Filter/Insert/Chart/AutoSum.
- PowerPoint / Canva / Figma: Left panel selects slides/pages/layers; center is the canvas; right panel edits properties/styles; top bar holds Share/Export/Present.
- Spotify / VLC / Media Players: Search bar finds tracks/playlists; bottom bar has Previous, Play/Pause, Next, Shuffle, Repeat, Volume.
- Steam / Epic: Library tab lists installed games; click game -> `Play` / `Update` / `Install`.""",
    ),
}

# Backwards-compatible default constant for callers/tests.
WINDOWS_SENSE_PROMPT = (
    UNIVERSAL_PLAYBOOK + "\n\n" + _DOMAIN_PLAYBOOKS["builtin_apps"][1]
)


def build_context_playbook(
    goal: str,
    window_title: str = "",
    open_windows: list[str] | None = None,
) -> str:
    """Return the universal playbook plus only the domain playbooks relevant right now."""
    context = " ".join([
        str(goal or ""),
        str(window_title or ""),
        " ".join(str(w) for w in (open_windows or [])),
    ])
    parts = [UNIVERSAL_PLAYBOOK]
    for _name, (pattern, text) in _DOMAIN_PLAYBOOKS.items():
        if pattern.search(context):
            parts.append(text)
    # If nothing specific matched (e.g. totally unknown custom app), add browser + OS basics
    # so the agent still has rich general Desktop/UI intuition.
    if len(parts) == 1:
        parts.append(_DOMAIN_PLAYBOOKS["windows_os"][1])
        parts.append(_DOMAIN_PLAYBOOKS["browser_web"][1])
    return "\n\n".join(parts)


def matched_domains(goal: str, window_title: str = "", open_windows: list[str] | None = None) -> list[str]:
    """Return names of domain playbooks selected for the given context (useful for tests/logs)."""
    context = " ".join([
        str(goal or ""),
        str(window_title or ""),
        " ".join(str(w) for w in (open_windows or [])),
    ])
    return [name for name, (pattern, _) in _DOMAIN_PLAYBOOKS.items() if pattern.search(context)]


_APP_ALIASES: dict[str, str] = {
    "calc": "Calculator",
    "calculator": "Calculator",
    "vscode": "Visual Studio Code",
    "vs code": "Visual Studio Code",
    "code": "Visual Studio Code",
    "chrome": "Google Chrome",
    "google chrome": "Google Chrome",
    "edge": "Microsoft Edge",
    "ms edge": "Microsoft Edge",
    "explorer": "File Explorer",
    "my computer": "File Explorer",
    "files": "File Explorer",
    "yt": "YouTube",
    "youtube": "YouTube",
    "wa": "WhatsApp",
    "whatsapp": "WhatsApp",
    "tg": "Telegram",
    "telegram": "Telegram",
    "notepad": "Notepad",
}


def canonical_app_name(name: str) -> str:
    """Normalize common Windows/app shorthand to canonical display names."""
    raw = str(name or "").strip()
    if not raw:
        return ""
    return _APP_ALIASES.get(raw.lower(), raw)


def list_taskbar_apps(max_items: int = 16) -> list[str]:
    """Read visible running/pinned button names from the Windows Taskbar (best-effort)."""
    if sys.platform != "win32":
        return []
    names: list[str] = []
    seen: set[str] = set()
    try:
        import win32gui
        from pywinauto import Desktop

        tray = win32gui.FindWindow("Shell_TrayWnd", None)
        if not tray:
            return []
        bar = Desktop(backend="uia").window(handle=tray)
        for ctrl in bar.descendants(control_type="Button"):
            if len(names) >= max_items:
                break
            try:
                nm = str(ctrl.element_info.name or "").strip()
                if not nm:
                    continue
                low = nm.lower()
                if low in seen or low in ("start", "search", "task view", "widgets", "show hidden icons"):
                    continue
                seen.add(low)
                names.append(nm[:60])
            except Exception:
                continue
    except Exception:
        return []
    return names
