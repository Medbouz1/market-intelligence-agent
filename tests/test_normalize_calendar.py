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

from tests.test_normalize import base_config, bundle, document, run as normalize_run, setUpModule  # noqa: F401
from tests.test_normalize_blocks import missing, stage

# Table of an aggregator, as in [yahoo.calendar]: [id, region, name (whole expression), label, unit, decimals, importance].
TABLE = {"yahoo": {"calendar": {
    "zones": {"US": "États-Unis", "EU": "Zone euro", "GB": "Royaume-Uni"},
    "indicators": [
        ["US-NFP", "US", "Non-Farm Payrolls", "Créations d'emplois non agricoles", "milliers", 0, "high"],
        ["US-UNEMP", "US", "Unemployment Rate", "Taux de chômage", "%", 1, "high"],
        ["US-AHE-MOM", "US", "Average Earnings MM", "Salaire horaire moyen, variation mensuelle", "%", 1, "medium"],
        ["US-CPI-MOM", "US", "CPI MM, SA", "Inflation (CPI), variation mensuelle", "%", 1, "high"],
        ["US-CPI-YOY", "US", "CPI YY, NSA", "Inflation (CPI), variation annuelle", "%", 1, "high"],
        ["US-CORECPI-YOY", "US", "Core CPI YY, NSA", "Inflation sous-jacente (CPI), variation annuelle", "%", 1, "high"],
        ["US-RETAIL", "US", "Retail Sales MM", "Ventes au détail, variation mensuelle", "%", 1, "high"],
        ["US-RETAIL-CONTROL", "US", "Retail Control", "Ventes au détail, groupe de contrôle", "%", 1, "medium"],
        ["US-DURABLES", "US", "Durable Goods", "Commandes de biens durables, variation mensuelle", "%", 1, "medium"],
        ["US-JOLTS", "US", "JOLTS Job Openings", "Offres d'emploi (JOLTS)", "millions", 2, "medium"],
        ["US-FOMC", "US", "Fed Funds Tgt Rate", "Décision de la Fed (taux des fonds fédéraux)", "%", 2, "high"],
        ["US-PMI", "US", "ISM Manufacturing PMI", "ISM manufacturier", "indice", 1, "high"],
        ["US-GDP", "US", "GDP Advance", "PIB, rythme annualisé (1re estimation)", "%", 1, "high"],
        ["EZ-HICP-FLASH", "EU", "HICP Flash YY", "Inflation (IPCH), estimation rapide, variation annuelle", "%", 1, "high"],
        ["EZ-HICPX-FLASH", "EU", "HICP-X F,E,A&T Flash YY", "Inflation sous-jacente (IPCH), estimation rapide", "%", 1, "high"],
    ]}}, "collect": {"statistics": {
        "EZ-HICP-YOY": {"releases": ["Flash estimate inflation euro area", "Inflation (HICP)"]},
        "EZ-HICP-CORE-YOY": {"releases": ["Flash estimate inflation euro area"]}}}}
CFG = deep_merge(base_config(), TABLE)
LEVELS = {name: level for _id, _zone, name, _label, _unit, _d, level in TABLE["yahoo"]["calendar"]["indicators"]}
IDS = {name: ident for ident, _zone, name, _label, _unit, _d, _level in TABLE["yahoo"]["calendar"]["indicators"]}
CPI = ("CPI YY, NSA *", "2030-01-09T13:30:00+00:00")                         # 14:30 in Paris, in the period
LATER = ("Non-Farm Payrolls *", "2030-01-10T13:30:00+00:00")                 # today, after the cutoff


def run(data=None, cfg=None, **options):
    return normalize_run(data, cfg=cfg or CFG, **options)


def releases(data, **options):
    return run(data, **options)["releases"]


def sha(name):
    return hashlib.sha256(("fictif:" + name).encode()).hexdigest()


def aggregator(data, name="yahoo-cal", at="2030-01-10T08:01:40+01:00", kind="aggregator"):
    """The calendar document of a fictitious aggregator, added once to a bundle; its sha256."""
    if not any(d["sha256"] == sha(name) for d in data["documents"]):
        data["documents"].append({
            "sha256": sha(name), "url": "https://example.org/" + name, "source_id": "YAHOO-CAL", "kind": kind,
            "title": "Agrégateur fictif - Calendrier économique (EXEMPLE FICTIF)", "publisher": "Agrégateur fictif",
            "origin": "Agrégateur fictif", "published_at": None, "published_precision": "unknown", "retrieved_at": at,
            "http_status": 200, "content_type": "text/csv", "collector": "yahoo"})
    return sha(name)


def item(data, title, start, region="US", name="yahoo-cal", at="2030-01-10T08:01:40+01:00", **extra):
    """Add one calendar line of the aggregator to a bundle."""
    key = nc.clean(title)
    data["calendar"].append({
        "title": title, "publisher": "Agrégateur fictif", "start": start, "time_verified": True, "zone": region,
        "importance": LEVELS.get(key, "low"), "url": "https://example.org/cal", "document": aggregator(data, name, at),
        "extract": title, "collector": "yahoo", "region": region, "period": "Dec", "unit": None, "decimals": None,
        "actual": None, "expected": None, "previous": None, "revised": None,
        "event_id": IDS.get(key, region + "-" + key) + "|Dec|" + str(start)[:10]} | extra)
    return data


def empty():
    data = bundle()
    data["calendar"], data["statistics"] = [], []
    return data


def older(day="2030-01-09", expected=2.9, at=None, title=CPI[0], start=CPI[1], name=None, **extra):
    """A bundle of an earlier edition whose calendar holds one expected figure."""
    data = empty()
    data["edition"] = {"date": day, "asof": day + "T08:00:00+01:00", "timezone": "Europe/Paris"}
    data["documents"] = []
    return item(data, title, start, name=name or "cal-" + day, at=at or day + "T08:01:00+01:00", expected=expected, **extra)


class TestPublished(unittest.TestCase):
    def data(self, **extra):
        return item(empty(), *CPI, **({"actual": 3.0, "previous": 2.8, "expected": 9.9} | extra))

    def test_a_release_since_the_previous_edition(self):
        r = releases(self.data())[0]
        self.assertEqual({k: r[k] for k in ("indicator", "zone", "period", "status", "released_at", "scheduled_at", "unit",
                                            "decimals", "actual", "previous", "revised_previous", "importance")},
                         {"indicator": "Inflation (CPI), variation annuelle", "zone": "États-Unis", "period": "Dec",
                          "status": "published", "released_at": "2030-01-09T14:30:00+01:00", "scheduled_at": None,
                          "unit": "%", "decimals": 1, "actual": 3.0, "previous": 2.8, "revised_previous": None,
                          "importance": "high"})
        self.assertTrue(r["source_id"].startswith("YAHOO-CAL-"))

    def test_the_macro_rules_accept_them(self):
        data = item(self.data(), *LATER, expected=150, previous=140)
        s = run(data, previous_bundles=[older()])
        sources = {i["id"]: i for i in s["sources"]}
        warnings = check_releases(s, sources, parse_time(s["edition"]["asof"]), CFG)
        self.assertEqual([w for w in warnings if "non officielle" not in w and "après le cutoff" not in w], [])
        rows = release_rows(s["releases"])
        self.assertEqual((rows[0]["surprise_value"], rows[0]["consensus_text"]), (0.1, "2,9"))

    def test_period_bounds(self):
        """[start of the period, cutoff): a release at 08:00 is to come that day, published the next one."""
        for start, status in (("2030-01-09T06:59:59+00:00", None), ("2030-01-09T07:00:00+00:00", "published"),
                              ("2030-01-10T06:59:59+00:00", "published"), ("2030-01-10T07:00:00+00:00", "upcoming")):
            s = run(item(empty(), CPI[0], start, actual=3.0, previous=2.8))
            self.assertEqual([(r["status"], r["actual"]) for r in s["releases"]],
                             [(status, 3.0 if status == "published" else None)] if status else [], start)
            self.assertEqual([e["asof"] for e in s["events"]],
                             ["2030-01-10T08:00:00+01:00"] if status == "upcoming" else [], start)

    def test_revised_previous(self):
        self.assertEqual(releases(self.data(revised=2.7))[0]["revised_previous"], 2.7)
        self.assertIsNone(releases(self.data(revised=2.8))[0]["revised_previous"])

    def test_nothing_without_a_figure_a_verified_time_or_a_unit(self):
        for change in ({"actual": None}, {"time_verified": False}, {"start": None, "date": "2030-01-09"},
                       {"actual": float("nan")}, {"title": "Unknown index", "unit": "", "importance": "high", "event_id": "x"}):
            data = self.data()
            data["calendar"][0].update(change)
            self.assertEqual(releases(data), [], change)
        self.assertIn("unité absente", stage(run(data), "normalize")["note"])

    def test_what_a_line_carries_wins_over_the_table(self):
        r = releases(self.data(unit="pt", decimals=2, label="Prix à la consommation", importance="medium"))[0]
        self.assertEqual((r["unit"], r["decimals"], r["indicator"], r["importance"]), ("pt", 2, "Prix à la consommation", "medium"))

    def test_decimals_come_from_the_figures_when_nothing_gives_them(self):
        def decimals(**extra):
            return releases(self.titled("Unknown index", importance="high", **extra))[0]["decimals"]
        self.assertEqual(decimals(unit="%", actual=3.25, previous=2.8), 2)
        self.assertEqual(decimals(unit="%", actual=3.0), 1)
        self.assertEqual(decimals(unit="k", actual=150.0, previous=140.0), 0)

    def titled(self, title, **extra):
        return item(empty(), title, CPI[1], **extra)

    def test_the_period_is_said_unknown_when_not_given(self):
        self.assertEqual(releases(self.data(period=None))[0]["period"], "non précisée")

    def test_low_importance_and_foreign_regions_stay_out(self):
        self.assertEqual(releases(self.titled("Baltic Dry Index", actual=1.0, unit="pts")), [])
        self.assertEqual(releases(self.data(region="NZ")), [])

    def test_one_line_per_event(self):
        data = item(self.data(), *CPI, actual=3.0)
        self.assertEqual(len(releases(data)), 1)

    def test_unique_ids(self):
        data = item(self.data(), "CPI MM, SA *", CPI[1], actual=0.2, event_id=None)
        item(data, "Core CPI YY, NSA *", CPI[1], actual=0.3, event_id=None)
        ids = [r["id"] for r in releases(data)]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), 3)

    def test_the_source_of_published_figures_is_dated_by_them(self):
        src = next(i for i in run(self.data())["sources"] if i["id"].startswith("YAHOO-CAL-"))
        self.assertEqual((src["published_at"], src["published_precision"]), ("2030-01-09T14:30:00+01:00", "exact"))

    def test_an_aggregator_whose_document_is_a_calendar(self):
        data = empty()
        aggregator(data, kind="calendar")
        self.assertEqual(len(releases(item(data, *CPI, actual=3.0))), 1)


class TestUpcoming(unittest.TestCase):
    def test_today_and_the_next_business_day(self):
        data = item(empty(), *LATER, expected=150, previous=140)
        item(data, "Retail Sales MM *", "2030-01-11T13:30:00+00:00", previous=0.1)
        item(data, "CPI YY, NSA *", "2030-01-14T13:30:00+00:00", expected=3.0)
        rows = releases(data)
        self.assertEqual([(r["indicator"], r["status"], r["actual"]) for r in rows],
                         [("Créations d'emplois non agricoles", "upcoming", None),
                          ("Ventes au détail, variation mensuelle", "upcoming", None)])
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
        s = run(item(empty(), *LATER, expected=150, previous=140))
        c = s["releases"][0]["consensus"]
        self.assertEqual((c["value"], c["asof"]), (150, "2030-01-10T08:01:40+01:00"))
        self.assertIn(c["source_id"], {i["id"] for i in s["sources"]})

    def test_a_reading_of_a_reconstituted_edition_is_no_consensus(self):
        """Two hours after the cutoff at most, else the newest older bundle read before the cutoff."""
        def data(at):
            return item(empty(), *LATER, at=at, expected=150, previous=140)
        self.assertEqual(releases(data("2030-01-10T10:00:00+01:00"))[0]["consensus"]["value"], 150)
        late = data("2030-01-10T10:00:01+01:00")
        self.assertIsNone(releases(late)[0]["consensus"])
        bundles = [older("2030-01-09", 148, at="2030-01-10T08:00:01+01:00", title=LATER[0], start=LATER[1]),
                   older("2030-01-08", 145, title=LATER[0], start=LATER[1])]
        self.assertEqual(releases(late, previous_bundles=bundles)[0]["consensus"]["value"], 145)

    def test_order_and_cap(self):
        data = item(empty(), *LATER, previous=140)
        item(data, *CPI, actual=3.0)
        item(data, "Unemployment Rate *", "2030-01-10T13:30:00+00:00", previous=4.2)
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
        later = older("2030-01-11", 2.9, at="2030-01-09T08:00:00+01:00")
        self.assertIsNone(releases(self.data(), previous_bundles=[later])[0]["consensus"])

    def test_the_next_older_one_when_the_newest_gives_none(self):
        bundles = [older("2030-01-09", None), older("2030-01-08", 2.7)]
        self.assertEqual(releases(self.data(), previous_bundles=bundles)[0]["consensus"]["value"], 2.7)

    def test_matched_by_event_id_else_by_zone_title_period_and_day(self):
        given = {"event_id": "US-CPI-YOY|Dec"}
        moved = older("2030-01-09", 2.9, start="2030-01-09T15:00:00+00:00", **given)                # rescheduled, same id
        self.assertEqual(releases(self.data(**given), previous_bundles=[moved])[0]["consensus"]["value"], 2.9)
        self.assertEqual(releases(self.data(), previous_bundles=[moved])[0]["consensus"]["value"], 2.9)   # id without day
        other = older("2030-01-09", 2.9, event_id="autre")
        self.assertIsNone(releases(self.data(**given), previous_bundles=[other])[0]["consensus"])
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

    def test_an_unknown_older_version_is_left_out(self):
        old = older()
        old["bundle_version"] = "0"
        self.assertIsNone(releases(self.data(), previous_bundles=[old])[0]["consensus"])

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
        return item(data, "HICP Flash YY *", "2030-01-09T10:00:00+00:00", "EU", **({"actual": 2.2, "previous": 2.0} | extra))

    def older(self, expected, **extra):
        return older("2030-01-09", expected, title="HICP Flash YY *", start="2030-01-09T10:00:00+00:00", region="EU", **extra)

    def test_one_release_with_the_official_value(self):
        s = run(self.data(), previous_bundles=[self.older(2.4)])
        self.assertEqual([(r["id"], r["actual"], r["previous"]) for r in s["releases"]], [("EZ-HICP-YOY", 2.3, 2.1)])
        self.assertTrue(s["releases"][0]["source_id"].startswith("ESTAT-"))
        self.assertEqual(s["releases"][0]["consensus"]["value"], 2.4)
        self.assertIn("2,3 retenu (source officielle), 2,2 chez l'agrégateur", stage(s, "normalize")["note"])
        self.assertEqual(stage(s, "normalize")["status"], "ok")

    def test_linked_by_the_title_when_there_is_no_event_id(self):
        self.assertEqual([r["actual"] for r in releases(self.data(event_id=None))], [2.3])

    def test_another_indicator_of_the_day_stays(self):
        data = item(self.data(), "HICP-X F,E,A&T Flash YY *", "2030-01-09T10:00:00+00:00", "EU", actual=1.9)
        self.assertEqual(sorted(r["actual"] for r in releases(data)), [1.9, 2.3])

    def test_the_aggregator_alone_when_the_statistic_was_not_collected(self):
        data = self.data()
        data["statistics"] = []
        self.assertEqual([r["actual"] for r in releases(data)], [2.2])

    def test_another_day_is_another_release(self):
        data = self.data()
        data["calendar"][0]["start"] = "2030-01-10T06:00:00+00:00"
        self.assertEqual(len(releases(data)), 1)
        data["statistics"][0]["released_at"] = "2030-01-07T11:00:00+01:00"
        self.assertEqual(len(releases(data, period_start="2030-01-05T08:00:00+01:00")), 2)

    def test_the_consensus_must_precede_the_official_time(self):
        data, bundles = self.data(), [self.older(2.4, at="2030-01-09T10:30:00+01:00")]
        self.assertEqual(releases(data, previous_bundles=bundles)[0]["consensus"]["value"], 2.4)
        data["statistics"][0]["released_at"] = "2030-01-09T10:00:00+01:00"
        self.assertIsNone(releases(data, previous_bundles=bundles)[0]["consensus"])

    def test_the_earlier_vintage_of_an_older_bundle_is_the_first_published_previous(self):
        data, past = self.data(), older()
        past["statistics"] = [dict(data["statistics"][0], period="2029-11", actual=2.2, previous=2.0, vintage="2029-12-10",
                                   released_at="2029-12-10T11:00:00+01:00", document=past["documents"][0]["sha256"])]
        r = releases(data, previous_bundles=[past])[0]
        self.assertEqual((r["previous"], r["revised_previous"]), (2.2, 2.1))


class TestDates(unittest.TestCase):
    """Events (next three by importance then date) and agenda, from every calendar."""

    def titles(self, s):
        return [e["title"] for e in s["events"]], [a["title"] for a in s["agenda"]]

    def official(self, data, title, day, importance="medium"):
        data["calendar"].append({"title": title, "publisher": "Office statistique fictif", "date": day,
                                 "time_verified": False, "zone": "Zone euro", "importance": importance,
                                 "url": "https://example.org/cal/9", "document": document(data, "ESTAT-CAL")["sha256"],
                                 "extract": title, "collector": "eurostat_calendar"})
        return data

    def test_the_importance_table_decides(self):
        data = empty()
        item(data, "Baltic Dry Index", "2030-01-10T10:00:00+00:00")
        item(data, "Durable Goods *", "2030-01-10T13:30:00+00:00")
        item(data, "Non-Farm Payrolls *", "2030-01-11T13:30:00+00:00")
        item(data, "Fed Funds Tgt Rate", "2030-01-16T19:00:00+00:00")
        item(data, "CPI YY, NSA *", "2030-01-15T13:30:00+00:00")
        events, agenda = self.titles(run(data))
        self.assertEqual(events, ["États-Unis : créations d'emplois non agricoles", "États-Unis : inflation (CPI)",
                                  "États-Unis : décision de la Fed (taux des fonds fédéraux)"])
        self.assertEqual(agenda, ["États-Unis : commandes de biens durables"])

    def test_the_level_of_the_collector_else_that_of_the_table(self):
        data = item(empty(), "Durable Goods *", LATER[1], importance="high")
        self.assertEqual(run(data)["events"][0]["importance"], "high")
        data["calendar"][0]["importance"] = None
        self.assertEqual(run(data)["events"][0]["importance"], "medium")

    def test_a_rule_of_the_normalisation_wins(self):
        rules = [{"zone": "États-Unis", "match": "^durable goods", "label": "Biens durables", "importance": "high"}]
        data = item(empty(), "Durable Goods *", LATER[1], event_id=None)
        cfg = deep_merge(CFG, {"normalize": {"calendar": {"rules": rules}}})
        event = run(data, cfg=cfg)["events"][0]
        self.assertEqual((event["title"], event["importance"]), ("États-Unis : biens durables", "high"))

    def test_paris_time_and_sources(self):
        event = run(item(empty(), *LATER))["events"][0]
        self.assertEqual((event["date"], event["asof"], event["verified"], event["importance"], event["zone"]),
                         ("2030-01-10", "2030-01-10T14:30:00+01:00", True, "high", "États-Unis"))
        self.assertEqual(len(event["source_ids"]), 1)

    def test_one_line_per_publication(self):
        data = item(empty(), *LATER)
        for title in ("Unemployment Rate *", "Average Earnings MM *"):
            item(data, title, LATER[1])
        events, agenda = self.titles(run(data))
        self.assertEqual((events, agenda), (["États-Unis : créations d'emplois non agricoles ; taux de chômage"], []))

    def test_the_measures_of_one_figure_are_one_label(self):
        data = item(empty(), "CPI MM, SA *", LATER[1])
        item(data, "CPI YY, NSA *", LATER[1])
        item(data, "Core CPI YY, NSA *", LATER[1])
        self.assertEqual(self.titles(run(data))[0], ["États-Unis : inflation (CPI) ; inflation sous-jacente (CPI)"])

    def test_a_title_that_is_already_the_label_is_shown_the_same(self):
        data = item(empty(), "Inflation (CPI), variation annuelle", LATER[1], event_id="US-CPI-YOY|Dec", importance="high")
        self.assertEqual(self.titles(run(data))[0], ["États-Unis : inflation (CPI)"])

    def test_an_official_date_gets_the_time_of_the_aggregator_and_both_sources(self):
        data = self.official(empty(), "Flash estimate inflation euro area", "2030-01-14", "high")
        item(data, "HICP Flash YY *", "2030-01-14T10:00:00+00:00", "EU")
        item(data, "HICP-X F,E,A&T Flash YY *", "2030-01-14T10:00:00+00:00", "EU")
        s = run(data)
        self.assertEqual([(e["title"], e["asof"]) for e in s["events"]],
                         [("Zone euro : inflation (IPCH), estimation rapide", "2030-01-14T11:00:00+01:00")])
        self.assertEqual(len(s["events"][0]["source_ids"]), 2)
        self.assertEqual(s["agenda"], [])

    def test_official_titles_get_a_french_label(self):
        data = self.official(empty(), "Retail trade", "2030-01-14")
        self.official(data, "Unknown publication", "2030-01-15")
        self.assertEqual(self.titles(run(data))[0], ["Zone euro : ventes au détail", "Unknown publication"])

    def test_an_aggregator_without_a_label_says_its_zone(self):
        data = item(empty(), "Unknown index", LATER[1], importance="high")
        self.assertEqual(self.titles(run(data))[0], ["États-Unis : Unknown index"])
        self.assertEqual(self.titles(run(item(empty(), "Unknown index", LATER[1]))), ([], []))

    def test_the_official_calendars_keep_their_low_entries(self):
        self.assertIn("EXEMPLE FICTIF: Balance of payments", self.titles(run(bundle()))[1])

    def test_regions_that_are_not_followed(self):
        s = run(item(empty(), "CPI YY, NSA *", LATER[1], "NZ", importance="high"))
        self.assertEqual((s["events"], s["agenda"]), ([], []))
        self.assertIn("1 rendez-vous hors des zones suivies", stage(s, "normalize")["note"])

    def test_horizon(self):
        data = item(empty(), "CPI YY, NSA *", "2030-01-25T13:30:00+00:00")
        self.assertEqual(run(data)["events"], [])
        cfg = deep_merge(CFG, {"normalize": {"calendar": {"days": 20}}})
        self.assertEqual(len(run(data, cfg=cfg)["events"]), 1)

    def test_the_agenda_keeps_the_most_important(self):
        data = empty()
        for n in range(4):
            item(data, "Fed Funds Tgt Rate", "2030-01-1" + str(4 + n) + "T19:00:00+00:00")
        for n in range(5):
            item(data, "JOLTS Job Openings *", "2030-01-1" + str(1 + n) + "T15:00:00+00:00")
        agenda = run(data)["agenda"]
        self.assertEqual(len(agenda), 5)
        self.assertEqual([a["date"] for a in agenda], sorted(a["date"] for a in agenda))
        self.assertIn("high", [a["importance"] for a in agenda])

    def test_fewer_than_three_is_missing(self):
        s = run(item(empty(), *LATER))
        self.assertEqual(missing(s, "events"), [{"block": "events", "reason": "input_missing"}])

    def test_no_advice_wording(self):
        data = item(empty(), "Buy index", LATER[1], importance="high")
        item(data, "Unknown index", LATER[1], importance="high", label="À l'achat")
        s = run(data)
        self.assertEqual(s["events"], [])
        self.assertIsNone(find_advice(str(s["events"]) + str(s["agenda"])))

    def test_calendar_citations_are_weak(self):
        src = [i for i in run(item(empty(), *LATER))["sources"] if i["id"].startswith("YAHOO-CAL-")]
        self.assertEqual([i["published_precision"] for i in src], ["unknown"])

    def test_summer_time(self):
        data = item(empty(), "CPI YY, NSA *", "2030-04-02T12:30:00+00:00")
        data["edition"] = {"date": "2030-04-01", "asof": "2030-04-01T08:00:00+02:00", "timezone": "Europe/Paris"}
        self.assertEqual(run(data)["events"][0]["asof"], "2030-04-02T14:30:00+02:00")
        self.assertEqual(datetime.fromisoformat("2030-04-02T14:30:00+02:00").astimezone(PARIS).hour, 14)


class TestTable(unittest.TestCase):
    def test_the_rules_of_the_default_configuration(self):
        conf = load_config()["normalize"]["calendar"]
        for rule in conf["rules"]:
            self.assertIn(rule["zone"], set(conf["zones"].values()))
            self.assertTrue(rule["label"])
        titles = {"Flash estimate inflation euro area": "Inflation (IPCH), estimation rapide",
                  "Inflation (HICP)": "Inflation (IPCH), chiffre définitif", "Unemployment": "Taux de chômage",
                  "GDP main aggregates and employment": "PIB et emploi, chiffres révisés",
                  "Industrial producer prices, domestic market": "Prix à la production industrielle"}
        for title, label in titles.items():
            self.assertEqual(next(r["label"] for r in conf["rules"] if nc.matches(r, title)), label)

    def test_event_ids_name_their_indicator(self):
        for event_id, ident, expected in (("US-CPI-YOY|2029-12", "US-CPI-YOY", True), ("US-CPI-YOY", "US-CPI-YOY", True),
                                          ("US-CPI-YOY-2029-12", "US-CPI-YOY", True), ("US-RETAIL-CONTROL|Dec", "US-RETAIL", False),
                                          ("US-CPI-YOYX", "US-CPI-YOY", False), (None, "US-CPI-YOY", False)):
            self.assertEqual(nc._names(event_id, ident), expected, event_id)

    def test_the_event_id_wins_over_the_title(self):
        data = item(empty(), "Retail Sales MM *", LATER[1], event_id="US-RETAIL-CONTROL|Dec", previous=0.1)
        self.assertEqual(releases(data)[0]["indicator"], "Ventes au détail, groupe de contrôle")

    def test_an_invalid_table_is_refused(self):
        for rules in ([{"match": "(", "importance": "high"}], [{"match": "x", "importance": "forte"}], [{"importance": "high"}]):
            with self.assertRaisesRegex(ValueError, "normalize.calendar"):
                run(item(empty(), *LATER), cfg=deep_merge(CFG, {"normalize": {"calendar": {"rules": rules}}}))

    def test_without_any_table(self):
        s = run(item(empty(), *LATER, importance="high", event_id=None, label=None), cfg=base_config())
        self.assertEqual([e["title"] for e in s["events"]], ["États-Unis : Non-Farm Payrolls"])


if __name__ == "__main__":
    unittest.main()
