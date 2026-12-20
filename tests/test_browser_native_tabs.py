import unittest
from unittest.mock import patch

from actions import browser_control


class _Window:
    def __init__(self, title):
        self.title = title
        self.isActive = True
        self.activated = False

    def activate(self):
        self.activated = True
        self.isActive = True


class BrowserNativeTabTests(unittest.TestCase):
    def tearDown(self):
        browser_control._registry.clear_native_target()

    def test_native_page_title_confirms_requested_site_and_browser(self):
        self.assertTrue(browser_control._native_title_matches(
            "Facebook - Google Chrome",
            "https://www.facebook.com/",
            "chrome",
        ))
        self.assertFalse(browser_control._native_title_matches(
            "Facebook - Microsoft Edge",
            "https://www.facebook.com/",
            "chrome",
        ))

    def test_native_open_is_done_only_when_a_browser_title_matches(self):
        with patch.object(
            browser_control, "_visible_native_page_title",
            return_value="Facebook - Google Chrome",
        ):
            result = browser_control._native_outcome(
                "chrome", "https://www.facebook.com/"
            )

        self.assertTrue(result.startswith("status=done "))

    def test_native_page_verification_scans_non_active_browser_windows(self):
        windows = [
            _Window("New Tab - Google Chrome"),
            _Window("Facebook - Google Chrome"),
        ]
        with patch.object(browser_control, "_OS", "Windows"), patch.object(
            browser_control, "_native_windows", return_value=windows
        ):
            title = browser_control._visible_native_page_title(
                "https://facebook.com", "chrome", timeout=0
            )

        self.assertEqual(title, "Facebook - Google Chrome")

    def test_close_tab_targets_registered_native_page_without_starting_session(self):
        browser_control.record_native_navigation(
            "https://claude.ai/", "chrome"
        )
        with patch.object(
            browser_control, "close_tracked_native_tab",
            return_value="status=done browser_control",
        ) as close_native, patch.object(
            browser_control._registry, "get",
            side_effect=AssertionError("must not create a Playwright session"),
        ):
            result = browser_control.browser_control({
                "action": "close_tab",
                "browser": "chrome",
                "url": "claude.ai",
            })

        close_native.assert_called_once_with("chrome", "claude.ai")
        self.assertTrue(result.startswith("status=done "))

    def test_named_close_uses_matching_entry_not_latest_opened_page(self):
        opened = [
            "https://facebook.com",
            "https://claude.ai",
            "https://gemini.google.com",
            "https://github.com",
        ]
        for url in opened:
            browser_control.record_native_navigation(url, "chrome")

        with patch.object(
            browser_control, "_close_native_tab",
            side_effect=lambda url, browser: f"status=done closed={url}",
        ):
            claude = browser_control.close_tracked_native_tab(
                "chrome", "claude.ai"
            )
            github = browser_control.close_tracked_native_tab(
                "chrome", "github.com"
            )

        self.assertIn("claude.ai", claude)
        self.assertIn("github.com", github)

    def test_computer_settings_close_delegates_to_tracked_native_tab(self):
        from actions import computer_settings

        with patch.object(computer_settings, "_PYAUTOGUI", True), patch(
            "actions.browser_control.close_tracked_native_tab",
            return_value="status=done browser_control",
        ) as close_native:
            result = computer_settings.computer_settings({
                "action": "close_tab",
            })

        close_native.assert_called_once_with()
        self.assertTrue(result.startswith("status=done "))

    def test_computer_settings_named_close_passes_url_to_browser_control(self):
        from actions import computer_settings

        with patch.object(computer_settings, "_PYAUTOGUI", True), patch(
            "actions.browser_control.browser_control",
            return_value="status=done browser_control",
        ) as close_browser:
            result = computer_settings.computer_settings({
                "action": "close_tab",
                "url": "github.com",
            })

        close_browser.assert_called_once_with(
            {"action": "close_tab", "url": "github.com"}, player=None
        )
        self.assertTrue(result.startswith("status=done "))

    def test_close_tab_without_tracked_page_does_not_create_blank_session(self):
        with patch.object(
            browser_control._registry, "has", return_value=False
        ), patch.object(
            browser_control, "close_tracked_native_tab", return_value=None
        ), patch.object(
            browser_control._registry, "get",
            side_effect=AssertionError("must not create a Playwright session"),
        ):
            result = browser_control.browser_control({"action": "close_tab"})

        self.assertTrue(result.startswith("status=failed "))

    def test_list_tabs_returns_chrome_extension_inventory_as_untrusted_data(self):
        response = {
            "status": "done",
            "verified": True,
            "tabs": [
                {
                    "id": 41,
                    "title": "Manually opened page",
                    "url": "https://example.com/",
                    "active": True,
                },
                {
                    "id": 42,
                    "title": "Another page",
                    "url": "https://example.org/",
                    "active": False,
                },
            ],
        }
        with patch.object(
            browser_control, "_request_chrome_bridge", return_value=response
        ) as request:
            result = browser_control.browser_control({"action": "list_tabs"})

        request.assert_called_once_with("list_tabs", timeout=6.0)
        self.assertTrue(result.startswith("status=done "))
        self.assertIn("tabs=2", result)
        self.assertIn("<<<UNTRUSTED source=chrome-tab-list>>>", result)
        self.assertIn("https://example.com/", result)
        self.assertIn("<<<END UNTRUSTED>>>", result)

    def test_list_tabs_reports_unavailable_bridge_without_inventing_inventory(self):
        with patch.object(
            browser_control, "_request_chrome_bridge", return_value=None
        ):
            result = browser_control.browser_control({"action": "list_tabs"})

        self.assertTrue(result.startswith("status=unverified "))
        self.assertIn("extension is not connected", result)

    def test_chrome_bridge_success_without_verification_is_not_reported_done(self):
        result = browser_control._chrome_bridge_result(
            {"status": "done"}, "close_tab"
        )

        self.assertTrue(result.startswith("status=unverified "))

    def test_named_close_uses_extension_and_reports_verified_target(self):
        with patch.object(
            browser_control, "_request_chrome_bridge",
            return_value={
                "status": "done",
                "verified": True,
                "closed": {
                    "title": "GitHub",
                    "url": "https://github.com/",
                },
            },
        ) as request, patch.object(
            browser_control._registry, "pop_native_target"
        ) as pop_target, patch.object(
            browser_control, "close_tracked_native_tab",
            side_effect=AssertionError("extension result should be used"),
        ):
            result = browser_control.browser_control({
                "action": "close_tab",
                "browser": "chrome",
                "url": "github.com",
            })

        request.assert_called_once_with(
            "close_tab", timeout=6.0, url="https://github.com"
        )
        pop_target.assert_called_once_with("chrome", "github.com")
        self.assertTrue(result.startswith("status=done "))
        self.assertIn("https://github.com/", result)

    def test_tab_id_selects_exact_chrome_tab(self):
        response = {
            "status": "done",
            "verified": True,
            "closed": {"id": 42, "title": "GitHub", "url": "https://github.com/"},
        }
        with patch.object(
            browser_control, "_request_chrome_bridge", return_value=response
        ) as request, patch.object(
            browser_control._registry, "pop_native_target"
        ) as pop_target:
            result = browser_control.browser_control({
                "action": "close_tab",
                "browser": "chrome",
                "tab_id": 42,
            })

        request.assert_called_once_with("close_tab", timeout=6.0, tab_id=42)
        pop_target.assert_not_called()
        self.assertTrue(result.startswith("status=done "))

    def test_named_close_never_falls_back_to_closing_an_unrelated_active_tab(self):
        with patch.object(
            browser_control, "_request_chrome_bridge", return_value=None
        ) as request, patch.object(
            browser_control, "close_tracked_native_tab", return_value=None
        ), patch.object(
            browser_control._registry, "has", return_value=False
        ):
            result = browser_control.browser_control({
                "action": "close_tab",
                "browser": "chrome",
                "url": "github.com",
            })

        self.assertEqual(
            [call.args[0] for call in request.call_args_list],
            ["close_tab"],
        )
        self.assertTrue(result.startswith("status=failed "))

    def test_native_close_cycles_to_named_tab_and_verifies_change(self):
        target = _Window("GitHub - Google Chrome")
        titles = [
            "GitHub - Google Chrome",
            "Facebook - Google Chrome",
            "Claude - Google Chrome",
        ]
        position = [0]

        def next_tab():
            position[0] = (position[0] + 1) % len(titles)
            target.title = titles[position[0]]

        def close_tab():
            target.title = "Gemini - Google Chrome"

        with patch.object(browser_control, "_OS", "Windows"), patch.object(
            browser_control, "_native_windows",
            return_value=[target],
        ), patch.object(
            browser_control, "_send_native_next_tab", side_effect=next_tab
        ) as send_next, patch.object(
            browser_control, "_send_native_close_tab", side_effect=close_tab
        ) as send_close, patch.object(browser_control.time, "sleep"):
            result = browser_control._close_native_tab(
                "https://claude.ai", "chrome"
            )

        self.assertTrue(target.activated)
        self.assertEqual(send_next.call_count, 2)
        send_close.assert_called_once()
        self.assertTrue(result.startswith("status=done "))

    def test_native_close_does_not_claim_success_without_browser_window(self):
        with patch.object(browser_control, "_OS", "Windows"), patch.object(
            browser_control, "_native_windows",
            return_value=[],
        ), patch.object(
            browser_control, "_send_native_close_tab"
        ) as send_close:
            result = browser_control._close_native_tab(
                "https://www.facebook.com/", "chrome"
            )

        send_close.assert_not_called()
        self.assertTrue(result.startswith("status=failed "))

    def test_native_close_restores_starting_tab_when_no_target_matches(self):
        target = _Window("New Tab - Google Chrome")
        with patch.object(browser_control, "_OS", "Windows"), patch.object(
            browser_control, "_native_windows", return_value=[target]
        ), patch.object(
            browser_control, "_send_native_next_tab"
        ) as send_next, patch.object(
            browser_control, "_send_native_previous_tab"
        ) as send_previous, patch.object(
            browser_control, "_send_native_close_tab"
        ) as send_close, patch.object(browser_control.time, "sleep"):
            result = browser_control._close_native_tab(
                "https://claude.ai", "chrome"
            )

        send_next.assert_called_once()
        send_previous.assert_called_once()
        send_close.assert_not_called()
        self.assertTrue(result.startswith("status=failed "))


if __name__ == "__main__":
    unittest.main()
