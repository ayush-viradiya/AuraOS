import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from actions import computer_control
from core.screenact import Point
from core.screenview import Element, ROLE_BUTTON


class ComputerControlScreenTests(unittest.TestCase):
    def test_exact_accessibility_label_avoids_vision_and_screenshot(self):
        target = Element(
            eid=1, role=ROLE_BUTTON, name="Save", value="",
            left=20, top=30, width=80, height=30,
        )
        view = SimpleNamespace(elements=[target])
        with patch("core.screenview.look", return_value=view), \
             patch("core.screenview.capture") as capture, \
             patch("core.gemini.call") as vision:
            found, error = computer_control._screen_target("Save")

        self.assertIs(found, target)
        self.assertEqual(error, "")
        capture.assert_not_called()
        vision.assert_not_called()

    def test_visual_fallback_uses_foreground_monitor_and_converts_coordinates(self):
        view = SimpleNamespace(elements=[], window_rect=(1050, 100, 800, 600))
        monitor = {"left": 1000, "top": 0, "width": 2000, "height": 1200}
        image = Image.new("RGB", (3000, 1800), "white")
        response = SimpleNamespace(text="300,200,400,300")
        with patch("core.screenview.look", return_value=view), \
             patch("core.screenview.monitor_rect", return_value=monitor) as rect, \
             patch("core.screenview.capture",
                   return_value=(image, monitor, 1.5)) as capture, \
             patch("core.gemini.call", return_value=response) as vision:
            target, error = computer_control._screen_target("Save button")

        rect.assert_called_once_with(view)
        capture.assert_called_once_with(monitor)
        vision.assert_called_once()
        self.assertIsInstance(target, Point)
        self.assertEqual((target.x, target.y), (1271, 255))
        self.assertEqual(target.origin, "vision")
        self.assertEqual(error, "")
        self.assertIn("tightest rectangle", vision.call_args.args[0][1])
        self.assertEqual(vision.call_args.args[0][0].size, (1236, 936))

    def test_visual_fallback_uses_the_shared_gemini_model_chain(self):
        view = SimpleNamespace(elements=[], window_rect=(0, 0, 100, 100))
        monitor = {"left": 0, "top": 0, "width": 100, "height": 100}
        response = SimpleNamespace(text="40,40,60,60")
        with patch("core.screenview.look", return_value=view), \
             patch("core.screenview.monitor_rect", return_value=monitor), \
             patch("core.screenview.capture",
                   return_value=(Image.new("RGB", (100, 100), "white"),
                                 monitor, 1.0)), \
             patch("core.gemini.call", return_value=response):
            target, error = computer_control._screen_target("Save")

        self.assertIsNotNone(target)
        self.assertEqual(error, "")

    def test_vision_coordinates_outside_capture_are_rejected(self):
        view = SimpleNamespace(elements=[], window_rect=(0, 0, 100, 100))
        monitor = {"left": 0, "top": 0, "width": 100, "height": 100}
        with patch("core.screenview.look", return_value=view), \
             patch("core.screenview.monitor_rect", return_value=monitor), \
             patch("core.screenview.capture",
                   return_value=(Image.new("RGB", (100, 100), "white"),
                                 monitor, 1.0)), \
             patch("core.gemini.call",
                   return_value=SimpleNamespace(text="90,90,110,110")):
            target, error = computer_control._screen_target("Save")

        self.assertIsNone(target)
        self.assertIn("outside the screenshot", error)

    def test_screen_click_uses_guarded_screenact_and_reports_delivery(self):
        target = Element(
            eid=1, role=ROLE_BUTTON, name="Save", value="",
            left=20, top=30, width=80, height=30,
        )
        act = SimpleNamespace(
            ok=True, error="", origin="element",
        )
        with patch.object(computer_control, "_screen_target",
                          return_value=(target, "")), \
             patch("core.screenact.click", return_value=act) as click:
            result = computer_control.computer_control({
                "action": "screen_click",
                "description": "Save",
            })

        click.assert_called_once_with(target)
        self.assertTrue(result.startswith("status=done "))
        self.assertIn("delivered=true", result)

    def test_screen_click_requires_an_element_description(self):
        result = computer_control.computer_control({
            "action": "screen_click",
        })

        self.assertTrue(result.startswith("status=ask "))
        self.assertIn("Which visible control", result)

    def test_screen_find_keeps_its_coordinate_result_shape(self):
        target = Element(
            eid=1, role=ROLE_BUTTON, name="Save", value="",
            left=20, top=30, width=80, height=30,
        )
        with patch.object(computer_control, "_screen_target",
                          return_value=(target, "")):
            result = computer_control.computer_control({
                "action": "screen_find",
                "description": "Save",
            })

        self.assertEqual(result, "60,45")


if __name__ == "__main__":
    unittest.main()
