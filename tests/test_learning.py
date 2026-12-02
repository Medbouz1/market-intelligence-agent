"""Forecast ledger, resolutions, scores and hypothetical returns. Fictitious data only, temporary folders."""
import contextlib
import copy
import io
import json
import math
import os
import sys
import tempfile
import types
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from market_intelligence import config, history, history_series, learning
from market_intelligence.config import load_config, reset_cache
from market_intelligence.engine import build_report, parse_time
from market_intelligence.schema_v2 import find_advice

from tests.helpers import DEMO_V3

_ENV = mock.patch.dict(os.environ)
CUTOFF = parse_time("2026-11-16T08:00:00+01:00")
LATER = parse_time("2026-12-01T08:00:00+01:00")
HISTORY_MODULE = "market_intelligence.history"


def setUpModule():
    _ENV.start()
    os.environ.pop(config.ENV_VAR, None)
    reset_cache()


def tearDownModule():
    _ENV.stop()
    reset_cache()


def cfg(min_resolved=20, cost_bps=5):
    c = copy.deepcopy(load_config())
    c["ledger"].update(min_resolved=min_resolved, cost_bps=cost_bps)
    return c


def scenario(probability, horizon="2026-11-30", **extra):
    return {"hypothesis": "EXEMPLE FICTIF : trajectoire de l'inflation fictive",
            "triggers": [{"indicator": "Indice fictif", "condition": "> consensus"}],
            "horizon_end": horizon, "invalidation": "EXEMPLE FICTIF : repli net de l'indice fictif",
            "probability": probability, "rationale": "EXEMPLE FICTIF : justification de plus de vingt caractères",
            "source_ids": ["FIC-PRESS"]} | extra


def risk(title, probabilities=(55, 25, 20), horizons=("2026-11-30",) * 3):
    keys = ("central", "favorable", "adverse")
    return {"title": title, "trigger": "EXEMPLE FICTIF", "invalidation": "EXEMPLE FICTIF",
            "scenarios": {k: scenario(p, h) for k, p, h in zip(keys, probabilities, horizons)}}


SOURCES = [{"id": "FIC-PRESS", "title": "Agence fictive - EXEMPLE FICTIF", "url": "https://example.org/a",
            "kind": "press", "published_at": "2026-11-15T20:00:00+01:00",
            "retrieved_at": "2026-11-16T07:40:00+01:00", "read_mode": "verbatim"},
           {"id": "FIC-OFF", "title": "Office fictif - EXEMPLE FICTIF", "url": "https://example.org/b",
            "kind": "official", "published_at": "2026-11-30T18:00:00+01:00",
            "retrieved_at": "2026-12-01T07:40:00+01:00", "read_mode": "verbatim"}]


def report(**over):
    """A fictitious 0.3 report: one risk with scenarios, one without, one without probabilities."""
    base = {
        "schema_version": "0.3", "synthetic": True,
        "edition": {"asof": "2026-11-16T08:00:00+01:00", "timezone": "Europe/Paris",
                    "produced_at": "2026-11-16T08:20:00+01:00"},
        "sources": copy.deepcopy(SOURCES),
        "markets": [{"instrument": "Brent", "value": 80.0}, {"instrument": "UST 2Y", "value": 3.0},
                    {"instrument": "WTI", "value": None}],
        "markets_ext": [{"instrument": "VIX", "value": 15.0}],
        "risks": [risk("EXEMPLE FICTIF : inflation"),
                  {"title": "EXEMPLE FICTIF : sans scénarios", "trigger": "x", "invalidation": "y"},
                  risk("EXEMPLE FICTIF : sans probabilités", (None, None, None))],
        "opportunities": {"status": "some", "items": [
            {"asset": "Pétrole (EXEMPLE FICTIF)", "instrument": "Brent", "expected_move": "hausse",
             "reference_level": 80.0, "horizon_end": "2026-11-20", "source_ids": ["FIC-PRESS"]},
            {"asset": "Panier fictif", "expected_move": "baisse", "reference_level": 100,
             "horizon_end": "2026-11-27", "source_ids": ["FIC-PRESS"]}]},
        "resolutions": [],
    }
    base.update(over)
    return base


def resolution(fid="2026-11-16:r1:central", outcome="central", **extra):
    return {"forecast_id": fid, "outcome": outcome, "resolved_at": "2026-12-01T07:30:00+01:00",
            "evidence": "EXEMPLE FICTIF : l'indice fictif a dépassé le consensus", "source_ids": ["FIC-OFF"]} | extra


def later(resolutions, **over):
    """A fictitious later edition (1 December) that only carries resolutions."""
    edition = {"asof": "2026-12-01T08:00:00+01:00", "timezone": "Europe/Paris",
               "produced_at": "2026-12-01T08:20:00+01:00"}
    return report(edition=edition, risks=[], opportunities={"status": "none", "statement": "x"},
                  resolutions=resolutions, **over)


def lines(path):
    """JSON lines of a ledger file, split on "\\n" only (a JSON text may hold U+2028, U+2029 or U+0085)."""
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").split("\n") if line.strip()]


def write_ledger(folder, name, records):
    """A ledger file written directly (records of an earlier version of the code)."""
    folder.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records)
    (folder / name).write_text(text, encoding="utf-8")


def legacy_forecasts(probabilities=(55, 25, 20), **extra):
    """Forecast records of group 2026-11-16:r1 as an earlier version wrote them (no edition_asof)."""
    return [{"forecast_id": "2026-11-16:r1:" + k, "edition_date": "2026-11-16", "risk_index": 1,
             "risk_title": "EXEMPLE FICTIF", "scenario": k, "probability": p, "horizon_end": "2026-11-30",
             "created_at": "2026-11-16T08:20:00+01:00"} | extra
            for k, p in zip(("central", "favorable", "adverse"), probabilities)]


BRENT_OBSERVATION = {"instrument": "Brent", "value": 80.0, "unit": "$/b", "data_type": "settlement",
                     "contract": {"month": "2027-01", "exchange": "ICE"}, "asof": "2026-11-15T19:30:00+00:00"}


def brent_hypothesis(horizon="2026-11-20", level=80.0):
    return {"status": "some", "items": [{"asset": "Pétrole (EXEMPLE FICTIF)", "instrument": "Brent",
                                         "expected_move": "hausse", "reference_level": level,
                                         "horizon_end": horizon, "source_ids": ["FIC-PRESS"]}]}


class TempDir(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name) / "ledger"


class TestIdentifiers(unittest.TestCase):
    def test_forecast_id(self):
        self.assertEqual(learning.forecast_id("2026-11-16", 1, "central"), "2026-11-16:r1:central")
        self.assertEqual(learning.forecast_id(date(2026, 11, 16), 12, "adverse"), "2026-11-16:r12:adverse")

    def test_forecast_id_rejects_bad_input(self):
        for args in (("2026-13-01", 1, "central"), ("16/11/2026", 1, "central"), ("2026-11-16", 0, "central"),
                     ("2026-11-16", True, "central"), ("2026-11-16", "1", "central"), ("2026-11-16", 1, "base")):
            with self.assertRaises(ValueError, msg=repr(args)):
                learning.forecast_id(*args)

    def test_hypothesis_id(self):
        self.assertEqual(learning.hypothesis_id("2026-11-16", 2), "2026-11-16:o2")
        with self.assertRaises(ValueError):
            learning.hypothesis_id("2026-11-16", 0)

    def test_group_of(self):
        self.assertEqual(learning.group_of("2026-11-16:r3:favorable"), "2026-11-16:r3")
        with self.assertRaises(ValueError):
            learning.group_of("2026-11-16:r3")

    def test_outcomes(self):
        self.assertEqual(learning.OUTCOMES, {"central", "favorable", "adverse", "invalidated", "unresolved"})


class TestForecasts(unittest.TestCase):
    def test_one_record_per_scenario_of_risks_with_scenarios(self):
        ids = [r["forecast_id"] for r in learning.forecasts_from_report(report())]
        self.assertEqual(ids, ["2026-11-16:r1:central", "2026-11-16:r1:favorable", "2026-11-16:r1:adverse",
                               "2026-11-16:r3:central", "2026-11-16:r3:favorable", "2026-11-16:r3:adverse"])

    def test_record_fields(self):
        first = learning.forecasts_from_report(report())[0]
        self.assertEqual(first, {
            "forecast_id": "2026-11-16:r1:central", "edition_date": "2026-11-16",
            "edition_asof": "2026-11-16T08:00:00+01:00", "risk_index": 1,
            "risk_title": "EXEMPLE FICTIF : inflation", "scenario": "central", "probability": 55,
            "horizon_end": "2026-11-30", "triggers": [{"indicator": "Indice fictif", "condition": "> consensus"}],
            "invalidation": "EXEMPLE FICTIF : repli net de l'indice fictif",
            "reference_levels": {"Brent": 80.0, "UST 2Y": 3.0, "VIX": 15.0},
            "created_at": "2026-11-16T08:20:00+01:00"})

    def test_missing_probabilities_stay_empty(self):
        records = learning.forecasts_from_report(report())
        self.assertEqual([r["probability"] for r in records[3:]], [None, None, None])

    def test_generated_at_wins_over_produced_at(self):
        records = learning.forecasts_from_report(report(generated_at="2026-11-16T08:27:00+01:00"))
        self.assertEqual({r["created_at"] for r in records}, {"2026-11-16T08:27:00+01:00"})

    def test_edition_date_is_the_paris_day(self):
        r = report()
        r["edition"]["asof"] = "2026-11-15T23:30:00-05:00"          # 16 Nov, 05:30 in Paris
        self.assertEqual(learning.forecasts_from_report(r)[0]["forecast_id"], "2026-11-16:r1:central")

    def test_horizon_end_required(self):
        r = report()
        r["risks"][0]["scenarios"]["adverse"]["horizon_end"] = "fin décembre"
        with self.assertRaisesRegex(ValueError, "horizon_end"):
            learning.forecasts_from_report(r)

    def test_horizon_before_the_edition_refused(self):
        r = report()
        r["risks"][0]["scenarios"]["favorable"]["horizon_end"] = "2026-11-15"
        with self.assertRaisesRegex(ValueError, "2026-11-16:r1:favorable : horizon_end antérieur à l'édition"):
            learning.forecasts_from_report(r)

    def test_horizon_on_the_edition_day_accepted(self):
        r = report(risks=[risk("EXEMPLE FICTIF", horizons=("2026-11-16",) * 3)])
        self.assertEqual({f["horizon_end"] for f in learning.forecasts_from_report(r)}, {"2026-11-16"})

    def test_probabilities_all_or_none(self):
        for probs in ((55, None, 45), (None, None, 100)):
            with self.assertRaisesRegex(ValueError, "2026-11-16:r1 : probabilités toutes renseignées ou toutes "
                                                    "absentes", msg=repr(probs)):
                learning.forecasts_from_report(report(risks=[risk("EXEMPLE FICTIF", probs)]))

    def test_missing_scenario_counts_as_a_missing_probability(self):
        r = report(risks=[risk("EXEMPLE FICTIF", (60, 30, 10))])
        del r["risks"][0]["scenarios"]["favorable"]
        r["risks"][0]["scenarios"]["central"]["probability"] = 90
        with self.assertRaisesRegex(ValueError, "toutes renseignées ou toutes absentes"):
            learning.forecasts_from_report(r)
        for sc in r["risks"][0]["scenarios"].values():
            sc["probability"] = None
        self.assertEqual(len(learning.forecasts_from_report(r)), 2)

    def test_probabilities_sum_to_100(self):
        for probs, total in (((90, 90, 90), 270), ((50, 30, 19), 99)):
            pattern = "somme des probabilités égale à " + str(total) + ", 100 attendu"
            with self.assertRaisesRegex(ValueError, pattern):
                learning.forecasts_from_report(report(risks=[risk("EXEMPLE FICTIF", probs)]))
        self.assertEqual(len(learning.forecasts_from_report(report(risks=[risk("x", (100, 0, 0))]))), 3)

    def test_no_risks(self):
        self.assertEqual(learning.forecasts_from_report(report(risks=[])), [])

    def test_built_report_shape(self):
        built = build_report(copy.deepcopy(DEMO_V3))      # build_report shares the blocks of its input
        self.assertEqual(learning.forecasts_from_report(built), [])
        built["risks"][1]["scenarios"] = risk("x")["scenarios"]
        records = learning.forecasts_from_report(built)
        self.assertEqual([r["forecast_id"] for r in records],
                         ["2026-11-16:r2:central", "2026-11-16:r2:favorable", "2026-11-16:r2:adverse"])
        self.assertEqual(records[0]["created_at"], DEMO_V3["edition"]["produced_at"])
        self.assertNotIn("WTI", records[0]["reference_levels"])
        self.assertEqual(records[0]["reference_levels"]["Brent"], 80)


class TestHypotheses(unittest.TestCase):
    def test_records(self):
        records = learning.hypotheses_from_report(report())
        no_ref = {"reference_asof": None, "reference_data_type": None, "reference_contract": None}
        self.assertEqual(records, [
            {"hypothesis_id": "2026-11-16:o1", "edition_date": "2026-11-16", "asset": "Pétrole (EXEMPLE FICTIF)",
             "instrument": "Brent", "expected_move": "hausse", "reference_level": 80.0,
             "horizon_end": "2026-11-20", "created_at": "2026-11-16T08:20:00+01:00"} | no_ref,
            {"hypothesis_id": "2026-11-16:o2", "edition_date": "2026-11-16", "asset": "Panier fictif",
             "instrument": None, "expected_move": "baisse", "reference_level": 100,
             "horizon_end": "2026-11-27", "created_at": "2026-11-16T08:20:00+01:00"} | no_ref])

    def test_reference_observation_recorded(self):
        r = report(markets=[copy.deepcopy(BRENT_OBSERVATION)], opportunities=brent_hypothesis())
        first = learning.hypotheses_from_report(r)[0]
        self.assertEqual((first["reference_asof"], first["reference_data_type"], first["reference_contract"]),
                         ("2026-11-15T19:30:00+00:00", "settlement", "2027-01"))

    def test_reference_observation_only_for_the_same_level(self):
        r = report(markets=[copy.deepcopy(BRENT_OBSERVATION)], opportunities=brent_hypothesis(level=81.5))
        first = learning.hypotheses_from_report(r)[0]
        self.assertEqual((first["reference_asof"], first["reference_contract"]), (None, None))

    def test_reference_observation_time_checked(self):
        r = report(markets=[BRENT_OBSERVATION | {"asof": "2026-11-15T19:30:00"}], opportunities=brent_hypothesis())
        with self.assertRaisesRegex(ValueError, "2026-11-16:o1 : heure d'observation de la référence"):
            learning.hypotheses_from_report(r)

    def test_horizon_before_the_edition_refused(self):
        r = report(opportunities=brent_hypothesis(horizon="2026-11-10"))
        with self.assertRaisesRegex(ValueError, "2026-11-16:o1 : horizon_end antérieur à l'édition"):
            learning.hypotheses_from_report(r)
        self.assertEqual(len(learning.hypotheses_from_report(report(opportunities=brent_hypothesis("2026-11-16")))), 1)

    def test_none_or_absent(self):
        self.assertEqual(learning.hypotheses_from_report(report(opportunities={"status": "none", "statement": "x"})), [])
        self.assertEqual(learning.hypotheses_from_report(report(opportunities={})), [])
        self.assertEqual(learning.hypotheses_from_report(build_report(copy.deepcopy(DEMO_V3))), [])

    def test_horizon_end_required(self):
        r = report()
        del r["opportunities"]["items"][0]["horizon_end"]
        with self.assertRaisesRegex(ValueError, "horizon_end"):
            learning.hypotheses_from_report(r)


class TestRecord(TempDir):
    def test_creates_folder_and_appends(self):
        nested = self.dir / "sous" / "dossier"
        counts = learning.record(report(), nested, allow_synthetic=True)
        self.assertEqual(counts, {"forecasts_added": 6, "forecasts_existing": 0,
                                  "hypotheses_added": 2, "hypotheses_existing": 0})
        self.assertEqual(len(lines(nested / "forecasts.jsonl")), 6)
        self.assertEqual(len(lines(nested / "hypotheses.jsonl")), 2)

    def test_idempotent(self):
        learning.record(report(), self.dir, allow_synthetic=True)
        counts = learning.record(report(), self.dir, allow_synthetic=True)
        self.assertEqual(counts, {"forecasts_added": 0, "forecasts_existing": 6,
                                  "hypotheses_added": 0, "hypotheses_existing": 2})
        self.assertEqual(len(lines(self.dir / "forecasts.jsonl")), 6)

    def test_only_new_records_are_added(self):
        learning.record(report(), self.dir, allow_synthetic=True)
        r = report()
        r["risks"].append(risk("EXEMPLE FICTIF : quatrième risque"))
        counts = learning.record(r, self.dir, allow_synthetic=True)
        self.assertEqual((counts["forecasts_added"], counts["forecasts_existing"]), (3, 6))
        self.assertEqual([x["forecast_id"] for x in lines(self.dir / "forecasts.jsonl")][-1], "2026-11-16:r4:adverse")

    def test_utf8_without_escapes(self):
        learning.record(report(), self.dir, allow_synthetic=True)
        raw = (self.dir / "hypotheses.jsonl").read_bytes().decode("utf-8")
        self.assertIn("Pétrole", raw)
        self.assertNotIn("\\u00e9", raw)
        self.assertNotIn("\r\n", raw)

    def test_synthetic_report_refused(self):
        with self.assertRaisesRegex(ValueError, "fictives"):
            learning.record(report(), self.dir)
        self.assertFalse(self.dir.exists())
        learning.record(report(synthetic=False), self.dir)
        self.assertTrue((self.dir / "forecasts.jsonl").is_file())

    def test_corrupt_ledger_line(self):
        self.dir.mkdir()
        (self.dir / "forecasts.jsonl").write_text('{"forecast_id": "a"}\nnot json\n', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "forecasts.jsonl, ligne 2"):
            learning.record(report(), self.dir, allow_synthetic=True)

    def test_inconsistent_probabilities_write_nothing(self):
        with self.assertRaisesRegex(ValueError, "somme des probabilités"):
            learning.record(report(risks=[risk("EXEMPLE FICTIF", (90, 90, 90))]), self.dir, allow_synthetic=True)
        self.assertFalse(self.dir.exists())


SEPARATORS = (" ", " ", "\x85", "\x1c", "\x1d", "\x1e")    # str.splitlines() breaks on all of them


class TestLineSeparators(TempDir):
    """A JSON line holding a Unicode line separator in a string must read back as one record."""

    def test_round_trip(self):
        for ch in SEPARATORS:
            with self.subTest(ch=repr(ch)):
                folder = self.dir / str(ord(ch))
                r = report(risks=[risk("EXEMPLE FICTIF" + ch + "titre")])
                learning.record(r, folder, allow_synthetic=True)
                self.assertEqual(learning.record(r, folder, allow_synthetic=True)["forecasts_existing"], 3)
                self.assertEqual(learning.due(folder, "2026-12-01")[0]["risk_title"], "EXEMPLE FICTIF" + ch + "titre")
                evidence = "EXEMPLE FICTIF : indice" + ch + "fictif au-dessus du consensus"
                res = later([resolution(evidence=evidence)])
                self.assertEqual(learning.record_resolutions(res, folder, allow_synthetic=True), 1)
                self.assertEqual(learning.record_resolutions(res, folder, allow_synthetic=True), 0)
                self.assertEqual(lines(folder / "resolutions.jsonl")[0]["evidence"], evidence)
                self.assertEqual(learning.score(folder, cfg())["n_resolved"], 1)
                self.assertEqual(learning.due(folder, "2026-12-01"), [])

    def test_hypotheses_and_command_line(self):
        r = report(opportunities={"status": "some", "items": [
            {"asset": "EXEMPLE" + " " + "FICTIF", "instrument": "Gold", "expected_move": "baisse",
             "reference_level": 2000, "horizon_end": "2026-11-20"}]})
        r["risks"][0]["title"] = "EXEMPLE FICTIF" + " " + "titre"
        learning.record(r, self.dir, allow_synthetic=True)
        history_dir = Path(self.tmp.name) / "history"
        write_history(history_dir)
        self.assertEqual(learning.evaluate_hypotheses(self.dir, history_dir, cfg(), "2026-12-01")["n"], 1)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = learning.main(["--ledger", str(self.dir), "--history", str(history_dir), "--date", "2026-12-01"])
        self.assertEqual(code, 0)
        self.assertIn("2026-11-16:r1 « EXEMPLE FICTIF titre » : horizon échu le 2026-11-30", out.getvalue())

    def test_crlf_ledger_still_reads(self):
        self.dir.mkdir()
        records = legacy_forecasts()
        (self.dir / "forecasts.jsonl").write_bytes("".join(json.dumps(x) + "\r\n" for x in records).encode("utf-8"))
        self.assertEqual([g["group"] for g in learning.due(self.dir, "2026-12-01")], ["2026-11-16:r1"])


class TestCheckResolutions(unittest.TestCase):
    def setUp(self):
        self.sources = {s["id"]: s for s in SOURCES}

    def check(self, *items):
        return learning.check_resolutions({"resolutions": list(items)}, self.sources, LATER)

    def assertBlocked(self, pattern, *items):
        with self.assertRaisesRegex(ValueError, pattern):
            self.check(*items)

    def test_absent_or_empty(self):
        self.assertEqual(learning.check_resolutions({}, self.sources, LATER), [])
        self.assertEqual(learning.check_resolutions({"resolutions": None}, self.sources, LATER), [])
        self.assertEqual(self.check(), [])

    def test_valid(self):
        self.assertEqual(self.check(resolution(), resolution("2026-11-16:r2:adverse", "invalidated")), [])

    def test_fits_the_module_check_signature(self):
        self.assertEqual(learning.check_resolutions({"resolutions": [resolution()]}, self.sources, LATER, cfg()), [])

    def test_block_must_be_a_list(self):
        with self.assertRaisesRegex(ValueError, "liste attendue"):
            learning.check_resolutions({"resolutions": {"x": 1}}, self.sources, LATER)
        self.assertBlocked("objet attendu", "2026-11-16:r1:central")

    def test_forecast_id_format(self):
        for fid in ("2026-11-16:r1", "2026-11-16:r0:central", "2026-11-16:r1:base", "16/11/2026:r1:central",
                    "2026-02-30:r1:central", None):
            self.assertBlocked("identifiant d'anticipation invalide", resolution(fid))

    def test_forecast_after_the_edition(self):
        self.assertBlocked("anticipation du 2026-12-02 non antérieure à l'édition du 2026-12-01",
                           resolution("2026-12-02:r1:central"))

    def test_forecast_of_the_cutoff_day_refused(self):
        """The forecasts of the edition being collected do not exist yet: they cannot be resolved."""
        self.assertBlocked("anticipation du 2026-12-01 non antérieure à l'édition du 2026-12-01",
                           resolution("2026-12-01:r1:central", resolved_at="2026-12-01T00:10:00+01:00"))
        self.assertEqual(self.check(resolution("2026-11-30:r1:central")), [])

    def test_cutoff_day_in_paris(self):
        cutoff = parse_time("2026-11-30T23:30:00-05:00")          # 1 December, 05:30 in Paris
        with self.assertRaisesRegex(ValueError, "non antérieure à l'édition du 2026-12-01"):
            learning.check_resolutions({"resolutions": [resolution("2026-12-01:r1:central",
                                                                   resolved_at="2026-11-30T23:00:00-05:00")]},
                                       self.sources, cutoff)

    def test_resolved_before_the_forecast_day_in_paris(self):
        self.assertBlocked("avant l'édition de l'anticipation",
                           resolution(resolved_at="2026-11-16T00:30:00+09:00"))    # 15 Nov, 16:30 in Paris

    def test_outcome(self):
        self.assertBlocked("issue inconnue", resolution(outcome="neutre"))
        self.assertBlocked("issue inconnue", resolution(outcome=None))

    def test_resolved_at(self):
        self.assertBlocked("resolved_at", resolution(resolved_at=None))
        self.assertBlocked("Fuseau horaire absent", resolution(resolved_at="2026-12-01T07:30:00"))
        self.assertBlocked("après le cutoff", resolution(resolved_at="2026-12-01T08:30:00+01:00"))
        self.assertBlocked("avant l'édition de l'anticipation", resolution(resolved_at="2026-11-15T12:00:00+01:00"))

    def test_evidence_and_sources_required(self):
        self.assertBlocked("preuve", resolution(evidence=" "))
        self.assertBlocked("preuve", resolution(evidence=None))
        self.assertBlocked("sources", resolution(source_ids=[]))
        self.assertBlocked("sources", resolution(source_ids=None))
        self.assertBlocked("source inconnue : NOPE", resolution(source_ids=["NOPE"]))

    def test_unresolved_needs_no_evidence(self):
        self.assertEqual(self.check(resolution(outcome="unresolved", evidence=None, source_ids=[])), [])
        self.assertBlocked("source inconnue", resolution(outcome="unresolved", source_ids=["NOPE"]))

    def test_one_outcome_per_group(self):
        self.assertBlocked("issues contradictoires pour 2026-11-16:r1",
                           resolution(), resolution("2026-11-16:r1:adverse", "adverse"))
        self.assertBlocked("issues contradictoires",
                           resolution(), resolution("2026-11-16:r1:favorable", "unresolved"))
        self.assertEqual(self.check(resolution(), resolution("2026-11-16:r1:favorable")),
                         ["Résolutions : 2026-11-16:r1 résolu deux fois (même issue)"])

    def test_no_recommendation(self):
        self.assertBlocked("recommandation interdite", resolution(evidence="EXEMPLE FICTIF : il fallait acheter"))


class TestRecordResolutions(TempDir):
    def setUp(self):
        super().setUp()
        learning.record(report(), self.dir, allow_synthetic=True)      # edition of 16 Nov, cutoff 08:00 Paris

    def test_records_and_is_idempotent(self):
        r = later([resolution(), resolution("2026-11-16:r3:adverse", "invalidated")])
        self.assertEqual(learning.record_resolutions(r, self.dir, allow_synthetic=True), 2)
        self.assertEqual(learning.record_resolutions(r, self.dir, allow_synthetic=True), 0)
        recorded = lines(self.dir / "resolutions.jsonl")
        self.assertEqual([x["forecast_id"] for x in recorded], ["2026-11-16:r1:central", "2026-11-16:r3:adverse"])
        self.assertEqual(recorded[0]["group"], "2026-11-16:r1")
        self.assertEqual(recorded[0]["recorded_edition"], "2026-12-01")
        self.assertEqual(recorded[0]["source_ids"], ["FIC-OFF"])

    def test_same_group_same_outcome_is_a_duplicate(self):
        learning.record_resolutions(later([resolution()]), self.dir, allow_synthetic=True)
        again = later([resolution("2026-11-16:r1:favorable", "central")])
        self.assertEqual(learning.record_resolutions(again, self.dir, allow_synthetic=True), 0)

    def test_unresolved_is_superseded(self):
        learning.record_resolutions(later([resolution(outcome="unresolved")]), self.dir, allow_synthetic=True)
        self.assertEqual(learning.record_resolutions(later([resolution()]), self.dir, allow_synthetic=True), 1)
        self.assertEqual(learning.record_resolutions(later([resolution(outcome="unresolved")]), self.dir,
                                                     allow_synthetic=True), 0)

    def test_contradiction_with_the_ledger(self):
        learning.record_resolutions(later([resolution()]), self.dir, allow_synthetic=True)
        clash = later([resolution("2026-11-16:r3:central"), resolution("2026-11-16:r1:adverse", "adverse")])
        with self.assertRaisesRegex(ValueError, "issue contradictoire pour 2026-11-16:r1"):
            learning.record_resolutions(clash, self.dir, allow_synthetic=True)
        self.assertEqual(len(lines(self.dir / "resolutions.jsonl")), 1)      # nothing written

    def test_validates_before_writing(self):
        with self.assertRaisesRegex(ValueError, "issue inconnue"):
            learning.record_resolutions(later([resolution(outcome="neutre")]), self.dir, allow_synthetic=True)
        self.assertFalse((self.dir / "resolutions.jsonl").exists())

    def test_synthetic_refused(self):
        with self.assertRaisesRegex(ValueError, "fictives"):
            learning.record_resolutions(later([resolution()]), self.dir)

    def test_nothing_to_record(self):
        self.assertEqual(learning.record_resolutions(later([]), self.dir, allow_synthetic=True), 0)

    def test_unknown_forecast_refused(self):
        res = later([resolution(), resolution("2026-11-15:r1:central")])
        with self.assertRaisesRegex(ValueError, "anticipation inconnue du registre : 2026-11-15:r1:central"):
            learning.record_resolutions(res, self.dir, allow_synthetic=True)
        self.assertFalse((self.dir / "resolutions.jsonl").exists())              # nothing written
        self.assertIn("2026-11-16:r1", [g["group"] for g in learning.due(self.dir, "2026-12-01")])

    def test_unknown_forecast_in_an_empty_ledger(self):
        with self.assertRaisesRegex(ValueError, "anticipation inconnue du registre"):
            learning.record_resolutions(later([resolution()]), Path(self.tmp.name) / "vide", allow_synthetic=True)
        with self.assertRaisesRegex(ValueError, "anticipation inconnue du registre"):
            learning.record_resolutions(later([resolution(outcome="unresolved")]), Path(self.tmp.name) / "vide",
                                        allow_synthetic=True)

    def test_resolved_before_the_forecast_was_issued(self):
        """Cutoff of the 16 Nov edition: 08:00 Paris (07:00 UTC); the outcome must come strictly later."""
        for at in ("2026-11-16T07:00:00+01:00",           # same Paris day, one hour before the cutoff
                   "2026-11-15T20:00:00-05:00",           # 16 Nov, 02:00 in Paris
                   "2026-11-16T06:59:00+00:00",           # 07:59 in Paris
                   "2026-11-16T08:00:00+01:00",           # the cutoff itself
                   "2026-11-16T16:00:00+09:00"):          # 08:00 in Paris
            with self.subTest(at=at), self.assertRaisesRegex(
                    ValueError, "résolue avant l'émission de l'anticipation \\(2026-11-16T08:00:00\\+01:00\\)"):
                learning.record_resolutions(later([resolution(resolved_at=at)]), self.dir, allow_synthetic=True)
        self.assertFalse((self.dir / "resolutions.jsonl").exists())
        for n, at in enumerate(("2026-11-16T07:01:00+00:00", "2026-11-16T02:30:00-05:00")):   # 08:01, 08:30 Paris
            with self.subTest(at=at):
                folder = Path(self.tmp.name) / ("accepte" + str(n))
                learning.record(report(), folder, allow_synthetic=True)
                self.assertEqual(learning.record_resolutions(later([resolution(resolved_at=at)]), folder,
                                                             allow_synthetic=True), 1)

    def test_legacy_record_falls_back_to_created_at(self):
        legacy = Path(self.tmp.name) / "ancien"
        write_ledger(legacy, "forecasts.jsonl", legacy_forecasts())            # created_at 08:20, no edition_asof
        with self.assertRaisesRegex(ValueError, "résolue avant l'émission de l'anticipation"):
            learning.record_resolutions(later([resolution(resolved_at="2026-11-16T08:10:00+01:00")]), legacy,
                                        allow_synthetic=True)
        self.assertEqual(learning.record_resolutions(later([resolution(resolved_at="2026-11-16T08:30:00+01:00")]),
                                                     legacy, allow_synthetic=True), 1)

    def test_legacy_record_without_issue_time(self):
        legacy = Path(self.tmp.name) / "ancien"
        write_ledger(legacy, "forecasts.jsonl", legacy_forecasts(created_at=None))
        with self.assertRaisesRegex(ValueError, "heure d'émission inconnue"):
            learning.record_resolutions(later([resolution(resolved_at="2026-11-16T23:00:00+01:00")]), legacy,
                                        allow_synthetic=True)
        self.assertEqual(learning.record_resolutions(later([resolution(resolved_at="2026-11-17T00:30:00+01:00")]),
                                                     legacy, allow_synthetic=True), 1)


class TestDue(TempDir):
    def setUp(self):
        super().setUp()
        r = report()
        r["risks"][1] = risk("EXEMPLE FICTIF : horizons étalés", horizons=("2026-11-20", "2026-11-25", "2026-12-05"))
        r["risks"].append(risk("EXEMPLE FICTIF : horizon court", horizons=("2026-11-20",) * 3))
        learning.record(r, self.dir, allow_synthetic=True)

    def test_due_groups(self):
        due = learning.due(self.dir, "2026-11-30")
        self.assertEqual([g["group"] for g in due], ["2026-11-16:r4", "2026-11-16:r1", "2026-11-16:r3"])
        self.assertEqual(due[0], {"group": "2026-11-16:r4", "edition_date": "2026-11-16", "risk_index": 4,
                                  "risk_title": "EXEMPLE FICTIF : horizon court", "horizon_end": "2026-11-20",
                                  "forecast_ids": ["2026-11-16:r4:central", "2026-11-16:r4:favorable",
                                                   "2026-11-16:r4:adverse"]})

    def test_latest_horizon_of_the_group(self):
        self.assertNotIn("2026-11-16:r2", [g["group"] for g in learning.due(self.dir, "2026-12-04")])
        self.assertIn("2026-11-16:r2", [g["group"] for g in learning.due(self.dir, date(2026, 12, 5))])

    def test_resolved_groups_are_not_due(self):
        learning.record_resolutions(later([resolution(), resolution("2026-11-16:r4:central", "unresolved")]),
                                    self.dir, allow_synthetic=True)
        self.assertEqual([g["group"] for g in learning.due(self.dir, "2026-11-30")], ["2026-11-16:r4", "2026-11-16:r3"])

    def test_empty_ledger(self):
        self.assertEqual(learning.due(Path(self.tmp.name) / "absent", "2026-11-30"), [])
        self.assertEqual(learning.due(self.dir, "2026-11-19"), [])

    def test_bad_day(self):
        with self.assertRaisesRegex(ValueError, "AAAA-MM-JJ"):
            learning.due(self.dir, "30/11/2026")


SCORE_RISKS = [  # (probabilities central/favorable/adverse, outcome)
    ((60, 30, 10), "central"),
    ((20, 50, 30), "adverse"),
    ((40, 40, 20), "favorable"),        # tie: excluded from the hit rate
    ((50, 30, 20), "invalidated"),
    ((None, None, None), "central"),    # resolved without probabilities
    ((50, 30, 20), None),               # not resolved
]


class TestScore(TempDir):
    def fill(self, risks=SCORE_RISKS):
        r = report(risks=[risk("EXEMPLE FICTIF " + str(n), probs) for n, (probs, _) in enumerate(risks, 1)])
        learning.record(r, self.dir, allow_synthetic=True)
        res = [resolution("2026-11-16:r" + str(n) + ":central", outcome)
               for n, (_, outcome) in enumerate(risks, 1) if outcome]
        learning.record_resolutions(later(res), self.dir, allow_synthetic=True)

    def test_metrics(self):
        self.fill()
        s = learning.score(self.dir, cfg())
        self.assertAlmostEqual(s["brier"], (0.26 + 0.78 + 0.56) / 3)
        self.assertAlmostEqual(s["log_loss"], -(math.log(0.6) + math.log(0.3) + math.log(0.4)) / 3)
        self.assertAlmostEqual(s["hit_rate"], 0.5)
        self.assertEqual((s["n_groups"], s["n_resolved"], s["n_invalidated"], s["n_unscored"]), (6, 3, 1, 1))

    def test_calibration(self):
        self.fill()
        calib = learning.score(self.dir, cfg())["calibration"]
        self.assertEqual([b["bin"] for b in calib], ["10-20", "20-30", "30-40", "40-50", "50-60", "60-70"])
        self.assertEqual([b["n"] for b in calib], [1, 2, 2, 2, 1, 1])
        self.assertEqual([b["predicted_mean"] for b in calib], [10, 20, 30, 40, 50, 60])
        self.assertEqual([b["observed_freq"] for b in calib], [0, 0, 50, 50, 0, 100])

    def test_insufficient_sample(self):
        self.fill()
        s = learning.score(self.dir, cfg())
        self.assertFalse(s["sufficient"])
        self.assertEqual(s["message"], "Échantillon insuffisant (n = 3 < 20) : "
                                       "aucune conclusion sur la qualité des anticipations.")
        self.assertIsNotNone(s["brier"])                       # computed, not published

    def test_sufficient_sample(self):
        self.fill()
        s = learning.score(self.dir, cfg(min_resolved=3))
        self.assertTrue(s["sufficient"])
        self.assertEqual(s["message"], "Mesuré sur n = 3 groupes.")

    def test_certain_forecast_and_zero_probability(self):
        self.fill([((100, 0, 0), "adverse")])
        s = learning.score(self.dir, cfg())
        self.assertAlmostEqual(s["log_loss"], -math.log(1e-6))
        self.assertAlmostEqual(s["brier"], 2.0)
        self.assertEqual(s["hit_rate"], 0.0)
        self.assertEqual([b["bin"] for b in s["calibration"]], ["0-10", "90-100"])

    def test_empty_ledger(self):
        s = learning.score(self.dir, cfg())
        self.assertEqual((s["brier"], s["log_loss"], s["hit_rate"], s["calibration"]), (None, None, None, []))
        self.assertEqual((s["n_groups"], s["n_resolved"], s["sufficient"]), (0, 0, False))
        self.assertEqual(s["message"], "Échantillon insuffisant (n = 0 < 20) : "
                                       "aucune conclusion sur la qualité des anticipations.")

    def test_only_ties(self):
        self.fill([((40, 40, 20), "central")])
        self.assertIsNone(learning.score(self.dir, cfg())["hit_rate"])

    def test_legacy_probabilities_not_summing_to_100_are_unscored(self):
        for probs in ((90, 90, 90), (50, 30, 19)):
            with self.subTest(probs=probs):
                folder = self.dir / str(sum(probs))
                write_ledger(folder, "forecasts.jsonl", legacy_forecasts(probs))
                learning.record_resolutions(later([resolution()]), folder, allow_synthetic=True)
                s = learning.score(folder, cfg(min_resolved=1))
                self.assertEqual((s["n_resolved"], s["n_unscored"], s["sufficient"]), (0, 1, False))
                self.assertEqual((s["brier"], s["log_loss"], s["calibration"]), (None, None, []))

    def test_default_configuration(self):
        self.fill()
        self.assertEqual(learning.score(self.dir, None)["message"],
                         learning.score(self.dir, cfg())["message"])


HISTORY = {  # code: rows (date, close, contract)
    "Brent": [("2026-11-14", 79.0, "2027-01"), ("2026-11-19", 81.0, "2027-01"), ("2026-11-21", 84.0, "2027-01"),
              ("2026-12-02", 90.0, "2027-01")],
    "Gold": [("2026-11-20", 2100.0, "")],
    "UST 2Y": [("2026-11-20", 2.90, "")],
    "US IG OAS": [("2026-11-25", 85.0, "")],
    "WTI": [("2026-11-13", 75.0, "2026-12"), ("2026-11-24", 74.0, "2027-01")],
}
OPPORTUNITIES = [  # (instrument, expected move, reference level, horizon end)
    ("Brent", "hausse", 80.0, "2026-11-20"),       # o1: exit 2026-11-21 at 84 → +4,9 %
    ("Gold", "baisse", 2000, "2026-11-20"),        # o2: exit 2026-11-20 at 2100 → −5,1 %
    ("UST 2Y", "baisse", 3.0, "2026-11-20"),       # o3: −10 pb, expected down → +10 pb
    ("US IG OAS", "hausse", 90, "2026-11-20"),     # o4: −5 pb, expected up → −5 pb
    (None, "hausse", 100, "2026-11-20"),           # o5: no instrument
    ("Copper", "hausse", 4.0, "2026-11-20"),       # o6: no exit close yet → pending
    ("Brent", "hausse", 80.0, "2026-12-31"),       # o7: not due
    ("VIX", "hausse", 15.0, "2026-11-20"),         # o8: volatility, not evaluated
    ("Instrument fictif", "hausse", 1.0, "2026-11-20"),   # o9: unknown to the configuration
    ("WTI", "baisse", 75.0, "2026-11-20"),         # o10: contract roll between reference and exit
    ("Brent", "hausse", None, "2026-11-20"),       # o11: no reference level
    ("Brent", "stable", 80.0, "2026-11-20"),       # o12: unknown expected move
]


def write_history(folder):
    """Fictitious history files in the format of ARCHITECTURE_CIBLE §2.9, named by history.file_for."""
    folder.mkdir(parents=True, exist_ok=True)
    for code, rows in HISTORY.items():
        text = "date,close,high,low,volume,unit,data_type,contract,source,origin,collected_at\n"
        text += "".join(d + "," + str(c) + ",,,,,close," + k + ",EXEMPLE FICTIF,user_csv,\n" for d, c, k in rows)
        history.file_for(code, folder).write_text(text, encoding="utf-8")


class TestEvaluateHypotheses(TempDir):
    def setUp(self):
        super().setUp()
        items = [{"asset": "EXEMPLE FICTIF " + str(n), "instrument": code, "expected_move": move,
                  "reference_level": level, "horizon_end": end, "source_ids": ["FIC-PRESS"]}
                 for n, (code, move, level, end) in enumerate(OPPORTUNITIES, 1)]
        for item in items:
            if item["instrument"] is None:
                del item["instrument"]
        learning.record(report(risks=[], opportunities={"status": "some", "items": items}), self.dir,
                        allow_synthetic=True)
        self.history = Path(self.tmp.name) / "history"
        write_history(self.history)

    def evaluate(self, c=None, day="2026-12-01"):
        return learning.evaluate_hypotheses(self.dir, self.history, c or cfg(), day)

    def test_price_returns_net_of_costs(self):
        e = self.evaluate()
        by_id = {r["hypothesis_id"]: r for r in e["returns"]}
        self.assertEqual(sorted(by_id), ["2026-11-16:o1", "2026-11-16:o2"])
        self.assertAlmostEqual(by_id["2026-11-16:o1"]["return_pct"], 4.9)
        self.assertEqual((by_id["2026-11-16:o1"]["exit_date"], by_id["2026-11-16:o1"]["exit_close"]), ("2026-11-21", 84.0))
        self.assertAlmostEqual(by_id["2026-11-16:o2"]["return_pct"], -5.1)
        self.assertTrue(by_id["2026-11-16:o1"]["hit"])
        self.assertFalse(by_id["2026-11-16:o2"]["hit"])

    def test_aggregates(self):
        e = self.evaluate()
        self.assertEqual(e["n"], 2)
        self.assertAlmostEqual(e["mean_return_pct"], -0.1)
        self.assertAlmostEqual(e["hit_rate"], 0.5)
        self.assertAlmostEqual(e["volatility_pct"], math.sqrt(50))
        self.assertAlmostEqual(e["max_drawdown_pct"], -5.1)        # Gold exits first: cumulative −5,1 then −0,2

    def test_cost_from_the_configuration(self):
        e = self.evaluate(cfg(cost_bps=0))
        self.assertAlmostEqual(e["mean_return_pct"], 0.0)

    def test_rates_and_spreads_reported_separately(self):
        moves = self.evaluate()["rate_moves"]
        by_id = {r["hypothesis_id"]: r for r in moves["items"]}
        self.assertAlmostEqual(by_id["2026-11-16:o3"]["change_pb"], 10.0)
        self.assertAlmostEqual(by_id["2026-11-16:o4"]["change_pb"], -5.0)
        self.assertEqual((moves["n"], moves["hit_rate"]), (2, 0.5))
        self.assertAlmostEqual(moves["mean_change_pb"], 2.5)
        self.assertFalse(moves["sufficient"])

    def test_pending_and_excluded(self):
        e = self.evaluate()
        self.assertEqual((e["pending"], e["pending_ids"], e["not_due"]), (1, ["2026-11-16:o6"], 1))
        reasons = {x["hypothesis_id"]: x["reason"] for x in e["excluded"]}
        self.assertEqual(sorted(reasons), ["2026-11-16:o10", "2026-11-16:o11", "2026-11-16:o12",
                                           "2026-11-16:o5", "2026-11-16:o8", "2026-11-16:o9"])
        self.assertIn("instrument", reasons["2026-11-16:o5"])
        self.assertIn("rupture de série", reasons["2026-11-16:o10"])
        self.assertIn("inconnu de la configuration", reasons["2026-11-16:o9"])
        self.assertIn("vol", reasons["2026-11-16:o8"])
        self.assertIn("niveau de référence", reasons["2026-11-16:o11"])
        self.assertIn("mouvement attendu", reasons["2026-11-16:o12"])

    def test_point_in_time_history(self):
        e = self.evaluate(day="2026-11-20")         # the 21 November close is not known yet
        self.assertEqual([r["hypothesis_id"] for r in e["returns"]], ["2026-11-16:o2"])
        self.assertIn("2026-11-16:o1", e["pending_ids"])

    def test_sample_messages(self):
        e = self.evaluate()
        self.assertFalse(e["sufficient"])
        self.assertEqual(e["message"], "Échantillon insuffisant (n = 2 < 20) : "
                                       "aucune conclusion sur le rendement des hypothèses de marché.")
        e = self.evaluate(cfg(min_resolved=2))
        self.assertTrue(e["sufficient"] and e["rate_moves"]["sufficient"])
        self.assertEqual(e["message"], "Mesuré sur n = 2 hypothèses de marché.")

    def test_empty(self):
        e = learning.evaluate_hypotheses(Path(self.tmp.name) / "absent", self.history, cfg(), "2026-12-01")
        self.assertEqual((e["n"], e["mean_return_pct"], e["hit_rate"], e["volatility_pct"], e["max_drawdown_pct"]),
                         (0, None, None, None, None))
        self.assertEqual((e["pending"], e["excluded"], e["rate_moves"]["n"]), (0, [], 0))

    def test_single_return_has_no_volatility(self):
        e = self.evaluate(day="2026-11-20")
        self.assertEqual(e["n"], 1)
        self.assertIsNone(e["volatility_pct"])

    def test_injected_loader(self):
        calls = []

        def load(code, folder):
            calls.append((code, Path(folder)))
            return [{"date": date(2026, 11, 21), "close": "84.0"}] if code == "Brent" else []

        e = learning.evaluate_hypotheses(self.dir, self.history, cfg(), "2026-12-01", loader=load)
        self.assertIn(("Brent", self.history), calls)
        self.assertEqual([r["hypothesis_id"] for r in e["returns"]], ["2026-11-16:o1"])
        self.assertEqual(e["returns"][0]["exit_date"], "2026-11-21")

    def test_default_loader_is_history_load(self):
        fake = types.SimpleNamespace(load=lambda code, folder: [{"date": "2026-11-21", "close": 84.0}])
        with mock.patch.dict(sys.modules, {HISTORY_MODULE: fake}):
            self.assertEqual(learning.load_history("Brent", self.history), [{"date": "2026-11-21", "close": 84.0}])
        self.assertEqual(learning.load_history("Brent", self.history), history.load("Brent", self.history))

    def test_bad_history_rows(self):
        for row in ({"date": "21/11/2026", "close": 1.0}, {"date": "2026-11-21", "close": "abc"},
                    {"date": "2026-11-21", "close": True}, {"date": "2026-11-21", "close": "nan"}):
            with self.assertRaisesRegex(ValueError, "Historique Brent", msg=repr(row)):
                learning.evaluate_hypotheses(self.dir, self.history, cfg(), "2026-12-01",
                                             loader=lambda code, folder, r=row: [r])

    def test_corrupt_history_file_is_blocking(self):
        history.file_for("Brent", self.history).write_text("date,close\n2026-11-21,abc\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Brent.csv"):
            self.evaluate()


def brent_rows(*rows):
    """Fictitious Brent history rows (date, close, contract, data type)."""
    return [{"date": d, "close": c, "contract": k, "data_type": t} for d, c, k, t in rows]


class TestEvaluationPointInTime(TempDir):
    """No exit close known at the edition, no return across a contract or data-type change."""

    def evaluate(self, rows, folder=None):
        return learning.evaluate_hypotheses(folder or self.dir, Path(self.tmp.name) / "history", cfg(),
                                            "2026-12-01", loader=lambda code, f: rows if code == "Brent" else [])

    def record(self, opportunities, markets=None):
        r = report(risks=[], opportunities=opportunities)
        if markets is not None:
            r["markets"] = markets
        learning.record(r, self.dir, allow_synthetic=True)

    def test_legacy_horizon_before_the_edition_is_excluded(self):
        legacy = {"hypothesis_id": "2026-11-16:o1", "edition_date": "2026-11-16", "asset": "EXEMPLE FICTIF",
                  "instrument": "Brent", "expected_move": "hausse", "reference_level": 80.0,
                  "horizon_end": "2026-11-10", "created_at": "2026-11-16T08:20:00+01:00"}
        write_ledger(self.dir, "hypotheses.jsonl", [legacy])
        e = self.evaluate(brent_rows(("2026-11-14", 79.0, "", ""), ("2026-11-19", 81.0, "", "")))
        self.assertEqual(e["returns"], [])
        self.assertEqual(e["excluded"], [{"hypothesis_id": "2026-11-16:o1",
                                          "reason": "horizon_end 2026-11-10 antérieur à l'édition du 2026-11-16"}])

    def test_exit_close_strictly_after_the_edition_day(self):
        self.record(brent_hypothesis(horizon="2026-11-16"))
        rows = brent_rows(("2026-11-15", 80.0, "", ""), ("2026-11-16", 82.0, "", ""), ("2026-11-19", 81.0, "", ""))
        e = self.evaluate(rows)
        self.assertEqual([(r["exit_date"], r["exit_close"]) for r in e["returns"]], [("2026-11-19", 81.0)])
        e = self.evaluate(rows[:2])
        self.assertEqual((e["n"], e["pending_ids"]), (0, ["2026-11-16:o1"]))

    def test_contract_roll_on_the_edition_day(self):
        """Without recorded reference metadata, the reference is the last close before the edition day."""
        self.record(brent_hypothesis())
        rows = brent_rows(("2026-11-15", 80.0, "2027-01", "settlement"), ("2026-11-16", 82.0, "2027-02", "settlement"),
                          ("2026-11-21", 84.0, "2027-02", "settlement"))
        e = self.evaluate(rows)
        self.assertEqual(e["returns"], [])
        self.assertIn("rupture de série", e["excluded"][0]["reason"])

    def test_data_type_change_on_the_edition_day(self):
        self.record(brent_hypothesis())
        rows = brent_rows(("2026-11-15", 80.0, "", "settlement"), ("2026-11-16", 82.0, "", "close"),
                          ("2026-11-21", 84.0, "", "close"))
        self.assertIn("rupture de série", self.evaluate(rows)["excluded"][0]["reason"])

    def test_data_type_change_before_the_exit(self):
        self.record(brent_hypothesis())
        rows = brent_rows(("2026-11-15", 80.0, "", "settlement"), ("2026-11-21", 84.0, "", "close"))
        self.assertIn("rupture de série", self.evaluate(rows)["excluded"][0]["reason"])

    def test_recorded_reference_contract(self):
        """The contract of the reference is recorded: a roll is seen even without the reference row."""
        self.record(brent_hypothesis(), markets=[copy.deepcopy(BRENT_OBSERVATION)])
        rows = brent_rows(("2026-11-16", 82.0, "2027-02", "settlement"), ("2026-11-21", 84.0, "2027-02", "settlement"))
        self.assertIn("rupture de série", self.evaluate(rows)["excluded"][0]["reason"])

    def test_recorded_reference_data_type(self):
        self.record(brent_hypothesis(), markets=[copy.deepcopy(BRENT_OBSERVATION)])
        rows = brent_rows(("2026-11-21", 84.0, "2027-01", "future_last"))
        self.assertIn("rupture de série", self.evaluate(rows)["excluded"][0]["reason"])

    def test_recorded_reference_without_break(self):
        self.record(brent_hypothesis(), markets=[copy.deepcopy(BRENT_OBSERVATION)])
        rows = brent_rows(("2026-11-15", 80.0, "2027-01", "settlement"), ("2026-11-16", 82.0, "2027-01", "settlement"),
                          ("2026-11-21", 84.0, "2027-01", "settlement"))
        e = self.evaluate(rows)
        self.assertEqual(e["excluded"], [])
        self.assertAlmostEqual(e["returns"][0]["return_pct"], 4.9)

    def test_recorded_reference_date_starts_the_window(self):
        """A roll before the reference observation is not a break between the reference and the exit."""
        self.record(brent_hypothesis(), markets=[copy.deepcopy(BRENT_OBSERVATION)])
        rows = brent_rows(("2026-11-14", 78.0, "2026-12", "settlement"), ("2026-11-15", 80.0, "2027-01", "settlement"),
                          ("2026-11-21", 84.0, "2027-01", "settlement"))
        self.assertEqual(self.evaluate(rows)["n"], 1)

    def typed(self, code, data_type, level, rows):
        """Evaluation of one hypothesis issued on the 16th for the 20th, from history files (data type, date, close)."""
        record = {"hypothesis_id": "2026-11-16:o1", "edition_date": "2026-11-16", "asset": "EXEMPLE FICTIF",
                  "instrument": code, "expected_move": "hausse", "reference_level": level, "horizon_end": "2026-11-20",
                  "reference_asof": "2026-11-16T07:59:00+01:00", "reference_data_type": data_type,
                  "reference_contract": None, "created_at": "2026-11-16T08:20:00+01:00"}
        write_ledger(self.dir, "hypotheses.jsonl", [record])
        folder = Path(self.tmp.name) / "history"
        for kind, day, close in rows:
            history_series.append(code, [dict.fromkeys(history.COLUMNS) | {
                "date": day, "close": close, "data_type": kind, "unit": "", "origin": "edition", "source": "FIC"}], folder)
        return learning.evaluate_hypotheses(self.dir, folder, cfg(), "2026-12-01")

    def test_a_price_in_session_is_measured_on_its_own_series(self):
        """EUR/USD at 8:00: the closes of the spot series, never the fixing of the plain file."""
        e = self.typed("EUR/USD", "spot", 1.10, [("reference_rate", "2026-11-20", 1.2), ("spot", "2026-11-13", 1.09),
                                                 ("spot", "2026-11-20", 1.122)])
        self.assertEqual([(r["exit_date"], r["exit_close"]) for r in e["returns"]], [("2026-11-20", 1.122)])
        self.assertEqual((e["pending"], e["excluded"]), (0, []))

    def test_a_hypothesis_waits_for_its_own_series(self):
        e = self.typed("EUR/USD", "spot", 1.10, [("reference_rate", "2026-11-20", 1.2)])
        self.assertEqual((e["pending_ids"], e["returns"], e["excluded"]), (["2026-11-16:o1"], [], []))

    def test_an_index_in_session_is_measured_on_its_closes(self):
        e = self.typed("S&P 500", "intraday", 1000.0, [("close", "2026-11-20", 1010.0)])
        self.assertEqual([(r["exit_date"], r["exit_close"]) for r in e["returns"]], [("2026-11-20", 1010.0)])

    def test_corrupt_recorded_reference_time(self):
        legacy = {"hypothesis_id": "2026-11-16:o1", "edition_date": "2026-11-16", "asset": "EXEMPLE FICTIF",
                  "instrument": "Brent", "expected_move": "hausse", "reference_level": 80.0,
                  "horizon_end": "2026-11-20", "reference_asof": "hier soir"}
        write_ledger(self.dir, "hypotheses.jsonl", [legacy])
        with self.assertRaisesRegex(ValueError, "Registre : reference_asof invalide pour 2026-11-16:o1"):
            self.evaluate(brent_rows(("2026-11-21", 84.0, "", "")))


class TestMain(TempDir):
    def run_main(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = learning.main(["--ledger", str(self.dir), "--history", str(Path(self.tmp.name) / "history"),
                                  *args])
        return code, out.getvalue()

    def test_empty_ledger(self):
        code, text = self.run_main("--date", "2026-12-01")
        self.assertEqual(code, 0)
        self.assertIn("Aucune anticipation échue à résoudre.", text)
        self.assertIn("Échantillon insuffisant (n = 0 < 20) : aucune conclusion sur la qualité des anticipations.", text)
        self.assertIn("aucune conclusion sur le rendement des hypothèses de marché.", text)
        self.assertIsNone(find_advice(text))

    def test_due_forecasts_and_hidden_metrics(self):
        learning.record(report(opportunities={}), self.dir, allow_synthetic=True)
        learning.record_resolutions(later([resolution()]), self.dir, allow_synthetic=True)
        code, text = self.run_main("--date", "2026-12-01")
        self.assertEqual(code, 0)
        self.assertIn("Anticipations échues à résoudre : 1", text)
        self.assertIn("2026-11-16:r3 « EXEMPLE FICTIF : sans probabilités » : horizon échu le 2026-11-30", text)
        self.assertIn("Échantillon insuffisant (n = 1 < 20)", text)
        self.assertNotIn("Brier", text)                         # not published below the threshold
        self.assertIsNone(find_advice(text))

    def test_published_metrics_above_the_threshold(self):
        learning.record(report(), self.dir, allow_synthetic=True)
        learning.record_resolutions(later([resolution()]), self.dir, allow_synthetic=True)
        override = Path(self.tmp.name) / "seuil.toml"
        override.write_text("[ledger]\nmin_resolved = 1\n", encoding="utf-8")
        fake = types.SimpleNamespace(load=lambda code, folder: [{"date": "2026-11-21", "close": 84.0}])
        with mock.patch.dict(sys.modules, {HISTORY_MODULE: fake}):
            code, text = self.run_main("--date", "2026-12-01", "--config", str(override))
        self.assertEqual(code, 0)
        self.assertIn("Mesuré sur n = 1 groupes.", text)
        self.assertIn("Score de Brier : 0,305", text)
        self.assertIn("Mesuré sur n = 1 hypothèses de marché.", text)
        self.assertIn("Rendement moyen : +4,90", text)
        self.assertIn("Non évaluables : 1", text)
        self.assertIsNone(find_advice(text))

    def test_console_without_unicode_minus(self):
        r = report(opportunities={"status": "some", "items": [
            {"asset": "EXEMPLE FICTIF", "instrument": "Gold", "expected_move": "baisse", "reference_level": 2000,
             "horizon_end": "2026-11-20"}]})
        learning.record(r, self.dir, allow_synthetic=True)
        override = Path(self.tmp.name) / "seuil.toml"
        override.write_text("[ledger]\nmin_resolved = 1\n", encoding="utf-8")
        fake = types.SimpleNamespace(load=lambda code, folder: [{"date": "2026-11-20", "close": 2100}])
        raw = io.BytesIO()
        stream = io.TextIOWrapper(raw, encoding="cp1252")
        with mock.patch.dict(sys.modules, {HISTORY_MODULE: fake}), contextlib.redirect_stdout(stream):
            code = learning.main(["--ledger", str(self.dir), "--date", "2026-12-01", "--config", str(override)])
        stream.flush()
        self.assertEqual(code, 0)
        self.assertIn("Rendement moyen : -5,10 %", raw.getvalue().decode("cp1252"))

    def test_invalid_date(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.run_main("--date", "01/12/2026")

    def test_corrupt_ledger(self):
        self.dir.mkdir()
        (self.dir / "forecasts.jsonl").write_text("pas du json\n", encoding="utf-8")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code, _ = self.run_main("--date", "2026-12-01")
        self.assertEqual(code, 1)
        self.assertIn("forecasts.jsonl, ligne 1", err.getvalue())


if __name__ == "__main__":
    unittest.main()
