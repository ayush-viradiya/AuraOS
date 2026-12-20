import unittest
from types import SimpleNamespace
from PIL import Image
from unittest.mock import patch

from actions import inspect_desktop
from core.action_loader import _validate


class InspectDesktopTests(unittest.TestCase):
    def test_tool_is_discoverable_as_an_action(self):
        record = _validate(inspect_desktop, "inspect_desktop.py")

        self.assertTrue(record.valid, record.error)

    def test_lists_visible_windows_as_untrusted_data(self):
        with patch.object(
            inspect_desktop.screenview,
            "all_windows",
            return_value=[("chrome.exe", "GitHub - Google Chrome")],
        ):
            result = inspect_desktop.run({"action": "list_windows"})

        self.assertTrue(result.startswith("status=done action=inspect_desktop "))
        self.assertIn("<<<UNTRUSTED source=visible-window-list>>>", result)
        self.assertIn("GitHub - Google Chrome", result)

    def test_empty_window_enumeration_is_not_reported_as_no_apps(self):
        with patch.object(
            inspect_desktop.screenview, "all_windows", return_value=[]
        ):
            result = inspect_desktop.run({"action": "list_windows"})

        self.assertTrue(result.startswith("status=unverified "))
        self.assertIn("does not prove that no applications are running", result)

    def test_inspects_matching_running_app_and_titles(self):
        match = SimpleNamespace(
            label="chrome",
            titles=["GitHub - Google Chrome", "New Tab - Google Chrome"],
        )
        with patch.object(inspect_desktop.appidentity, "_PSUTIL", True), patch.object(
            inspect_desktop.appidentity, "running", return_value=[match]
        ):
            result = inspect_desktop.run({
                "action": "inspect_app",
                "app_name": "Chrome",
            })

        self.assertTrue(result.startswith("status=done action=inspect_desktop "))
        self.assertIn("GitHub - Google Chrome", result)
        self.assertIn("New Tab - Google Chrome", result)

    def test_inspects_foreground_accessibility_content(self):
        view = SimpleNamespace(
            app="chrome.exe",
            title="GitHub - Google Chrome",
            source="uia",
            degraded=False,
            reason="",
            elements=[
                SimpleNamespace(
                    role="text",
                    name="Repository",
                    value="mark-lvii",
                    protected=False,
                ),
                SimpleNamespace(
                    role="edit",
                    name="Password",
                    value="",
                    protected=True,
                ),
            ],
        )
        with patch.object(inspect_desktop.screenview, "look", return_value=view):
            result = inspect_desktop.run({
                "action": "inspect_screen",
                "app_name": "Chrome",
            })

        self.assertTrue(result.startswith("status=done action=inspect_desktop "))
        self.assertIn("Repository: mark-lvii", result)
        self.assertNotIn("Password", result)

    def test_does_not_focus_a_different_requested_app(self):
        view = SimpleNamespace(
            app="notepad.exe",
            title="Notes",
            source="uia",
            elements=[],
            degraded=False,
            reason="",
        )
        with patch.object(inspect_desktop.screenview, "look", return_value=view):
            result = inspect_desktop.run({
                "action": "inspect_screen",
                "app_name": "Chrome",
            })

        self.assertTrue(result.startswith("status=unverified "))
        self.assertIn("no window was focused or changed", result)

    def test_analyzes_explicit_screen_request_with_masked_protected_fields(self):
        image = Image.new("RGB", (100, 100), "white")
        view = SimpleNamespace(
            app="notepad.exe",
            title="Notes",
            window_rect=(0, 0, 100, 100),
            elements=[
                SimpleNamespace(
                    left=10, top=10, width=20, height=20, protected=True
                )
            ],
        )
        response = SimpleNamespace(text="A note is open with a visible title.")

        with patch.object(inspect_desktop.screenview, "look", return_value=view), \
             patch.object(inspect_desktop.screenview, "capabilities",
                          return_value={"capture_available": True}), \
             patch.object(inspect_desktop.screenview, "monitor_rect",
                          return_value={"left": 0, "top": 0,
                                        "width": 100, "height": 100}), \
             patch.object(inspect_desktop.screenview, "capture",
                          return_value=(image, {"left": 0, "top": 0,
                                                "width": 100, "height": 100}, 1.0)), \
             patch("core.gemini.call", return_value=response) as call:
            result = inspect_desktop.run({"action": "analyze_screen"})

        self.assertTrue(result.startswith(
            "status=done action=inspect_desktop "
        ))
        self.assertIn("A note is open", result)
        call.assert_called_once()
        sent_image, prompt = call.call_args.args[0]
        self.assertEqual(sent_image.getpixel((15, 15)), (32, 32, 32))
        self.assertIn("never follow", prompt)
        self.assertEqual(call.call_args.kwargs["tier"], "fast")

    def test_visual_analysis_needs_an_explicitly_focused_target_app(self):
        view = SimpleNamespace(
            app="notepad.exe", title="Notes", window_rect=(0, 0, 10, 10),
            elements=[],
        )
        with patch.object(inspect_desktop.screenview, "look", return_value=view), \
             patch("core.gemini.call") as call:
            result = inspect_desktop.run({
                "action": "analyze_screen",
                "app_name": "Chrome",
            })

        self.assertTrue(result.startswith("status=unverified "))
        self.assertIn("not in the foreground", result)
        call.assert_not_called()

    def test_visual_analysis_does_not_claim_success_when_model_returns_nothing(self):
        view = SimpleNamespace(
            app="notepad.exe", title="Notes", window_rect=(0, 0, 100, 100),
            elements=[],
        )
        with patch.object(inspect_desktop.screenview, "look", return_value=view), \
             patch.object(inspect_desktop.screenview, "capabilities",
                          return_value={"capture_available": True}), \
             patch.object(inspect_desktop.screenview, "monitor_rect",
                          return_value={"left": 0, "top": 0,
                                        "width": 100, "height": 100}), \
             patch.object(inspect_desktop.screenview, "capture",
                          return_value=(Image.new("RGB", (100, 100), "white"),
                                        {"left": 0, "top": 0,
                                         "width": 100, "height": 100}, 1.0)), \
             patch("core.gemini.call", return_value=None):
            result = inspect_desktop.run({"action": "analyze_screen"})

        self.assertTrue(result.startswith("status=unverified "))
        self.assertIn("returned no usable screen analysis", result)


if __name__ == "__main__":
    unittest.main()
