"""Signs, scores, the rating rule with its gates and its hysteresis, the ledger and its scoring."""
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from market_intelligence.equity import events, ledger, rating, scores, signals, study
from market_intelligence.equity import fundamentals as fu
from test_equity_support import company, config, dataset, drift, estimates, sessions, sheet, year_row, years

CFG = config()
CONF = CFG["equity"]["rating"]
KE = 0.10


def fair(low=90.0, central=100.0, high=110.0):
    return {"low": low, "central": central, "high": high, "bear": 80.0, "base": 100.0, "bull": 120.0}


def valuation(price=100.0, centre=100.0, **more):
    """A valuation whose fair range is a fixed proportion of ``centre`` at any price: intrinsic value only."""
    scenarios = {name: {"probability": p, "intrinsic": centre * k, "intrinsic_raw": centre * k, "relative": None,
                        "factor": 1.0, "value": centre * k, "intrinsic_weight": 1.0}
                 for name, p, k in (("bear", 0.25, 0.8), ("base", 0.5, 1.0), ("bull", 0.25, 1.2))}
    found = {"kind": "standard", "loss_making": False, "loss_reason": None, "capital": {"ke": KE}, "scenarios": scenarios,
             "fair": fair(centre * 0.9, centre, centre * 1.1), "intrinsic": {"method": "dcf", "scenarios": {
                 "base": {"value": {"terminal_share": 0.5}}}}, "relative": {"reason": "aucun"}, "centres": {}}
    return found | more


def score(name, value=7.0, coverage=1.0, criteria=()):
    return {"name": name, "label": scores.LABELS[name], "score": value, "coverage": coverage, "criteria": list(criteria)}


def context(price=100.0, centre=100.0, signs=0, unknown=0, vol60=0.25, **kw):
    marks = {name: score(name) for name in scores.ORDER}
    marks.update(kw.pop("scores", {}))
    states = [{"id": str(i), "label": "Signe " + str(i), "state": signals.YES} for i in range(signs)]
    states += [{"id": "u" + str(i), "label": "Inconnu", "state": signals.UNKNOWN} for i in range(unknown)]
    base = {"valuation": valuation(price, centre), "scores": marks, "signs": states, "price": price, "checks": [],
            "blocking": [], "technical": {"vol60": vol60, "vol60_median": 0.25}, "eps": {}, "operating_margin": 0.2,
            "deterioration_max": CONF["deterioration_max"]}
    return base | kw


def decide(previous=None, **kw):
    return rating.decide(context(**kw), CFG, previous)


class DecisionTests(unittest.TestCase):
    def test_hold_when_the_price_is_inside_the_range(self):
        found = decide(price=100.0)
        self.assertEqual(found["rating"], rating.HOLD)
        self.assertEqual({l["id"]: l["state"] for l in found["lines"]}["return"], rating.NEUTRAL)
        self.assertAlmostEqual(found["expected_return"], KE)

    def test_buy_needs_both_price_lines(self):
        self.assertEqual(decide(price=85.0)["rating"], rating.BUY)            # under 90 and +8 points of excess
        self.assertEqual(decide(price=91.0)["rating"], rating.HOLD)           # cheap on return, not under the range
        found = decide(price=85.0)
        self.assertEqual([l["id"] for l in found["lines"] if l["decisive"]], ["return", "range"])

    def test_each_gate_can_refuse_a_buy_and_says_why(self):
        for kw, gate in (({"signs": 3}, "deterioration"), ({"vol60": 0.70}, "risk"),
                         ({"scores": {"quality": score("quality", 3.0)}}, "quality"),
                         ({"scores": {"balance": score("balance", 2.0)}}, "quality"),
                         ({"scores": {"quality": score("quality", 9.0, coverage=0.4)}}, "quality"),
                         ({"scores": {"risk": score("risk", 1.0)}}, "risk")):
            found = decide(price=85.0, **kw)
            self.assertEqual((found["rating"], found["vote"]), (rating.HOLD, rating.BUY), gate)
            self.assertEqual([l["id"] for l in found["lines"] if l["decisive"]], [gate])
            self.assertTrue(next(l for l in found["lines"] if l["id"] == gate)["reasons"])

    def test_unknown_signs_close_nothing_and_are_not_counted(self):
        found = decide(price=85.0, unknown=5)
        self.assertEqual(found["rating"], rating.BUY)
        self.assertEqual(next(l for l in found["lines"] if l["id"] == "deterioration")["values"]["known"], 0)

    def test_a_sell_on_price_needs_a_confirmation(self):
        found = decide(price=130.0)
        self.assertEqual((found["rating"], found["vote"]), (rating.HOLD, rating.SELL))
        self.assertEqual([l["id"] for l in found["lines"] if l["decisive"]], ["confirmation"])
        for kw in ({"scores": {"quality": score("quality", 4.5)}}, {"scores": {"momentum": score("momentum", 2.0)}},
                   {"signs": 2}):
            self.assertEqual(decide(price=130.0, **kw)["rating"], rating.SELL)

    def test_many_signs_sell_unless_the_price_is_under_the_value(self):
        self.assertEqual(decide(price=101.0, signs=4)["rating"], rating.SELL)
        self.assertEqual(decide(price=85.0, signs=4)["rating"], rating.HOLD)

    def test_loss_making_company_is_never_a_buy(self):
        ctx = context(price=50.0)
        ctx["valuation"] |= {"loss_making": True, "loss_reason": "perte"}
        self.assertEqual(rating.decide(ctx, CFG)["rating"], rating.HOLD)

    def test_blocking_data_give_no_rating(self):
        found = decide(price=85.0, blocking=[{"text": "Capitalisation incohérente."}])
        self.assertEqual((found["rating"], found["reasons"]), (rating.NOT_RATED, ["Capitalisation incohérente."]))
        ctx = context()
        ctx["valuation"] |= {"fair": None}
        self.assertEqual(rating.decide(ctx, CFG)["rating"], rating.NOT_RATED)

    def test_hysteresis_keeps_a_previous_rating_inside_the_margin(self):
        before = {"rating": rating.BUY, "price_date": "2029-12-01"}
        self.assertEqual(decide(price=93.0)["rating"], rating.HOLD)
        kept = decide(before, price=93.0)                                    # 90 x 1.05 = 94.5 and excess still above 2
        self.assertEqual((kept["rating"], kept["kept_by_hysteresis"]), (rating.BUY, True))
        self.assertEqual(decide(before, price=96.0)["rating"], rating.HOLD)
        self.assertFalse(decide(before, price=85.0)["kept_by_hysteresis"])
        sold = {"rating": rating.SELL, "price_date": "2029-12-01"}
        weak = {"scores": {"momentum": score("momentum", 2.0)}}
        self.assertEqual(decide(price=106.0, **weak)["rating"], rating.HOLD)
        self.assertEqual(decide(sold, price=106.0, **weak)["rating"], rating.SELL)

    def test_a_gate_prevails_over_hysteresis(self):
        before = {"rating": rating.BUY, "price_date": "2029-12-01"}
        self.assertEqual(decide(before, price=85.0, signs=3)["rating"], rating.HOLD)

    def test_levels_are_where_the_vote_changes(self):
        found = decide(price=100.0)["levels"]
        self.assertAlmostEqual(found["buy_below"], 90.0, places=1)
        self.assertAlmostEqual(found["sell_above"], 110.0, places=1)
        v = valuation()
        self.assertEqual(rating.vote_at(v, found["buy_below"] * 0.999, CFG), rating.BUY)
        self.assertEqual(rating.vote_at(v, found["buy_below"] * 1.001, CFG), rating.HOLD)
        self.assertAlmostEqual(decide(price=85.0)["levels"]["keep"], 94.5, places=1)

    def test_previous_rating_must_be_recent_and_earlier(self):
        entries = [{"ticker": "T", "price_date": "2028-01-01", "rating": "BUY"},
                   {"ticker": "T", "price_date": "2029-06-01", "rating": "SELL"},
                   {"ticker": "T", "price_date": "2030-01-09", "rating": "HOLD"}]
        self.assertEqual(rating.previous_rating(entries, "T", "2030-01-09", CONF)["rating"], "SELL")
        self.assertIsNone(rating.previous_rating(entries[:1], "T", "2030-01-09", CONF))


class ConfidenceTests(unittest.TestCase):
    def level(self, **kw):
        ctx = context(**kw)
        return rating.confidence(ctx, rating.decide(ctx, CFG), CFG)

    def test_doubts_are_counted_one_by_one(self):
        base = self.level()
        self.assertEqual([d["points"] for d in base["reasons"]], [1])          # no relative value
        self.assertEqual(base["level"], rating.HIGH)
        checks = [{"id": "analysts", "status": "warning", "text": "mince"}, {"id": "currency", "status": "warning", "text": "x"},
                  {"id": "price_jumps", "status": "warning", "text": "pas un doute"}]
        self.assertEqual(self.level(checks=checks)["points"], 3)
        self.assertEqual(self.level(checks=checks)["level"], rating.MEDIUM)
        few = {name: score(name, coverage=0.5) for name in ("growth",)}
        self.assertEqual(self.level(checks=checks, scores=few)["level"], rating.LOW)

    def test_two_methods_that_disagree(self):
        ctx = context(price=100.0)
        ctx["valuation"]["centres"] = {"intrinsic": 60.0, "relative": 105.0}
        found = rating.confidence(ctx, rating.decide(ctx, CFG), CFG)
        self.assertIn(2, [d["points"] for d in found["reasons"]])


class SignalTests(unittest.TestCase):
    conf = CFG["equity"]["signals"]

    def state(self, ds, ident, kind="standard"):
        found = signals.evaluate(ds, fu.profile(ds.company), kind, CFG)
        return next(s for s in found if s["id"] == ident)

    def test_a_healthy_company_shows_no_sign(self):
        ds = dataset(est=estimates(trend={"+1y": (2.0, 2.0)}))
        found = signals.evaluate(ds, fu.profile(ds.company), "standard", CFG)
        self.assertEqual(signals.active(found), [])

    def test_missing_figures_are_unknown(self):
        rows = [{k: v for k, v in r.items() if k not in ("receivables", "inventory")} for r in years([100.0, 110.0])]
        ds = dataset(company(annual=rows))
        self.assertEqual(self.state(ds, "receivables")["state"], signals.UNKNOWN)
        self.assertEqual(self.state(ds, "revisions")["state"], signals.UNKNOWN)

    def test_each_sign_by_hand(self):
        fall = dataset(company(annual=years([100.0, 97.0])))
        self.assertEqual(self.state(fall, "revenue")["state"], signals.YES)
        margin = dataset(company(annual=[year_row("2028-12-31", 100.0, 0.20), year_row("2029-12-31", 110.0, 0.17)]))
        found = self.state(margin, "margin")
        self.assertEqual((found["state"], round(found["value"], 4)), (signals.YES, -0.03))
        slow = dataset(company(annual=[year_row("2028-12-31", 100.0), year_row("2029-12-31", 110.0, receivables=13.0)]))
        self.assertEqual(self.state(slow, "receivables")["state"], signals.YES)   # 0.118 against 0.100
        stock = dataset(company(annual=[year_row("2028-12-31", 100.0), year_row("2029-12-31", 110.0, inventory=13.5)]))
        self.assertEqual(self.state(stock, "inventory")["state"], signals.YES)
        cash = dataset(company(annual=years([100.0, 110.0, 121.0]) + [year_row("2028-12-31", 133.1, ocf=10.0)]))
        self.assertEqual(self.state(cash, "conversion")["state"], signals.YES)
        shares = dataset(company(annual=[year_row("2028-12-31", 100.0), year_row("2029-12-31", 110.0, shares=104.0)]))
        self.assertEqual(self.state(shares, "dilution")["state"], signals.YES)
        cut = dataset(est=estimates(trend={"+1y": (1.8, 2.0)}))
        self.assertEqual(self.state(cut, "revisions")["state"], signals.YES)
        debt = dataset(company(annual=[year_row("2028-12-31", 100.0), year_row("2029-12-31", 110.0, debt=80.0)]))
        self.assertEqual(self.state(debt, "leverage")["state"], signals.YES)      # (80 − 11) / 26.4 = 2.6 times

    def test_a_bank_has_its_own_signs(self):
        ds = dataset(company(annual=[year_row("2027-12-31", 100.0), year_row("2028-12-31", 110.0),
                                     year_row("2029-12-31", 121.0, 0.10)]), kind="bank")
        ids = [s["id"] for s in signals.evaluate(ds, fu.profile(ds.company), "bank", CFG)]
        self.assertNotIn("receivables", ids)
        self.assertEqual(self.state(ds, "roe", "bank")["state"], signals.YES)


class ScoreTests(unittest.TestCase):
    def test_missing_data_lower_the_coverage_not_the_score(self):
        conf = CFG["equity"]["scores"]
        full = [scores.criterion(conf, "growth", "revenue_history", "a", 0.09, "%", "f"),
                scores.criterion(conf, "growth", "eps_expected", "b", 0.10, "%", "f")]
        part = [full[0], scores.criterion(conf, "growth", "eps_expected", "b", None, "%", "f")]
        self.assertAlmostEqual(full[0]["score"], 5.0)
        self.assertAlmostEqual(scores.total("growth", full)["score"], 5.0)
        found = scores.total("growth", part)
        self.assertAlmostEqual(found["score"], 5.0)
        self.assertAlmostEqual(found["coverage"], 1.0 / 2.5)

    def test_no_criterion_at_all_gives_no_score(self):
        self.assertIsNone(scores.total("growth", [])["score"])

    def test_every_criterion_of_a_study_shows_its_formula_and_its_bounds(self):
        report = study.analyse(full_dataset(), CFG)
        for name, found in report["scores"].items():
            for item in found["criteria"]:
                self.assertTrue(item["formula"], name)
                self.assertNotEqual(item["zero"], item["ten"])
                if item["value"] is not None:
                    self.assertTrue(0.0 <= item["score"] <= 10.0)


def full_dataset(price=8.0, **kw):
    info = sheet(marketCap=price * 100, forwardPE=10.0, trailingPE=10.0, trailingEps=0.2, totalCash=13.0, totalDebt=13.0,
                 totalRevenue=133.1, ebitda=32.0, currentPrice=price)
    own = company(info=info, prices=sessions(drift(1400, price / 2, 0.0005)))
    est = estimates(revenue={"0y": (146.0, 143.0, 149.0, 133.1, 9), "+1y": (160.0, 154.0, 166.0, 146.0, 9)},
                    eps={"0y": (0.22, 0.21, 0.23, 0.20, 9), "+1y": (0.24, 0.22, 0.26, 0.22, 9)},
                    trend={"+1y": (0.24, 0.24)}, revisions={"+1y": (3, 1)})
    market = company(prices=sessions(drift(1400, 1000.0, 0.0003, 0.002)), ticker="^GSPC", annual=[])
    return dataset(own, est=est, benchmark=market, **kw)


class StudyTests(unittest.TestCase):
    def test_a_whole_study_is_serialisable_and_rated(self):
        report = study.analyse(full_dataset(), CFG)
        text = json.dumps(report, ensure_ascii=False, allow_nan=False)
        self.assertIn(report["rating"]["rating"], ("BUY", "HOLD", "SELL"))
        self.assertNotIn("series", report["valuation"]["relative"].get("history") or {})
        self.assertGreater(len(text), 5000)

    def test_the_same_data_give_the_same_report(self):
        a = json.dumps(study.analyse(full_dataset(), CFG), sort_keys=True)
        b = json.dumps(study.analyse(full_dataset(), CFG), sort_keys=True)
        self.assertEqual(a, b)

    def test_the_hash_of_the_parameters_follows_the_method_not_the_folders(self):
        other = config()
        other["equity"]["output_dir"] = "ailleurs"
        self.assertEqual(study.parameters_hash(other), study.parameters_hash(CFG))
        other["equity"]["rating"]["excess_return"] = 0.10
        self.assertNotEqual(study.parameters_hash(other), study.parameters_hash(CFG))

    def test_only_a_live_rating_enters_the_ledger(self):
        now = datetime(2030, 1, 10, 18, tzinfo=timezone.utc)
        report = study.analyse(full_dataset(), CFG)
        self.assertIsNotNone(study.ledger_entry(report, now))
        for mode in ("frozen", "retrospective"):
            self.assertIsNone(study.ledger_entry(study.analyse(full_dataset(mode=mode), CFG), now))

    def test_a_study_without_rate_is_not_rated_but_comes_out(self):
        ds = full_dataset()
        ds.rate = None
        report = study.analyse(ds, CFG)
        self.assertEqual(report["rating"]["rating"], rating.NOT_RATED)
        json.dumps(report, allow_nan=False)


def entry(ticker="T", day="2029-01-02", rated="BUY", price=100.0, **more):
    return {"ticker": ticker, "name": ticker, "price_date": day, "rating": rated, "price": price, "confidence": "moyenne",
            "currency": "USD", "fair_low": 110.0, "fair_high": 140.0, "benchmark": "^B", "sector_etf": "E", "method": "1.0",
            "parameters": "abc"} | more


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.dir = Path(self.folder.name)

    def test_append_only_chain_and_no_duplicate(self):
        first, new = ledger.record(self.dir, entry())
        self.assertTrue(new)
        self.assertEqual(first["id"], "T-2029-01-02-1")
        again, new = ledger.record(self.dir, entry(recorded_at="plus tard"))
        self.assertEqual((again["id"], new), (first["id"], False))
        second, _ = ledger.record(self.dir, entry(rated="HOLD", price=130.0))
        self.assertEqual((second["id"], second["previous_hash"]), ("T-2029-01-02-2", first["hash"]))
        self.assertEqual(len(ledger.load(self.dir)), 2)

    def test_a_rewritten_past_stops_everything(self):
        ledger.record(self.dir, entry())
        ledger.record(self.dir, entry(day="2029-02-01", rated="HOLD"))
        path = ledger.path_of(self.dir)
        path.write_text(path.read_text(encoding="utf-8").replace('"BUY"', '"SELL"'), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "altéré"):
            ledger.record(self.dir, entry(day="2029-03-01"))

    def test_distribution_and_coverage_use_the_last_rating_of_each_company(self):
        for item in (entry(), entry(day="2029-05-02", rated="HOLD", price=120.0), entry("U", "2029-04-02", "SELL")):
            ledger.record(self.dir, item)
        entries = ledger.load(self.dir)
        self.assertEqual(ledger.distribution(entries, "2029-06-01"), {"companies": 2, "BUY": 0, "HOLD": 1, "SELL": 1})
        rows = {r["ticker"]: r for r in ledger.coverage(entries)}
        self.assertEqual((rows["T"]["change"], rows["T"]["since"]), ("BUY → HOLD", "2029-01-02"))
        self.assertAlmostEqual(rows["T"]["price_change"], 0.20)
        self.assertEqual(rows["U"]["change"], "nouveau")
        self.assertEqual({r["ticker"]: r["rating"] for r in ledger.coverage(entries, "2029-03-01")}, {"T": "BUY"})

    def test_scores_only_count_horizons_that_are_over(self):
        own = sessions([100.0 + i for i in range(60)])
        flat = sessions([50.0] * 60)
        day = own[0]["date"]
        tables = {"T": own, "^B": flat, "E": sessions([10.0 + 0.05 * i for i in range(60)])}
        found = ledger.outcome(entry(day=day), tables.get, own[-1]["date"])
        self.assertEqual(set(found), {"1m"})
        self.assertAlmostEqual(found["1m"]["return"], 0.21)
        self.assertAlmostEqual(found["1m"]["vs_benchmark"], 0.21)
        self.assertAlmostEqual(found["1m"]["vs_sector"], 0.21 - 0.105)
        self.assertTrue(found["1m"]["right"])
        self.assertEqual(ledger.outcome(entry(day=day), tables.get, own[10]["date"]), {})
        self.assertFalse(ledger.outcome(entry(day=day, rated="SELL"), tables.get, own[-1]["date"])["1m"]["right"])
        self.assertIsNone(ledger.outcome(entry(day=day, rated="HOLD"), tables.get, own[-1]["date"])["1m"]["right"])
        board = ledger.scoreboard([entry(day=day, id="x")], tables.get, own[-1]["date"])
        self.assertEqual((board["BUY 1m"]["count"], board["BUY 1m"]["right"]), (1, 1.0))


class EventTests(unittest.TestCase):
    def build(self, at):
        closes = [100.0] * 780
        closes[-10:] = [100.0] * 4 + [110.0] * 6                              # jump on the 4th of January 2030
        rows = sessions(closes)
        return dataset(company(prices=rows), earnings=[{"at": at, "estimate": 1.0, "reported": 1.1, "surprise_pct": 10.0}]), rows

    def test_after_the_close_and_before_the_open(self):
        ds, rows = self.build("2029-12-31T16:05:00-05:00")
        jump = next(i for i, r in enumerate(rows) if r["close"] == 110.0)
        self.assertEqual(rows[jump - 1]["date"], "2030-01-01")
        evening = dataset(company(prices=rows), earnings=[{"at": rows[jump - 1]["date"] + "T16:05:00-05:00",
                                                           "estimate": 1.0, "reported": 1.1, "surprise_pct": 10.0}])
        morning = dataset(company(prices=rows), earnings=[{"at": rows[jump]["date"] + "T07:00:00-05:00",
                                                           "estimate": 1.0, "reported": 1.1, "surprise_pct": 10.0}])
        for ds in (evening, morning):
            found = events.reactions(ds)
            self.assertEqual(found[0]["date"], rows[jump - 1]["date"])
            self.assertAlmostEqual(found[0]["reaction"], 0.10)
            self.assertAlmostEqual(found[0]["surprise"], 0.10)

    def test_next_announcement_and_summary(self):
        ds = dataset(earnings=[{"at": "2030-02-05T16:00:00-05:00", "estimate": 1.0, "reported": None, "surprise_pct": None}])
        self.assertEqual(events.next_announcement(ds), {"date": "2030-02-05", "confirmed": False})
        found = [{"reaction": r, "drift": 0.0, "surprise": r} for r in (0.02, -0.04, 0.06, 0.08)]
        self.assertAlmostEqual(events.summary(found)["absolute"], 0.05)
        self.assertIsNone(events.summary(found[:3]))                          # too few to average
        self.assertIsNone(events.next_announcement(dataset()))

    def test_revisions(self):
        ds = dataset(est=estimates(trend={"+1y": (2.1, 2.0)}, revisions={"0y": (3, 1), "+1y": (2, 0)}))
        found = events.revisions(ds)
        self.assertAlmostEqual(found["+1y"], 0.05)
        self.assertAlmostEqual(found["balance"], 4 / 6)


if __name__ == "__main__":
    unittest.main()
