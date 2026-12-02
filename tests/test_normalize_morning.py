"""Morning band filled by the code, and the 0.4 instruments of the second wave. All data is fictitious."""
import unittest

from market_intelligence import crossasset, normalize as nz
from market_intelligence.config import deep_merge, instrument_spec, load_config
from market_intelligence.engine import MARKETS, parse_time
from market_intelligence.fmt import NB
from market_intelligence.schema_v2 import _check_morning, find_advice

from tests.test_normalize import bundle, hist, market, run, setUpModule  # noqa: F401
from tests.test_normalize_blocks import missing, stage
from tests.test_normalize_select import yahoo

CFG = load_config()
MARCH = {"month": "2030-03", "exchange": "EXEMPLE", "symbol": "ESH30.FIC"}


def futures(data=None, **extra):
    """A bundle with three fictitious index futures and one crypto asset, in another order than the configured one."""
    data = data or bundle()
    yahoo(data, "BTC-USD", 100234.4, "2030-01-10T07:55:00+01:00", "spot", **({"morning": True} | extra))
    for code, value in (("RTY=F", 2500.1), ("NQ=F", 25100.25), ("ES=F", 7045.25)):
        yahoo(data, code, value, "2030-01-10T07:50:00+01:00", "future_last", contract=MARCH, delay_minutes=10,
              **({"morning": True} | extra))
    return data


HISTORY = {"ES=F": [hist("2030-01-09", 7000.0, "future_last", "", "2030-03")],
           "BTC-USD": [hist("2030-01-09", 100000.0, "spot", "$")]}


class TestMorning(unittest.TestCase):
    def test_the_configured_order(self):
        band = run(futures())["morning"]
        self.assertEqual([m["label"] for m in band], ["Future S&P 500", "Future Nasdaq 100", "Future Russell 2000", "Bitcoin"])

    def test_one_item(self):
        s = run(futures(), history=HISTORY)
        es, btc = s["morning"][0], s["morning"][3]
        self.assertEqual({k: es[k] for k in ("value_text", "change_value", "change_unit", "asof", "note")},
                         {"value_text": "7" + NB + "045,25", "change_value": 0.65, "change_unit": "%",
                          "asof": "2030-01-10T07:50:00+01:00", "note": "mars 2030, différé de 10 min"})
        self.assertEqual((btc["value_text"], btc["change_value"], btc["note"]), ("100" + NB + "234" + NB + "$", 0.23, None))
        self.assertTrue(set(es["source_ids"]) <= {i["id"] for i in s["sources"]})

    def test_without_a_previous_close_the_level_alone(self):
        es = run(futures())["morning"][0]
        self.assertNotIn("change_value", es)
        self.assertTrue(es["value_text"])

    def test_the_02_rules_accept_it(self):
        s = run(futures(), history=HISTORY)
        sources = {i["id"]: i for i in s["sources"]}
        self.assertEqual(_check_morning(s, sources, parse_time(s["edition"]["asof"])), [])
        self.assertTrue(all(find_advice(str(m)) is None for m in s["morning"]))

    def test_never_one_of_the_twelve_nor_an_unknown_instrument(self):
        data = futures()
        yahoo(data, "Gold", 3000.5, "2030-01-10T07:50:00+01:00", "future_last", contract=MARCH)
        cfg = deep_merge(CFG, {"normalize": {"morning": ["Gold", "Inconnu", "ES=F"]}})
        s = run(data, cfg=cfg)
        self.assertEqual([m["label"] for m in s["morning"]], ["Future S&P 500"])
        self.assertIn("bande du matin (2)", stage(s, "normalize")["note"])

    def test_six_at_most(self):
        data = futures()
        codes = ["ES=F", "NQ=F", "RTY=F", "BTC-USD"]
        for n, code in enumerate(("DAX", "Kospi", "Nikkei 225")):
            yahoo(data, code, 1000.0 + n, "2030-01-09T17:30:00+01:00", "close", precision="convention")
        cfg = deep_merge(CFG, {"normalize": {"morning": codes + ["DAX", "Kospi", "Nikkei 225"]}})
        s = run(data, cfg=cfg)
        self.assertEqual(len(s["morning"]), 6)
        self.assertIn("1 instruments au-delà des 6", stage(s, "normalize")["note"])

    def test_late_and_stale_prices_stay_out(self):
        late = yahoo(bundle(), "ES=F", 7045.25, "2030-01-10T08:00:30+01:00", "future_last", contract=MARCH)
        stale = yahoo(bundle(), "ES=F", 7045.25, "2030-01-02T07:50:00+01:00", "future_last", contract=MARCH)
        for data in (late, stale):
            s = run(data)
            self.assertEqual(s["morning"], [])
            self.assertIsNone(market(s, "ES=F")["value"])

    def test_missing_when_nothing_was_collected(self):
        self.assertEqual(missing(run(), "morning"), [{"block": "morning", "reason": "source_unavailable"}])
        cfg = deep_merge(CFG, {"normalize": {"morning": []}})
        self.assertEqual(missing(run(cfg=cfg), "morning"), [{"block": "morning", "reason": "input_missing"}])
        self.assertEqual(missing(run(futures()), "morning"), [])

    def test_they_are_marked_among_the_extended_markets(self):
        s = run(futures())
        self.assertEqual({m["instrument"] for m in s["markets_ext"] if m.get("morning")}, {"ES=F", "NQ=F", "RTY=F", "BTC-USD"})
        cfg = nz.edition_config(CFG)
        self.assertNotIn("Bitcoin", crossasset.coverage(s, cfg)["missing"])
        sources = {i["id"]: i for i in s["sources"]}
        crossasset.check_markets_ext(s, sources, parse_time(s["edition"]["asof"]), cfg)

    def test_a_flag_does_not_make_the_band(self):
        data = yahoo(bundle(), "HYG", 80.12, "2030-01-09T16:00:00-05:00", "close", precision="convention", morning=True)
        self.assertEqual(run(data)["morning"], [])


class TestInstruments(unittest.TestCase):
    NEW = {"HYG": "credit", "LQD": "credit", "ES=F": "actions", "NQ=F": "actions", "RTY=F": "actions",
           "BTC-USD": "cryptoactifs"}

    def test_specs(self):
        cfg = nz.edition_config(CFG)
        for code, asset_class in self.NEW.items():
            spec = instrument_spec(code, cfg)
            self.assertEqual((spec["asset_class"], spec["kind"], spec["change_unit"]), (asset_class, "price", "%"), code)
            self.assertNotIn(code, CFG["instruments"]["extended"])
        ids = [s["id"] for s in cfg["instruments"]["extended"].values()]
        self.assertEqual(len(ids), len(set(ids)))

    def test_every_listed_code_is_configured(self):
        cfg = nz.edition_config(CFG)
        conf = CFG["instruments"]["licence"]
        for code in conf["required"] + [c for codes in conf["unless"].values() for c in codes] + CFG["normalize"]["morning"]:
            self.assertIsNotNone(instrument_spec(code, cfg), code)
        self.assertFalse(set(CFG["normalize"]["morning"]) & set(MARKETS))


if __name__ == "__main__":
    unittest.main()
