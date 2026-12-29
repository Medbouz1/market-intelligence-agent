"""Alerts: an edition that did not come out, a source that no longer moves, a computer left on battery before an edition."""
import http.client
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from market_intelligence import alerts, control
from market_intelligence.config import load_config
from market_intelligence.fmt import PARIS
from market_intelligence.run import folders_from
from market_intelligence.runstate import open_run

CFG = load_config()
STALE = "donnée périmée (stale) : dernière observation le {}, plus de 4 jours ouvrés avant l'édition"


def at(text):
    return datetime.fromisoformat(text).replace(tzinfo=PARIS)


class Ticks:
    """The stop event of the service, which lets the watcher look ``count`` times."""

    def __init__(self, count):
        self.left = count

    def wait(self, _seconds):
        self.left -= 1
        return self.left < 0


class AlertsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.folders = folders_from(CFG, self.root, {})
        self.reports = self.folders.reports
        self.reports.mkdir()

    def publish(self, day, *texts):
        (self.reports / "newsletter.json").write_text(json.dumps({"latest": {"date": day, "alerts": list(texts)}}), encoding="utf-8")

    def current(self, moment):
        return alerts.current(self.root, self.folders, CFG["control"], at(moment))

    def test_a_missing_edition_is_told_from_the_due_time_on_the_days_it_runs(self):
        late = ["Aucune newsletter du 11/01/2030 à 8h30. Vérifier que l'application Claude est ouverte."]
        self.assertEqual(self.current("2030-01-11T08:29"), [])
        self.assertEqual(self.current("2030-01-11T08:30"), late)
        self.publish("2030-01-10", "Source figée : Gilt")
        self.assertEqual(self.current("2030-01-11T08:30"), late + ["Source figée : Gilt"])
        self.publish("2030-01-11", "Source figée : Gilt")
        self.assertEqual(self.current("2030-01-11T09:00"), ["Source figée : Gilt"])
        self.publish("2030-01-10")
        self.assertEqual(self.current("2030-01-12T09:00"), [])                        # Saturday
        control.update(self.root, {"newsletter": {"enabled": False}}, at("2030-01-11T07:00"))
        self.assertEqual(self.current("2030-01-11T09:00"), [])

    def test_an_edition_being_written_is_not_missing(self):
        state, _ = open_run(self.folders.runs / "2030-01-11_0750", "2030-01-11_0750", lambda: at("2030-01-11T08:22"))
        self.assertEqual(self.current("2030-01-11T08:30"), [])
        self.assertEqual(len(self.current("2030-01-11T09:10")), 1)                    # it stopped on the way
        state.finish("failed")
        self.assertEqual(len(self.current("2030-01-11T08:31")), 1)

    def test_the_sources_that_no_longer_move_are_named_once_with_their_last_day(self):
        log = [{"status": "stale", "collector": "boe_gilts", "note": code + " : " + STALE.format(day)}
               for code, day in (("Gilt 2Y", "04/01/2030"), ("Gilt 10Y", "04/01/2030"), ("TTF", "05/01/2030"))]   # a holiday
        log += [{"status": "stale", "note": "Publié à 8h24, après l'heure d'arrêt : non utilisé"},   # a page of the research
                {"status": "stale", "collector": "yahoo", "note": "séances ^GSPC : 40 ligne(s)"},    # its line above has the day
                {"status": "ok", "collector": "boe_gilts", "note": "lu"}]
        report = {"schema_version": "0.6", "edition": {"date": "2030-01-11", "collection": {"log": log}}}
        self.assertEqual(alerts.frozen(report, CFG), ["Source figée : Gilt 2 ans, Gilt 10 ans, dernière observation le 04/01/2030."])
        self.assertEqual(alerts.frozen({"schema_version": "0.6", "edition": {}}, CFG), [])

    def shown(self, *moments, battery=False):
        said, clock = [], iter([at(m) for m in moments])
        alerts.watch(self.root, self.folders, CFG["control"], lambda: next(clock), Ticks(len(moments)), battery=lambda: battery,
                     show=said.append)
        return said

    def test_the_screen_says_each_thing_once(self):
        self.assertEqual(len(self.shown("2030-01-11T08:30", "2030-01-11T08:31", "2030-01-14T08:30")), 2)
        self.publish("2030-01-11", "Source figée : Gilt")
        self.assertEqual(self.shown("2030-01-11T08:30"), [])                          # frozen sources: no window

    def test_a_computer_on_battery_before_an_edition(self):
        self.publish("2030-01-10")
        night = ("2030-01-10T20:30", "2030-01-10T21:00", "2030-01-10T21:01", "2030-01-11T02:18")
        self.assertEqual(self.shown(*night, battery=True),
                         ["Le PC est sur batterie : le brancher, sinon la newsletter de 7h50 risque de manquer."])
        self.assertEqual(self.shown(*night), [])
        self.publish("2030-01-11")
        self.assertEqual(self.shown("2030-01-11T21:00", battery=True), [])            # Friday evening

    def test_the_outside_watchdog_is_told_or_the_reason_is_given(self):
        with mock.patch("urllib.request.urlopen") as opened:
            self.assertIsNone(alerts.ping("https://watch.example/x"))
        self.assertEqual(opened.call_args.args, ("https://watch.example/x",))
        for failure in (OSError("panne"), http.client.InvalidURL("espace"), http.client.BadStatusLine("?")):
            with mock.patch("urllib.request.urlopen", side_effect=failure):
                self.assertIn("non prévenue", alerts.ping("https://watch.example/x"))
        self.assertIn("non prévenue", alerts.ping("pas une adresse"))

    def test_an_unreadable_file_does_not_stop_the_watch(self):
        (self.reports / "newsletter.json").write_text("{", encoding="utf-8")
        self.assertEqual(self.shown("2030-01-11T08:30", "2030-01-11T08:31"), [])


if __name__ == "__main__":
    unittest.main()
