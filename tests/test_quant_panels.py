"""Breadth and movers of the quant block, from panels of closes and volumes. Every figure is fictitious."""
import copy
import json
import unittest

from market_intelligence.quant.breadth import breadth
from market_intelligence.quant.inputs import Missing
from market_intelligence.quant.movers import movers

from tests.test_quant_fakes import CFG, LAST, PARIS_CLOSE, World, weekdays

INDEX = "Indice fictif"
LASTS = {"AAA": (100.0, 102.0), "BBB": (50.0, 49.0), "CCC": (10.0, 10.0), "DDD": (200.0, 210.0), "EEE": (80.0, 78.0)}


def line(before, last, n=10, days=None, levels=None):
    """``n`` sessions at ``before``, the last one at ``last``, and the dated ``levels``."""
    days = days or weekdays(n)
    values = [before] * (len(days) - 1) + [last]
    return [(d, (levels or {}).get(d, v)) for d, v in zip(days, values)]


def lines(n=10, lasts=LASTS, **changed):
    return {ticker: line(*pair, n=n) for ticker, pair in lasts.items()} | changed


def world(closes=None, volumes=None, index=INDEX, **fields):
    out = World()
    out.panel(index, "close", lines() if closes is None else closes, **fields)
    if volumes is not None:
        out.panel(index, "volume", volumes, **fields)
    return out


def row_of(out):
    return breadth(out.inputs())[0][0]


def without(points, *days):
    return [p for p in points if p[0] not in days]


class TestCounts(unittest.TestCase):
    def test_one_day_by_hand(self):
        row = row_of(world())
        self.assertEqual((row["members"], row["covered"]), (5, 5))
        self.assertEqual((row["advancers"], row["decliners"], row["unchanged"]), (2, 2, 1))
        self.assertAlmostEqual(row["equal_weight_1d"], 0.5)          # (2 - 2 + 0 + 5 - 2,5) / 5
        self.assertAlmostEqual(row["median_1d"], 0.0)
        self.assertEqual((row["index"], row["date"], row["asof"]), (INDEX, LAST, "2030-01-09T16:00:00-05:00"))
        self.assertEqual(len(row["source_ids"]), 1)
        json.dumps(row)

    def test_a_list_of_members_read_after_the_cutoff_is_said(self):
        rows, note = breadth(world(coverage={"list_note": "liste lue le 11/01/2030, après l'heure d'arrêt"}).inputs())
        self.assertEqual((rows[0]["covered"], note), (5, INDEX + " : liste lue le 11/01/2030, après l'heure d'arrêt"))
        self.assertIsNone(breadth(world(coverage={"list_note": None}).inputs())[1])

    def test_median_of_an_even_number(self):
        row = row_of(world({k: v for k, v in lines().items() if k != "CCC"}))
        self.assertAlmostEqual(row["median_1d"], 0.0)                # between -2 and 2
        self.assertAlmostEqual(row["equal_weight_1d"], 0.625)

    def test_members_come_from_the_constituents_when_known(self):
        out = world()
        out.members = {INDEX: {t: {"name": t, "sector": None} for t in list(LASTS) + ["ZZZ"]}}
        row = row_of(out)
        self.assertEqual((row["members"], row["covered"]), (6, 5))

    def test_two_documents_of_one_index_are_one_panel(self):
        out = World()
        data = lines()
        out.panel(INDEX, "close", {t: data[t] for t in ("AAA", "BBB", "CCC")})
        out.panel(INDEX, "close", {t: data[t] for t in ("DDD", "EEE")})
        row = row_of(out)
        self.assertEqual((row["covered"], len(row["source_ids"])), (5, 2))

    def test_one_row_per_index(self):
        out = world()
        out.panel("Autre indice", "close", lines(), **PARIS_CLOSE)
        self.assertEqual([r["index"] for r in breadth(out.inputs())[0]], [INDEX, "Autre indice"])


class TestMissingDays(unittest.TestCase):
    def test_no_close_on_the_session(self):
        closes = lines(FFF=line(100.0, 101.0)[:-1])
        row = row_of(world(closes))
        self.assertEqual((row["members"], row["covered"], row["advancers"]), (6, 5, 2))
        self.assertIn("1 titre sans clôture comparable", row["note"])

    def test_no_previous_close_is_not_a_two_day_change(self):
        closes = lines(FFF=without(line(100.0, 150.0), "2030-01-08"))
        row = row_of(world(closes))
        self.assertEqual((row["covered"], row["advancers"]), (5, 2))

    def test_empty_line(self):
        self.assertEqual(row_of(world(lines(FFF=[])))["covered"], 5)

    def test_a_partial_last_day_is_not_a_session(self):
        closes = {t: p if t in ("AAA", "BBB") else p[:-1] for t, p in lines(EXTRA=line(1.0, 1.0)).items()}
        row = row_of(world(closes))
        self.assertEqual(row["date"], "2030-01-08")
        self.assertEqual((row["covered"], row["unchanged"]), (6, 6))

    def test_insufficient_coverage_gives_no_figure(self):
        closes = lines(FFF=[], GGG=[])
        row = row_of(world(closes))                                       # 5 of 7: 71 %
        self.assertEqual((row["members"], row["covered"]), (7, 5))
        for key in ("advancers", "decliners", "unchanged", "median_1d", "equal_weight_1d", "above_ma50_pct",
                    "new_high_52w"):
            self.assertIsNone(row[key], key)
        self.assertIn("couverture insuffisante (5 titres sur 7)", row["reason"])

    def test_all_null(self):
        with self.assertRaisesRegex(Missing, "aucune séance"):
            breadth(world({"AAA": [], "BBB": []}).inputs())

    def test_one_session_only(self):
        row = row_of(world({t: p[-1:] for t, p in lines().items()}))
        self.assertEqual((row["covered"], row["advancers"]), (0, None))
        self.assertIn("couverture insuffisante", row["reason"])

    def test_a_stale_panel(self):
        with self.assertRaisesRegex(Missing, "trop ancienne"):
            breadth(world({t: line(*p, days=weekdays(10, "2029-12-28")) for t, p in LASTS.items()}).inputs())

    def test_nothing_after_the_cutoff(self):
        days = weekdays(11, "2030-01-10")
        row = row_of(world({t: line(*p, days=days) for t, p in LASTS.items()}))
        self.assertEqual((row["date"], row["unchanged"]), ("2030-01-09", 5))

    def test_no_panel(self):
        with self.assertRaisesRegex(Missing, "aucun panneau"):
            breadth(World().inputs())

    def test_an_unreadable_panel_does_not_stop_the_others(self):
        out = world()
        out.panel("Autre indice", "close", ValueError("fichier tronqué"))
        rows, note = breadth(out.inputs())
        self.assertEqual([r["index"] for r in rows], [INDEX])
        self.assertIn("fichier tronqué", note)


class TestCalendars(unittest.TestCase):
    """Two exchanges (suffix of the tickers) with their own holidays."""

    def closes(self, holiday):
        out = {t + ".PA": line(*p) for t, p in LASTS.items()}
        return out | {t + ".DE": without(line(*p), holiday) for t, p in LASTS.items()}

    def test_the_previous_session_is_that_of_the_exchange(self):
        row = row_of(world(self.closes("2030-01-08")))                # Frankfurt closed the day before
        self.assertEqual((row["covered"], row["advancers"], row["decliners"], row["unchanged"]), (10, 4, 4, 2))

    def test_a_closed_exchange_is_not_unchanged(self):
        row = row_of(world(self.closes(LAST)))                        # Frankfurt closed on the session itself
        self.assertEqual((row["members"], row["covered"], row["unchanged"]), (10, 5, None))
        self.assertIn("5 titres d'une place fermée", row["note"])

    def test_a_long_closure_gives_no_one_day_change(self):
        days = weekdays(5, "2029-12-21") + [LAST]
        closes = {t + ".PA": line(*p) for t, p in LASTS.items()} | {"AAA.HK": line(100.0, 130.0, days=days)}
        row = row_of(world(closes))
        self.assertEqual((row["members"], row["covered"], row["advancers"]), (6, 5, 2))


class TestAverages(unittest.TestCase):
    def test_share_above_the_fifty_day_average(self):
        row = row_of(world(lines(60)))
        self.assertAlmostEqual(row["above_ma50_pct"], 40.0)           # AAA and DDD; CCC equals its average
        self.assertEqual((row["eligible_ma50"], row["above_ma200_pct"], row["eligible_ma200"]), (5, None, 0))
        self.assertIn("MM200 : historique insuffisant (0 titre sur 5)", row["reason"])

    def test_share_above_the_two_hundred_day_average(self):
        row = row_of(world(lines(205)))
        self.assertAlmostEqual(row["above_ma200_pct"], 40.0)
        self.assertEqual((row["eligible_ma200"], row["new_high_52w"], row["eligible_52w"]), (5, None, 0))

    def test_fifty_closes_exactly(self):
        self.assertEqual(row_of(world(lines(50)))["eligible_ma50"], 5)
        self.assertEqual(row_of(world(lines(49)))["eligible_ma50"], 0)

    def test_a_short_line_is_left_out_of_the_share(self):
        closes = lines(60, FFF=line(10.0, 11.0, n=20))
        row = row_of(world(closes))
        self.assertEqual((row["covered"], row["eligible_ma50"]), (6, 5))
        self.assertAlmostEqual(row["above_ma50_pct"], 40.0)

    def test_a_few_missing_days_are_tolerated_many_are_not(self):
        days = weekdays(60)
        few = [p for p in line(10.0, 11.0, n=60) if p[0] not in days[20:24]]
        many = [p for p in line(10.0, 11.0, n=60) if p[0] not in days[20:27]]
        self.assertEqual(row_of(world(lines(60, FFF=few)))["eligible_ma50"], 6)
        self.assertEqual(row_of(world(lines(60, FFF=many)))["eligible_ma50"], 5)

    def test_the_share_needs_most_of_the_covered_lines(self):
        closes = lines(60) | {"S" + str(i): line(10.0, 11.0, n=20) for i in range(3)}
        row = row_of(world(closes))                                       # 5 of 8
        self.assertIsNone(row["above_ma50_pct"])
        self.assertIn("MM50 : historique insuffisant (5 titres sur 8)", row["reason"])


class TestExtremes(unittest.TestCase):
    def test_new_highs_and_lows_over_52_weeks(self):
        closes = lines(270, DDD=line(200.0, 210.0, n=270, levels={"2029-06-15": 220.0}),
                       EEE=line(80.0, 78.0, n=270, levels={"2029-06-15": 70.0}))
        row = row_of(world(closes))
        self.assertEqual((row["new_high_52w"], row["new_low_52w"], row["eligible_52w"]), (1, 1, 5))    # AAA, BBB

    def test_a_tie_with_the_previous_extreme_is_not_new(self):
        closes = lines(270, AAA=line(100.0, 102.0, n=270, levels={"2029-06-15": 102.0}))
        self.assertEqual(row_of(world(closes))["new_high_52w"], 1)                                    # DDD only

    def test_an_extreme_older_than_52_weeks_does_not_count(self):
        closes = lines(275, AAA=line(100.0, 102.0, n=275, levels={"2029-01-08": 150.0}))
        self.assertEqual(row_of(world(closes))["new_high_52w"], 2)                                    # AAA and DDD

    def test_a_shorter_history_is_not_eligible(self):
        row = row_of(world(lines(240)))
        self.assertEqual((row["new_high_52w"], row["new_low_52w"], row["eligible_52w"]), (None, None, 0))
        self.assertIn("52 semaines : historique insuffisant", row["reason"])


class TestJumps(unittest.TestCase):
    def test_a_probable_split_of_the_day_is_set_aside_and_named(self):
        row = row_of(world(lines(FFF=line(100.0, 50.2))))
        self.assertEqual((row["covered"], row["decliners"]), (5, 2))
        self.assertIn("FFF (−49,8 %)", row["note"])
        self.assertIn("saut de cours suspect", row["note"])

    def test_a_null_price_is_set_aside_without_a_percentage(self):
        row = row_of(world(lines(FFF=line(0.0, 10.0), GGG=line(10.0, 0.0))))
        self.assertEqual((row["members"], row["covered"]), (7, 5))
        self.assertIn("FFF (prix nul), GGG (−100,0 %)", row["note"])

    def test_a_large_but_possible_move_is_counted(self):
        self.assertEqual(row_of(world(lines(FFF=line(100.0, 56.0))))["decliners"], 3)

    def test_an_older_jump_only_blocks_the_statistics_that_cross_it(self):
        days = weekdays(270)
        jumped = [(d, 200.0 if i < 255 else 100.0) for i, d in enumerate(days)]
        row = row_of(world(lines(270, FFF=jumped)))
        self.assertEqual((row["covered"], row["unchanged"], row["eligible_ma50"], row["eligible_ma200"],
                          row["eligible_52w"]), (6, 2, 5, 5, 5))
        jumped = [(d, 200.0 if i < 215 else 100.0) for i, d in enumerate(days)]
        row = row_of(world(lines(270, FFF=jumped)))
        self.assertEqual((row["eligible_ma50"], row["eligible_ma200"], row["eligible_52w"]), (6, 5, 5))


# --- movers -----------------------------------------------------------------------------------

def volumes(tickers, last=500_000.0, usual=200_000.0, n=30):
    return {t: line(usual, last, n=n) for t in tickers}


def ten():
    """Ten lines: five up (+1 to +5 %), five down (-1 to -5 %), price 100."""
    out = {"U" + str(i): line(100.0, 100.0 + i, n=30) for i in range(1, 6)}
    return out | {"D" + str(i): line(100.0, 100.0 - i, n=30) for i in range(1, 6)}


def board(closes=None, data=None, **fields):
    closes = ten() if closes is None else closes
    return world(closes, volumes(closes) if data is None else data, **fields)


def found(out):
    return movers(out.inputs())[0][0]


class TestMovers(unittest.TestCase):
    def test_five_up_and_five_down_by_hand(self):
        group = found(board())
        self.assertEqual([(m["ticker"], round(m["change_1d"], 9)) for m in group["up"]],
                         [("U5", 5.0), ("U4", 4.0), ("U3", 3.0), ("U2", 2.0), ("U1", 1.0)])
        self.assertEqual([m["ticker"] for m in group["down"]], ["D5", "D4", "D3", "D2", "D1"])
        self.assertEqual((group["universe"], group["date"], group["asof"]),
                         (INDEX, LAST, "2030-01-09T16:00:00-05:00"))
        self.assertEqual(len(group["source_ids"]), 2)
        json.dumps(group)

    def test_volume_ratio_to_the_mean_of_the_twenty_previous_sessions(self):
        self.assertAlmostEqual(found(board())["up"][0]["volume_ratio"], 2.5)
        data = volumes(ten())
        days = weekdays(30)
        data["U5"] = [(d, 400_000.0 if d == days[-2] else 1.0 if d < days[-21] else v) for d, v in data["U5"]]
        self.assertAlmostEqual(found(board(data=data))["up"][0]["volume_ratio"], 500 / 210)       # (19 x 200 + 400) / 20

    def test_at_most_five_and_only_in_the_right_direction(self):
        closes = ten() | {"U6": line(100.0, 106.0, n=30), "FLAT": line(100.0, 100.0, n=30)}
        self.assertEqual([m["ticker"] for m in found(board(closes))["up"]], ["U6", "U5", "U4", "U3", "U2"])
        closes = {t: p for t, p in ten().items() if t in ("U1", "U2")} | {"FLAT": line(100.0, 100.0, n=30)}
        group = found(board(closes))
        self.assertEqual(([m["ticker"] for m in group["up"]], group["down"]), (["U2", "U1"], []))

    def test_ties_are_ordered_by_ticker(self):
        closes = {t: line(100.0, 103.0, n=30) for t in ("ZED", "ABC", "MID")}
        self.assertEqual([m["ticker"] for m in found(board(closes))["up"]], ["ABC", "MID", "ZED"])

    def test_names_and_sectors_come_from_the_constituents(self):
        out = board()
        out.members = {INDEX: {"U5": {"name": "Société fictive", "sector": "Énergie"}}}
        up = found(out)["up"]
        self.assertEqual((up[0]["name"], up[0]["sector"]), ("Société fictive", "Énergie"))
        self.assertEqual((up[1]["name"], up[1]["sector"]), (None, None))


class TestLiquidity(unittest.TestCase):
    def excluded(self, closes=None, data=None, cfg=None):
        out = board(closes, data)
        out.cfg = cfg or CFG
        return [m["ticker"] for m in found(out)["up"]]

    def test_zero_or_missing_volume_on_the_day(self):
        for last in (0.0, None):
            data = volumes(ten())
            data["U5"] = line(200_000.0, last, n=30)
            self.assertNotIn("U5", self.excluded(data=data), last)

    def test_low_usual_volume_or_turnover(self):
        for usual in (5_000.0, 20_000.0):                # too few shares; too little money (2 million)
            data = volumes(ten())
            data["U5"] = line(usual, 900_000.0, n=30)
            self.assertNotIn("U5", self.excluded(data=data), usual)

    def test_too_few_shares_even_for_a_lot_of_money(self):
        closes = ten() | {"U5": line(2000.0, 2100.0, n=30)}
        data = volumes(closes) | {"U5": line(9_000.0, 90_000.0, n=30)}
        self.assertNotIn("U5", self.excluded(closes, data))

    def test_low_price(self):
        closes = ten() | {"U5": line(0.50, 0.60, n=30)}
        data = volumes(closes) | {"U5": line(90_000_000.0, 90_000_000.0, n=30)}
        self.assertNotIn("U5", self.excluded(closes, data))

    def test_too_few_days_of_volume(self):
        data = volumes(ten())
        data["U5"] = data["U5"][-15:]                      # 14 sessions before the day
        self.assertNotIn("U5", self.excluded(data=data))
        data["U5"] = volumes(["U5"])["U5"][-16:]
        self.assertIn("U5", self.excluded(data=data))

    def test_the_thresholds_are_configured(self):
        cfg = copy.deepcopy(CFG)
        cfg["quant"]["movers"]["min_avg_turnover"] = 10 ** 12
        out = board()
        out.cfg = cfg
        group = found(out)
        self.assertEqual((group["up"], group["down"]), ([], []))
        self.assertIn("10 titres écartés", group["note"])

    def test_without_volumes_no_line_can_be_vouched_for(self):
        with self.assertRaisesRegex(Missing, "volumes absents"):
            movers(world(ten()).inputs())

    def test_a_suspicious_jump_is_never_a_mover(self):
        closes = ten() | {"SPLIT": line(100.0, 50.0, n=30), "ERR": line(100.0, 900.0, n=30)}
        group = found(board(closes))
        self.assertNotIn("SPLIT", [m["ticker"] for m in group["down"]])
        self.assertNotIn("ERR", [m["ticker"] for m in group["up"]])
        self.assertIn("SPLIT (−50,0 %)", group["note"])

    def test_insufficient_coverage(self):
        closes = ten() | {"E" + str(i): [] for i in range(5)}
        with self.assertRaisesRegex(Missing, "couverture insuffisante"):
            movers(board(closes, volumes(ten())).inputs())

    def test_one_index_without_volumes_does_not_stop_the_other(self):
        out = board()
        out.panel("Autre indice", "close", ten())
        groups, note = movers(out.inputs())
        self.assertEqual([g["universe"] for g in groups], [INDEX])
        self.assertIn("Autre indice", note)


if __name__ == "__main__":
    unittest.main()
