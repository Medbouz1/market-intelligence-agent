"""The whole ``quant`` block: independence of the sub-blocks, point in time, sources. Every figure is fictitious."""
import copy
import json
import math
import sys
import types
import unittest
from unittest import mock

from market_intelligence import quant
from market_intelligence.crossasset import _CAUSAL, _plain
from market_intelligence.engine import MARKETS, parse_time
from market_intelligence.provenance import check_point_in_time, check_sources
from market_intelligence.quant import block as block_module
from market_intelligence.schema_v2 import find_advice

from tests.test_quant_fakes import (
    ASOF, CFG, LAST, PARIS_CLOSE, TOKYO, World, bars, document, item, official, rate, sha, weekdays,
)

EIGHT = "2030-01-10T07:55:00+01:00"
SESSIONS = 300
FEW = 130                               # enough for the tests that only compare two runs


def wave(n, first, *cycle):
    """A deterministic price path, never flat, without any jump."""
    out = [float(first)]
    for i in range(n - 1):
        out.append(round(out[-1] * (1 + cycle[i % len(cycle)]), 4))
    return out


def full_world(sessions=SESSIONS):
    """An edition with every family of data: indices, spot, future, rates, sectors, styles, panels, earnings."""
    w = World()
    paths = {"S&P 500": ("^GSPC", {}), "Nasdaq 100": ("^NDX", {}), "CAC 40": ("^FCHI", PARIS_CLOSE),
             "Euro Stoxx 50": ("^STOXX50E", PARIS_CLOSE)}
    for n, (code, (ticker, clock)) in enumerate(paths.items()):
        closes = wave(sessions, 1000 + n, 0.004, -0.003, 0.002, 0.001 * (n + 1), -0.005)
        w.ohlcv(ticker, bars(closes, span=1.0), instrument=code, **clock)
        w.market(item(code, closes[-1], LAST + ("T17:30:00+01:00" if clock else "T16:00:00-05:00")))
    w.ohlcv("EURUSD=X", bars(wave(sessions, 1.1, 0.001, -0.002, 0.0015)), instrument="EUR/USD", data_type="spot",
            close_time="17:00")
    w.market(item("EUR/USD", w.rows[w.series[-1]["document"]][-1]["close"] * 1.001, EIGHT, "spot"))
    w.ohlcv("GCG30.CMX", bars(wave(sessions, 2000, 0.003, -0.004, 0.0035)), instrument="Gold", close_time="17:00",
            data_type="future_last", contract={"month": "2030-02"})
    w.market(item("Gold", w.rows[w.series[-1]["document"]][-1]["close"] + 1, EIGHT, "future_last",
                  contract={"month": "2030-02"}))
    w.ohlcv("^VIX", bars(wave(sessions, 18, 0.03, -0.02, 0.01, -0.018)), instrument="VIX")
    w.ohlcv("^VIX3M", bars(wave(sessions, 20, 0.01, -0.009)))
    w.documents.append(document(sha("ust"), "UST", kind="official", published_at=LAST, published_precision="date"))
    for code, level in (("UST 2Y", 4.0), ("UST 10Y", 4.5), ("UST 30Y", 4.8), ("Bund 2Y", 2.0), ("Bund 10Y", 2.5)):
        for i, day in enumerate(weekdays(sessions)):
            w.observations.append(official(code, round(level + (i * 7 % 11) / 100, 4), day, sha("ust")))
        w.market(rate(code, w.observations[-1]["value"], source_id="OFF-1"))
    for code in ("SPY", "RSP", "IWM", "IWF", "IWD"):
        w.ohlcv(code, bars(wave(sessions, 400, 0.002, -0.001, 0.0005 * len(code))), role="style")
    for n, code in enumerate(CFG["quant"]["rotation"]["universes"]["US"]["sectors"]):
        w.ohlcv(code, bars(wave(sessions, 100, 0.002 + n / 5000, -0.0015, 0.0005)), role="sector_us")
    w.ohlcv("^STOXX", bars(wave(sessions, 500, 0.001, -0.0008)), tz="Europe/Paris", close_time="17:35")
    for n, code in enumerate(CFG["quant"]["rotation"]["universes"]["EU"]["sectors"]):
        w.ohlcv(code, bars(wave(sessions, 50, 0.002, -0.001 - n / 4000)), role="sector_eu", tz="Europe/Berlin",
                close_time="17:35")
    days = weekdays(sessions)
    for index, size in (("S&P 500", 40), ("Euro Stoxx 50", 20)):
        tickers = [("T" if index == "S&P 500" else "E") + str(i) for i in range(size)]
        w.panel(index, "close", {t: list(zip(days, wave(sessions, 50 + i, 0.004 - i / 5000, -0.002, i / 9000)))
                                 for i, t in enumerate(tickers)})
        w.panel(index, "volume", {t: [(d, 1e6 + 1e4 * i) for i, d in enumerate(days)] for t in tickers})
        w.members[index] = {t: {"name": "Société " + t, "sector": "Fictif"} for t in tickers}
    w.documents.append(document(sha("cal"), "YF-CAL"))
    w.calendar = [{"kind": "earnings", "ticker": "T1", "name": "Société T1", "date": "2030-01-14", "timing": "AMC",
                   "eps_estimate": 1.0, "marketcap_usd": 1e11, "document": sha("cal")}]
    return w


def run(world, snapshot=None, **options):
    snapshot = world.snapshot() if snapshot is None else snapshot
    return quant.build(world.bundle(), snapshot, world.cfg, **(world.options() | options)), snapshot


def walk(value, path=""):
    """(path, leaf) of every leaf of a block."""
    if isinstance(value, dict):
        for key, inner in value.items():
            yield from walk(inner, path + "." + str(key))
    elif isinstance(value, list):
        for n, inner in enumerate(value):
            yield from walk(inner, path + "[" + str(n) + "]")
    else:
        yield path, value


class TestComplete(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = full_world()
        cls.block, cls.snapshot = run(cls.world)

    def test_every_sub_block_is_there(self):
        self.assertEqual(list(self.block), list(quant.SUB_BLOCKS) + ["meta"])
        self.assertEqual(quant.SUB_BLOCKS, ("horizons", "sparklines", "curves", "rotation", "styles", "breadth",
                                            "movers", "ideas", "volatility", "correlations", "technicals", "earnings"))

    def test_shapes_of_the_contract(self):
        for name in ("horizons", "rotation", "styles", "breadth", "movers", "technicals", "earnings"):
            self.assertIsInstance(self.block[name], list, name)
            self.assertTrue(self.block[name], name)
        for name in ("sparklines", "curves", "volatility", "correlations"):
            self.assertIsInstance(self.block[name], dict, name)
        self.assertEqual(len(self.block["horizons"]), 14)                # the twelve, the 30-year Treasury and the VIX
        self.assertLessEqual({"instrument", "label", "group", "asof", "unit", "1d", "5d", "mtd", "ytd", "1y",
                              "dist_high_52w", "dist_low_52w", "streak", "refs", "reason"},
                             set(self.block["horizons"][0]))
        self.assertEqual([u["universe"] for u in self.block["rotation"]], ["US", "EU"])
        self.assertEqual([len(u["rows"]) for u in self.block["rotation"]], [11, 19])
        self.assertEqual([b["index"] for b in self.block["breadth"]], ["S&P 500", "Euro Stoxx 50"])
        for group in self.block["movers"]:
            self.assertEqual(max(len(group["up"]), len(group["down"])), 5)
            self.assertEqual({row["sector"] for row in group["up"] + group["down"]}, {"Fictif"})
        self.assertEqual(len(self.block["styles"]), 3)
        self.assertEqual([(g["universe"], g["new"], g["open"]) for g in self.block["ideas"]],
                         [("États-Unis", [], []), ("Europe", [], [])])

    def test_the_figures_expected_of_complete_data_are_not_null(self):
        row = next(r for r in self.block["horizons"] if r["instrument"] == "S&P 500")
        self.assertTrue(all(row[k] is not None for k in ("1d", "5d", "mtd", "ytd", "1y", "dist_high_52w", "streak")))
        for universe in self.block["rotation"]:
            for sector in universe["rows"]:
                self.assertIsNotNone(sector["quadrant"], sector["code"])
        for key in ("vix", "vix_prev", "vix3m", "term_ratio", "vix_pctile_1y"):
            self.assertIsNotNone(self.block["volatility"][key], key)
        for index in self.block["breadth"]:
            self.assertIsNotNone(index["above_ma200_pct"])
            self.assertIsNotNone(index["new_high_52w"])
        pair = self.block["correlations"]["pairs"][0]
        self.assertEqual((pair["a"], pair["b"], pair["n"], pair["n_prev"]), ("S&P 500", "UST 10Y", 60, 60))
        self.assertEqual(len(self.block["sparklines"]["S&P 500"]), 60)
        self.assertLessEqual({"XLK", "EXV1.DE", "SPY", "UST 2Y"}, set(self.block["sparklines"]))

    def test_every_source_cited_is_in_the_snapshot_and_every_new_one_is_cited(self):
        known = {s["id"] for s in self.snapshot["sources"]}
        cited = {leaf for path, leaf in walk(self.block) if ".source_ids[" in path}
        self.assertLessEqual(cited, known)
        self.assertEqual({s["id"] for s in self.snapshot["sources"] if s["id"].startswith("YF")} - cited, set())
        for name in quant.SUB_BLOCKS:
            self.assertTrue(self.block["meta"][name]["source_ids"], name)

    def test_the_sources_pass_the_existing_rules(self):
        added = [s for s in self.snapshot["sources"] if s["id"].startswith("YF")]
        self.assertEqual(check_sources({"sources": added}, parse_time(ASOF), CFG), [])
        sources = {s["id"]: s for s in self.snapshot["sources"]}
        warnings = check_point_in_time({"quant": self.block}, sources, parse_time(ASOF))
        self.assertEqual([w for w in warnings if "YF-CAL" not in w], [])

    def test_numbers_are_finite_and_texts_carry_neither_advice_nor_cause(self):
        for path, leaf in walk(self.block):
            if isinstance(leaf, float):
                self.assertTrue(math.isfinite(leaf), path)
                self.assertNotEqual(str(leaf), "-0.0", path)
            if isinstance(leaf, str):
                self.assertIsNone(find_advice(leaf), path)
                self.assertIsNone(_CAUSAL.search(_plain(leaf)), path)

    def test_serialisable_without_loss(self):
        self.assertEqual(json.loads(json.dumps(self.block)), self.block)

    def test_nothing_is_dated_after_the_cutoff(self):
        cutoff = parse_time(ASOF)
        for path, leaf in walk({k: v for k, v in self.block.items() if k != "earnings"}):
            key = path.rsplit(".", 1)[-1]
            if key == "asof" and leaf:
                self.assertLessEqual(parse_time(leaf), cutoff, path)
            if (key == "date" or ".refs." in path) and leaf:
                self.assertLessEqual(leaf, "2030-01-10", path)

    def test_deterministic(self):
        self.assertEqual(run(full_world())[0], self.block)

    def test_building_twice_adds_no_source_twice(self):
        again, snapshot = run(self.world, copy.deepcopy(self.snapshot))
        self.assertEqual(snapshot["sources"], self.snapshot["sources"])
        self.assertEqual(again, self.block)


class TestPure(unittest.TestCase):
    def test_only_the_sources_of_the_snapshot_change(self):
        world = full_world(FEW)
        bundle, snapshot, cfg = world.bundle(), world.snapshot(), copy.deepcopy(CFG)
        frozen = copy.deepcopy((bundle, {k: v for k, v in snapshot.items() if k != "sources"}, world.history, cfg))
        quant.build(bundle, snapshot, cfg, **world.options())
        self.assertEqual((bundle, {k: v for k, v in snapshot.items() if k != "sources"}, world.history, cfg), frozen)

    def test_the_rows_read_by_the_loaders_are_not_modified(self):
        world = full_world(FEW)
        frozen = copy.deepcopy(world.rows)
        run(world)
        self.assertEqual(world.rows, frozen)

    def test_compute_leaves_the_snapshot_alone_and_returns_the_sources(self):
        world = full_world(FEW)
        snapshot = world.snapshot()
        frozen = copy.deepcopy(snapshot)
        found, sources = quant.compute(world.bundle(), snapshot, world.cfg, **world.options())
        self.assertEqual(snapshot, frozen)
        built, after = run(world)
        self.assertEqual(found, built)
        self.assertEqual(after["sources"], frozen["sources"] + sources)


class TestPointInTime(unittest.TestCase):
    def test_rows_after_the_cutoff_change_nothing(self):
        world, late = full_world(FEW), full_world(FEW)
        extra = weekdays(5, "2030-01-16")
        for digest, rows in late.rows.items():
            if isinstance(rows, list):
                late.rows[digest] = rows + [dict(rows[-1], date=d, close=rows[-1]["close"] * 2, high=None, low=None)
                                            for d in extra if d > LAST]
            else:
                late.rows[digest] = {t: p + [(d, p[-1][1] * 2) for d in extra if d > LAST] for t, p in rows.items()}
        late.history = {"UST 10Y": [{"date": "2030-01-10", "close": 99.0, "unit": "%", "data_type": "yield_curve",
                                     "contract": None, "break": None}]}
        late.observations.append(official("UST 10Y", 99.0, "2030-01-10", sha("ust"), after_cutoff=True))
        self.assertEqual(run(late)[0], run(world)[0])

    def test_an_asian_session_closed_before_the_cutoff_counts(self):
        world = World()
        world.ohlcv("^N225", bars(wave(30, 100, 0.01, -0.005), end="2030-01-10"), instrument="Nikkei 225", **TOKYO)
        block, _snapshot = run(world)
        row = next(r for r in block["horizons"] if r["instrument"] == "Nikkei 225")
        self.assertEqual(row["date"], "2030-01-10")


class TestIndependence(unittest.TestCase):
    def test_a_failure_gives_a_note_and_never_stops_the_others(self):
        world = full_world(FEW)
        expected = run(world)[0]
        for name in quant.SUB_BLOCKS:
            broken = dict(block_module.COMPUTED, **{name: mock.Mock(side_effect=RuntimeError("panne buy"))})
            with mock.patch.object(block_module, "COMPUTED", broken):
                found, _snapshot = run(world)
            self.assertNotIn(name, found)
            self.assertIn("RuntimeError", found["meta"][name]["note"])
            self.assertIsNone(find_advice(found["meta"][name]["note"]))
            self.assertEqual(found["meta"][name]["source_ids"], [])
            for other in quant.SUB_BLOCKS:
                if other != name:
                    self.assertEqual(found[other], expected[other], (name, other))

    def test_the_sources_of_a_failed_sub_block_are_not_added(self):
        def broken(inputs):
            inputs.cite(inputs.series[0], LAST)
            raise ValueError("panne")
        world = World()
        world.ohlcv("XLK", bars([1.0, 2.0]), role="sector_us")
        with mock.patch.object(block_module, "COMPUTED", dict(block_module.COMPUTED, rotation=broken)):
            _block, snapshot = run(world)
        self.assertEqual([s["id"] for s in snapshot["sources"] if s["id"].startswith("YF")], [])

    def test_one_broken_document_only_removes_its_own_figures(self):
        world = full_world(FEW)
        world.rows[next(e["document"] for e in world.series if e["ticker"] == "XLK")] = ValueError("fichier tronqué")
        found, _snapshot = run(world)
        us = found["rotation"][0]
        self.assertNotIn("XLK", [r["code"] for r in us["rows"]])
        self.assertEqual(len(us["rows"]), 10)
        self.assertIn("fichier tronqué", us["note"])
        self.assertNotIn("XLK", found["sparklines"])

    def test_nothing_collected(self):
        found, snapshot = run(World())
        self.assertEqual(list(found), ["horizons", "meta"])
        self.assertEqual([r["instrument"] for r in found["horizons"]][:2], ["S&P 500", "Nasdaq 100"])
        self.assertEqual({r["instrument"] for r in found["horizons"]}, set(MARKETS))
        for name in quant.SUB_BLOCKS:
            self.assertTrue(found["meta"][name]["note"], name)
        self.assertEqual(snapshot["sources"], [])


class TestLoaders(unittest.TestCase):
    def test_the_default_loaders_are_those_of_series(self):
        world = full_world(FEW)
        module = types.ModuleType("market_intelligence.series")
        module.load_ohlcv, module.load_panel = world.load_ohlcv, world.load_panel
        with mock.patch.dict(sys.modules, {"market_intelligence.series": module}):
            found, _snapshot = run(world, load_ohlcv=None, load_panel=None)
        self.assertEqual(found, run(full_world(FEW))[0])

    def test_without_the_module_the_series_are_missing_not_the_edition(self):
        world = full_world(FEW)
        with mock.patch.dict(sys.modules, {"market_intelligence.series": None}):
            found, _snapshot = run(world, load_ohlcv=None, load_panel=None)
        self.assertIn("curves", found)
        self.assertNotIn("rotation", found)
        self.assertIn("lecteur de séries", found["meta"]["rotation"]["note"])

    def test_the_store_reaches_the_loader(self):
        world, seen = full_world(FEW), []
        store = object()
        run(world, store=store, load_ohlcv=lambda e, s, until=None: seen.append(s) or world.load_ohlcv(e, s, until))
        self.assertEqual(set(map(id, seen)), {id(store)})


class TestMembers(unittest.TestCase):
    """Names and sectors of the members: the lists of the Yahoo collector, read when it is there."""

    def world(self):
        days = weekdays(30)
        world = World()
        world.panel("S&P 500", "close", {"T1": [(d, 100.0 + i) for i, d in enumerate(days)]})
        world.panel("S&P 500", "volume", {"T1": [(d, 1e6) for d in days]})
        return world

    def run_with(self, module):
        with mock.patch.dict(sys.modules, {"market_intelligence.yahoo": types.ModuleType("market_intelligence.yahoo"),
                                           "market_intelligence.yahoo.constituents": module}):
            return run(self.world(), members=None)[0]

    def module(self, members):
        found = types.ModuleType("market_intelligence.yahoo.constituents")
        found.members = members
        return found

    def test_read_from_the_lists(self):
        found = self.run_with(self.module(lambda cfg: {"S&P 500": {"T1": {"name": "Société T1", "sector": "Énergie"}}}))
        row = found["movers"][0]["up"][0]
        self.assertEqual((row["name"], row["sector"], found["meta"]["movers"]["note"]), ("Société T1", "Énergie", None))

    def test_unreadable_lists_are_said(self):
        def broken(cfg):
            raise ValueError("Liste de membres introuvable : x.csv")
        found = self.run_with(self.module(broken))
        self.assertIsNone(found["movers"][0]["up"][0]["name"])
        self.assertIn("Liste de membres introuvable", found["meta"]["movers"]["note"])

    def test_no_collector(self):
        found = self.run_with(None)
        self.assertIsNone(found["movers"][0]["up"][0]["name"])
        self.assertIn("noms et secteurs", found["meta"]["movers"]["note"])


if __name__ == "__main__":
    unittest.main()
