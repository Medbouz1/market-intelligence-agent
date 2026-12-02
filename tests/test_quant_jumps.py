"""Jumps that look like an unadjusted split or a data error: fictitious prices."""
import unittest

from market_intelligence.quant.jumps import last_jump, suspicious

RULES = {"max_change_pct": 60, "split_tolerance_pct": 3}


class TestSuspicious(unittest.TestCase):
    def test_a_large_but_possible_move_is_kept(self):
        for after in (56.0, 155.0, 100.0, 45.0, 67.0):          # -44 %, +55 %, 0 %, -55 %, -33 %
            self.assertFalse(suspicious(100.0, after, RULES), after)

    def test_a_halved_price_looks_like_a_split(self):
        for after in (50.0, 48.6, 51.4):
            self.assertTrue(suspicious(100.0, after, RULES), after)
        self.assertFalse(suspicious(100.0, 48.4, RULES))
        self.assertFalse(suspicious(100.0, 51.6, RULES))

    def test_a_move_beyond_the_limit_is_not_believed(self):
        for after in (40.0, 10.0, 160.0, 1000.0):
            self.assertTrue(suspicious(100.0, after, RULES), after)

    def test_a_null_or_negative_price_is_suspicious(self):
        self.assertTrue(suspicious(0.0, 5.0, RULES))
        self.assertTrue(suspicious(5.0, 0.0, RULES))
        self.assertTrue(suspicious(-1.0, 5.0, RULES))


class TestLastJump(unittest.TestCase):
    def test_index_of_the_first_close_after_the_last_jump(self):
        self.assertEqual(last_jump([200.0, 100.0, 101.0, 50.5, 51.0], RULES), 3)
        self.assertEqual(last_jump([100.0, 101.0], RULES), 0)
        self.assertEqual(last_jump([100.0], RULES), 0)
        self.assertEqual(last_jump([], RULES), 0)


if __name__ == "__main__":
    unittest.main()
