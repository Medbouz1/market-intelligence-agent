"""collect.bundle: every blocking rule of docs/DATA_CONTRACT.md §3, saving and loading. No network."""
import copy
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from market_intelligence.collect.bundle import load_bundle, plain, save_bundle, validate_bundle
from market_intelligence.collect.run import collect
from market_intelligence.collect.store import RawStore
from market_intelligence.config import load_config

from tests.test_collect_run import FakeNetwork

ASOF = datetime.fromisoformat("2026-12-02T08:00:00+01:00")
NOW = datetime.fromisoformat("2026-12-02T08:00:30+01:00")


class ValidateTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.store = RawStore(self.folder / "raw")
        self.cfg = load_config()
        self.cfg["instruments"]["extended_v4"] = {}
        self.bundle = collect("2026-12-02", ASOF, self.cfg, self.store, now=NOW, fetcher=FakeNetwork())

    def refuse(self, word, change):
        bundle = copy.deepcopy(self.bundle)
        change(bundle)
        with self.subTest(word), self.assertRaisesRegex(ValueError, word):
            validate_bundle(bundle, self.store, self.cfg)

    def test_shape(self):
        self.refuse("Version de bundle inconnue", lambda b: b.update(bundle_version="2"))
        self.refuse("liste headlines", lambda b: b.pop("headlines"))
        self.refuse("liste series", lambda b: b.update(series={}))
        self.refuse("bloc run", lambda b: b.pop("run"))
        self.refuse("identifiant", lambda b: b.update(bundle_id="2026-12-02_0900_00000000"))
        self.refuse("date d'édition", lambda b: b["edition"].update(date="2026-12-03"))
        self.refuse("Europe/Paris", lambda b: b["edition"].update(timezone="UTC"))
        with self.assertRaises(ValueError):
            validate_bundle([], self.store, self.cfg)

    def test_a_bundle_without_series_is_accepted(self):
        bundle = copy.deepcopy(self.bundle)
        del bundle["series"]
        validate_bundle(bundle, self.store, self.cfg)

    def test_run_window(self):
        self.refuse("avant l'heure d'arrêt", lambda b: b["run"].update(started_at="2026-12-02T07:59:00+01:00"))
        self.refuse("incohérente", lambda b: b["run"].update(ended_at="2026-12-02T08:00:00+01:00"))
        self.refuse("hors de la fenêtre",
                    lambda b: b["documents"][0].update(retrieved_at="2026-12-02T09:00:00+01:00"))
        self.refuse("config_hash", lambda b: b["run"].update(config_hash=""))

    def test_documents(self):
        self.refuse("absent du magasin", lambda b: b["documents"][0].update(sha256="0" * 64))
        self.refuse("Document en double", lambda b: b["documents"].append(dict(b["documents"][0])))
        self.refuse("type", lambda b: b["documents"][0].update(kind="blog"))
        self.refuse("HTTPS", lambda b: b["documents"][0].update(url="http://home.treasury.gov/x"))
        self.refuse("champ publisher", lambda b: b["documents"][0].update(publisher=""))
        self.refuse("published_precision", lambda b: b["documents"][0].update(published_precision="guess"))
        self.refuse("précision inconnue", lambda b: b["documents"][0].update(published_precision="unknown"))
        self.refuse("avant sa publication",
                    lambda b: b["documents"][0].update(published_at="2026-12-02T09:00:00+01:00"))
        self.refuse("collecteur inconnu", lambda b: b["documents"][0].update(collector="x"))

    def test_altered_raw_document(self):
        sha = self.bundle["documents"][0]["sha256"]
        next((self.folder / "raw" / sha[:2]).glob(sha + ".xml")).write_bytes(b"x")
        self.refuse("altéré", lambda b: None)

    def test_observations(self):
        def first(**kw):
            return lambda b: b["observations"][0].update(**kw)
        self.refuse("absent de la configuration", first(instrument="JGB 10Y"))
        self.refuse("non numérique", first(value="1.0907"))
        self.refuse("unité", first(unit="pb"))
        self.refuse("data_type", first(data_type="quote"))
        self.refuse("contract.month", first(data_type="settlement"))
        self.refuse("asof_precision", first(asof_precision="vague"))
        self.refuse("document absent", first(document="0" * 64))
        self.refuse("extrait absent", first(extract=" "))
        self.refuse("extrait introuvable", first(extract="1.0907 selon un site"))
        self.refuse("valeur introuvable", first(value=1.5))
        self.refuse("valeur introuvable", first(value=-self.bundle["observations"][0]["value"]))
        self.refuse("non marqué", first(observed_at="2026-12-02T08:00:10+01:00"))
        self.refuse("non marqué", first(published_at="2026-12-03", published_precision="date"))
        self.refuse("Fuseau horaire", first(observed_at="2026-12-01"))
        self.refuse("en double", lambda b: b["observations"].append(dict(b["observations"][0])))
        self.refuse("booléen", first(after_cutoff="oui"))

    def test_publication_of_an_observation_is_optional(self):
        bundle = copy.deepcopy(self.bundle)
        for key in ("published_at", "published_precision"):
            del bundle["observations"][0][key]
        validate_bundle(bundle, self.store, self.cfg)

    def test_marked_observation_after_the_cutoff_is_accepted(self):
        bundle = copy.deepcopy(self.bundle)
        bundle["observations"][0].update(observed_at="2026-12-02T14:10:00+01:00", after_cutoff=True)
        validate_bundle(bundle, self.store, self.cfg)

    def test_collector_and_log(self):
        self.refuse("statut inconnu", lambda b: b["collectors"][0].update(status="parfait"))
        self.refuse("en double", lambda b: b["collectors"].append(dict(b["collectors"][0])))
        self.refuse("statut inconnu", lambda b: b["log"][0].update(status="parfait"))
        self.refuse("URL HTTPS", lambda b: b["log"][0].update(url="ftp://x"))
        self.refuse("recommandation interdite", lambda b: b["log"][0].update(note="acheter le titre"))

    def test_headlines(self):
        def first(**kw):
            return lambda b: next(h for h in b["headlines"] if not h.get("after_cutoff")).update(**kw)
        self.refuse("titre introuvable", first(title="Invented title"))
        self.refuse("extrait introuvable", first(extract="<item>Invented title</item>"))
        self.refuse("HTTPS", first(url="http://example.org"))
        self.refuse("langue", first(lang=""))
        self.refuse("non marqué", first(published_at="2026-12-02T08:30:00+01:00"))
        self.refuse("document absent", first(document="0" * 64))

    def test_calendar(self):
        def first(**kw):
            return lambda b: b["calendar"][0].update(**kw)
        self.refuse("titre introuvable", first(title="Invented event"))
        self.refuse("date introuvable", first(date="2026-12-05"))
        self.refuse("date invalide", first(date="2026-13-05"))
        self.refuse("l'une des deux", first(start="2026-12-02T11:00:00+01:00"))
        self.refuse("time_verified", first(time_verified=True))
        self.refuse("importance", first(importance="énorme"))
        self.refuse("zone", first(zone=""))
        self.refuse("extrait introuvable", first(extract="SUMMARY:x"))

    def test_statistics(self):
        def first(**kw):
            return lambda b: b["statistics"][0].update(**kw)
        self.refuse("valeur introuvable", first(actual=9.9))
        self.refuse("valeur introuvable", first(previous=9.9))
        self.refuse("période introuvable", first(period="2026-12"))
        self.refuse("non numérique", first(actual=None))
        self.refuse("postérieure au millésime", first(released_at="2026-12-01T12:00:00+01:00"))
        self.refuse("non marqué", first(vintage="2026-12-02T11:00:00+01:00"))
        self.refuse("décimales", first(decimals="1"))
        self.refuse("champ unit", first(unit=""))
        self.refuse("en double", lambda b: b["statistics"].append(dict(b["statistics"][0])))

    def series(self, **kw):
        sha = self.store.put(b"date;close\n2026-12-01;5.5\n", {"url": "https://example.org", "content_type": ""}, "csv")
        bundle = copy.deepcopy(self.bundle)
        bundle["documents"].append(dict(bundle["documents"][0], sha256=sha, kind="aggregator", published_at=None,
                                        published_precision="unknown"))
        entry = {"instrument": "S&P 500", "ticker": "^X", "kind": "ohlcv", "data_type": "close", "document": sha,
                 "collector": bundle["collectors"][0]["id"]}
        bundle["series"].append(entry | kw)
        return bundle

    def test_series(self):
        for kw in ({}, {"instrument": None}, {"kind": "panel", "field": "volume", "data_type": None}):
            validate_bundle(self.series(**kw), self.store, self.cfg)
        for word, kw in (("document absent", {"document": "0" * 64}), ("absent de la configuration", {"instrument": "X"}),
                         ("nature de la série", {"kind": "table"}), ("type de donnée", {"data_type": "quote"}),
                         ("lignes", {"rows": []}), ("collecteur inconnu", {"collector": "x"})):
            with self.subTest(word), self.assertRaisesRegex(ValueError, word):
                validate_bundle(self.series(**kw), self.store, self.cfg)

    def cross(self, **kw):
        """Bundle with a cross-check of UST 10Y resting on another archived document."""
        body = b"<rate date=\"2026-12-01\">5.06</rate>"
        sha = self.store.put(body, {"url": "https://example.org", "content_type": "text/xml"}, "xml")
        bundle = copy.deepcopy(self.bundle)
        bundle["documents"].append(dict(bundle["documents"][0], sha256=sha, source_id="FED-H15",
                                        url="https://example.org/h15"))
        check = {"name": "cross_source", "instrument": "UST 10Y", "source_id": "FED-H15", "document": sha,
                 "value": 5.06, "asof": "2026-12-01T16:15:00-05:00", "agrees": True, "note": None}
        check.update(kw)
        bundle["checks"].append(check)
        return bundle

    def test_cross_checks(self):
        validate_bundle(self.cross(), self.store, self.cfg)
        for word, kw in (("valeur \\(value\\) absente", {"value": None}), ("introuvable", {"value": 5.07}),
                         ("source_id", {"source_id": "X"}), ("agrees", {"agrees": False}),
                         ("même jour", {"asof": "2026-11-26T16:15:00-05:00"}),
                         ("même jour", {"instrument": "Gold"}), ("même jour", {"data_type": "close"}),
                         ("document absent", {"document": "0" * 64}),
                         ("après l'heure d'arrêt", {"asof": "2026-12-02T16:15:00+01:00"})):
            with self.subTest(word, **kw), self.assertRaisesRegex(ValueError, word):
                validate_bundle(self.cross(**kw), self.store, self.cfg)

    def test_save_and_load(self):
        path = self.folder / "out" / "bundle.json"
        save_bundle(self.bundle, path)
        self.assertEqual(load_bundle(path), self.bundle)
        path.write_text(json.dumps(dict(self.bundle, bundle_version="9")), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Version"):
            load_bundle(path)
        path.write_text("{", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "illisible"):
            load_bundle(path)

    def test_plain(self):
        self.assertEqual(plain("<![CDATA[A &amp; B]]>  c\r\n  d\\, e"), "A & B c d, e")


if __name__ == "__main__":
    unittest.main()
