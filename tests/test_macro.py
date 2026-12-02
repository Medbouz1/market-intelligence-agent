"""Macro releases of schema 0.3 (§2.4). Every figure, source, title and indicator here is fictitious."""
import copy
import os
import unittest
from unittest import mock

from market_intelligence import config, macro
from market_intelligence.config import load_config
from market_intelligence.engine import parse_time, validate
from market_intelligence.fmt import MINUS, NB

from tests.helpers import DEMO_V3

CUTOFF = parse_time("2026-11-16T08:00:00+01:00")
CFG = None


def setUpModule():
    global CFG
    with mock.patch.dict(os.environ):
        os.environ.pop(config.ENV_VAR, None)
        CFG = load_config()


def src(sid, kind):
    return {"id": sid, "kind": kind, "title": "Organisme fictif - " + sid,
            "url": "https://" + sid.lower() + ".example.org/page"}


SOURCES = {s["id"]: s for s in (src("OFF", "official"), src("PRESS", "press"),
                                src("AGG", "aggregator"), src("CAL", "calendar"))}

NAN, INF = float("nan"), float("inf")


def sources_with(sid, **fields):
    """SOURCES with the source ``sid`` completed (or overridden) by ``fields``."""
    out = copy.deepcopy(SOURCES)
    out[sid] = dict(out.get(sid) or src(sid, "press"), **fields)
    return out


def published(**extra):
    """A fictitious published release that passes every rule without a warning."""
    item = {"id": "FX-CPI-2026-10", "indicator": "Inflation fictive (IPC)", "zone": "Zone fictive",
            "period": "2026-10", "status": "published", "released_at": "2026-11-14T11:00:00+01:00",
            "scheduled_at": None, "source_id": "OFF", "unit": "%", "decimals": 1,
            "actual": 4.1, "previous": 4.0, "revised_previous": None,
            "consensus": {"value": 4.2, "source_id": "PRESS", "asof": "2026-11-13T18:00:00+01:00",
                          "range": [4.0, 4.3]},
            "higher_means": "EXEMPLE FICTIF : plus d'inflation, pression sur la banque centrale fictive",
            "importance": "high", "why_it_matters": "EXEMPLE FICTIF : dernière donnée avant la réunion",
            "sensitive_assets": ["Obligation fictive 2 ans", "Devise fictive"],
            "priced_in": {"text": "EXEMPLE FICTIF : une baisse de taux est attendue", "source_ids": ["PRESS"]},
            "reaction": {"text": "EXEMPLE FICTIF : le taux 2 ans fictif recule", "source_ids": ["AGG"],
                         "window": "11h00-11h30"},
            "interpretation": {"kind": "interpretation", "text": "EXEMPLE FICTIF : lecture attribuée",
                               "source_ids": ["PRESS"]}}
    item.update(extra)
    return item


def upcoming(**extra):
    """A fictitious upcoming release with a consensus and no realised value."""
    item = {"id": "FX-JOBS-2026-11", "indicator": "Emploi fictif", "zone": "Pays fictif", "period": "2026-11",
            "status": "upcoming", "released_at": None, "scheduled_at": "2026-11-20T14:30:00+01:00",
            "source_id": "CAL", "unit": "k", "decimals": 0, "actual": None, "previous": 150,
            "consensus": {"value": 180, "source_id": "PRESS", "asof": "2026-11-15T20:00:00+01:00"},
            "importance": "medium"}
    item.update(extra)
    return item


def consensus(**extra):
    value = copy.deepcopy(published()["consensus"])
    value.update(extra)
    return value


class TestConstants(unittest.TestCase):
    def test_vocabularies(self):
        self.assertEqual(macro.RELEASE_STATUS, {"published", "upcoming"})
        self.assertEqual(macro.IMPORTANCE, {"high", "medium", "low"})
        self.assertEqual(macro.INTERPRETATION_KINDS, {"interpretation", "hypothesis"})

    def test_surprise_principle_is_documented(self):
        self.assertIn("une amélioration par rapport au précédent n'est pas une surprise", macro.__doc__)
        self.assertIn("seule compte l'attente du marché", macro.__doc__)


class CheckCase(unittest.TestCase):
    def run_check(self, *releases, sources=SOURCES):
        return macro.check_releases({"releases": list(releases)}, sources, CUTOFF, CFG)

    def assertBlocked(self, release, pattern, sources=SOURCES):
        with self.assertRaisesRegex(ValueError, pattern):
            self.run_check(release, sources=sources)

    def assertWarns(self, release, fragment, sources=SOURCES):
        warnings = self.run_check(release, sources=sources)
        self.assertEqual(len(warnings), 1, warnings)
        self.assertIn(fragment, warnings[0])
        self.assertIn(release["id"], warnings[0])


class TestCheckBlock(CheckCase):
    def test_absent_or_empty_block(self):
        for data in ({}, {"releases": None}, {"releases": []}):
            self.assertEqual(macro.check_releases(data, SOURCES, CUTOFF, CFG), [])

    def test_valid_releases_have_no_warning(self):
        self.assertEqual(self.run_check(published(), upcoming()), [])

    def test_block_must_be_a_list(self):
        with self.assertRaisesRegex(ValueError, r"^Publications macro \(releases\) : liste attendue$"):
            macro.check_releases({"releases": published()}, SOURCES, CUTOFF, CFG)

    def test_entry_must_be_an_object(self):
        with self.assertRaisesRegex(ValueError, "entrée 2 : objet attendu"):
            macro.check_releases({"releases": [published(), "texte"]}, SOURCES, CUTOFF, CFG)

    def test_id_required(self):
        for value in (None, "", "  ", 12):
            with self.subTest(value=value):
                self.assertBlocked(published(id=value), "entrée 1 : identifiant .id. absent")

    def test_id_unique(self):
        with self.assertRaisesRegex(ValueError, "identifiant en double : FX-CPI-2026-10"):
            self.run_check(published(), upcoming(id="FX-CPI-2026-10"))

    def test_required_texts(self):
        for field in ("indicator", "zone", "period", "unit"):
            for value in (None, "", " "):
                with self.subTest(field=field, value=value):
                    self.assertBlocked(published(**{field: value}), "FX-CPI-2026-10 : champ " + field + " vide")

    def test_decimals(self):
        release = published()
        del release["decimals"]
        self.assertEqual(self.run_check(release), [])
        self.assertEqual(self.run_check(published(decimals=None)), [])
        self.assertEqual(self.run_check(published(decimals=4)), [])
        self.assertEqual(self.run_check(upcoming(decimals=0)), [])
        for value in (-1, 5, 1.0, True, "1"):
            with self.subTest(value=value):
                self.assertBlocked(published(decimals=value), "decimals doit être un entier de 0 à 4")

    def test_status(self):
        for value in (None, "released", "PUBLISHED"):
            with self.subTest(value=value):
                self.assertBlocked(published(status=value), "statut inconnu")

    def test_importance(self):
        release = published()
        del release["importance"]
        self.assertBlocked(release, "importance doit valoir high, medium ou low")
        self.assertBlocked(published(importance="critique"), "importance doit valoir high, medium ou low")
        for value in ("high", "medium", "low"):
            self.assertEqual(self.run_check(published(importance=value)), [])

    def test_sensitive_assets(self):
        release = published()
        del release["sensitive_assets"]
        self.assertEqual(self.run_check(release), [])
        for value in ("Obligation fictive", [""], [12]):
            with self.subTest(value=value):
                self.assertBlocked(published(sensitive_assets=value), "sensitive_assets")

    def test_written_labels_must_be_texts(self):
        # A list or an object would carry its wording past the advice guard straight to the view.
        for field, value in (("why_it_matters", ["EXEMPLE FICTIF : acheter le Bund fictif"]),
                             ("higher_means", {"t": "EXEMPLE FICTIF : vendre"}),
                             ("why_it_matters", 12), ("higher_means", True)):
            with self.subTest(field=field, value=value):
                self.assertBlocked(published(**{field: value}), "FX-CPI-2026-10 : " + field + " : texte attendu")
        self.assertEqual(self.run_check(published(why_it_matters=None, higher_means=None)), [])


class TestFiniteNumbers(CheckCase):
    """json.loads accepts NaN and Infinity: a non-finite number is not a value."""

    def test_actual(self):
        for value in (NAN, INF, -INF):
            with self.subTest(value=value):
                self.assertBlocked(published(actual=value), "valeur réalisée .actual. numérique obligatoire")

    def test_previous_and_revision(self):
        for field in ("previous", "revised_previous"):
            for value in (NAN, INF, -INF):
                with self.subTest(field=field, value=value):
                    self.assertBlocked(published(**{field: value}), field + " non numérique")
        self.assertBlocked(upcoming(previous=NAN), "previous non numérique")

    def test_consensus_value(self):
        for value in (NAN, INF, -INF):
            with self.subTest(value=value):
                self.assertBlocked(published(consensus=consensus(value=value, range=None)),
                                   "consensus : valeur numérique")
                self.assertBlocked(upcoming(consensus={"value": value, "source_id": "PRESS"}),
                                   "consensus : valeur numérique")

    def test_range(self):
        for bounds in ([NAN, 4.3], [4.0, NAN], [-INF, 4.3], [4.0, INF]):
            with self.subTest(bounds=bounds):
                self.assertBlocked(published(consensus=consensus(range=bounds)), "consensus : fourchette")


class TestPrecision(CheckCase):
    """A value with more decimals than shown is rounded on display and in the computed differences."""

    def test_more_precise_value_warns(self):
        cases = {"actual": published(actual=4.15),
                 "previous": published(previous=4.05),
                 "revised_previous": published(revised_previous=3.95),
                 "consensus.value": published(consensus=consensus(value=4.15)),
                 "consensus.range": published(consensus=consensus(range=[4.0, 4.25]))}
        for field, release in cases.items():
            with self.subTest(field=field):
                self.assertWarns(release, field + " : valeur plus précise que decimals")

    def test_value_at_the_shown_precision_does_not_warn(self):
        self.assertEqual(self.run_check(published(actual=4.15, decimals=2)), [])
        self.assertEqual(self.run_check(upcoming(previous=150.0)), [])     # decimals 0: 150.0 shows 150
        self.assertEqual(self.run_check(published(actual=4.1, previous=4.0, decimals=3)), [])


class TestPublished(CheckCase):
    def test_actual_numeric(self):
        for value in (None, "4,1", True):
            with self.subTest(value=value):
                self.assertBlocked(published(actual=value), "valeur réalisée .actual. numérique obligatoire")

    def test_released_at_required_and_timed(self):
        for value in (None, "", "14/11/2026", "2026-11-14T11:00:00"):
            with self.subTest(value=value):
                self.assertBlocked(published(released_at=value), "released_at")

    def test_released_after_cutoff_blocks(self):
        self.assertBlocked(published(released_at="2026-11-16T08:01:00+01:00"),
                           "FX-CPI-2026-10 : publication postérieure au cutoff")
        self.assertEqual(self.run_check(published(released_at="2026-11-16T07:00:00+00:00")), [])

    def test_actual_source_known(self):
        for value in (None, "ABSENT"):
            with self.subTest(value=value):
                self.assertBlocked(published(source_id=value), "source de la valeur réalisée inconnue")

    def test_unofficial_actual_warns(self):
        self.assertWarns(published(source_id="PRESS"), "valeur réalisée non officielle")

    def test_actual_source_read_in_summary_blocks(self):
        self.assertBlocked(published(), "FX-CPI-2026-10 : source OFF lue en résumé : relire le texte brut",
                           sources=sources_with("OFF", read_mode="summary"))
        for mode in ("verbatim", "browser", None):
            with self.subTest(mode=mode):
                self.assertEqual(self.run_check(published(), sources=sources_with("OFF", read_mode=mode)), [])

    def test_previous_missing_warns(self):
        self.assertWarns(published(previous=None), "valeur précédente absente")
        release = published()
        del release["previous"]
        self.assertWarns(release, "valeur précédente absente")

    def test_previous_and_revision_numeric(self):
        self.assertBlocked(published(previous="4,0"), "previous non numérique")
        self.assertBlocked(published(revised_previous=True), "revised_previous non numérique")
        self.assertEqual(self.run_check(published(revised_previous=3.9)), [])


class TestUpcoming(CheckCase):
    def test_actual_must_be_null(self):
        self.assertBlocked(upcoming(actual=175), "FX-JOBS-2026-11 : publication à venir avec une valeur réalisée")

    def test_scheduled_at_optional_but_timed(self):
        self.assertEqual(self.run_check(upcoming(scheduled_at=None)), [])
        release = upcoming()
        del release["scheduled_at"]
        del release["source_id"]
        self.assertEqual(self.run_check(release), [])
        for value in ("20/11", "2026-11-20T14:30:00"):
            with self.subTest(value=value):
                self.assertBlocked(upcoming(scheduled_at=value), "scheduled_at")

    def test_known_source_when_given(self):
        self.assertBlocked(upcoming(source_id="ABSENT"), "source inconnue .ABSENT.")

    def test_no_previous_does_not_warn(self):
        self.assertEqual(self.run_check(upcoming(previous=None)), [])

    def test_consensus_optional(self):
        self.assertEqual(self.run_check(upcoming(consensus=None)), [])

    def test_consensus_dated_after_cutoff_warns(self):
        release = upcoming(consensus={"value": 180, "source_id": "PRESS", "asof": "2026-11-16T09:00:00+01:00"})
        self.assertWarns(release, "consensus daté après le cutoff")

    def test_a_consensus_dated_by_its_day_counts_until_the_end_of_that_day(self):
        self.assertEqual(self.run_check(published(consensus=consensus(asof="2026-11-12"))), [])
        self.assertEqual(self.run_check(upcoming(consensus={"value": 180, "source_id": "PRESS", "asof": "2026-11-15"})), [])
        self.assertWarns(upcoming(consensus={"value": 180, "source_id": "PRESS", "asof": "2026-11-16"}),
                         "consensus daté après le cutoff")
        day = published()["released_at"][:10]
        self.assertWarns(published(consensus=consensus(asof=day)), "consensus daté après la publication")
        self.assertBlocked(published(consensus=consensus(asof="2026-13-40")), "consensus : asof")

    def automated(self, *releases, pipeline="automated", start="08:00", end="08:05"):
        """Warnings of an edition whose collection runs from 8:00 to 8:05, the cutoff being 8:00."""
        edition = {"collection": {key: "2026-11-16T" + clock + ":00+01:00"
                                  for key, clock in (("started_at", start), ("ended_at", end))},
                   "production": {"pipeline": pipeline}}
        return macro.check_releases({"edition": edition, "releases": list(releases)}, SOURCES, CUTOFF, CFG)

    def read_at(self, clock, **extra):
        return upcoming(consensus={"value": 180, "source_id": "PRESS", "asof": "2026-11-16T" + clock + ":00+01:00"}, **extra)

    def test_automated_pipeline_reads_the_consensus_just_after_the_cutoff(self):
        self.assertEqual(self.automated(self.read_at("08:02")), [])
        self.assertEqual(self.automated(self.read_at("08:05")), [])

    def test_automated_pipeline_keeps_the_rule_after_the_collection(self):
        self.assertIn("consensus daté après le cutoff", self.automated(self.read_at("08:06"))[0])

    def test_a_reconstituted_edition_keeps_the_rule(self):
        """A reading is accepted two hours after the cutoff at most, the limit of the « édition reconstituée »."""
        self.assertEqual(self.automated(self.read_at("10:00"), start="09:58", end="10:03"), [])
        for clock, start, end in (("10:01", "09:58", "10:03"), ("15:53", "15:52", "15:54")):
            warnings = self.automated(self.read_at(clock), start=start, end=end)
            self.assertIn("consensus daté après le cutoff", warnings[0])

    def test_assistant_pipeline_keeps_the_rule(self):
        self.assertIn("consensus daté après le cutoff", self.automated(self.read_at("08:02"), pipeline="assistant")[0])

    def test_a_consensus_read_after_the_scheduled_time_warns(self):
        release = self.read_at("08:04", scheduled_at="2026-11-16T08:03:00+01:00")
        self.assertIn("consensus daté après le cutoff", self.automated(release)[0])

    def test_a_published_release_keeps_the_strict_rule(self):
        late = consensus(asof="2026-11-16T08:02:00+01:00")
        self.assertIn("consensus daté après la publication", self.automated(published(consensus=late))[0])

    def test_calendar_source_read_in_summary_is_allowed(self):
        self.assertEqual(self.run_check(upcoming(), sources=sources_with("CAL", read_mode="summary")), [])

    def test_no_market_reaction_before_the_release(self):
        # A reaction to a figure not yet published is either invented or read after the cutoff.
        reaction = {"text": "EXEMPLE FICTIF : le taux 2 ans fictif recule après le chiffre", "source_ids": ["LATE"]}
        self.assertBlocked(upcoming(reaction=reaction),
                           r"FX-JOBS-2026-11 : publication à venir : réaction de marché impossible \(reaction\)",
                           sources=sources_with("LATE", published_at="2026-11-16T10:00:00+01:00"))
        self.assertBlocked(upcoming(reaction={"text": "EXEMPLE FICTIF", "source_ids": ["AGG"]}),
                           "réaction de marché impossible")
        self.assertEqual(self.run_check(upcoming(reaction=None)), [])

    def test_only_a_hypothesis_before_the_release(self):
        reading = {"kind": "interpretation", "text": "EXEMPLE FICTIF : lecture attribuée", "source_ids": ["PRESS"]}
        self.assertBlocked(upcoming(interpretation=reading),
                           r"FX-JOBS-2026-11 : publication à venir : interprétation impossible, "
                           r"hypothèse \(kind hypothesis\) seulement")
        hypothesis = {"kind": "hypothesis", "text": "EXEMPLE FICTIF : un chiffre faible relancerait la détente"}
        self.assertEqual(self.run_check(upcoming(interpretation=hypothesis)), [])

    def test_priced_in_before_the_release(self):
        priced = {"text": "EXEMPLE FICTIF : une hausse de 180k est attendue", "source_ids": ["PRESS"]}
        self.assertEqual(self.run_check(upcoming(priced_in=priced)), [])


class TestConsensus(CheckCase):
    def test_value_numeric(self):
        for value in (None, "4,2", False):
            with self.subTest(value=value):
                self.assertBlocked(published(consensus=consensus(value=value)), "consensus : valeur numérique")

    def test_must_be_an_object(self):
        self.assertBlocked(published(consensus=4.2), "consensus : objet attendu")

    def test_source_required_and_known(self):
        for value in (None, "ABSENT"):
            with self.subTest(value=value):
                self.assertBlocked(published(consensus=consensus(source_id=value)),
                                   "FX-CPI-2026-10 : consensus sans source connue")

    def test_dated_after_release_warns(self):
        self.assertWarns(published(consensus=consensus(asof="2026-11-14T11:05:00+01:00")),
                         "consensus daté après la publication")
        self.assertEqual(self.run_check(published(consensus=consensus(asof="2026-11-14T11:00:00+01:00"))), [])

    def test_undated_warns(self):
        self.assertWarns(published(consensus=consensus(asof=None)), "consensus non daté")

    def test_source_read_in_summary_warns(self):
        # The surprise rests on the consensus: a summary may round or misquote it.
        summary = sources_with("PRESS", read_mode="summary")
        self.assertWarns(published(), "consensus : source PRESS lue en résumé", sources=summary)
        self.assertWarns(upcoming(), "consensus : source PRESS lue en résumé", sources=summary)

    def test_asof_must_be_iso_with_timezone(self):
        for value in ("13/11/2026", "2026-11-13T18:00:00"):
            with self.subTest(value=value):
                self.assertBlocked(published(consensus=consensus(asof=value)), "consensus : asof")

    def test_range(self):
        self.assertEqual(self.run_check(published(consensus=consensus(range=None))), [])
        self.assertEqual(self.run_check(published(consensus=consensus(range=[4.2, 4.2]))), [])
        for value in ([4.0], [4.0, 4.3, 4.4], ["4,0", 4.3], [4.3, 4.0], [4.3, 4.5], [3.9, 4.1], "4,0-4,3"):
            with self.subTest(value=value):
                self.assertBlocked(published(consensus=consensus(range=value)), "consensus : fourchette")


class TestWrittenBlocks(CheckCase):
    def test_blocks_are_optional(self):
        release = published(priced_in=None, reaction=None, interpretation=None)
        del release["why_it_matters"]
        del release["higher_means"]
        self.assertEqual(self.run_check(release), [])

    def test_text_and_sources_required(self):
        for field in ("priced_in", "reaction", "interpretation"):
            block = published()[field]
            with self.subTest(field=field):
                self.assertBlocked(published(**{field: dict(block, text=" ")}), field + " : texte vide")
                self.assertBlocked(published(**{field: dict(block, source_ids=[])}), field + " : source")
                self.assertBlocked(published(**{field: dict(block, source_ids=["ABSENT"])}), field + " : source")
                self.assertBlocked(published(**{field: "texte"}), field + " : objet attendu")

    def test_interpretation_kind(self):
        block = published()["interpretation"]
        self.assertBlocked(published(interpretation=dict(block, kind="fact")), "interpretation : nature")
        self.assertBlocked(published(interpretation=dict(block, kind=None)), "interpretation : nature")

    def test_hypothesis_may_have_no_source(self):
        hypothesis = {"kind": "hypothesis", "text": "EXEMPLE FICTIF : effet de base possible"}
        self.assertEqual(self.run_check(published(interpretation=hypothesis)), [])
        self.assertEqual(self.run_check(published(interpretation=dict(hypothesis, source_ids=[]))), [])
        self.assertBlocked(published(interpretation=dict(hypothesis, source_ids=["ABSENT"])),
                           "interpretation : source")

    def test_advice_guard(self):
        advice = "EXEMPLE FICTIF : acheter l'obligation fictive"
        cases = {
            "why_it_matters": published(why_it_matters=advice),
            "higher_means": published(higher_means=advice),
            "priced_in.text": published(priced_in={"text": advice, "source_ids": ["PRESS"]}),
            "reaction.text": published(reaction={"text": advice, "source_ids": ["AGG"]}),
            "interpretation.text": published(interpretation={"kind": "hypothesis", "text": advice}),
        }
        for field, release in cases.items():
            with self.subTest(field=field):
                self.assertBlocked(release, r"FX-CPI-2026-10 : recommandation interdite \(" + field + r"\) : acheter")

    def test_sell_off_is_not_advice(self):
        release = published(reaction={"text": "EXEMPLE FICTIF : sell-off sur la devise fictive",
                                      "source_ids": ["AGG"]})
        self.assertEqual(self.run_check(release), [])


class TestDemoSnapshot(unittest.TestCase):
    """A fictitious release on the demo sources: same shape as the edition the collector writes."""

    def snapshot(self):
        data = copy.deepcopy(DEMO_V3)
        data["releases"] = [
            published(source_id="DEMO-OFF", consensus=consensus(source_id="DEMO-PRESS"),
                      priced_in={"text": "EXEMPLE FICTIF : baisse attendue", "source_ids": ["DEMO-PRESS"]},
                      reaction={"text": "EXEMPLE FICTIF : réaction", "source_ids": ["DEMO-AGG"]},
                      interpretation={"kind": "hypothesis", "text": "EXEMPLE FICTIF : effet de base"}),
            upcoming(source_id="DEMO-CAL", consensus={"value": 180, "source_id": "DEMO-PRESS",
                                                      "asof": "2026-11-16T07:40:00+01:00"}),
        ]
        return data

    def test_demo_releases_pass(self):
        """The demo sources carry valid releases (module call only: says nothing of the wiring)."""
        data = self.snapshot()
        sources = {item["id"]: item for item in data["sources"]}
        cutoff = parse_time(data["edition"]["asof"])
        self.assertEqual(macro.check_releases(data, sources, cutoff, CFG), [])
        warnings = validate(data, CFG)
        self.assertEqual([w for w in warnings if "FX-CPI-2026-10" in w or "FX-JOBS-2026-11" in w], [])


class TestEngineWiring(unittest.TestCase):
    """engine.validate applies the release rules to a 0.3 snapshot (schema_v3.MODULE_CHECKS).

    Fails as long as ("releases", macro.check_releases) is not registered in schema_v3.MODULE_CHECKS.
    """

    def snapshot(self, **extra):
        data = copy.deepcopy(DEMO_V3)
        data["releases"] = [published(source_id="DEMO-OFF", consensus=None, priced_in=None, reaction=None,
                                      interpretation=None, **extra)]
        return data

    def test_release_after_cutoff_blocks_validation(self):
        with self.assertRaisesRegex(ValueError, "FX-CPI-2026-10 : publication postérieure au cutoff"):
            validate(self.snapshot(released_at="2099-01-01T00:00:00+00:00"), CFG)

    def test_non_numeric_actual_blocks_validation(self):
        with self.assertRaisesRegex(ValueError, r"FX-CPI-2026-10 : valeur réalisée \(actual\) numérique"):
            validate(self.snapshot(actual="pas un nombre"), CFG)


class TestSurprise(unittest.TestCase):
    def test_actual_minus_consensus(self):
        self.assertEqual(macro.surprise(published()), -0.1)
        self.assertEqual(macro.surprise(upcoming(actual=227)), 47.0)

    def test_none_when_a_term_is_missing(self):
        self.assertIsNone(macro.surprise(upcoming()))
        self.assertIsNone(macro.surprise(published(consensus=None)))
        self.assertIsNone(macro.surprise(published(consensus=consensus(value=None))))
        release = published()
        del release["consensus"]
        self.assertIsNone(macro.surprise(release))

    def test_half_up_on_the_decimal_values(self):
        # Each term is rounded half-up on its decimal value (0.15 shows 0.2, not the binary 0.1499...).
        self.assertEqual(macro.surprise(published(actual=0.15, consensus=consensus(value=0.1, range=None))), 0.1)
        self.assertEqual(macro.surprise(published(actual=0.1, consensus=consensus(value=0.15, range=None))), -0.1)
        self.assertEqual(macro.surprise(published(actual=4.24, consensus=consensus(value=4.2))), 0.0)
        # 0.3 - 0.1 is 0.19999... in binary floating point: the difference is taken on decimals.
        self.assertEqual(macro.surprise(published(actual=0.3, consensus=consensus(value=0.1, range=None))), 0.2)

    def test_difference_of_the_shown_figures(self):
        # 4.15 and 4.2 both show « 4,2 »: the surprise shown must be the gap between the figures shown.
        self.assertEqual(macro.surprise(published(actual=4.15)), 0.0)
        self.assertEqual(macro.surprise(published(actual=4.2, consensus=consensus(value=4.15, range=None))), 0.0)
        self.assertEqual(macro.change_vs_previous(published(actual=4.1, previous=4.05)), 0.0)
        self.assertEqual(macro.change_vs_previous(published(actual=4.1, revised_previous=4.05)), 0.0)

    def test_non_finite_terms_give_none(self):
        for value in (NAN, INF):
            with self.subTest(value=value):
                self.assertIsNone(macro.surprise(published(actual=value)))
                self.assertIsNone(macro.surprise(published(consensus=consensus(value=value))))
                self.assertIsNone(macro.change_vs_previous(published(previous=value)))

    def test_default_decimals(self):
        release = published(actual=4.26)
        del release["decimals"]
        self.assertEqual(macro.surprise(release), 0.1)
        self.assertEqual(macro.surprise(published(actual=4.26, decimals=2)), 0.06)

    def test_improvement_is_not_a_surprise(self):
        release = published(actual=4.2, previous=4.0)
        self.assertEqual(macro.surprise(release), 0.0)
        self.assertEqual(macro.change_vs_previous(release), 0.2)


class TestChangeVsPrevious(unittest.TestCase):
    def test_against_previous(self):
        self.assertEqual(macro.change_vs_previous(published()), 0.1)

    def test_against_revised_previous(self):
        self.assertEqual(macro.change_vs_previous(published(revised_previous=3.9)), 0.2)
        self.assertEqual(macro.change_vs_previous(published(previous=None, revised_previous=3.9)), 0.2)

    def test_none_when_a_term_is_missing(self):
        self.assertIsNone(macro.change_vs_previous(upcoming()))
        self.assertIsNone(macro.change_vs_previous(published(previous=None)))


ROW_KEYS = {"id", "indicator", "zone", "period", "status_label", "when", "unit", "actual_text", "consensus_text",
            "previous_text", "surprise_value", "surprise_text", "surprise_direction", "delta_text",
            "higher_means", "importance", "why", "sensitive", "priced_in", "reaction", "interpretation",
            "source_ids"}


class TestReleaseRows(unittest.TestCase):
    def row(self, release):
        return macro.release_rows([release])[0]

    def test_empty(self):
        self.assertEqual(macro.release_rows([]), [])

    def test_keys(self):
        self.assertEqual(set(self.row(published())), ROW_KEYS)
        self.assertEqual(set(self.row(upcoming())), ROW_KEYS)

    def test_order_published_first_then_importance(self):
        releases = [upcoming(id="U-HIGH", importance="high"), published(id="P-LOW", importance="low"),
                    upcoming(id="U-LOW", importance="low"), published(id="P-HIGH", importance="high"),
                    published(id="P-MED", importance="medium"), published(id="P-HIGH-2", importance="high")]
        self.assertEqual([r["id"] for r in macro.release_rows(releases)],
                         ["P-HIGH", "P-HIGH-2", "P-MED", "P-LOW", "U-HIGH", "U-LOW"])

    def test_published_row(self):
        row = self.row(published())
        self.assertEqual(row["id"], "FX-CPI-2026-10")
        self.assertEqual((row["indicator"], row["zone"], row["period"]),
                         ("Inflation fictive (IPC)", "Zone fictive", "2026-10"))
        self.assertEqual(row["status_label"], "publié")
        self.assertEqual(row["when"], "2026-11-14T11:00:00+01:00")
        self.assertEqual(row["unit"], "%")
        self.assertEqual(row["actual_text"], "4,1")
        self.assertEqual(row["consensus_text"], "4,2 (4,0–4,3)")
        self.assertEqual(row["previous_text"], "4,0")
        self.assertEqual(row["surprise_value"], -0.1)
        self.assertEqual(row["surprise_text"], MINUS + "0,1" + NB + "pt (calculé)")
        self.assertEqual(row["surprise_direction"], -1)
        self.assertEqual(row["delta_text"], "+0,1" + NB + "pt (calculé)")
        self.assertEqual(row["importance"], "high")
        self.assertEqual(row["higher_means"], published()["higher_means"])
        self.assertEqual(row["why"], published()["why_it_matters"])
        self.assertEqual(row["sensitive"], ["Obligation fictive 2 ans", "Devise fictive"])
        self.assertEqual(row["priced_in"], published()["priced_in"])
        self.assertEqual(row["reaction"], published()["reaction"])
        self.assertEqual(row["interpretation"], published()["interpretation"])
        self.assertEqual(row["source_ids"], ["OFF", "PRESS", "AGG"])

    def test_revised_previous(self):
        row = self.row(published(revised_previous=3.9))
        self.assertEqual(row["previous_text"], "4,0, révisé 3,9")
        self.assertEqual(row["delta_text"], "+0,2" + NB + "pt (calculé)")
        self.assertEqual(self.row(published(previous=None, revised_previous=3.9))["previous_text"], "révisé 3,9")
        self.assertIsNone(self.row(published(previous=None))["previous_text"])

    def test_upcoming_row(self):
        row = self.row(upcoming())
        self.assertEqual(row["status_label"], "à venir")
        self.assertEqual(row["when"], "2026-11-20T14:30:00+01:00")
        self.assertIsNone(row["actual_text"])
        self.assertEqual(row["consensus_text"], "180")
        self.assertEqual(row["previous_text"], "150")
        self.assertIsNone(row["surprise_value"])
        self.assertIsNone(row["surprise_text"])
        self.assertIsNone(row["surprise_direction"])
        self.assertIsNone(row["delta_text"])
        self.assertEqual(row["sensitive"], [])
        self.assertEqual((row["why"], row["higher_means"]), (None, None))
        self.assertEqual((row["priced_in"], row["reaction"], row["interpretation"]), (None, None, None))
        self.assertEqual(row["source_ids"], ["CAL", "PRESS"])

    def test_when_absent(self):
        self.assertIsNone(self.row(upcoming(scheduled_at=None))["when"])

    def test_other_units(self):
        row = self.row(upcoming(status="published", released_at="2026-11-14T14:30:00+01:00", actual=227))
        self.assertEqual(row["actual_text"], "227")
        self.assertEqual(row["surprise_text"], "+47" + NB + "k (calculé)")
        self.assertEqual(row["delta_text"], "+77" + NB + "k (calculé)")
        self.assertEqual(row["surprise_direction"], 1)

    def test_direction_ignores_moves_below_half_a_unit(self):
        flat = self.row(published(actual=4.24))
        self.assertEqual((flat["surprise_value"], flat["surprise_direction"]), (0.0, 0))
        self.assertEqual(flat["surprise_text"], "0,0" + NB + "pt (calculé)")
        self.assertEqual(self.row(published(actual=4.25))["surprise_direction"], 1)
        self.assertEqual(self.row(published(actual=4.16))["surprise_direction"], 0)
        self.assertEqual(self.row(published(actual=4.2))["surprise_direction"], 0)

    def test_shown_gaps_match_the_shown_figures(self):
        """Same figures shown → zero gap and no direction; the gap shown is the gap between the figures."""
        def shown(text):
            body = text.split(" (")[0].replace(NB + "pt", "")
            return float(body.replace(MINUS, "-").replace(NB, "").replace(",", "."))

        cases = [published(actual=4.15), published(actual=4.2, consensus=consensus(value=4.15, range=None)),
                 published(actual=4.24), published(actual=4.25), published(actual=0.15, consensus=consensus(
                     value=0.1, range=None)), published(actual=1.05, previous=1.0, decimals=1,
                                                         consensus=consensus(value=1.149, range=None)),
                 published(actual=4.1, previous=4.05), published(actual=4.1, revised_previous=4.05)]
        for release in cases:
            row = self.row(release)
            with self.subTest(actual=row["actual_text"], consensus=row["consensus_text"],
                              previous=row["previous_text"]):
                gap = round(shown(row["actual_text"]) - shown(row["consensus_text"]), 6)
                self.assertEqual(row["surprise_value"], gap)
                self.assertEqual(row["surprise_direction"], (gap > 0) - (gap < 0))
                self.assertEqual(shown(row["surprise_text"]), gap)
                base = row["previous_text"].split("révisé ")[-1]
                self.assertEqual(shown(row["delta_text"]), round(shown(row["actual_text"]) - shown(base), 6))

    def test_same_figures_shown_give_a_flat_row(self):
        row = self.row(published(actual=4.15))
        self.assertEqual((row["actual_text"], row["consensus_text"]), ("4,2", "4,2 (4,0–4,3)"))
        self.assertEqual((row["surprise_text"], row["surprise_direction"]), ("0,0" + NB + "pt (calculé)", 0))
        row = self.row(published(actual=4.1, previous=4.05))
        self.assertEqual((row["actual_text"], row["previous_text"]), ("4,1", "4,1"))
        self.assertEqual(row["delta_text"], "0,0" + NB + "pt (calculé)")

    def test_non_finite_values_are_not_shown(self):
        for value in (NAN, INF):
            with self.subTest(value=value):
                row = self.row(published(actual=value, previous=value, consensus=consensus(value=value)))
                self.assertEqual((row["actual_text"], row["previous_text"], row["consensus_text"]),
                                 (None, None, None))
                self.assertEqual((row["surprise_value"], row["surprise_text"], row["surprise_direction"],
                                  row["delta_text"]), (None, None, None, None))

    def test_french_numbers(self):
        row = self.row(published(actual=1234.5, previous=-0.25, decimals=2,
                                 consensus={"value": -0.1, "source_id": "PRESS", "range": [-0.3, 0.0]}))
        self.assertEqual(row["actual_text"], "1" + NB + "234,50")
        self.assertEqual(row["consensus_text"], MINUS + "0,10 (" + MINUS + "0,30–0,00)")
        self.assertEqual(row["previous_text"], MINUS + "0,25")

    def test_consensus_without_range(self):
        self.assertEqual(self.row(published(consensus=consensus(range=None)))["consensus_text"], "4,2")
        self.assertIsNone(self.row(published(consensus=None))["consensus_text"])

    def test_source_ids_deduplicated_in_order(self):
        release = published(source_id="PRESS", reaction={"text": "x", "source_ids": ["AGG", "PRESS"]},
                            interpretation={"kind": "hypothesis", "text": "x"})
        self.assertEqual(self.row(release)["source_ids"], ["PRESS", "AGG"])

    def test_input_not_mutated(self):
        releases = [upcoming(), published()]
        before = copy.deepcopy(releases)
        rows = macro.release_rows(releases)
        rows[0]["priced_in"]["text"] = "modifié"
        rows[0]["sensitive"].append("autre")
        self.assertEqual(releases, before)


if __name__ == "__main__":
    unittest.main()
