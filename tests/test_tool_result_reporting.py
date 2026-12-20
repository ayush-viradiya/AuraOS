import unittest
from unittest.mock import patch

from core import outcome
from core.action_loader import ActionRecord, ActionRegistry
from core.plugin_loader import PluginRecord, PluginRegistry


class ToolResultReportingTests(unittest.TestCase):
    def test_empty_handler_result_is_unverified_not_success(self):
        result = outcome.normalize_result("automation", None)

        self.assertTrue(result.startswith("status=unverified action=automation "))
        self.assertIn("completion could not be confirmed", result)

    def test_action_registry_preserves_handler_result(self):
        registry = ActionRegistry({
            "automation": ActionRecord(
                name="automation",
                valid=True,
                handler=lambda parameters: "status=done action=automation verified=true",
            )
        }, logger=lambda _message: None)

        self.assertEqual(
            registry.run("automation", {}),
            "status=done action=automation verified=true",
        )

    def test_action_registry_does_not_turn_empty_result_into_done(self):
        registry = ActionRegistry({
            "automation": ActionRecord(
                name="automation",
                valid=True,
                handler=lambda parameters: "",
            )
        }, logger=lambda _message: None)

        self.assertTrue(
            registry.run("automation", {}).startswith(
                "status=unverified action=automation "
            )
        )

    def test_plugin_registry_does_not_turn_empty_result_into_done(self):
        registry = PluginRegistry({
            "automation": PluginRecord(
                name="automation",
                valid=True,
                run=lambda parameters: None,
            )
        }, logger=lambda _message: None)

        with patch("core.plugin_loader.get_plugin_enabled", return_value=True):
            result = registry.run("automation", {})

        self.assertTrue(result.startswith("status=unverified action=automation "))


if __name__ == "__main__":
    unittest.main()
