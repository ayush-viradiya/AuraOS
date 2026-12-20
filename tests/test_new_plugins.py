import unittest
from pathlib import Path

from core.action_loader import discover_actions
from core.plugin_loader import discover_plugins


class NewPluginsAndActionsTests(unittest.TestCase):
    def test_all_expected_plugins_discover_cleanly(self):
        actions = discover_actions(Path("actions"))
        core_names = set(actions.names())
        reg = discover_plugins(Path("plugins"), core_names)
        names = {p["name"] for p in reg.list_for_ui() if p["valid"]}
        expected = {
            "image_studio",
            "telegram_remote",
            "whatsapp",
            "gmail",
            "calendar",
            "planet_watch",
            "face_lock",
            "gesture_control",
            "holo_desk",
            "screen_agent",
            "screen_vision",
            "pushup_counter",
            "knowledge_vault",
            "focus_timer",
            "network_guard",
            "git_workspace",
        }
        missing = expected - names
        self.assertEqual(missing, set(), f"Missing plugins: {missing}")

    def test_window_control_and_inspect_desktop_actions_present(self):
        actions = discover_actions(Path("actions"))
        names = set(actions.names())
        self.assertIn("window_control", names)
        self.assertIn("inspect_desktop", names)

    def test_knowledge_vault_and_calendar_roundtrip(self):
        actions = discover_actions(Path("actions"))
        reg = discover_plugins(Path("plugins"), set(actions.names()))
        kv_res = reg.run("knowledge_vault", {"action": "save", "title": "__test_note__", "content": "hello world"})
        self.assertIn("__test_note__", kv_res)
        kv_read = reg.run("knowledge_vault", {"action": "read", "title": "__test_note__"})
        self.assertIn("hello world", kv_read)
        reg.run("knowledge_vault", {"action": "delete", "title": "__test_note__"})

        cal_res = reg.run("calendar", {"action": "add", "title": "__test_event__", "start": "2026-12-20 10:00"})
        self.assertIn("__test_event__", cal_res)
        # Clean up test event
        import json
        p = Path("memory/calendar_events.json")
        if p.is_file():
            data = [e for e in json.loads(p.read_text(encoding="utf-8")) if e.get("title") != "__test_event__"]
            p.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def test_screen_vision_parse_and_highlight_overlay(self):
        from plugins import screen_vision
        boxes = screen_vision._parse_norm_boxes(
            '[{"box_2d": [100, 200, 180, 260], "label": "Call icon"}]'
        )
        self.assertEqual(len(boxes), 1)
        self.assertEqual(boxes[0]["label"], "Call icon")
        self.assertEqual(boxes[0]["left"], 200.0)

        from PyQt6.QtWidgets import QApplication
        import sys
        app = QApplication.instance() or QApplication(sys.argv)
        from gui.screen_highlight import ScreenHighlightOverlay
        ov = ScreenHighlightOverlay()
        for kind in ("box", "spotlight", "arrow", "circle", "underline"):
            ov.show_targets([{"kind": kind, "x": 100, "y": 100, "w": 48, "h": 48, "label": "TEST"}])
            self.assertTrue(ov.isVisible())
        ov.show_targets([{"kind": "sketch", "points": [[10, 10], [80, 80], [140, 40]]}])
        self.assertTrue(ov.isVisible())
        ov.clear_targets()
        self.assertFalse(ov.isVisible())


if __name__ == "__main__":
    unittest.main()
