import unittest

from actions.computer_settings import _detect_action


class ComputerSettingsIntentTests(unittest.TestCase):
    def test_close_it_resolves_to_closing_the_active_tab(self):
        self.assertEqual(_detect_action("close it")["action"], "close_tab")


if __name__ == "__main__":
    unittest.main()
