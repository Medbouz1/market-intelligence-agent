"""Bundle -> snapshot 0.4: edition, sources, markets, changes, verification. All data is fictitious."""
import copy
import json
import os
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from market_intelligence import config, engine, normalize as nz
from market_intelligence.config import deep_merge, instrument_spec, load_config
from market_intelligence.fmt import PARIS
from market_intelligence.provenance import evidence_origins
from market_intelligence.schema_v2 import find_advice

BUNDLE = json.loads((Path(__file__).parent / "fixtures/normalize/bundle.json").read_text(encoding="utf-8"))
NOW = datetime(2030, 1, 10, 8, 4, tzinfo=PARIS)
CFG = None


def base_config():
    """Default configuration without the sections of the collectors: the fixture has its own."""
    with mock.patch.dict(os.environ):
        os.environ.pop(config.ENV_VAR, None)
        cfg = load_config()
    return {key: value for key, value in cfg.items() if key not in ("collect", "yahoo")}


def setUpModule():
    global CFG
    CFG = base_config()


def bundle():
    return copy.deepcopy(BUNDLE)


def run(data=None, cfg=None, history=None, **options):
    return nz.normalize(bundle() if data is None else data, cfg or CFG, history, **({"now": NOW} | options))


def market(snapshot, code):
    items = snapshot["markets"] + snapshot["markets_ext"]
    return next((m for m in items if m["instrument"] == code), None)


def observation(data, code, day):
    return next(o for o in data["observations"] if o["instrument"] == code and o["observed_at"].startswith(day))


def document(data, source_id):
    return next(d for d in data["documents"] if d["source_id"] == source_id)


def without(data, code):
    data["observations"] = [o for o in data["observations"] if o["instrument"] != code]
    return data


def hist(day, close, data_type="yield_curve", unit="%", contract=None):
    return {"date": day, "close": close, "unit": unit, "data_type": data_type, "contract": contract, "break": None}


class TestConfig(unittest.TestCase):
    NEW = ["Bund 30Y", "Gilt 2Y", "Gilt 10Y", "Gilt 30Y", "JGB 2Y", "JGB 10Y", "JGB 30Y"]

    def test_new_instruments_join_the_extended_universe_for_04_only(self):
        self.assertFalse(set(self.NEW) & set(CFG["instruments"]["extended"]))
        merged = nz.edition_config(CFG)
        for code in self.NEW:
            spec = instrument_spec(code, merged)
            self.assertEqual((spec["asset_class"], spec["kind"], spec["unit"], spec["change_unit"]),
                             ("taux", "rate", "%", "pb"), code)
        ids = [spec["id"] for spec in merged["instruments"]["extended"].values()]
        self.assertEqual(len(ids), len(set(ids)))

    def test_idempotent_and_pure(self):
        frozen = copy.deepcopy(CFG)
        merged = nz.edition_config(CFG)
        self.assertEqual(nz.edition_config(merged), merged)
        self.assertEqual(CFG, frozen)

    def test_the_user_table_wins(self):
        cfg = deep_merge(CFG, {"instruments": {"extended": {"Gilt 10Y": {"label": "Gilt (fictif)"}}}})
        self.assertEqual(instrument_spec("Gilt 10Y", nz.edition_config(cfg))["label"], "Gilt (fictif)")
        self.assertEqual(instrument_spec("Gilt 10Y", nz.edition_config(cfg))["id"], "GB10Y")

    def test_every_licensed_code_is_configured(self):
        for code in CFG["instruments"]["licence"]["required"]:
            self.assertIsNotNone(instrument_spec(code, CFG), code)


class TestEdition(unittest.TestCase):
    def test_header(self):
        s = run()
        self.assertEqual((s["schema_version"], s["synthetic"]), ("0.4", False))
        e = s["edition"]
        self.assertEqual((e["date"], e["asof"], e["timezone"]),
                         ("2030-01-10", "2030-01-10T08:00:00+01:00", "Europe/Paris"))
        coll = e["collection"]
        self.assertEqual((coll["started_at"], coll["ended_at"]),
                         ("2030-01-10T08:00:04+01:00", "2030-01-10T08:03:00+01:00"))
        self.assertEqual(coll["pages_opened"], 11)
        self.assertNotIn("budget_pages", coll)

    def test_budget_from_the_configuration(self):
        cfg = deep_merge(CFG, {"collect": {"budget_pages": 40}})
        self.assertEqual(run(cfg=cfg)["edition"]["collection"]["budget_pages"], 40)

    def test_log_is_copied(self):
        log = run()["edition"]["collection"]["log"]
        self.assertEqual(log[0], BUNDLE["log"][0])
        self.assertEqual([e["url"] for e in log[:len(BUNDLE["log"])]], [e["url"] for e in BUNDLE["log"]])

    def test_period_start(self):
        self.assertEqual(run()["edition"]["period_start"], "2030-01-09T08:00:00+01:00")
        self.assertEqual(run(period_start="2030-01-09T07:30:00+01:00")["edition"]["period_start"],
                         "2030-01-09T07:30:00+01:00")

    def test_period_start_after_a_weekend_and_a_clock_change(self):
        data = bundle()
        data["edition"] = {"date": "2030-04-01", "asof": "2030-04-01T08:00:00+02:00", "timezone": "Europe/Paris"}
        data["run"]["started_at"] = data["run"]["ended_at"] = "2030-04-01T08:01:00+02:00"
        self.assertEqual(run(data)["edition"]["period_start"], "2030-03-29T08:00:00+01:00")

    def test_period_start_must_precede_the_cutoff(self):
        with self.assertRaisesRegex(ValueError, "Début de période"):
            run(period_start="2030-01-10T08:00:00+01:00")

    def test_portfolio_is_inaccessible(self):
        self.assertEqual(run()["portfolio"], {"status": "inaccessible"})

    def test_contract_errors(self):
        cases = [("Version de bundle", lambda b: b.update(bundle_version="2")),
                 ("Europe/Paris", lambda b: b["edition"].update(timezone="UTC")),
                 ("Fuseau horaire", lambda b: b["edition"].update(asof="2030-01-10T08:00:00")),
                 ("document inconnu", lambda b: b["observations"][0].update(document="0" * 64)),
                 ("instrument inconnu", lambda b: b["observations"][0].update(instrument="Bitcoin (fictif)")),
                 ("type de donnée", lambda b: b["observations"][0].update(data_type="estimate")),
                 ("type de donnée", lambda b: b["observations"][0].update(data_type="inconnu")),
                 ("non numérique", lambda b: b["observations"][0].update(value="4,12")),
                 ("non numérique", lambda b: b["observations"][0].update(value=float("nan"))),
                 ("unité", lambda b: b["observations"][0].update(unit="pb"))]
        for message, damage in cases:
            data = bundle()
            damage(data)
            with self.assertRaisesRegex(ValueError, message):
                run(data)

    def test_pure(self):
        data, frozen = bundle(), bundle()
        history = {"UST 10Y": [hist("2030-01-08", 4.06)]}
        self.assertEqual(run(data, history=history), run(data, history=copy.deepcopy(history)))
        self.assertEqual(data, frozen)

    def test_the_snapshot_shares_nothing_with_the_bundle(self):
        data = bundle()
        observation(data, "EUR/USD", "2030-01-09")["contract"] = {"month": "2030-03"}
        s = run(data)
        market(s, "EUR/USD")["contract"]["month"] = "autre"
        s["edition"]["collection"]["log"][0]["url"] = "autre"
        self.assertEqual(observation(data, "EUR/USD", "2030-01-09")["contract"], {"month": "2030-03"})
        self.assertEqual(data["log"], BUNDLE["log"])


class TestSources(unittest.TestCase):
    def test_one_per_cited_document(self):
        s = run()
        ids = [item["id"] for item in s["sources"]]
        self.assertEqual(len(ids), len(set(ids)))
        doc = document(BUNDLE, "UST-YIELD")
        self.assertIn("UST-YIELD-" + doc["sha256"][:8], ids)
        self.assertEqual(sum(i.startswith("UST-YIELD-") for i in ids), 1)      # the real curve founds nothing here

    def test_two_documents_of_one_source_are_two_sources(self):
        data = bundle()
        second = [d for d in data["documents"] if d["source_id"] == "UST-YIELD"][1]
        observation(data, "UST 2Y", "2030-01-09")["document"] = second["sha256"]
        ids = [item["id"] for item in run(data)["sources"]]
        self.assertEqual(sum(i.startswith("UST-YIELD-") for i in ids), 2)

    def test_fields(self):
        doc = document(BUNDLE, "ECB-FX")
        src = next(i for i in run()["sources"] if i["id"].startswith("ECB-FX-"))
        self.assertEqual(src, {
            "id": "ECB-FX-" + doc["sha256"][:8], "kind": "official", "title": doc["title"], "url": doc["url"],
            "origin": "BCE fictive", "published_at": "2030-01-09T16:00:00+01:00", "published_precision": "exact",
            "retrieved_at": doc["retrieved_at"], "read_mode": "verbatim", "document": doc["sha256"]})

    def test_title_gets_its_publisher_and_unknown_publication_is_said(self):
        data = bundle()
        document(data, "ECB-FX").update(title="Taux du jour (EXEMPLE FICTIF)", origin=None, published_at=None,
                                        published_precision=None)
        src = next(i for i in run(data)["sources"] if i["id"].startswith("ECB-FX-"))
        self.assertEqual(src["title"], "BCE fictive - Taux du jour (EXEMPLE FICTIF)")
        self.assertEqual((src["origin"], src["published_at"], src["published_precision"]),
                         ("BCE fictive", None, "unknown"))

    def test_an_undated_document_takes_the_latest_publication_of_what_it_founds(self):
        data = bundle()
        document(data, "UST-YIELD").update(published_at=None, published_precision="unknown")
        for code, published in (("UST 2Y", "2030-01-08"), ("UST 10Y", "2030-01-09"), ("UST 30Y", "2030-01-08")):
            observation(data, code, "2030-01-09").update(published_at=published, published_precision="date")
        src = next(i for i in run(data)["sources"] if i["id"].startswith("UST-YIELD-"))
        self.assertEqual((src["published_at"], src["published_precision"]), ("2030-01-09", "date"))
        observation(data, "UST 10Y", "2030-01-09").update(published_at=None, published_precision="unknown")
        src = next(i for i in run(data)["sources"] if i["id"].startswith("UST-YIELD-"))
        self.assertEqual((src["published_at"], src["published_precision"]), (None, "unknown"))

    def test_same_id_for_two_documents_is_refused(self):
        data = bundle()
        twin = dict(document(data, "ECB-FX"))
        twin["sha256"] = twin["sha256"][:8] + "0" * 56
        data["documents"].append(twin)
        observation(data, "EUR/USD", "2030-01-08").update(
            document=twin["sha256"], observed_at="2030-01-09T14:15:00+01:00", vintage="2030-01-09")
        with self.assertRaisesRegex(ValueError, "identifiant de source"):
            run(data)


class TestMarkets(unittest.TestCase):
    def test_the_twelve_are_always_there_in_order(self):
        self.assertEqual([m["instrument"] for m in run()["markets"]], list(engine.MARKETS))

    def test_valued_item(self):
        doc = document(BUNDLE, "UST-YIELD")
        m = market(run(), "UST 10Y")
        expected = {"instrument": "UST 10Y", "id": "US10Y", "value": 4.12, "unit": "%", "data_type": "yield_curve",
                    "contract": None, "asof": "2030-01-09T15:30:00-05:00", "asof_precision": "convention",
                    "extract": "EXEMPLE FICTIF 2030-01-09 : 4.12", "source_id": "UST-YIELD-" + doc["sha256"][:8],
                    "collector": "ust_par_yield", "status": "reference", "change_value": 6.0, "change_unit": "pb",
                    "change_origin": "computed"}
        self.assertEqual({k: m[k] for k in expected}, expected)

    def test_status_table(self):
        for data_type, status in {"yield_curve": "reference", "bond_yield": "reference", "reference_rate": "reference",
                                  "fixing": "fixing", "close": "close", "settlement": "close"}.items():
            data = bundle()
            for o in data["observations"]:
                if o["instrument"] == "EUR/USD":
                    o.update(data_type=data_type, contract={"month": "2030-03"} if data_type == "settlement" else None)
            self.assertEqual(market(run(data), "EUR/USD")["status"], status, data_type)

    def test_not_collected_without_licence(self):
        m = market(run(), "Gold")
        self.assertEqual((m["value"], m["status"], m["change_value"], m["source_id"], m["asof"]),
                         (None, "unavailable", None, None, None))
        self.assertIn("non collecté", m["notes"])
        self.assertIn("licence", m["notes"])
        self.assertEqual((m["id"], m["unit"], m["change_unit"]), ("XAU", "$/oz", "%"))

    def test_not_collected_gives_the_failure(self):
        data = without(bundle(), "Bund 10Y")
        entry = next(c for c in data["collectors"] if c["id"] == "bundesbank")
        entry.update(status="failed", errors=["HTTP 503"])
        m = market(run(data), "Bund 10Y")
        self.assertIn("non collecté", m["notes"])
        self.assertIn("Bundesbank fictive", m["notes"])              # never an internal identifier in a text
        self.assertNotIn("bundesbank", m["notes"])
        self.assertIn("HTTP 503", m["notes"])

    def test_failure_cause_prefers_the_collector_that_names_the_instrument(self):
        data = without(bundle(), "Bund 10Y")
        for c in data["collectors"]:
            if c["id"] == "fed_h15":
                c.update(status="failed", errors=["délai dépassé"])
            if c["id"] == "bundesbank":
                c.update(status="partial", errors=[{"instrument": "Bund 10Y", "error": "série absente"}])
        note = market(run(data), "Bund 10Y")["notes"]
        self.assertIn("série absente", note)
        self.assertNotIn("délai dépassé", note)

    def test_an_unrelated_failure_is_listed_but_never_called_the_cause(self):
        data = without(bundle(), "Bund 10Y")
        next(c for c in data["collectors"] if c["id"] == "fed_press").update(status="failed", errors=["HTTP 503"])
        note = market(run(data), "Bund 10Y")["notes"]
        self.assertEqual(note, "non collecté : aucune observation dans la collecte ; "
                               "sources en échec ce jour : Réserve fédérale fictive (HTTP 503)")

    def test_a_collector_that_declares_the_instrument_is_the_cause(self):
        data = without(bundle(), "Bund 10Y")
        next(c for c in data["collectors"] if c["id"] == "bundesbank").update(
            status="failed", errors=["HTTP 503"], instruments=["Bund 2Y", "Bund 10Y"])
        self.assertEqual(market(run(data), "Bund 10Y")["notes"],
                         "non collecté : source en échec : Bundesbank fictive (HTTP 503)")

    def test_the_configuration_says_what_a_collector_gives(self):
        data = without(bundle(), "Bund 10Y")
        next(c for c in data["collectors"] if c["id"] == "bundesbank").update(status="failed", errors=["HTTP 503"])
        cfg = deep_merge(CFG, {"collect": {"collectors": {"bundesbank": {
            "publisher": "Deutsche Bundesbank (fictive)", "instruments": {"Bund 10Y": "CODE"}}}}})
        self.assertEqual(market(run(data, cfg=cfg), "Bund 10Y")["notes"],
                         "non collecté : source en échec : Deutsche Bundesbank (fictive) (HTTP 503)")

    def test_not_collected_without_any_failure(self):
        self.assertIn("aucune observation", market(run(without(bundle(), "Bund 10Y")), "Bund 10Y")["notes"])

    def test_a_licensed_instrument_collected_is_valued(self):
        data = bundle()
        o = dict(observation(data, "EUR/USD", "2030-01-09"), instrument="Gold", value=3000.5, unit="$/oz",
                 data_type="fixing", extract="EXEMPLE FICTIF : 3000.5")
        data["observations"].append(o)
        self.assertEqual(market(run(data), "Gold")["value"], 3000.5)

    def test_error_text_never_carries_advice(self):
        data = without(bundle(), "Bund 10Y")
        next(c for c in data["collectors"] if c["id"] == "bundesbank").update(status="failed", errors=["buy now"])
        self.assertIsNone(find_advice(market(run(data), "Bund 10Y")["notes"]))

    def test_observations_after_the_cutoff_are_never_used(self):
        data = bundle()
        data["observations"].append(dict(observation(data, "UST 10Y", "2030-01-09"), value=9.99,
                                         observed_at="2030-01-10T08:00:01+01:00", extract="9.99"))
        self.assertEqual(run(data)["markets"], run()["markets"])
        only = without(bundle(), "Bund 10Y")
        only["observations"].append(dict(observation(data, "UST 10Y", "2030-01-09"), instrument="Bund 10Y",
                                         observed_at="2030-01-10T09:00:00+01:00", vintage="2030-01-10"))
        m = market(run(only), "Bund 10Y")
        self.assertIsNone(m["value"])
        self.assertIn("après l'heure d'arrêt", m["notes"])

    def test_a_document_published_after_the_cutoff_founds_nothing(self):
        data = bundle()
        document(data, "ECB-FX").update(published_at="2030-01-10T08:00:30+01:00", published_precision="exact")
        s = run(data)
        self.assertIsNone(market(s, "EUR/USD")["value"])
        self.assertIn("publié après l'heure d'arrêt", market(s, "EUR/USD")["notes"])
        self.assertFalse([i for i in s["sources"] if i["id"].startswith("ECB-FX-")])

    def test_a_vintage_after_the_cutoff_day_is_not_used(self):
        data = bundle()
        data["observations"].append(dict(observation(data, "UST 10Y", "2030-01-09"), value=4.99, vintage="2030-01-11"))
        self.assertEqual(market(run(data), "UST 10Y")["value"], 4.12)

    def test_an_observation_published_or_marked_after_the_cutoff_is_not_used(self):
        for extra in ({"after_cutoff": True},
                      {"published_at": "2030-01-10T08:00:01+01:00", "published_precision": "exact"},
                      {"published_at": "2030-01-11", "published_precision": "date"},
                      {"vintage": "2030-01-10T08:30:00+01:00"}):
            data = bundle()
            data["observations"].append(dict(observation(data, "UST 10Y", "2030-01-09"), value=4.99) | extra)
            s = run(data)
            self.assertEqual(market(s, "UST 10Y")["value"], 4.12, extra)
            note = next(x for x in s["edition"]["production"]["stages"] if x["name"] == "normalize")["note"]
            self.assertIn("UST 10Y : 1 observation(s) ignorée(s)", note, extra)

    def test_a_vintage_that_is_neither_a_date_nor_a_time_says_nothing(self):
        data = bundle()
        observation(data, "UST 10Y", "2030-01-09")["vintage"] = "version-2"
        self.assertEqual(market(run(data), "UST 10Y")["value"], 4.12)

    def test_a_date_only_observation_of_the_cutoff_day_is_not_used(self):
        data = bundle()
        data["observations"].append(dict(observation(data, "UST 10Y", "2030-01-09"), value=4.99, vintage=None,
                                         asof_precision="date", observed_at="2030-01-10T00:00:00+01:00"))
        self.assertEqual(market(run(data), "UST 10Y")["value"], 4.12)

    def test_the_latest_vintage_wins(self):
        data = bundle()
        data["observations"].append(dict(observation(data, "UST 10Y", "2030-01-09"), value=4.13, vintage="2030-01-10",
                                         extract="4.13"))
        m = market(run(data), "UST 10Y")
        self.assertEqual((m["value"], m["verification"]["checks"][0]["agrees"]), (4.13, True))

    def test_only_collected_or_expected_instruments_in_markets_ext(self):
        codes = {m["instrument"]: m["value"] for m in run()["markets_ext"]}
        self.assertEqual({c for c, v in codes.items() if v is not None}, {"UST 30Y", "JGB 10Y"})
        self.assertIn("Gilt 10Y", codes)
        self.assertNotIn("VIX", codes)
        self.assertIn("non collecté", market(run(), "JGB 2Y")["notes"])


class TestStaleness(unittest.TestCase):
    def test_stale_is_unavailable_with_its_last_date(self):
        s = run()
        m = market(s, "Gilt 10Y")
        self.assertEqual((m["value"], m["status"], m["change_value"], m["asof"]), (None, "unavailable", None, None))
        self.assertIn("périmée (stale)", m["notes"])
        self.assertIn("02/01/2030", m["notes"])
        self.assertNotIn("4,4", m["notes"])
        entry = s["edition"]["collection"]["log"][-1]
        self.assertEqual((entry["status"], entry["url"]), ("stale", "https://example.org/boe"))

    def test_a_limit_of_one_day_is_written_in_the_singular(self):
        cfg = deep_merge(CFG, {"instruments": {"staleness": {"instrument": {"Gilt 10Y": 1}}}})
        self.assertIn("plus de 1 jour ouvré avant l'édition", market(run(cfg=cfg), "Gilt 10Y")["notes"])

    def test_limit_counts_business_days(self):
        data = bundle()
        for o in data["observations"]:
            if o["instrument"] == "Bund 10Y":
                o["observed_at"] = o["observed_at"].replace("2030-01-09", "2030-01-07").replace("2030-01-08", "2030-01-04")
        self.assertEqual(market(run(data), "Bund 10Y")["value"], 2.57)          # 8, 9, 10: three business days
        for o in data["observations"]:
            if o["instrument"] == "Bund 10Y":
                o["observed_at"] = o["observed_at"].replace("2030-01-07", "2030-01-04")
        self.assertIsNone(market(run(data), "Bund 10Y")["value"])               # 7, 8, 9, 10: four

    def test_configured_by_instrument_then_type(self):
        cfg = deep_merge(CFG, {"instruments": {"staleness": {"instrument": {"Gilt 10Y": 6}}}})
        self.assertEqual(market(run(cfg=cfg), "Gilt 10Y")["value"], 4.4012)
        cfg = deep_merge(CFG, {"instruments": {"staleness": {"data_type": {"reference_rate": 0}}}})
        self.assertIsNone(market(run(cfg=cfg), "EUR/USD")["value"])


class TestChanges(unittest.TestCase):
    def test_from_the_bundle(self):
        s = run()
        self.assertEqual([market(s, c)["change_value"] for c in ("UST 2Y", "UST 10Y", "Bund 2Y", "Bund 10Y")],
                         [-1.0, 6.0, -2.0, 2.0])
        self.assertEqual((market(s, "EUR/USD")["change_value"], market(s, "EUR/USD")["change_unit"]), (0.9, "%"))
        basis = market(s, "UST 10Y")["comparison_basis"]
        self.assertIn("08/01/2030", basis)
        self.assertIn("collecte", basis)

    def test_from_the_history_when_the_bundle_has_one_row(self):
        m = market(run(history={"JGB 10Y": [hist("2030-01-08", 1.80, "bond_yield")]}), "JGB 10Y")
        self.assertEqual((m["change_value"], m["change_origin"]), (2.0, "computed"))      # 1,5 pb, half up
        self.assertIn("08/01/2030", m["comparison_basis"])
        self.assertIn("historique local", m["comparison_basis"])

    def test_the_most_recent_previous_row_wins_and_the_bundle_wins_a_tie(self):
        m = market(run(history={"UST 10Y": [hist("2030-01-08", 4.50)]}), "UST 10Y")
        self.assertEqual(m["change_value"], 6.0)
        data = bundle()
        data["observations"] = [o for o in data["observations"] if not o["observed_at"].startswith("2030-01-08")]
        m = market(run(data, history={"UST 10Y": [hist("2030-01-08", 4.50)]}), "UST 10Y")
        self.assertEqual(m["change_value"], -38.0)

    def test_another_type_unit_or_contract_never_serves(self):
        rows = [hist("2030-01-08", 1.80, "yield_curve"), hist("2030-01-08", 180.0, "bond_yield", "pb"),
                hist("2030-01-08", 1.80, "bond_yield", contract="2030-03"), hist("2030-01-09", 1.5, "bond_yield"),
                hist("2030-01-10", 1.5, "bond_yield")]
        for row in rows:
            m = market(run(history={"JGB 10Y": [row]}), "JGB 10Y")
            self.assertIsNone(m["change_value"], row)

    def test_without_previous_observation_the_basis_says_so(self):
        m = market(run(), "JGB 10Y")
        self.assertIsNone(m["change_value"])
        self.assertIsNone(m["change_origin"])
        self.assertIn("aucune observation précédente", m["comparison_basis"])
        self.assertEqual(m["changes"], {"1w": None, "1m": None})

    def test_a_long_gap_is_no_change_of_the_day(self):
        m = market(run(history={"JGB 10Y": [hist("2029-12-20", 1.80, "bond_yield")]}), "JGB 10Y")
        self.assertIsNone(m["change_value"])
        self.assertEqual(m["comparison_basis"], "observation précédente de même type du 20/12/2029 (historique local), "
                                                "14 jours ouvrés avant (maximum 3) : variation du jour non calculée")

    def test_one_week_and_one_month(self):
        changes = market(run(), "UST 10Y")["changes"]
        self.assertEqual(changes["1w"], {"value": 10.0, "unit": "pb", "origin": "computed", "reference_date": "2030-01-02"})
        self.assertEqual(changes["1m"], {"value": 12.0, "unit": "pb", "origin": "computed", "reference_date": "2029-12-07"})

    def test_horizon_is_null_when_the_history_is_too_short_or_too_sparse(self):
        m = market(run(history={"JGB 10Y": [hist("2030-01-08", 1.80, "bond_yield")]}), "JGB 10Y")
        self.assertEqual(m["changes"], {"1w": None, "1m": None})
        m = market(run(history={"JGB 10Y": [hist("2029-10-01", 1.70, "bond_yield")]}), "JGB 10Y")
        self.assertEqual(m["changes"], {"1w": None, "1m": None})

    def test_horizons_read_the_history_too(self):
        rows = [hist("2029-12-07", 1.70, "bond_yield"), hist("2030-01-02", 1.75, "bond_yield")]
        changes = market(run(history={"JGB 10Y": rows}), "JGB 10Y")["changes"]
        self.assertEqual((changes["1w"]["value"], changes["1m"]["value"]), (7.0, 12.0))

    def test_null_price(self):
        m = market(run(history={"EUR/USD": []}, data=self._zero()), "EUR/USD")
        self.assertIsNone(m["change_value"])
        self.assertIn("nul", m["comparison_basis"])

    def _zero(self):
        data = bundle()
        observation(data, "EUR/USD", "2030-01-08")["value"] = 0
        return data


class TestVerification(unittest.TestCase):
    def kind(self, data, source_id, kind):
        document(data, source_id)["kind"] = kind
        return data

    def test_official_is_confirmed_and_the_check_is_carried(self):
        m = market(run(), "UST 10Y")
        self.assertEqual(m["verification"]["status"], "confirmed")
        check = m["verification"]["checks"][0]
        self.assertEqual((check["value"], check["asof"], check["agrees"], check["note"]),
                         (4.12, "2030-01-09T15:30:00-05:00", True, None))
        self.assertTrue(check["source_id"].startswith("FED-H15-"))
        self.assertIsNone(m["verification"]["discrepancy"])

    def test_agrees_is_recomputed_never_declared(self):
        data = bundle()
        data["checks"][0].update(value=4.14, agrees=True)
        ver = market(run(data), "UST 10Y")["verification"]
        self.assertEqual((ver["status"], ver["checks"][0]["agrees"]), ("contradicted", False))
        self.assertTrue(ver["discrepancy"]["source_id"].startswith("FED-H15-"))
        self.assertEqual(ver["discrepancy"]["value"], 4.14)
        self.assertIn("hors tolérance", ver["discrepancy"]["note"])
        data["checks"][0].update(value=4.13, agrees=False)
        self.assertEqual(market(run(data), "UST 10Y")["verification"]["status"], "confirmed")

    def test_press_alone_is_single_source(self):
        data = self.kind(bundle(), "ECB-FX", "press")
        self.assertEqual(market(run(data), "EUR/USD")["verification"]["status"], "single_source")

    def test_two_independent_origins_confirm(self):
        data = self.kind(bundle(), "UST-YIELD", "press")
        self.assertEqual(market(run(data), "UST 2Y")["verification"]["status"], "single_source")
        s = run(data)
        m = market(s, "UST 10Y")
        self.assertEqual(m["verification"]["status"], "confirmed")
        self.assertEqual(len(evidence_origins(m, {i["id"]: i for i in s["sources"]}, CFG)), 2)

    def test_the_same_origin_twice_does_not_confirm(self):
        data = self.kind(bundle(), "UST-YIELD", "press")
        document(data, "FED-H15")["origin"] = "Trésor fictif"
        self.assertEqual(market(run(data), "UST 10Y")["verification"]["status"], "single_source")

    def test_a_check_of_another_date_instrument_or_after_the_cutoff_is_not_one(self):
        for change in ({"asof": "2030-01-08T15:30:00-05:00"}, {"asof": "2030-01-10T08:30:00+01:00"}, {"value": None},
                       {"data_type": "bond_yield"}, {"name": "value_range"}):
            data = bundle()
            data["checks"][0].update(change)
            s = run(data)
            self.assertEqual(market(s, "UST 10Y")["verification"]["checks"], [], change)
            self.assertFalse([i for i in s["sources"] if i["id"].startswith("FED-H15-")], change)

    def test_a_second_source_for_the_same_day_is_a_check(self):
        data = bundle()
        data["checks"] = []
        h15 = document(data, "FED-H15")["sha256"]
        data["observations"].append(dict(observation(data, "UST 10Y", "2030-01-09"), document=h15, value=4.13,
                                         extract="4.13", collector="fed_h15"))
        m = market(run(data), "UST 10Y")
        self.assertEqual((m["value"], m["collector"], m["verification"]["checks"][0]["value"]),
                         (4.12, "ust_par_yield", 4.13))
        data["observations"][-1]["value"] = 4.30
        self.assertEqual(market(run(data), "UST 10Y")["verification"]["status"], "contradicted")

    def test_one_source_giving_two_values_contradicts_itself(self):
        data = bundle()
        data["checks"] = []
        data["observations"].append(dict(observation(data, "UST 10Y", "2030-01-09"), value=4.30, extract="4.30"))
        self.assertEqual(market(run(data), "UST 10Y")["verification"]["status"], "contradicted")


class TestDataRules(unittest.TestCase):
    """The data blocks pass the existing 0.3 rules as they are, completed with fictitious written blocks."""

    def full(self, snapshot):
        data = copy.deepcopy(snapshot)
        data["schema_version"] = "0.3"
        data["edition"].pop("production")
        data.pop("headlines")
        sid = data["sources"][0]["id"]
        data["summary"] = [{"kind": "fact", "text": "EXEMPLE FICTIF", "theme": "t", "source_ids": [sid]}]
        data["macro"] = []
        data["diagnostic"] = {"text": "EXEMPLE FICTIF", "source_ids": [sid]}
        data["risks"] = [{"title": t, "trigger": "EXEMPLE FICTIF", "invalidation": "EXEMPLE FICTIF"} for t in "abc"]
        data["key_event"] = {"event_index": 0, "why": "EXEMPLE FICTIF", "watch": "EXEMPLE FICTIF"}
        data["opportunities"] = {"status": "none", "statement": "EXEMPLE FICTIF : aucune hypothèse retenue."}
        return data

    def test_validate_03(self):
        warnings = engine.validate(self.full(run()), nz.edition_config(CFG))
        expected = ("recherche terminée après le cutoff", "source sans date de publication",
                    "heure inconnue", "donnée ancienne")
        self.assertEqual([w for w in warnings if not any(e in w for e in expected)], [])

    def test_report_and_history(self):
        report = engine.build_report(self.full(run()), nz.edition_config(CFG))
        self.assertEqual(report["provenance"]["UST 10Y"]["confidence"]["level"], "élevée")
        self.assertEqual({d["code"]: d["value"] for d in report["analytics"]["derived"]}["US 2s10s"], 49.0)


if __name__ == "__main__":
    unittest.main()
