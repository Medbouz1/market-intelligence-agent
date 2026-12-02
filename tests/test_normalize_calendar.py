"""Economic calendar: events, agenda, releases with figures, archived consensus. All data is fictitious."""
import copy
import hashlib
import unittest
from datetime import datetime

from market_intelligence import normalize_calendar as nc
from market_intelligence.config import deep_merge, load_config
from market_intelligence.engine import parse_time
from market_intelligence.fmt import PARIS
from market_intelligence.macro import check_releases, release_rows
from market_intelligence.schema_v2 import find_advice

from tests.test_normalize import bundle, document, run, setUpModule  # noqa: F401
from tests.test_normalize_blocks import missing, stage

CFG = load_config()


def sha(name):
    return hashlib.sha256(("fictif:" + name).encode()).hexdigest()


def aggregator(data, name="yahoo-cal", at="2030-01-10T08:01:40+01:00"):
    """The calendar document of a fictitious aggregator, added once to a bundle; its sha256."""
    if not any(d["sha256"] == sha(name) for d in data["documents"]):
        data["documents"].append({
            "sha256": sha(name), "url": "https://example.org/" + name, "source_id": "YAHOO-CAL", "kind": "aggregator",
            "title": "Agrégateur fictif - Calendrier économique (EXEMPLE FICTIF)", "publisher": "Agrégateur fictif",
            "origin": "Agrégateur fictif", "published_at": None, "published_precision": "unknown", "retrieved_at": at,
            "http_status": 200, "content_type": "text/csv", "collector": "yahoo"})
    return sha(name)


def item(data, title, start, region="US", name="yahoo-cal", at="2030-01-10T08:01:40+01:00", **extra):
    """Add one calendar line of the aggregator to a bundle."""
    data["calendar"].append({
        "title": title, "publisher": "Agrégateur fictif", "start": start, "time_verified": True, "zone": region,
        "importance": "low", "url": "https://example.org/cal", "document": aggregator(data, name, at),
        "extract": title, "collector": "yahoo", "region": region, "period": "Dec", "unit": "%", "decimals": 1,
        "actual": None, "expected": None, "previous": None, "revised": None,
        "event_id": region + "|" + title + "|Dec"} | extra)
    return data


def empty():
    data = bundle()
    data["calendar"], data["statistics"] = [], []
    return data


CPI = ("CPI YY, NSA*", "2030-01-09T13:30:00+00:00")                          # 14:30 in Paris, in the period
LATER = ("Non-Farm Payrolls*", "2030-01-10T13:30:00+00:00")                  # today, after the cutoff


def older(day="2030-01-09", expected=2.9, at=None, title=CPI[0], start=CPI[1], name=None, **extra):
    """A bundle of an earlier edition whose calendar holds one expected figure."""
    data = empty()
    data["edition"] = {"date": day, "asof": day + "T08:00:00+01:00", "timezone": "Europe/Paris"}
    data["documents"] = []
    return item(data, title, start, name=name or "cal-" + day, at=at or day + "T08:01:00+01:00", expected=expected, **extra)


def releases(data, **options):
    return run(data, **options)["releases"]


class TestPublished(unittest.TestCase):
    def data(self, **extra):
        return item(empty(), *CPI, **({"actual": 3.0, "previous": 2.8, "expected": 9.9} | extra))

    def test_a_release_since_the_previous_edition(self):
        r = releases(self.data())[0]
        self.assertEqual({k: r[k] for k in ("indicator", "zone", "period", "status", "released_at", "scheduled_at", "unit",
                                            "decimals", "actual", "previous", "revised_previous", "importance")},
                         {"indicator": "Inflation (CPI), sur un an", "zone": "États-Unis", "period": "Dec",
                          "status": "published", "released_at": "2030-01-09T14:30:00+01:00", "scheduled_at": None,
                          "unit": "%", "decimals": 1, "actual": 3.0, "previous": 2.8, "revised_previous": None,
                          "importance": "high"})
        self.assertTrue(r["source_id"].startswith("YAHOO-CAL-"))

    def test_the_macro_rules_accept_them(self):
        data = item(self.data(), *LATER, unit="k", decimals=0, expected=150, previous=140)
        s = run(data, previous_bundles=[older()])
        sources = {i["id"]: i for i in s["sources"]}
        warnings = check_releases(s, sources, parse_time(s["edition"]["asof"]), CFG)
        self.assertEqual([w for w in warnings if "non officielle" not in w and "après le cutoff" not in w], [])
        rows = release_rows(s["releases"])
        self.assertEqual((rows[0]["surprise_value"], rows[0]["consensus_text"]), (0.1, "2,9"))

    def test_period_bounds(self):
        for start, count in (("2030-01-09T07:00:00+00:00", 0), ("2030-01-09T07:00:01+00:00", 1),
                             ("2030-01-10T07:00:00+00:00", 1), ("2030-01-10T07:00:01+00:00", 0)):
            data = item(empty(), CPI[0], start, actual=3.0)
            self.assertEqual(len([r for r in releases(data) if r["status"] == "published"]), count, start)

    def test_revised_previous(self):
        self.assertEqual(releases(self.data(revised=2.7))[0]["revised_previous"], 2.7)
        self.assertIsNone(releases(self.data(revised=2.8))[0]["revised_previous"])

    def test_nothing_without_a_figure_a_verified_time_or_a_unit(self):
        for change in ({"actual": None}, {"time_verified": False}, {"start": None, "date": "2030-01-09"},
                       {"actual": float("nan")}, {"title": "Unknown index", "unit": "", "importance": "high"}):
            data = self.data()
            data["calendar"][0].update(change)
            self.assertEqual(releases(data), [], change)
        self.assertIn("unité absente", stage(run(data), "normalize")["note"])

    def test_the_unit_of_the_table_only_when_the_source_gives_none(self):
        self.assertEqual(releases(self.data(unit=None))[0]["unit"], "%")
        self.assertEqual(releases(self.data(unit="pt"))[0]["unit"], "pt")

    def test_decimals_come_from_the_figures_when_not_given(self):
        self.assertEqual(releases(self.data(decimals=None, actual=3.25, previous=2.8))[0]["decimals"], 2)
        self.assertEqual(releases(self.data(decimals=None, actual=3.0, previous=2.0))[0]["decimals"], 1)
        jobs = item(empty(), LATER[0], CPI[1], unit="k", decimals=None, actual=150.0, previous=140.0)
        self.assertEqual(releases(jobs)[0]["decimals"], 0)

    def test_the_period_is_said_unknown_when_not_given(self):
        self.assertEqual(releases(self.data(period=None))[0]["period"], "non précisée")

    def test_low_importance_and_foreign_regions_stay_out(self):
        self.assertEqual(releases(item(empty(), "Baltic Dry Index", CPI[1], actual=1.0)), [])
        self.assertEqual(releases(self.data(region="NZ")), [])

    def test_one_line_per_event(self):
        data = item(self.data(), *CPI, actual=3.0)
        self.assertEqual(len(releases(data)), 1)

    def test_unique_ids(self):
        data = item(self.data(), "CPI MM, SA*", CPI[1], actual=0.2, event_id=None)
        item(data, "Core CPI MM, SA*", CPI[1], actual=0.3, event_id=None)
        ids = [r["id"] for r in releases(data)]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), 3)

    def test_the_source_of_published_figures_is_dated_by_them(self):
        src = next(i for i in run(self.data())["sources"] if i["id"].startswith("YAHOO-CAL-"))
        self.assertEqual((src["published_at"], src["published_precision"]), ("2030-01-09T14:30:00+01:00", "exact"))


class TestUpcoming(unittest.TestCase):
    def test_today_and_the_next_business_day(self):
        data = item(empty(), *LATER, unit="k", decimals=0, expected=150, previous=140)
        item(data, "Retail Sales MM*", "2030-01-11T13:30:00+00:00", previous=0.1)
        item(data, "CPI YY, NSA*", "2030-01-14T13:30:00+00:00", expected=3.0)
        rows = releases(data)
        self.assertEqual([(r["indicator"], r["status"], r["actual"]) for r in rows],
                         [("Emploi non agricole", "upcoming", None), ("Ventes au détail, sur un mois", "upcoming", None)])
        self.assertEqual((rows[0]["scheduled_at"], rows[0]["released_at"]), ("2030-01-10T14:30:00+01:00", None))
        cfg = deep_merge(CFG, {"normalize": {"calendar": {"upcoming_business_days": 2}}})
        self.assertEqual(len(releases(data, cfg=cfg)), 3)

    def test_the_realised_value_of_a_release_after_the_cutoff_is_never_used(self):
        data = item(empty(), CPI[0], "2030-01-10T07:00:30+00:00", actual=3.0, expected=2.9, previous=2.8)
        r = releases(data)[0]
        self.assertEqual((r["status"], r["actual"], r["consensus"]), ("upcoming", None, None))     # read after the release
        r = releases(data, previous_bundles=[older(start="2030-01-10T07:00:30+00:00")])[0]
        self.assertEqual(r["consensus"]["value"], 2.9)

    def test_an_upcoming_release_needs_a_figure(self):
        self.assertEqual(releases(item(empty(), *LATER)), [])

    def test_the_consensus_read_this_morning_precedes_the_release(self):
        data = item(empty(), *LATER, unit="k", decimals=0, expected=150, previous=140)
        s = run(data)
        c = s["releases"][0]["consensus"]
        self.assertEqual((c["value"], c["asof"]), (150, "2030-01-10T08:01:40+01:00"))
        self.assertIn(c["source_id"], {i["id"] for i in s["sources"]})

    def test_order_and_cap(self):
        data = item(empty(), *LATER, unit="k", decimals=0, previous=140)
        item(data, *CPI, actual=3.0)
        item(data, "Unemployment Rate*", "2030-01-10T13:30:00+00:00", previous=4.2)
        rows = releases(data)
        self.assertEqual([r["status"] for r in rows], ["published", "upcoming", "upcoming"])
        s = run(data, cfg=deep_merge(CFG, {"normalize": {"calendar": {"max_releases": 1}}}))
        self.assertEqual([r["status"] for r in s["releases"]], ["published"])
        self.assertIn("2 publications", stage(s, "normalize")["note"])


class TestConsensus(unittest.TestCase):
    def data(self, **extra):
        return item(empty(), *CPI, **({"actual": 3.0, "previous": 2.8, "expected": 9.9} | extra))

    def test_never_the_one_read_after_the_release(self):
        self.assertIsNone(releases(self.data())[0]["consensus"])

    def test_from_the_newest_bundle_archived_before_the_release(self):
        bundles = [older("2030-01-09", 2.9), older("2030-01-08", 2.7)]
        s = run(self.data(), previous_bundles=bundles)
        c = s["releases"][0]["consensus"]
        self.assertEqual((c["value"], c["asof"]), (2.9, "2030-01-09T08:01:00+01:00"))
        src = next(i for i in s["sources"] if i["id"] == c["source_id"])
        self.assertEqual((src["document"], src["retrieved_at"]), (sha("cal-2030-01-09"), "2030-01-09T08:01:00+01:00"))
        self.assertEqual(run(self.data(), previous_bundles=bundles[::-1])["releases"][0]["consensus"], c)

    def test_a_bundle_read_after_the_release_never_serves(self):
        late = older("2030-01-09", 5.0, at="2030-01-09T14:30:00+01:00")
        self.assertIsNone(releases(self.data(), previous_bundles=[late])[0]["consensus"])
        c = releases(self.data(), previous_bundles=[late, older("2030-01-08", 2.7)])[0]["consensus"]
        self.assertEqual(c["value"], 2.7)

    def test_a_bundle_of_a_later_edition_never_serves(self):
        self.assertIsNone(releases(self.data(), previous_bundles=[older("2030-01-11", 2.9, at="2030-01-09T08:00:00+01:00")])[0][
            "consensus"])

    def test_the_next_older_one_when_the_newest_gives_none(self):
        bundles = [older("2030-01-09", None), older("2030-01-08", 2.7)]
        self.assertEqual(releases(self.data(), previous_bundles=bundles)[0]["consensus"]["value"], 2.7)

    def test_matched_by_event_id_else_by_zone_title_period_and_day(self):
        moved = older("2030-01-09", 2.9, start="2030-01-09T15:00:00+00:00")                      # rescheduled, same id
        self.assertEqual(releases(self.data(), previous_bundles=[moved])[0]["consensus"]["value"], 2.9)
        other = older("2030-01-09", 2.9, event_id="autre")
        self.assertIsNone(releases(self.data(), previous_bundles=[other])[0]["consensus"])
        plain = older("2030-01-09", 2.9, event_id=None)
        self.assertEqual(releases(self.data(event_id=None), previous_bundles=[plain])[0]["consensus"]["value"], 2.9)
        another = older("2030-01-09", 2.9, event_id=None, period="Nov")
        self.assertIsNone(releases(self.data(event_id=None), previous_bundles=[another])[0]["consensus"])

    def test_the_same_document_read_again_is_one_source(self):
        s = run(self.data(), previous_bundles=[older("2030-01-09", 2.9, name="yahoo-cal")])
        self.assertEqual(s["releases"][0]["consensus"]["asof"], "2030-01-09T08:01:00+01:00")
        self.assertEqual(len([i for i in s["sources"] if i["id"].startswith("YAHOO-CAL-")]), 1)

    def test_pages_count_this_run_only(self):
        data = self.data()
        s = run(data, previous_bundles=[older()])
        self.assertEqual(s["edition"]["collection"]["pages_opened"], len(data["documents"]))

    def test_inputs_are_not_modified(self):
        data, bundles = self.data(), [older()]
        frozen = copy.deepcopy((data, bundles))
        run(data, previous_bundles=bundles)
        self.assertEqual((data, bundles), frozen)


class TestOfficialFirst(unittest.TestCase):
    """The official statistic wins over the aggregator for the realised value; the consensus completes it."""

    def data(self, **extra):
        data = bundle()
        data["calendar"] = []
        data["statistics"] = [dict(data["statistics"][0], id="EZ-HICP-YOY")]
        return item(data, "HICP Flash YY*", "2030-01-09T10:00:00+00:00", "EU", **({"actual": 2.2, "previous": 2.0} | extra))

    def test_one_release_with_the_official_value(self):
        s = run(self.data(), previous_bundles=[older(title="HICP Flash YY*", start="2030-01-09T10:00:00+00:00", region="EU",
                                                     event_id="EU|HICP Flash YY*|Dec", expected=2.4)])
        self.assertEqual([(r["id"], r["actual"], r["previous"]) for r in s["releases"]], [("EZ-HICP-YOY", 2.3, 2.1)])
        self.assertTrue(s["releases"][0]["source_id"].startswith("ESTAT-"))
        self.assertEqual(s["releases"][0]["consensus"]["value"], 2.4)
        self.assertIn("2,3 retenu (source officielle), 2,2 chez l'agrégateur", stage(s, "normalize")["note"])
        self.assertEqual(stage(s, "normalize")["status"], "ok")

    def test_the_aggregator_alone_when_the_statistic_was_not_collected(self):
        data = self.data()
        data["statistics"] = []
        self.assertEqual([r["actual"] for r in releases(data)], [2.2])

    def test_another_day_is_another_release(self):
        data = self.data()
        data["statistics"][0]["released_at"] = "2030-01-09T11:00:00+01:00"
        data["calendar"][0]["start"] = "2030-01-10T06:00:00+00:00"
        self.assertEqual(len(releases(data)), 1)
        data["statistics"][0]["released_at"] = "2030-01-07T11:00:00+01:00"
        self.assertEqual(len(releases(data, period_start="2030-01-05T08:00:00+01:00")), 2)

    def test_the_consensus_must_precede_the_official_time(self):
        data = self.data()
        bundles = [older("2030-01-09", 2.4, at="2030-01-09T10:30:00+01:00", title="HICP Flash YY*",
                         start="2030-01-09T10:00:00+00:00", region="EU", event_id="EU|HICP Flash YY*|Dec")]
        self.assertEqual(releases(data, previous_bundles=bundles)[0]["consensus"]["value"], 2.4)
        data["statistics"][0]["released_at"] = "2030-01-09T10:00:00+01:00"
        self.assertIsNone(releases(data, previous_bundles=bundles)[0]["consensus"])

    def test_the_earlier_vintage_of_an_older_bundle_is_the_first_published_previous(self):
        data = self.data()
        past = older()
        past["statistics"] = [dict(data["statistics"][0], period="2029-11", actual=2.2, previous=2.0, vintage="2029-12-10",
                                   released_at="2029-12-10T11:00:00+01:00", document=past["documents"][0]["sha256"])]
        r = releases(data, previous_bundles=[past])[0]
        self.assertEqual((r["previous"], r["revised_previous"]), (2.2, 2.1))


class TestDates(unittest.TestCase):
    """Events (next three by importance then date) and agenda, from every calendar."""

    def titles(self, s):
        return [e["title"] for e in s["events"]], [a["title"] for a in s["agenda"]]

    def test_the_importance_table_decides(self):
        data = empty()
        item(data, "Baltic Dry Index", "2030-01-10T10:00:00+00:00")
        item(data, "Durable Goods*", "2030-01-10T13:30:00+00:00")
        item(data, "Non-Farm Payrolls*", "2030-01-11T13:30:00+00:00")
        item(data, "Fed Funds Tgt Rate", "2030-01-16T19:00:00+00:00")
        item(data, "CPI YY, NSA*", "2030-01-15T13:30:00+00:00")
        events, agenda = self.titles(run(data))
        self.assertEqual(events, ["États-Unis : emploi non agricole", "États-Unis : inflation (CPI), sur un an",
                                  "États-Unis : décision de la Fed (taux directeur)"])
        self.assertEqual(agenda, ["États-Unis : commandes de biens durables, sur un mois"])

    def test_paris_time_and_sources(self):
        event = run(item(empty(), *LATER))["events"][0]
        self.assertEqual((event["date"], event["asof"], event["verified"], event["importance"], event["zone"]),
                         ("2030-01-10", "2030-01-10T14:30:00+01:00", True, "high", "États-Unis"))
        self.assertEqual(len(event["source_ids"]), 1)

    def test_one_line_per_publication(self):
        data = item(empty(), *LATER)
        for title in ("Unemployment Rate*", "Average Earnings MM*", "Average Earnings YY*"):
            item(data, title, LATER[1])
        events, agenda = self.titles(run(data))
        self.assertEqual((events, agenda), (["États-Unis : emploi non agricole ; taux de chômage"], []))

    def test_an_official_date_gets_the_time_of_the_aggregator_and_both_sources(self):
        data = empty()
        ics = document(data, "ESTAT-CAL")["sha256"]
        data["calendar"].append({"title": "Flash estimate inflation euro area", "publisher": "Office statistique fictif",
                                 "date": "2030-01-14", "time_verified": False, "zone": "Zone euro", "importance": "high",
                                 "url": "https://example.org/cal/9", "document": ics, "extract": "x",
                                 "collector": "eurostat_calendar"})
        item(data, "HICP Flash YY*", "2030-01-14T10:00:00+00:00", "EU")
        events = run(data)["events"]
        self.assertEqual([(e["title"], e["asof"]) for e in events],
                         [("Zone euro : inflation (IPCH, estimation rapide), sur un an", "2030-01-14T11:00:00+01:00")])
        self.assertEqual(len(events[0]["source_ids"]), 2)

    def test_the_level_given_by_the_collector_when_the_table_says_nothing(self):
        data = item(empty(), "Unknown index", LATER[1], importance="high")
        self.assertEqual(self.titles(run(data))[0], ["États-Unis : Unknown index"])
        low = item(empty(), "Unknown index", LATER[1])
        self.assertEqual(self.titles(run(low)), ([], []))

    def test_the_official_calendars_keep_their_titles_and_their_low_entries(self):
        data = bundle()
        self.assertIn("EXEMPLE FICTIF: Balance of payments", self.titles(run(data))[1])

    def test_regions_that_are_not_followed(self):
        s = run(item(empty(), "CPI YY, NSA*", LATER[1], "NZ", importance="high"))
        self.assertEqual((s["events"], s["agenda"]), ([], []))
        self.assertIn("hors des zones suivies", stage(s, "normalize")["note"])

    def test_horizon(self):
        data = item(empty(), "CPI YY, NSA*", "2030-01-25T13:30:00+00:00")
        self.assertEqual(run(data)["events"], [])
        cfg = deep_merge(CFG, {"normalize": {"calendar": {"days": 20}}})
        self.assertEqual(len(run(data, cfg=cfg)["events"]), 1)

    def test_the_agenda_keeps_the_most_important(self):
        data = empty()
        for n in range(4):
            item(data, "Fed Funds Tgt Rate", "2030-01-1" + str(4 + n) + "T19:00:00+00:00", event_id="f" + str(n))
        for n, title in enumerate(("Durable Goods*", "JOLTS Job Openings*", "Consumer Confidence*", "Industrial Production MM*",
                                   "ADP National Employment*")):
            item(data, title, "2030-01-1" + str(1 + n) + "T15:00:00+00:00")
        agenda = run(data)["agenda"]
        self.assertEqual(len(agenda), 5)
        self.assertEqual([a["date"] for a in agenda], sorted(a["date"] for a in agenda))
        self.assertIn("high", [a["importance"] for a in agenda])

    def test_fewer_than_three_is_missing(self):
        s = run(item(empty(), *LATER))
        self.assertEqual(missing(s, "events"), [{"block": "events", "reason": "input_missing"}])

    def test_no_advice_wording(self):
        data = item(empty(), "Buy index", LATER[1], importance="high")
        s = run(data)
        self.assertEqual(s["events"], [])
        self.assertIsNone(find_advice(str(s["events"]) + str(s["agenda"])))

    def test_calendar_citations_are_weak(self):
        src = [i for i in run(item(empty(), *LATER))["sources"] if i["id"].startswith("YAHOO-CAL-")]
        self.assertEqual([i["published_precision"] for i in src], ["unknown"])


class TestTable(unittest.TestCase):
    def rule(self, title, zone):
        found = [r for r in CFG["normalize"]["calendar"]["rules"] if r["zone"] == zone and nc.matches(r, title)]
        return found[0] if found else None

    def test_the_rules_are_complete(self):
        zones = set(CFG["normalize"]["calendar"]["zones"].values())
        for rule in CFG["normalize"]["calendar"]["rules"]:
            self.assertIn(rule["zone"], zones)
            self.assertIn(rule["importance"], ("high", "medium", "low"))
            self.assertTrue(rule["label"])
            self.assertIn(rule.get("unit"), (None, "%", "pts"))

    def test_first_match(self):
        cases = [("Core CPI YY, NSA*", "États-Unis", "Inflation sous-jacente (CPI), sur un an"),
                 ("CPI YY, NSA*", "États-Unis", "Inflation (CPI), sur un an"),
                 ("Non-Farm Payrolls*", "États-Unis", "Emploi non agricole"),
                 ("ISM Manufacturing PMI", "États-Unis", "ISM manufacturier"),
                 ("ISM N-Mfg PMI", "États-Unis", "ISM des services"),
                 ("S&P Global Svcs PMI Final", "États-Unis", "PMI des services (S&P Global)"),
                 ("GDP 2nd Estimate*", "États-Unis", "PIB, rythme annualisé"),
                 ("HICP Flash YY*", "Zone euro", "Inflation (IPCH, estimation rapide), sur un an"),
                 ("HICP-X F,E,A&T Flash YY*", "Zone euro", "Inflation sous-jacente (IPCH, estimation rapide), sur un an"),
                 ("Flash estimate inflation euro area", "Zone euro", "Inflation (IPCH, estimation rapide), sur un an"),
                 ("Inflation (HICP)", "Zone euro", "Inflation (IPCH, définitive), sur un an"),
                 ("ECB Deposit Rate", "Zone euro", "Décision de la BCE (taux directeur)"),
                 ("BOE Bank Rate", "Royaume-Uni", "Décision de la Banque d'Angleterre (taux directeur)"),
                 ("Retail trade", "Zone euro", "Ventes au détail, sur un mois")]
        for title, zone, label in cases:
            self.assertEqual((self.rule(title, zone) or {}).get("label"), label, title)

    def test_an_invalid_table_is_refused(self):
        for rules in ([{"match": "(", "importance": "high"}], [{"match": "x", "importance": "forte"}], [{"importance": "high"}]):
            with self.assertRaisesRegex(ValueError, "normalize.calendar"):
                run(item(empty(), *LATER), cfg=deep_merge(CFG, {"normalize": {"calendar": {"rules": rules}}}))

    def test_summer_time(self):
        data = item(empty(), "CPI YY, NSA*", "2030-04-02T12:30:00+00:00")
        data["edition"] = {"date": "2030-04-01", "asof": "2030-04-01T08:00:00+02:00", "timezone": "Europe/Paris"}
        self.assertEqual(run(data)["events"][0]["asof"], "2030-04-02T14:30:00+02:00")
        self.assertEqual(datetime.fromisoformat("2030-04-02T14:30:00+02:00").astimezone(PARIS).hour, 14)


if __name__ == "__main__":
    unittest.main()
