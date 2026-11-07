"""Phase 7c: AUTO default block and the Windows power plan check."""
import unittest

import power_plan as pp
import settings_store as ss


class PowerPlanTests(unittest.TestCase):
    def test_parse_balanced(self):
        t = "Power Scheme GUID: 381b4222-f694-41f0-9685-ff5bb260df2e  (Balanced)\r\n"
        self.assertEqual(pp.parse_active_scheme(t), (pp.BALANCED, "Balanced"))

    def test_parse_high_performance_uppercase_guid(self):
        t = "Power Scheme GUID: 8C5E7FDA-E8BF-4A96-9A85-A6E23A8C635C  (High performance)"
        self.assertEqual(pp.parse_active_scheme(t), (pp.HIGH_PERFORMANCE, "High performance"))

    def test_parse_no_name_and_garbage(self):
        self.assertEqual(pp.parse_active_scheme("GUID: " + pp.POWER_SAVER), (pp.POWER_SAVER, ""))
        self.assertIsNone(pp.parse_active_scheme("no guid here"))
        self.assertIsNone(pp.parse_active_scheme(None))

    def test_warning_only_for_slow_plans(self):
        self.assertIn("Balanced", pp.warning_for((pp.BALANCED, "Balanced")))
        self.assertIn("Power saver", pp.warning_for((pp.POWER_SAVER, "Power saver")))
        self.assertIn("High performance", pp.warning_for((pp.BALANCED, "Balanced")))
        self.assertIsNone(pp.warning_for((pp.HIGH_PERFORMANCE, "High performance")))
        self.assertIsNone(pp.warning_for((pp.ULTIMATE, "Ultimate Performance")))
        self.assertIsNone(pp.warning_for(("11111111-2222-3333-4444-555555555555", "My plan")))
        self.assertIsNone(pp.warning_for(None))

    def test_describe(self):
        self.assertIn("n/a", pp.describe(None))
        self.assertIn("Balanced", pp.describe((pp.BALANCED, "Balanced")))

    def test_not_windows_returns_none(self):
        import sys
        if not sys.platform.startswith("win"):
            self.assertIsNone(pp.get_active_scheme())


class AutoDefaultTests(unittest.TestCase):
    def test_auto_is_block_128(self):
        self.assertEqual(ss.auto_choice()["block_size"], 128)
        self.assertEqual(ss.DEFAULT_SETTINGS["block_size"], 128)
        self.assertIn(128, ss.BLOCK_SIZES)


if __name__ == "__main__":
    unittest.main()
