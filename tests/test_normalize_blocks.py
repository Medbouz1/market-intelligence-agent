"""Bundle -> snapshot 0.4: releases, calendar, headlines, production; seeding of the history. Fictitious data."""
import copy
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from market_intelligence import history as hist, normalize as nz, normalize_blocks as blocks
from market_intelligence.config import deep_merge
from market_intelligence.fmt import PARIS
from market_intelligence.provenance import check_point_in_time

from tests.test_normalize import (  # noqa: F401
    BUNDLE, NOW, base_config, bundle, document, market, observation, run, setUpModule, without,
)

CFG = base_config()


def stage(snapshot, name):
    return next(s for s in snapshot["edition"]["production"]["stages"] if s["name"] == name)


def missing(snapshot, block):
    return [m for m in snapshot["edition"]["production"]["missing"] if m["block"] == block]


class TestReleases(unittest.TestCase):
    def test_only_those_of_the_period(self):
        rows = run()["releases"]
        self.assertEqual([r["id"] for r in rows], ["EZ-HICP"])
        r = rows[0]
        self.assertEqual((r["status"], r["actual"], r["previous"], r["revised_previous"], r["consensus"]),
                         ("published", 2.3, 2.1, None, None))
        self.assertEqual((r["indicator"], r["zone"], r["period"], r["unit"], r["decimals"], r["released_at"]),
                         ("Inflation (IPCH, EXEMPLE FICTIF)", "Zone euro", "2029-12", "%", 1, "2030-01-09T11:00:00+01:00"))
        self.assertTrue(r["source_id"].startswith("ESTAT-"))
        self.assertEqual(r["importance"], "medium")

    def test_period_bounds(self):
        for released, kept in (("2030-01-09T07:59:59+01:00", False), ("2030-01-09T08:00:00+01:00", True),
                               ("2030-01-10T07:59:59+01:00", True), ("2030-01-10T08:00:00+01:00", False)):
            data = bundle()
            data["statistics"][0]["released_at"] = released
            self.assertEqual([r["id"] for r in run(data)["releases"]] == ["EZ-HICP"], kept, released)
        ids = [r["id"] for r in run(period_start="2030-01-07T08:00:00+01:00")["releases"]]
        self.assertEqual(ids, ["EZ-HICP", "EZ-UNEMP"])

    def test_importance_and_texts_come_from_the_configuration(self):
        table = {"EZ-HICP": {"importance": "high", "higher_means": "EXEMPLE FICTIF"}}
        for conf in (table, [{"id": "EZ-HICP", "importance": "high", "higher_means": "EXEMPLE FICTIF"}]):
            r = run(cfg=deep_merge(CFG, {"collect": {"statistics": conf}}))["releases"][0]
            self.assertEqual((r["importance"], r["higher_means"]), ("high", "EXEMPLE FICTIF"))

    def test_revision_read_from_an_earlier_vintage(self):
        data = bundle()
        data["statistics"].append(dict(data["statistics"][0], period="2029-11", actual=2.2, previous=2.0,
                                       vintage="2029-12-10", released_at="2029-12-10T11:00:00+01:00"))
        r = run(data)["releases"][0]
        self.assertEqual((r["previous"], r["revised_previous"]), (2.2, 2.1))
        data["statistics"][-1]["actual"] = 2.1
        self.assertIsNone(run(data)["releases"][0]["revised_previous"])
        data["statistics"][-1].update(actual=2.2, vintage="2030-01-09")        # same vintage: not a revision
        self.assertEqual(run(data)["releases"][0]["previous"], 2.1)

    def test_previous_period(self):
        self.assertEqual([blocks._previous_period(p) for p in ("2030-01", "2030-11", "2030-Q1", "2030-Q4", "2030", None)],
                         ["2029-12", "2030-10", "2029-Q4", "2030-Q3", None, None])

    def test_marked_after_the_cutoff(self):
        data = bundle()
        data["statistics"][0]["after_cutoff"] = True
        data["headlines"][0]["after_cutoff"] = True
        s = run(data)
        self.assertEqual((s["releases"], len(s["headlines"])), ([], 1))

    def test_vintages_compare_as_times(self):
        data = bundle()
        data["statistics"][0]["vintage"] = "2030-01-09T23:30:00+02:00"                 # 21:30 UTC
        data["statistics"].append(dict(data["statistics"][0], actual=2.4, vintage="2030-01-09T22:00:00+00:00"))
        self.assertEqual(run(data)["releases"][0]["actual"], 2.4)

    def test_latest_vintage_of_one_period_and_two_periods(self):
        data = bundle()
        data["statistics"].append(dict(data["statistics"][0], actual=2.4, vintage="2030-01-10",
                                       released_at="2030-01-09T17:00:00+01:00"))
        data["statistics"].append(dict(data["statistics"][0], period="2029-11", actual=2.1))
        rows = run(data)["releases"]
        self.assertEqual([(r["id"], r["actual"]) for r in rows], [("EZ-HICP", 2.4), ("EZ-HICP-2029-11", 2.1)])

    def test_unusable_statistics_are_left_out_and_named(self):
        for change in ({"released_at": None}, {"released_at": "2030-01-09"}, {"actual": None}, {"unit": ""}, {"period": None}):
            data = bundle()
            data["statistics"][0].update(change)
            s = run(data)
            self.assertEqual(s["releases"], [], change)
            self.assertIn("EZ-HICP", stage(s, "normalize")["note"])
            self.assertEqual(stage(s, "normalize")["status"], "partial")

    def test_document_published_after_the_cutoff(self):
        data = bundle()
        document(data, "ESTAT").update(published_at="2030-01-10T08:01:00+01:00")
        s = run(data)
        self.assertEqual(s["releases"], [])
        self.assertIn("publié après l'heure d'arrêt", stage(s, "normalize")["note"])


class TestCalendar(unittest.TestCase):
    def test_three_events_by_importance_then_date_others_in_the_agenda(self):
        s = run()
        self.assertEqual([e["date"] for e in s["events"]], ["2030-01-17", "2030-01-22", "2030-01-14"])
        self.assertEqual([a["date"] for a in s["agenda"]], ["2030-01-11"])
        self.assertEqual(missing(s, "events"), [])

    def test_paris_time_only_when_the_source_gives_it(self):
        final, meeting, _production = run()["events"]
        self.assertEqual((final["asof"], final["verified"]), ("2030-01-17T11:00:00+01:00", True))
        self.assertEqual((meeting["asof"], meeting["verified"], meeting["date"]), (None, False, "2030-01-22"))
        self.assertEqual(final["impact"], None)
        self.assertEqual(len(final["source_ids"]), 1)
        item = run()["agenda"][0]
        self.assertEqual((item["when"], item["time_verified"]), ("11h00", True))

    def test_an_unverified_start_gives_only_its_paris_date(self):
        data = bundle()
        data["calendar"][1].update(start="2030-01-17T23:30:00+00:00", time_verified=False)
        event = next(e for e in run(data)["events"] if "Inflation" in e["title"])
        self.assertEqual((event["date"], event["asof"], event["verified"]), ("2030-01-18", None, False))

    def test_summer_time(self):
        data = bundle()
        data["edition"] = {"date": "2030-04-01", "asof": "2030-04-01T08:00:00+02:00", "timezone": "Europe/Paris"}
        for entry in data["calendar"]:
            entry.update(start="2030-04-02T14:00:00-04:00", time_verified=True, title=entry["title"])
        self.assertEqual(run(data)["events"][0]["asof"], "2030-04-02T20:00:00+02:00")

    def test_fewer_than_three_are_never_completed(self):
        data = bundle()
        data["calendar"] = data["calendar"][:2]
        s = run(data)
        self.assertEqual(([e["date"] for e in s["events"]], s["agenda"]), (["2030-01-17", "2030-01-14"], []))
        self.assertEqual(missing(s, "events"), [{"block": "events", "reason": "input_missing"}])
        data["calendar"] = []
        self.assertEqual(run(data)["events"], [])
        self.assertEqual(missing(run(data), "events"), [{"block": "events", "reason": "source_unavailable"}])

    def test_past_far_and_duplicate_entries(self):
        data = bundle()
        base = data["calendar"][1]
        data["calendar"] += [dict(base, title="EXEMPLE FICTIF: passé", start="2030-01-10T06:30:00+00:00"),
                             dict(base, title="EXEMPLE FICTIF: hier", start=None, date="2030-01-09"),
                             dict(base, title="EXEMPLE FICTIF: loin", start="2030-01-25T10:00:00+00:00"),
                             dict(base)]
        s = run(data)
        titles = [e["title"] for e in s["events"] + s["agenda"]]
        self.assertEqual(len(titles), 4)
        self.assertFalse([t for t in titles if "passé" in t or "hier" in t or "loin" in t])
        cfg = deep_merge(CFG, {"normalize": {"calendar": {"days": 20}}})
        self.assertTrue([e for e in run(data, cfg=cfg)["events"] if "loin" in e["title"]])

    def test_today_without_a_time_is_kept(self):
        data = bundle()
        data["calendar"][3].update(start=None, date="2030-01-10")
        self.assertEqual(run(data)["agenda"][0], {
            "date": "2030-01-10", "title": "EXEMPLE FICTIF: Balance of payments", "when": "", "time_verified": False,
            "source_ids": run(data)["agenda"][0]["source_ids"], "zone": "Zone euro", "importance": "low"})

    def test_agenda_holds_five(self):
        data = bundle()
        base = data["calendar"][3]
        data["calendar"] += [dict(base, title="EXEMPLE FICTIF: " + str(n), start=None, date="2030-01-15") for n in range(6)]
        s = run(data)
        self.assertEqual(len(s["agenda"]), 5)
        self.assertIn("2 rendez-vous", stage(s, "normalize")["note"])
        self.assertEqual(stage(s, "normalize")["status"], "ok")

    def test_undated_and_advice_titles_are_left_out_and_named(self):
        data = bundle()
        data["calendar"].append(dict(data["calendar"][0], title="EXEMPLE FICTIF: sans date", start=None, date=None))
        data["calendar"].append(dict(data["calendar"][0], title="EXEMPLE FICTIF: buy now"))
        s = run(data)
        self.assertIn("sans date", stage(s, "normalize")["note"])
        self.assertFalse([e for e in s["events"] + s["agenda"] if "buy" in e["title"]])


class TestHeadlines(unittest.TestCase):
    def test_period_newest_first(self):
        rows = run()["headlines"]
        self.assertEqual([h["publisher"] for h in rows], ["Réserve fédérale fictive", "BCE fictive"])
        self.assertEqual(set(rows[0]), {"title", "publisher", "published_at", "published_precision", "lang", "source_id"})
        self.assertEqual((rows[0]["title"], rows[0]["lang"]), ("EXEMPLE FICTIF: Board issues fictional statement", "en"))

    def test_capped_and_said(self):
        s = run(cfg=deep_merge(CFG, {"normalize": {"max_headlines": 1}}))
        self.assertEqual(len(s["headlines"]), 1)
        self.assertIn("1 communiqués", stage(s, "normalize")["note"])

    def test_period_bounds(self):
        data = bundle()
        for at, kept in (("2030-01-09T07:59:59+01:00", False), ("2030-01-09T08:00:00+01:00", True),
                         ("2030-01-10T07:59:59+01:00", True), ("2030-01-10T08:00:00+01:00", False)):
            data["headlines"][0]["published_at"] = at
            self.assertEqual(len(run(data)["headlines"]), 2 if kept else 1, at)

    def test_a_feed_generated_after_the_cutoff_keeps_its_dated_headlines(self):
        data = bundle()
        document(data, "FED-PRESS").update(published_at="2030-01-10T08:00:30+01:00", published_precision="exact")
        self.assertEqual(len(run(data)["headlines"]), 2)

    def test_a_title_is_a_quotation(self):
        data = bundle()
        data["headlines"][0].update(title="EXEMPLE FICTIF: Desk to buy bills", lang="anglais",
                                    published_precision=None, publisher=None)
        row = run(data)["headlines"][0]
        self.assertEqual((row["title"], row["lang"], row["published_precision"], row["publisher"]),
                         ("EXEMPLE FICTIF: Desk to buy bills", None, "exact", "Réserve fédérale fictive"))

    def test_date_only_appears_in_one_edition(self):
        data = bundle()
        for day, kept in (("2030-01-08", False), ("2030-01-09", True), ("2030-01-10", False)):
            data["headlines"][1].update(published_at=day, published_precision="date")
            self.assertEqual(len(run(data)["headlines"]), 2 if kept else 1, day)

    def test_only_official_feeds(self):
        data = bundle()
        document(data, "ECB-PRESS")["kind"] = "press"
        s = run(data)
        self.assertEqual([h["publisher"] for h in s["headlines"]], ["Réserve fédérale fictive"])
        self.assertIn("source non officielle", stage(s, "normalize")["note"])

    def test_invalid_date_and_duplicates(self):
        data = bundle()
        data["headlines"].append(dict(data["headlines"][0]))
        data["headlines"][1]["published_at"] = "hier"
        s = run(data)
        self.assertEqual(len(s["headlines"]), 1)
        self.assertIn("date de publication invalide", stage(s, "normalize")["note"])

    def test_point_in_time_holds(self):
        s = run()
        cutoff = datetime(2030, 1, 10, 8, tzinfo=PARIS)
        check_point_in_time(s, {i["id"]: i for i in s["sources"]}, cutoff)
        cited = {h["source_id"] for h in s["headlines"]}
        self.assertTrue(cited <= {i["id"] for i in s["sources"]})


class TestProduction(unittest.TestCase):
    def test_pipeline_and_stages(self):
        p = run()["edition"]["production"]
        self.assertEqual((p["pipeline"], p["bundle_id"]), ("automated", "2030-01-10_0800_9f2c1a7b"))
        self.assertNotIn("mode", p)
        self.assertEqual([s["name"] for s in p["stages"]], ["collect", "normalize"])
        self.assertEqual(p["stages"][0], {"name": "collect", "status": "ok", "started_at": "2030-01-10T08:00:04+01:00",
                                          "ended_at": "2030-01-10T08:03:00+01:00", "note": None})
        self.assertEqual(p["stages"][1], {"name": "normalize", "status": "ok", "started_at": NOW.isoformat(),
                                          "ended_at": NOW.isoformat(), "note": None})

    def test_missing_markets(self):
        self.assertEqual(missing(run(), "markets"), [
            {"block": "markets", "reason": "not_licensed",
             "items": ["S&P 500", "Nasdaq 100", "CAC 40", "Euro Stoxx 50", "Gold", "Brent", "WTI"]}])
        s = run(without(bundle(), "Bund 10Y"))
        self.assertEqual(missing(s, "markets")[1], {"block": "markets", "items": ["Bund 10Y"],
                                                    "reason": "source_unavailable"})

    def test_a_stale_licensed_market_is_not_called_unlicensed(self):
        data = bundle()
        data["observations"].append(dict(observation(data, "EUR/USD", "2030-01-09"), instrument="Gold", value=3000.5,
                                         unit="$/oz", data_type="fixing", observed_at="2029-12-20T15:00:00+00:00"))
        self.assertEqual(missing(run(data), "markets")[1]["items"], ["Gold"])

    def test_stale_markets_are_source_unavailable(self):
        data = bundle()
        for o in data["observations"]:
            if o["instrument"] == "EUR/USD":
                o["observed_at"] = "2029-12-20T14:15:00+01:00"
        self.assertEqual(missing(run(data), "markets")[1], {"block": "markets", "items": ["EUR/USD"],
                                                            "reason": "source_unavailable"})

    def test_collect_stage_reports_the_failures(self):
        data = bundle()
        data["collectors"][3].update(status="failed", errors=["HTTP 503"])
        st = stage(run(data), "collect")
        self.assertEqual(st["status"], "partial")
        self.assertIn("BCE fictive", st["note"])
        self.assertIn("HTTP 503", st["note"])
        for key in ("documents", "observations", "checks", "headlines", "calendar", "statistics"):
            data[key] = []
        self.assertEqual(stage(run(data), "collect")["status"], "failed")

    def test_a_skipped_collector_is_not_a_failure(self):
        data = bundle()
        data["collectors"][4].update(status="skipped")
        self.assertEqual(stage(run(data), "collect")["status"], "ok")

    def test_critical_sources(self):
        data = bundle()
        data["collectors"][4].update(status="partial", critical=True)              # boe_gilts, source BOE
        self.assertEqual(missing(run(data), "sources"), [])
        data["collectors"][4].update(status="failed")
        self.assertEqual(missing(run(data), "sources")[0]["items"], ["Banque d'Angleterre fictive"])
        data["collectors"][4].update(critical=False)
        self.assertEqual(missing(run(data), "sources"), [])
        for name in ("boe_gilts", "BOE"):
            s = run(data, cfg=deep_merge(CFG, {"collect": {"critical_sources": [name]}}))
            self.assertEqual(missing(s, "sources"), [{"block": "sources", "items": ["Banque d'Angleterre fictive"],
                                                      "reason": "source_unavailable"}])

    def test_written_blocks_are_not_produced(self):
        self.assertFalse({"diagnostic", "summary", "macro", "risks", "key_event", "watchlist"} & set(run()))

    def test_empty_bundle(self):
        data = bundle()
        for key in ("documents", "observations", "log", "checks", "headlines", "calendar", "statistics"):
            data[key] = []
        s = run(data)
        self.assertTrue(all(m["value"] is None for m in s["markets"]))
        self.assertEqual((s["sources"], s["releases"], s["headlines"], s["agenda"]), ([], [], [], []))

    def test_default_clock(self):
        s = nz.normalize(bundle(), CFG)
        self.assertIsNotNone(datetime.fromisoformat(stage(s, "normalize")["ended_at"]).tzinfo)


class TestSeedHistory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "history"

    def tearDown(self):
        self.tmp.cleanup()

    def test_earlier_rows_only(self):
        result = nz.seed_history(bundle(), CFG, self.dir)
        rows = hist.load("UST 10Y", self.dir)
        self.assertEqual([r["date"] for r in rows], ["2029-12-07", "2030-01-02", "2030-01-03", "2030-01-04",
                                                     "2030-01-07", "2030-01-08"])
        self.assertEqual((rows[-1]["close"], rows[-1]["unit"], rows[-1]["data_type"], rows[-1]["origin"]),
                         (4.06, "%", "yield_curve", "official"))
        self.assertTrue(rows[-1]["source"].startswith("UST-YIELD-"))
        self.assertEqual(rows[-1]["collected_at"], "2030-01-10T08:00:30+01:00")
        self.assertEqual(hist.load("JGB 10Y", self.dir), [])
        self.assertEqual(result["added"], 3 * 6 + 2 + 1)
        self.assertEqual((result["conflicts"], result["excluded"], result["breaks"]), ([], [], []))

    def test_idempotent_then_the_edition_follows(self):
        nz.seed_history(bundle(), CFG, self.dir)
        again = nz.seed_history(bundle(), CFG, self.dir)
        self.assertEqual((again["added"], again["skipped"], again["conflicts"]), (0, 21, []))
        appended = hist.append_from_report(run(), self.dir)
        self.assertEqual((appended["conflicts"], appended["breaks"], appended["excluded"]), ([], [], []))
        self.assertEqual(hist.load("UST 10Y", self.dir)[-1]["date"], "2030-01-09")

    def test_the_first_edition_reads_it(self):
        nz.seed_history(bundle(), CFG, self.dir)
        rows = {"UST 10Y": hist.load("UST 10Y", self.dir)}
        data = bundle()
        data["observations"] = [o for o in data["observations"] if o["observed_at"].startswith("2030-01-09")]
        m = market(run(data, history=rows), "UST 10Y")
        self.assertEqual((m["change_value"], m["changes"]["1w"]["value"], m["changes"]["1m"]["value"]), (6.0, 10.0, 12.0))

    def test_existing_values_are_kept_and_the_conflict_reported(self):
        hist.append_rows("UST 10Y", [{"date": "2030-01-08", "close": 4.5, "unit": "%", "data_type": "yield_curve",
                                      "origin": "edition"}], self.dir)
        result = nz.seed_history(bundle(), CFG, self.dir)
        self.assertEqual(len(result["conflicts"]), 1)
        self.assertEqual(hist.load("UST 10Y", self.dir)[-1]["close"], 4.5)

    def test_late_estimated_and_contradicted_rows_stay_out(self):
        data = bundle()
        observation(data, "UST 2Y", "2030-01-08")["asof_precision"] = "estimated"
        data["observations"].append(dict(observation(data, "UST 10Y", "2030-01-08"), value=4.50,
                                         document=document(data, "FED-H15")["sha256"]))
        data["observations"].append(dict(observation(data, "UST 30Y", "2030-01-09"), value=9.9,
                                         observed_at="2030-01-10T21:30:00+01:00"))
        result = nz.seed_history(data, CFG, self.dir)
        self.assertEqual(len(result["excluded"]), 2)
        self.assertNotIn("2030-01-08", [r["date"] for r in hist.load("UST 2Y", self.dir)])
        self.assertNotIn("2030-01-08", [r["date"] for r in hist.load("UST 10Y", self.dir)])
        self.assertEqual(hist.load("UST 30Y", self.dir)[-1]["date"], "2030-01-08")

    def test_append_rows_checks_before_writing(self):
        good = {"date": "2030-01-08", "close": 4.5, "origin": "official"}
        for bad in ({"date": "8/1/2030"}, {"close": None}, {"close": True}, {"close": float("inf")}, {"origin": "web"},
                    {"date": "2030-01-08"}):
            rows = [good, dict(good, date="2030-01-09") | bad]
            with self.assertRaisesRegex(ValueError, "Historique UST 10Y"):
                hist.append_rows("UST 10Y", rows, self.dir)
        self.assertEqual(hist.load("UST 10Y", self.dir), [])
        self.assertEqual(hist.append_rows("UST 10Y", [], self.dir)["added"], 0)

    def test_bundle_unchanged(self):
        data = copy.deepcopy(BUNDLE)
        nz.seed_history(data, CFG, self.dir)
        self.assertEqual(data, BUNDLE)


if __name__ == "__main__":
    unittest.main()
