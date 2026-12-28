"""Windows Search guards exercised without touching a real pointer or process."""
from itertools import count
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from actions import open_app as app
from core import aura_pointer as pointer


@pytest.fixture
def desktop(monkeypatch):
    monkeypatch.setattr(app, "_SYSTEM", "Windows")
    monkeypatch.setattr(app, "_PYAUTOGUI", False)
    monkeypatch.setattr(app, "get_assistant_name", lambda: "Aura")
    monkeypatch.setattr(app, "time", SimpleNamespace(
        monotonic=count(0, .1).__next__, sleep=Mock()))
    monkeypatch.setattr(app.installed_apps, "find", lambda _: SimpleNamespace(name="Notepad"))
    monkeypatch.setattr(app.appidentity, "wait_for_launch", Mock(return_value=None))
    monkeypatch.setitem(app._LAUNCHERS, "Windows", Mock(return_value=True))
    monkeypatch.setattr(app, "_verified_button", Mock(return_value=True))
    monkeypatch.setattr(app, "_search_foreground", Mock(return_value=(15, 20)))
    monkeypatch.setattr(app, "_search_ready", Mock(return_value=True))
    for name, value in [("reset_abort", None), ("is_aborted", False),
                        ("find_windows_search_box", (10, 20)), ("click", True),
                        ("type_text", True), ("hotkey", True), ("hide", None)]:
        monkeypatch.setattr(pointer, name, Mock(return_value=value))
    return app._LAUNCHERS["Windows"]


def launch():
    return app._launch_and_verify(Mock(), "Notepad", "notepad.exe", set(), notify=False)


def test_poll_focus_and_verified_app(desktop):
    app._search_foreground.side_effect = [None, (15, 20), (15, 20), (15, 20), (15, 20), (15, 20)]
    app._search_ready.side_effect = [True, False, True]
    app.appidentity.wait_for_launch.return_value = SimpleNamespace(label="Notepad")
    assert launch().startswith("status=done")
    assert pointer.type_text.call_args.args == ("Notepad",)
    assert pointer.hotkey.call_args.args == ("enter",)
    assert app.time.sleep.call_count == 2
    desktop.assert_not_called()
    pointer.hide.assert_called_once()


@pytest.mark.parametrize("failure", ["early", "after_typing", "before_enter", "aborted"])
def test_changed_focus_or_cancel_stops_search(desktop, failure):
    surface = (15, 20)
    if failure == "early":
        app._search_foreground.side_effect = [surface, None]
    elif failure == "after_typing":
        app._search_foreground.side_effect = [surface, surface, (15, 21)]
    elif failure == "before_enter":
        app._search_foreground.side_effect = [surface, surface, surface, (99, 20)]
    else:
        pointer.is_aborted.return_value = True
    assert launch().startswith("status=failed")
    if failure in {"early", "aborted"}:
        pointer.type_text.assert_not_called()
    pointer.hotkey.assert_not_called()
    desktop.assert_not_called()
    pointer.hide.assert_called_once()


@pytest.mark.parametrize("uncertain", [True, False, RuntimeError("unknown")])
def test_enter_never_retried_when_app_unconfirmed(desktop, uncertain):
    if isinstance(uncertain, Exception):
        pointer.hotkey.side_effect = uncertain
    else:
        pointer.hotkey.return_value = uncertain
    assert launch().startswith("status=unverified")
    pointer.hotkey.assert_called_once()
    app.appidentity.wait_for_launch.assert_called_once()
    desktop.assert_not_called()


@pytest.mark.parametrize("unavailable", ["taskbar", "focus", "result"])
def test_direct_fallback_only_without_enter(desktop, unavailable):
    if unavailable == "taskbar":
        app._verified_button.return_value = False
    elif unavailable == "focus":
        app._search_foreground.return_value = None
    else:
        app._search_ready.side_effect = lambda hwnd, query: query == ""
    assert launch().startswith("status=unverified")
    desktop.assert_called_once_with("notepad.exe")
    if unavailable == "taskbar":
        pointer.click.assert_not_called()
    if unavailable != "result":
        pointer.type_text.assert_not_called()
    pointer.hotkey.assert_not_called()


@pytest.mark.parametrize("name", ["Notepad\nOther", "Note", "Notepad.exe /a", "unlisted app"])
def test_no_arbitrary_search_input(desktop, name):
    assert not app._pointer_search_launch(Mock(), name)
    assert not app._desktop_search(name)
    pointer.click.assert_not_called()
    pointer.type_text.assert_not_called()


@pytest.mark.parametrize("cancelled", [True, False])
def test_browser_fallback_respects_escape_and_never_assumes_page_open(monkeypatch, desktop, cancelled):
    monkeypatch.setattr(pointer, "smooth_move", Mock(return_value=not cancelled))
    monkeypatch.setattr(app, "shutil", SimpleNamespace(which=lambda _: "chrome.exe"))
    monkeypatch.setattr(app, "os", SimpleNamespace(path=SimpleNamespace(isfile=lambda _: True)))
    monkeypatch.setattr(app, "subprocess", Mock())
    monkeypatch.setitem(sys.modules, "webbrowser", Mock())
    result = app._open_in_chrome_fallback(None, "GitHub")
    if cancelled:
        assert result.startswith("status=failed")
        app.subprocess.Popen.assert_not_called()
    else:
        assert result.startswith("status=unverified")
        app.subprocess.Popen.assert_called_once()


@pytest.mark.parametrize("path,expected", [
    (r"C:\Windows\SystemApps\Search\SearchHost.exe", (15, 20)),
    (r"C:\Windows\SystemApps\Search\Other.exe", None),
    (r"C:\Windows\SystemAppsCopy\SearchHost.exe", None),
    (r"C:\Users\test\SearchHost.exe", None),
])
def test_real_search_process_path_only(monkeypatch, path, expected):
    monkeypatch.setenv("SystemRoot", r"C:\Windows")
    monkeypatch.setitem(sys.modules, "win32gui", SimpleNamespace(
        GetForegroundWindow=lambda: 15, IsWindowVisible=lambda _: True))
    monkeypatch.setitem(sys.modules, "win32process", SimpleNamespace(
        GetWindowThreadProcessId=lambda _: (1, 20)))
    monkeypatch.setitem(sys.modules, "psutil", SimpleNamespace(
        Process=lambda _: SimpleNamespace(exe=lambda: path)))
    assert app._search_foreground() == expected


def test_selected_exact_application_only(monkeypatch):
    control = Mock()
    control.get_value.return_value = "notepad"
    item = Mock()
    window = Mock()
    window.descendants.side_effect = lambda control_type: [control if control_type == "Edit" else item]
    fake = Mock()
    fake.Desktop.return_value.window.return_value.wrapper_object.return_value = window
    monkeypatch.setitem(sys.modules, "pywinauto", fake)
    for label in ["Notepad, web", "Notepad++, app", "Notepad.txt"]:
        item.window_text.return_value = label
        assert not app._search_ready(15, "Notepad")
    item.window_text.return_value = "Notepad, App"
    assert app._search_ready(15, "Notepad")
    item.is_selected.return_value = False
    assert not app._search_ready(15, "Notepad")
