"""Alerts: an edition that did not come out, a source that no longer moves, a computer left on battery before an edition;
and the connected model that writes the edition when the Claude session does not."""
import http.client
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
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


def looks(first, last):
    """The moments at which the service looks, one per minute."""
    return [at(first) + timedelta(minutes=n) for n in range(int((at(last) - at(first)).total_seconds() // 60) + 1)]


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

    def publish(self, day, *texts, highlights=("Hausse des taux.",)):
        (self.reports / "newsletter.json").write_text(json.dumps({"latest": {"date": day, "alerts": list(texts), "highlights": highlights}}),
                                                      encoding="utf-8")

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

    def shown(self, moments, battery=False):
        said, clock = [], iter(moments)
        alerts.watch(self.root, self.folders, CFG["control"], lambda: next(clock), Ticks(len(moments)), battery=lambda: battery,
                     show=said.append)
        return said

    def test_the_screen_says_each_thing_once(self):
        friday, monday = looks("2030-01-11T08:10", "2030-01-11T08:40"), looks("2030-01-14T08:10", "2030-01-14T08:40")
        self.assertEqual([text[:41] for text in self.shown(friday + monday)],
                         ["Aucune newsletter du 11/01/2030 à 8h30. V", "Aucune newsletter du 14/01/2030 à 8h30. V"])
        self.publish("2030-01-11", "Source figée : Gilt")
        self.assertEqual(self.shown(friday), [])                                      # frozen sources: no window

    def test_a_computer_just_switched_on_leaves_the_session_the_time_to_start(self):
        self.assertEqual(self.shown([at("2030-01-11T07:00")] + looks("2030-01-11T09:20", "2030-01-11T09:29")), [])
        self.assertEqual(len(self.shown(looks("2030-01-11T09:20", "2030-01-11T09:40"))), 1)

    def test_a_computer_on_battery_before_an_edition(self):
        self.publish("2030-01-10")
        night = [at(m) for m in ("2030-01-10T20:30", "2030-01-10T21:00", "2030-01-10T21:01", "2030-01-11T02:18")]
        self.assertEqual(self.shown(night, battery=True),
                         ["Le PC est sur batterie : le brancher, sinon la newsletter de 7h50 risque de manquer."])
        self.assertEqual(self.shown(night), [])
        self.publish("2030-01-11")
        self.assertEqual(self.shown([at("2030-01-11T21:00")], battery=True), [])      # Friday evening

    def test_the_outside_watchdog_is_told_or_the_reason_is_given(self):
        with mock.patch("urllib.request.urlopen") as opened:
            self.assertIsNone(alerts.ping("https://watch.example/x"))
        self.assertEqual(opened.call_args.args, ("https://watch.example/x",))
        for failure in (OSError("panne"), http.client.InvalidURL("espace"), http.client.BadStatusLine("?")):
            with mock.patch("urllib.request.urlopen", side_effect=failure):
                self.assertIn("non prévenue", alerts.ping("https://watch.example/x"))
        self.assertIn("non prévenue", alerts.ping("pas une adresse"))

    # --- the connected model ---------------------------------------------------------------------------------

    def connect(self, main=False, **table):
        (control.folder(self.root) / "ai.json").write_text(json.dumps({"provider": "gemini", "model": "m", "main": main, "budget": {}, "table": {
            "adapter": "replay", "enabled": True} | table}), encoding="utf-8")

    def relay(self, moments, codes=(0,), online=lambda moment: True, called=True, highlights=("Hausse des taux.",), battery=False):
        """(when the edition was asked for without the session, what the screen said); ``called``: the backup was needed."""
        asked, said, left, clock = [], [], list(codes), iter(moments)

        def now():
            self.moment = next(clock)
            return self.moment

        def write(root, conf, day):
            self.assertEqual(day, self.moment.date())
            asked.append(self.moment.strftime("%H:%M"))
            code = left.pop(0)
            if isinstance(code, Exception):
                raise code
            if code == 0:
                self.publish(day.isoformat(), highlights=highlights)
            return code, called
        alerts.watch(self.root, self.folders, CFG["control"], now, Ticks(len(moments)), battery=lambda: battery, show=said.append,
                     write=write, online=lambda: online(self.moment))
        return asked, said

    def test_the_backup_writes_the_edition_that_the_session_never_began(self):
        self.connect()
        self.assertEqual(self.relay(looks("2030-01-11T07:30", "2030-01-11T08:40")),
                         (["08:00"], ["La session Claude n'a pas écrit la newsletter : gemini:m a pris le relais, elle est sortie."]))

    def test_a_session_at_work_keeps_the_edition_as_long_as_it_moves(self):
        self.connect()
        clock = [at("2030-01-11T07:51")]
        state, _ = open_run(self.folders.runs / "2030-01-11_0750", "2030-01-11_0750", lambda: clock[0])
        state.start("extract")
        clock[0] = at("2030-01-11T07:53")
        state.end("extract", "waiting")
        self.assertEqual(self.relay(looks("2030-01-11T07:30", "2030-01-11T08:12"))[0], [])
        clock[0] = at("2030-01-11T08:06")
        state.start("write")
        self.assertEqual(self.relay(looks("2030-01-11T07:30", "2030-01-11T08:40"))[0], ["08:26"])
        self.publish("2030-01-10")
        answer = state.folder / "ai" / "answers" / "write_edition.json"
        answer.parent.mkdir(parents=True)
        answer.write_text("{}", encoding="utf-8")
        os.utime(answer, (at("2030-01-11T08:20").timestamp(),) * 2)                   # it has just answered: it comes back at once
        self.assertEqual(self.relay(looks("2030-01-11T07:30", "2030-01-11T08:50"))[0], ["08:40"])

    def test_an_edition_that_failed_is_begun_again_without_waiting_for_the_session(self):
        self.connect()
        state, _ = open_run(self.folders.runs / "2030-01-11_0750", "2030-01-11_0750", lambda: at("2030-01-11T07:55"))
        state.finish("failed")
        self.assertEqual(self.relay(looks("2030-01-11T07:30", "2030-01-11T08:40"))[0], ["08:00"])

    def test_a_computer_that_wakes_up_lets_the_session_start_first(self):
        self.connect()
        self.assertEqual(self.relay([at("2030-01-11T07:30")] + looks("2030-01-11T09:20", "2030-01-11T09:50"))[0], ["09:30"])

    def test_a_main_model_begins_at_the_hour_and_says_nothing(self):
        self.connect(main=True)
        self.assertEqual(self.relay(looks("2030-01-11T07:30", "2030-01-11T08:40"), called=False), (["07:51"], []))
        self.publish("2030-01-10")
        self.assertEqual(self.relay([at("2030-01-11T07:30")] + looks("2030-01-11T09:20", "2030-01-11T09:50"), called=False)[0], ["09:21"])

    def test_an_edition_without_its_texts_is_told(self):
        text = "La newsletter est sortie sans tous ses textes : vérifier la clé, le crédit et le plafond de gemini:m. Journal : control/newsletter.log."
        for main in (True, False):
            self.connect(main=main)
            self.publish("2030-01-10")
            self.assertEqual(self.relay(looks("2030-01-11T07:30", "2030-01-11T08:40"), called=not main, highlights=())[1], [text])

    def test_a_backup_that_was_not_needed_takes_no_credit(self):
        self.connect()                                                                # the session had answered everything
        self.assertEqual(self.relay(looks("2030-01-11T07:30", "2030-01-11T08:40"), called=False, highlights=()), (["08:00"], []))

    def test_nobody_is_asked_when_no_edition_is_awaited(self):
        morning = looks("2030-01-11T07:30", "2030-01-11T09:00")
        self.assertEqual(self.relay(morning)[0], [])                                  # no model connected
        self.connect()
        self.assertEqual(self.relay(looks("2030-01-12T07:30", "2030-01-12T09:00"))[0], [])      # Saturday
        self.assertEqual(self.relay(morning, online=lambda moment: moment < at("2030-01-11T08:00"))[0], [])
        self.publish("2030-01-11")
        self.assertEqual(self.relay(morning)[0], [])
        self.publish("2030-01-10")
        control.update(self.root, {"newsletter": {"enabled": False}}, at("2030-01-11T07:00"))
        self.assertEqual(self.relay(morning)[0], [])

    def test_the_edition_waits_for_the_internet(self):
        self.connect()
        self.assertEqual(self.relay(looks("2030-01-11T07:30", "2030-01-11T08:40"), online=lambda moment: moment.minute == 12)[0], ["08:12"])

    def test_a_model_that_fails_is_asked_once_and_another_run_in_progress_is_no_failure(self):
        self.connect()
        asked, said = self.relay(looks("2030-01-11T07:30", "2030-01-11T10:00"), codes=[3, 1])
        self.assertEqual(asked, ["08:00", "08:01"])
        self.assertEqual(said, ["La newsletter n'a pas pu être écrite : code 1. Journal : control/newsletter.log."])
        self.assertEqual(self.current("2030-01-11T08:30"),
                         ["Aucune newsletter du 11/01/2030 à 8h30. Vérifier Internet et le journal control/newsletter.log."])

    def test_a_backup_that_gives_nothing_leaves_the_edition_waiting_and_says_what_to_check(self):
        self.connect()
        self.assertEqual(self.relay(looks("2030-01-11T07:30", "2030-01-11T10:00"), codes=[10]),
                         (["08:00"], ["La newsletter n'est pas sortie : ni la session Claude ni gemini:m n'ont répondu. Vérifier l'application "
                                      "Claude, puis la clé, le crédit et le plafond de gemini:m. Journal : control/newsletter.log."]))

    def test_a_run_that_cannot_start_is_told_once_and_the_other_alerts_go_on(self):
        self.connect()
        moments = looks("2030-01-10T07:30", "2030-01-10T08:40") + [at("2030-01-10T21:00")]
        asked, said = self.relay(moments, codes=[ValueError("control/local.json illisible")], battery=True)
        self.assertEqual((asked, said[1]), (["08:00"], "La newsletter n'a pas pu être écrite : control/local.json illisible. "
                                                        "Journal : control/newsletter.log."))
        self.assertEqual([text[:22] for text in said], ["Le PC est sur batterie", "La newsletter n'a pas ", "Le PC est sur batterie"])

    def test_a_model_that_cannot_answer_is_not_asked_and_the_alert_says_why(self):
        self.connect(api_key_env="CLE_ABSENTE")
        asked, said = self.relay(looks("2030-01-11T07:30", "2030-01-11T08:40"))
        self.assertEqual((asked, len(said)), ([], 1))
        self.assertIn("Vérifier que l'application Claude est ouverte. IA de secours inutilisable : ", said[0])
        self.assertIn("CLE_ABSENTE", said[0])
        self.connect(main=True, api_key_env="CLE_ABSENTE")
        said = self.relay(looks("2030-01-11T07:30", "2030-01-11T08:40"))[1]
        self.assertIn("8h30. IA branchée inutilisable : ", said[0])

    def test_an_unreadable_file_does_not_stop_the_watch(self):
        (self.reports / "newsletter.json").write_text("{", encoding="utf-8")
        self.assertEqual(self.shown(looks("2030-01-11T08:10", "2030-01-11T08:31")), [])


if __name__ == "__main__":
    unittest.main()
