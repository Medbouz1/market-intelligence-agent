import unittest
from datetime import date, datetime

from market_intelligence.engine import MARKETS
from market_intelligence.fmt import (
    INSTRUMENTS, WEATHER_GROUPS, abs_text, change_text, date_long, date_words,
    day_label, direction, edition_day, hour_text, month_abbr, number,
    shown, status_text, typo,
)

NB, M = " ", "−"


class TestFmt(unittest.TestCase):
    def test_number(self):
        self.assertEqual(number(7344.73, 2), "7" + NB + "344,73")
        self.assertEqual(number(0.65, 2, sign=True), "+0,65")
        self.assertEqual(number(-0.0063, 4, sign=True), M + "0,0063")
        self.assertEqual(number(0, 0, sign=True), "0")

    def test_change_and_abs_text(self):
        self.assertEqual(change_text(5, "pb"), "+5" + NB + "pb")
        self.assertEqual(change_text(-0.58, "%"), M + "0,58" + NB + "%")
        self.assertEqual(abs_text(47.24, "pts", 2), "+47,24" + NB + "pts")
        self.assertEqual(abs_text(-0.68, "USD", 2), M + "0,68" + NB + "$")
        self.assertEqual(abs_text(-0.0063, "", 4), M + "0,0063")

    def test_direction_thresholds(self):
        self.assertEqual(direction(0.25, 0.25), 1)
        self.assertEqual(direction(-0.25, 0.25), -1)
        self.assertEqual(direction(0.249, 0.25), 0)
        self.assertEqual(direction(-0.07, 0.25), 0)
        self.assertEqual(direction(2, 2), 1)
        self.assertEqual(direction(0.1 + 0.15, 0.25), 1)   # tolérance flottante
        self.assertIsNone(direction(None, 0.25))

    def test_typo(self):
        self.assertEqual(typo("S&P 500 à 7 344,73, +0,65 %"),
                         "S&P 500 à 7" + NB + "344,73, +0,65" + NB + "%")
        self.assertEqual(typo("1 000 000 $ et +5 pb."),
                         "1" + NB + "000" + NB + "000" + NB + "$ et +5" + NB + "pb.")

    def test_dates(self):
        self.assertEqual(date_long(date(2026, 12, 1)), "Mardi 1er décembre 2026")
        self.assertEqual(date_long(date(2026, 11, 30)), "Lundi 30 novembre 2026")
        self.assertEqual(date_words(date(2026, 11, 30)), "lundi 30 novembre")
        self.assertEqual(day_label(date(2026, 12, 5)), "sam. 5")
        self.assertEqual(month_abbr(date(2026, 12, 4)), "DÉC.")
        self.assertEqual(hour_text(datetime(2026, 12, 4, 14, 30)), "14h30")

    def test_paris_time(self):
        self.assertEqual(edition_day("2026-12-01T08:00:00+01:00"), date(2026, 12, 1))
        self.assertEqual(status_text("close", "2026-11-30T16:00:00-05:00"), "Clôture 30/11")
        self.assertEqual(status_text("intraday", "2026-12-01T15:45:00+09:00"), "Séance 01/12 07:45")
        self.assertEqual(status_text("unavailable", None), "Non vérifié")

    def test_instruments_cover_markets(self):
        self.assertEqual(set(INSTRUMENTS), set(MARKETS))
        self.assertTrue(all(i.group in WEATHER_GROUPS for i in INSTRUMENTS.values()))


class TestReviewFixes(unittest.TestCase):
    def test_number_rounds_half_up(self):
        self.assertEqual(number(0.125, 2), "0,13")
        self.assertEqual(number(-1.5, 0, sign=True), M + "2")
        self.assertEqual(number(2.675, 2), "2,68")

    def test_shown_matches_display(self):
        self.assertEqual(shown(-1.6, "pb"), -2)
        self.assertEqual(shown(0.249, "%"), 0.25)
        self.assertEqual(shown(-0.0063, "%"), -0.01)

    def test_typo_minus_and_narrow_space(self):
        self.assertEqual(typo("-3,1 % vendredi"), M + "3,1" + NB + "% vendredi")
        self.assertEqual(typo("(-0,6 %)"), "(" + M + "0,6" + NB + "%)")
        self.assertEqual(typo("5\u202f%"), "5" + NB + "%")
        for kept in ("2026-11-16", "8-9 déc.", "Covid-19", "S&P 500"):
            self.assertEqual(typo(kept), kept)


if __name__ == "__main__":
    unittest.main()
