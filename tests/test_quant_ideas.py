"""Trading ideas of the quant block: the rule, its order, its follow-up. Every figure is fictitious."""
import copy
import json
import unittest

from market_intelligence.quant.ideas import ideas
from market_intelligence.quant.inputs import Missing

from tests.test_quant_fakes import CFG, LAST, World, weekdays

INDEX, OTHER = "Indice fictif", "Autre indice fictif"
RECORD = {"since": 2016, "until": 2026, "cases": 100, "gain": 1.3, "won_pct": 52, "worst": -17.0}
N = 60                                       # sessions of the panels; the last one is number 59
DAYS = weekdays(N)


def config(indices=(INDEX,), **changed):
    out = copy.deepcopy(CFG)
    out["quant"]["ideas"] |= {"universes": [{"name": "Univers fictif", "indices": list(indices), "currency": "€",
                                             "record": RECORD}]} | changed
    return out


def steps(*levels, start=100.0):
    """A line at ``start``, then at each (session, level) from that session on."""
    out, level, changes = [], start, dict(levels)
    for i, day in enumerate(DAYS):
        level = changes.get(i, level)
        out.append((day, level))
    return out


def fallen(at, *names, level=88.0):
    return {name: steps((at, level)) for name in names}


FLAT = {name: steps() for name in ("P1", "P2", "P3", "P4", "P5")}


def volumes(closes, last=(), at=N - 1):
    """Usual volume of 200,000; {ticker: ratio} of the session ``at``."""
    return {t: [(d, 200_000.0 * (dict(last).get(t, 1.0) if i == at else 1.0)) for i, d in enumerate(DAYS)] for t in closes}


def world(closes, data=None, cfg=None, index=INDEX):
    out = World(cfg=cfg or config())
    out.panel(index, "close", closes)
    out.panel(index, "volume", volumes(closes) if data is None else data)
    return out


def group_of(*args, **options):
    return ideas(world(*args, **options).inputs())[0][0]


class TestRule(unittest.TestCase):
    def test_a_fall_shared_by_three_members_makes_ideas_the_quietest_first(self):
        closes = FLAT | fallen(N - 1, "AAA", "BBB", "CCC")
        group = group_of(closes, volumes(closes, {"AAA": 2.0, "BBB": 0.5, "CCC": 1.0}))
        self.assertEqual([row["ticker"] for row in group["new"]], ["BBB", "CCC", "AAA"])
        self.assertEqual((group["universe"], group["date"], group["crossed"]), ("Univers fictif", LAST, 3))
        row = group["new"][0]
        self.assertAlmostEqual(row["fall"], -12.0)
        self.assertAlmostEqual(row["volume_ratio"], 0.5)
        self.assertEqual((row["reference"], row["before"]), (88.0, 100.0))
        self.assertAlmostEqual(row["invalid"], 79.2)                         # 10 % under the last close
        self.assertEqual((group["currency"], group["record"]), ("€", RECORD))
        self.assertEqual(group["rule"], {"fall_sessions": 5, "fall_pct": 10, "min_names": 3, "horizon": 20, "invalid_pct": 10, "top": 5})
        json.dumps(group)

    def test_an_isolated_fall_makes_no_idea_and_is_counted(self):
        group = group_of(FLAT | fallen(N - 1, "AAA", "BBB"))
        self.assertEqual((group["new"], group["open"], group["crossed"]), ([], [], 2))

    def test_only_the_first_session_under_the_line_counts(self):
        group = group_of(FLAT | fallen(N - 2, "AAA", "BBB", "CCC"))
        self.assertEqual((group["new"], group["crossed"]), ([], 0))
        self.assertEqual([day["date"] for day in group["open"]], [DAYS[N - 2]])

    def test_a_slow_fall_does_not_count(self):
        slow = {t: steps(*((N - 20 + i, 100.0 - i) for i in range(20))) for t in ("AAA", "BBB", "CCC")}
        self.assertEqual(group_of(FLAT | slow)["crossed"], 0)

    def test_a_member_already_under_the_line_when_first_seen_does_not_count(self):
        falling = {t: [(d, 100.0 - 3 * min(i, 6)) for i, d in enumerate(DAYS)] for t in ("AAA", "BBB", "CCC")}
        self.assertEqual(group_of(FLAT | falling)["closed"], None)           # −15 % at the first session that can be read

    def test_two_share_classes_are_one_name(self):
        out = World(cfg=config())
        closes = FLAT | fallen(N - 1, "FOX", "FOXA", "IT")
        out.panel(INDEX, "close", closes)
        out.panel(INDEX, "volume", volumes(closes, {"FOX": 0.5}))
        out.members = {INDEX: {"FOX": {"name": "Société F (Class B)"}, "FOXA": {"name": "Société F (Class A)"}, "IT": {"name": "Société I"}}}
        group = ideas(out.inputs())[0][0]
        self.assertEqual((group["crossed"], group["new"]), (2, []))

    def test_at_most_five_names(self):
        group = group_of(FLAT | fallen(N - 1, *("T" + str(i) for i in range(7))))
        self.assertEqual((len(group["new"]), group["crossed"]), (5, 7))

    def test_an_unknown_volume_comes_last(self):
        closes = FLAT | fallen(N - 1, "AAA", "BBB", "CCC")
        data = {t: v for t, v in volumes(closes, {"BBB": 3.0}).items() if t != "AAA"}
        group = group_of(closes, data)
        self.assertEqual([(row["ticker"], row["volume_ratio"]) for row in group["new"]][-1], ("AAA", None))

    def test_a_probable_split_is_not_a_fall(self):
        group = group_of(FLAT | fallen(N - 1, "AAA", "BBB") | fallen(N - 1, "CCC", level=50.0))
        self.assertEqual((group["new"], group["crossed"]), ([], 2))

    def test_a_member_without_a_close_that_day_is_left_out(self):
        closes = FLAT | fallen(N - 1, "AAA", "BBB", "CCC")
        closes["CCC"] = fallen(N - 2, "CCC")["CCC"][:-1]
        self.assertEqual(group_of(closes)["crossed"], 2)

    def test_two_indices_make_one_universe_and_a_member_of_both_counts_once(self):
        out = World(cfg=config((INDEX, OTHER)))
        one, two = FLAT | fallen(N - 1, "AAA", "BBB"), FLAT | fallen(N - 1, "BBB", "CCC")
        out.panel(INDEX, "close", one)
        out.panel(OTHER, "close", two)
        out.members = {OTHER: {"CCC": {"name": "Société fictive", "sector": "Énergie"}}}
        group = ideas(out.inputs())[0][0]
        self.assertEqual(sorted(row["ticker"] for row in group["new"]), ["AAA", "BBB", "CCC"])
        self.assertEqual([(r["name"], r["sector"]) for r in group["new"] if r["ticker"] == "CCC"], [("Société fictive", "Énergie")])


class TestFollowUp(unittest.TestCase):
    def test_an_open_idea_is_measured_from_the_next_close_against_the_members(self):
        at = N - 5
        closes = FLAT | {t: steps((at, 88.0), (at + 1, 80.0), (N - 1, 88.0)) for t in ("AAA", "BBB", "CCC")}
        opened = group_of(closes)["open"]
        self.assertEqual([(day["date"], day["sessions"]) for day in opened], [(DAYS[at], 3)])
        row = opened[0]["rows"][0]
        self.assertAlmostEqual(row["change"], 10.0)                          # 80 to 88
        self.assertAlmostEqual(row["relative"], 10.0 - 30.0 / 8)             # three members at +10 %, five at zero
        self.assertFalse(row["invalidated"])                                 # 80 is not 10 % under 88

    def test_a_close_under_the_level_invalidates_an_open_idea_for_good(self):
        closes = FLAT | fallen(N - 5, "AAA", "BBB") | {"CCC": steps((N - 5, 88.0), (N - 3, 79.0), (N - 1, 90.0))}
        rows = group_of(closes)["open"][0]["rows"]
        self.assertEqual({row["ticker"]: row["invalidated"] for row in rows}, {"AAA": False, "BBB": False, "CCC": True})

    def test_a_closed_idea_stops_after_twenty_sessions(self):
        at = 30
        closes = FLAT | {t: steps((at, 88.0), (at + 21, 96.8), (at + 22, 130.0)) for t in ("AAA", "BBB", "CCC")}
        closes |= {"CCC": steps((at, 88.0), (at + 21, 79.2))}
        group = group_of(closes, cfg=config(top=2) | {})
        self.assertEqual(group["open"], [])
        self.assertEqual((group["closed"]["n"], group["closed"]["since"], group["closed"]["won_pct"]), (2, DAYS[at], 100.0))
        self.assertAlmostEqual(group["closed"]["mean"], 10.0 - 10.0 / 8)     # +10, +10 and -10 % over eight members

    def test_a_suspicious_change_after_the_signal_keeps_the_idea_and_does_not_measure_it(self):
        closes = FLAT | fallen(N - 5, "AAA", "BBB") | {"CCC": steps((N - 5, 88.0), (N - 2, 44.0))}
        rows = {row["ticker"]: row for row in group_of(closes)["open"][0]["rows"]}
        self.assertEqual((rows["CCC"]["change"], rows["CCC"]["relative"], rows["CCC"]["invalidated"]), (None, None, False))
        self.assertEqual((rows["AAA"]["change"], rows["AAA"]["relative"]), (0.0, 0.0))       # the others are measured without it
        closes = FLAT | fallen(30, "AAA", "BBB") | {"CCC": steps((30, 88.0), (40, 44.0))}
        closed = group_of(closes)["closed"]
        self.assertEqual((closed["n"], closed["unmeasured"]), (2, 1))

    def test_an_old_suspicious_change_leaves_the_later_ideas(self):
        early = {t: steps((3, 200.0), (30, 176.0)) for t in ("AAA", "BBB", "CCC")}
        self.assertEqual(group_of(FLAT | early)["closed"]["n"], 3)

    def test_a_member_whose_exchange_was_closed_never_enters_the_follow_up(self):
        # −8 % the day before; on the closed day the same close is compared with a higher one, and seems to cross the line.
        slow = {t: steps((N - 7, 104.0), (N - 3, 92.0), (N - 1, 103.0)) for t in ("D1.DE", "D2.DE", "D3.DE")}
        closes = FLAT | {t: [p for p in points if p[0] != DAYS[N - 2]] for t, points in slow.items()}
        self.assertEqual(group_of(closes)["open"], [])

    def test_without_any_closed_idea_there_is_no_record_of_the_year(self):
        self.assertIsNone(group_of(FLAT)["closed"])


class TestMissing(unittest.TestCase):
    def test_a_missing_index_leaves_the_other(self):
        groups, note = ideas(world(FLAT | fallen(N - 1, "AAA", "BBB", "CCC"), cfg=config((OTHER, INDEX))).inputs())
        self.assertEqual(len(groups[0]["new"]), 3)
        self.assertIn(OTHER, note)

    def test_no_panel_says_why(self):
        with self.assertRaises(Missing):
            ideas(World(cfg=config()).inputs())

    def test_a_closed_exchange_keeps_the_follow_up_of_its_ideas(self):
        closed = {name: points[:-1] for name, points in fallen(N - 5, "D1.DE", "D2.DE", "D3.DE").items()}
        group = group_of(FLAT | closed)                                      # 5 closes of the day out of 8 members
        self.assertEqual((group["date"], group["new"]), (LAST, []))
        self.assertEqual([row["ticker"] for row in group["open"][0]["rows"]], ["D1.DE", "D2.DE", "D3.DE"])

    def test_insufficient_coverage(self):
        closes = FLAT | {"Q" + str(i): steps()[:-1] for i in range(5)}
        with self.assertRaisesRegex(Missing, "couverture insuffisante"):
            ideas(world(closes).inputs())


if __name__ == "__main__":
    unittest.main()
