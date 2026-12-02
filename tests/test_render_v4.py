"""Rendering of 0.4 and 0.5 editions (view, Markdown, PDF): degraded, complete, failed. Fictitious data only."""
import copy
import io
import os
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from reportlab.lib.units import mm
from reportlab.platypus import CondPageBreak, PageBreak, Paragraph, Spacer, Table

from market_intelligence import config, pdf
from market_intelligence.config import load_config, reset_cache
from market_intelligence.engine import MARKETS, build_report
from market_intelligence.fmt import NB
from market_intelligence.fonts import register_fonts
from market_intelligence.markdown import render_markdown
from market_intelligence.pdf import (
    FRAME_H, ROOM, W, _Builder, build_story, dashboard_overflows, draw_first_page, draw_later_page, render_pdf,
)
from market_intelligence.pdf_widgets import Tiles, Timeline
from market_intelligence.schema_v4 import BLOCKS, REASONS
from market_intelligence.view import PART_TITLES, build_view
from market_intelligence.view_production import (
    BLOCK_LABELS, CATEGORY_LABELS, NOT_COLLECTED, REASON_SHORT, REASON_TEXTS,
)

from tests.helpers import DEMO, DEMO_V3_FULL, DEMO_V4, DEMO_V5, failed_edition, production, strip_v02, wide_fonts
from tests.test_pdf import RecordingCanvas, _drawn, _flatten, _headings, _pages, _texts

F, WIDE, HELVETICA = register_fonts(), wide_fonts(), register_fonts(candidates=[])
FONTS = (F, WIDE, HELVETICA)
_ENV = mock.patch.dict(os.environ)
NOT_COLLECTED_CODES = ("S&P 500", "Nasdaq 100", "CAC 40", "Euro Stoxx 50", "Gold", "Brent", "WTI")


def setUpModule():
    _ENV.start()
    os.environ.pop(config.ENV_VAR, None)
    reset_cache()


def tearDownModule():
    _ENV.stop()
    reset_cache()


def finished(demo):
    """The report of a demo as the CLI leaves it."""
    report = build_report(copy.deepcopy(demo))
    report.update(generated_at=demo["edition"]["date"] + "T08:07:10+01:00", code_version="0.1.0")
    return report


def tile(view, code):
    return next(t for t in view["tiles"] if t["code"] == code)


def part(view, number):
    return next(p["blocks"] for p in view["parts"] if p["number"] == number)


DEGRADED, COMPLETE, FAILED = finished(DEMO_V4), finished(DEMO_V5), finished(failed_edition())
V4, V5 = build_view(DEGRADED), build_view(COMPLETE)


class TestLabels(unittest.TestCase):
    def test_every_block_and_reason_has_french_words(self):
        self.assertEqual(set(BLOCK_LABELS), set(BLOCKS))
        self.assertEqual((set(REASON_TEXTS), set(REASON_SHORT)), (set(REASONS), set(REASONS)))
        self.assertEqual(CATEGORY_LABELS, {"established": "Établi", "statement": "Attribué", "expectation": "Non réalisé"})


class TestDegradedView(unittest.TestCase):
    def test_banner(self):
        self.assertEqual(V4["degraded"]["title"], "ÉDITION DÉGRADÉE")
        line = V4["degraded"]["line"]
        self.assertTrue(line.startswith("Blocs absents : marchés (7 instruments), sources critiques (1), "
                                        "mouvements du jour, "))
        for label in ("diagnostic du matin", "rendez-vous clé", "risques et scénarios", "secteurs", "bande du matin"):
            self.assertIn(label, line)
        self.assertTrue(line.endswith("Causes en partie 6, « Limites des données »."))

    def test_full_list_with_causes_heads_the_limits(self):
        limits = V4["limits"]
        self.assertEqual(limits[0], "Donnée sous licence, licence non prise (non collecté) : marchés (S&P 500, Nasdaq 100, "
                                    "CAC 40, Euro Stoxx 50, Or, Brent, WTI), secteurs, bande du matin.")
        self.assertEqual(limits[1], "Source critique indisponible : sources critiques (FIC-ENERGIE).")
        self.assertTrue(limits[2].startswith("IA désactivée ou aucun fournisseur actif : mouvements du jour, "))
        named = " ".join(limits[:3])
        for entry in production(DEMO_V4)["missing"]:
            self.assertIn(BLOCK_LABELS[entry["block"]], named)
        self.assertFalse(any(line.startswith("Indisponibles") for line in limits))      # said once, with its cause

    def test_not_collected_tiles(self):
        self.assertEqual([t["code"] for t in V4["tiles"]], list(MARKETS))
        for code in NOT_COLLECTED_CODES:
            t = tile(V4, code)
            self.assertEqual((t["value_text"], t["status_text"], t["unit"]), ("Non collecté", "licence non prise", ""))
            self.assertIsNone(t["direction"])
        self.assertEqual(tile(V4, "UST 2Y")["value_text"], "3,12")

    def test_cause_of_a_failed_source(self):
        snapshot = copy.deepcopy(DEMO_V4)
        prod = production(snapshot)
        prod["missing"][0]["items"].remove("Gold")
        prod["missing"].append({"block": "markets", "items": ["Gold"], "reason": "source_unavailable"})
        view = build_view(build_report(snapshot))
        self.assertEqual(tile(view, "Gold")["status_text"], "source indisponible")

    def test_weather_words(self):
        words = {chip["name"]: chip["main"] for chip in V4["weather"]}
        self.assertEqual((words["Actions US"], words["Or"], words["Taux US"]), ("Non collecté", "Non collecté", "Hausse"))

    def test_parts_hold_no_empty_block(self):
        self.assertEqual([(p["number"], p["blocks"]) for p in V4["parts"]], [
            (1, ["stamp", "degraded", "regime", "weather", "tile_rows"]),
            (2, ["releases", "headlines"]),
            (3, ["bars", "markets_ext", "coverage", "derived", "alignment", "comovements", "technicals"]),
            (4, ["learning"]),
            (5, ["registers", "portfolio"]),
            (6, ["timeline", "events", "provenance", "sources", "collection", "limits", "calendar", "production"])])

    def test_registers_do_not_claim_a_judgement(self):
        texts = {r["name"]: r["text"] for r in V4["registers"]}
        self.assertTrue(any("bloc absent de cette édition" in t for t in texts.values()))
        self.assertFalse(any("aucune hypothèse formulée" in t for t in texts.values()))

    def test_regime_is_undetermined_with_its_reason(self):
        self.assertTrue(V4["regime"]["undetermined"])
        self.assertIn("instruments non collectés : S&P 500, Nasdaq 100", V4["regime"]["rule"])

    def test_headlines(self):
        rows = V4["headlines"]
        self.assertEqual([r["when_text"] for r in rows],
                         ["02/12 21h00", "02/12 18h30", "02/12 14h15", "02/12 10h00", "01/12, heure inconnue"])
        self.assertEqual(rows[0]["publisher"], "Trésor fictif")
        numbers = {s["id"]: s["number"] for g in V4["sources"] for s in g["items"]}
        self.assertEqual([r["number"] for r in rows],
                         [numbers[h["source_id"]] for h in (DEMO_V4["headlines"][i] for i in (2, 1, 0, 3, 4))])
        self.assertEqual(sorted(numbers.values()), list(range(1, len(DEMO_V4["sources"]) + 1)))
        self.assertEqual(rows[0]["title"], DEMO_V4["headlines"][2]["title"])              # quoted as published

    def test_headlines_limit(self):
        snapshot = copy.deepcopy(DEMO_V4)
        snapshot["headlines"] = [dict(snapshot["headlines"][0], title="EXAMPLE ONLY %d" % n) for n in range(40)]
        cfg = load_config()
        view = build_view(build_report(snapshot), cfg)
        self.assertEqual((len(view["headlines"]), view["headlines_more"]), (30, 10))
        cfg["report"]["max_headlines"] = 12
        view = build_view(build_report(snapshot), cfg)
        self.assertEqual((len(view["headlines"]), view["headlines_more"]), (12, 28))

    def test_nothing_is_said_twice(self):
        """Automated editions: one line for the instruments not collected, one for a shared comparison basis."""
        rows = [r["code"] for r in V4["provenance"]]
        self.assertEqual(rows, ["UST 2Y", "UST 10Y", "Bund 2Y", "Bund 10Y", "EUR/USD", "UST 30Y"])
        self.assertEqual(V4["provenance_absent"], "Non collectés (causes ci-dessous, « Limites des données ») : S&P 500, "
                                                  "Nasdaq 100, CAC 40, Euro Stoxx 50, Or, Brent, WTI.")
        notes = V4["provenance_notes"]
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0][0], "Treasury 2 ans, Treasury 10 ans, Bund 2 ans, Bund 10 ans, EUR/USD, Treasury 30 ans")
        self.assertTrue(notes[0][1].startswith("Base : EXEMPLE FICTIF : calculé depuis l'observation du 01/12/2026"))
        missing = len(DEGRADED["analytics"]["coverage"]["missing"])
        self.assertIn("Univers étendu : %d instrument(s) non collecté(s), liste en partie 3." % missing, V4["limits"])
        self.assertFalse(any(line.startswith("Non collectés (univers étendu)") for line in V4["limits"]))

    def test_undetermined_comovements_on_one_line(self):
        """0.4 and later: a co-movement that cannot be read gives one line with what it lacks, not a table row."""
        self.assertEqual(V4["comovements"], [])
        self.assertEqual(V4["comovements_blind"],
                         "Indéterminés, faute d'instrument collecté ou de variation : Révision monétaire restrictive (Or) ; "
                         "Fuite vers la qualité (S&P 500, Or, VIX) ; Reflation (Brent, S&P 500).")
        self.assertEqual((len(V5["comovements"]), V5["comovements_blind"]), (3, None))
        old = build_view(finished(DEMO_V3_FULL))
        self.assertEqual((len(old["comovements"]), old["comovements_blind"]), (3, None))

    def test_single_bar_is_not_a_chart(self):
        self.assertEqual(V4["bars_pct"], [])                       # EUR/USD alone
        self.assertEqual(len(V4["bars_pb"]), 4)

    def test_release_sources_on_one_line(self):
        self.assertTrue(all(not r["links"] for r in V4["releases"]))
        self.assertEqual([x["label"] for x in V4["release_links"]], ["Office statistique fictif"])

    def test_market_register_says_what_the_edition_holds(self):
        text = V4["registers"][0]["text"]
        self.assertEqual(text, "données sourcées et calculs ; les blocs rédigés absents sont listés en partie 6.")
        self.assertIn("scénarios", V5["registers"][0]["text"])

    def test_production_block(self):
        lines = V4["production"]
        self.assertEqual(lines[0], "Chaîne automatique · lot de collecte 2026-12-03_0800_9f2c1a7b · issue : dégradée")
        self.assertIn("collecte : partielle (EXEMPLE FICTIF : 2 sources sur 10 en échec)", lines[1])
        self.assertIn("rédaction : non exécutée", lines[1])
        self.assertFalse(any(line.startswith("IA :") for line in lines))

    def test_computed_horizons_are_said_once(self):
        """Every 1-week and 1-month change comes from the code: the legend says it, not each tile."""
        self.assertEqual(tile(V4, "UST 2Y")["changes_text"], "1 sem. +6" + NB + "pb · 1 mois −3" + NB + "pb")
        self.assertIn("1 semaine et 1 mois : variations calculées par le code", V4["tile_note"])
        snapshot = copy.deepcopy(DEMO_V4)
        entry = next(m for m in snapshot["markets"] if m["instrument"] == "UST 2Y")["changes"]["1w"]
        entry.update(origin="published", source_id=snapshot["sources"][0]["id"])
        mixed = build_view(build_report(snapshot))
        self.assertEqual(tile(mixed, "UST 2Y")["changes_text"],
                         "1 sem. +6" + NB + "pb · 1 mois −3" + NB + "pb (calculé)")
        self.assertIsNone(mixed["tile_note"])
        self.assertIsNone(build_view(finished(DEMO_V3_FULL))["tile_note"])

    def test_safety_line(self):
        self.assertEqual(V4["safety"], "Sources publiques archivées · aucune connexion IBKR · aucun ordre")
        self.assertEqual(build_view(build_report(DEMO))["safety"],
                         "Recherche web publique · aucune connexion IBKR · aucun ordre")


class TestCompleteView(unittest.TestCase):
    def test_no_banner(self):
        self.assertIsNone(V5["degraded"])
        self.assertFalse(any("Donnée sous licence" in line for line in V5["limits"]))

    def test_same_blocks_as_03(self):
        old = build_view(finished(DEMO_V3_FULL))
        extra = {"headlines", "production"}
        for new_part, old_part in zip(V5["parts"], old["parts"]):
            self.assertEqual([b for b in new_part["blocks"] if b not in extra],
                             [b for b in old_part["blocks"] if b != "warnings"])

    def test_morning_instruments_are_not_in_the_extended_table(self):
        report = copy.deepcopy(COMPLETE)
        marked = report["markets_ext"][0]
        marked["morning"] = True
        labels = (lambda view: [r["code"] for g in view["markets_ext"] for r in g["rows"]])
        self.assertIn(marked["instrument"], labels(V5))
        self.assertNotIn(marked["instrument"], labels(build_view(report)))
        report["morning"] = []                          # no band: the table keeps them
        self.assertIn(marked["instrument"], labels(build_view(report)))

    def test_crypto_assets_have_their_title(self):
        report = copy.deepcopy(COMPLETE)
        item = copy.deepcopy(report["markets_ext"][0])
        item["instrument"] = "BTC-USD"
        report["markets_ext"].append(item)
        report["provenance"]["BTC-USD"] = copy.deepcopy(report["provenance"][report["markets_ext"][0]["instrument"]])
        titles = {r["code"]: g["title"] for g in build_view(report)["markets_ext"] for r in g["rows"]}
        self.assertEqual(titles["BTC-USD"], "Cryptoactifs")

    def test_categories(self):
        self.assertEqual([b["category"] for b in V5["summary"]],
                         ["established", "established", "established", "expectation", "statement", "expectation"])
        self.assertEqual(V5["headlines"][0]["category"], "statement")
        self.assertEqual(V5["category_legend"], "headlines")
        self.assertIsNone(V4["category_legend"])

    def test_facts_of_two_categories_never_merge(self):
        snapshot = copy.deepcopy(DEMO_V5)
        snapshot["summary"][3]["theme"] = snapshot["summary"][2]["theme"]
        view = build_view(build_report(snapshot))
        self.assertEqual(len(view["summary"]), len(V5["summary"]))

    def test_ai_line(self):
        self.assertEqual(V5["production"][-1], "IA : 46 appels · coût 0,82" + NB + "$ (budget journalier 2,50" + NB
                         + "$) · modèles : modele-fictif-rapide, modele-fictif-redaction")
        snapshot = copy.deepcopy(DEMO_V5)
        production(snapshot)["ai"]["calls"] = 0
        self.assertEqual(build_view(build_report(snapshot))["production"][-1], "IA : aucun appel")

    def test_ai_line_of_a_session(self):
        snapshot = copy.deepcopy(DEMO_V5)
        production(snapshot)["ai"] = {"mode": "session", "calls": 2, "models": ["modele-fictif"], "cost_usd": 0}
        self.assertEqual(build_view(build_report(snapshot))["production"][-1],
                         "IA : 2 appels · session d'abonnement, sans coût d'API · modèle : modele-fictif")

    def test_source_numbers_only_from_04(self):
        self.assertTrue(all(s["number"] for g in V5["sources"] for s in g["items"]))
        old = build_view(finished(DEMO_V3_FULL))
        self.assertTrue(all(s.get("number") is None for g in old["sources"] for s in g["items"]))


class TestMarkdown(unittest.TestCase):
    MD4, MD5 = render_markdown(DEGRADED), render_markdown(COMPLETE)

    def test_degraded_banner(self):
        head = self.MD4.split("## 1.")[0]
        self.assertIn("> **ÉDITION DÉGRADÉE**", head)
        self.assertIn("> Blocs absents : marchés (7 instruments)", head)
        self.assertNotIn("DÉGRADÉE", self.MD5)

    def test_no_empty_heading(self):
        for md in (self.MD4, self.MD5):
            lines = [line for line in md.split("\n") if line.strip()]
            for line, following in zip(lines, lines[1:] + ["fin"]):
                level, nxt = re.match(r"#+ ", line), re.match(r"#+ ", following)
                if level and nxt:
                    self.assertGreater(len(nxt.group(0)), len(level.group(0)), line)
        for absent in ("Diagnostic du matin", "Mouvements du jour", "Analyse par zone", "Hypothèses de marché",
                       "Secteurs\n", "Lectures cross-asset", "Valeurs à suivre", "Signal transversal"):
            self.assertNotIn(absent, self.MD4.replace("Blocs absents", ""))

    def test_not_collected_rows(self):
        self.assertIn("| Or | Non collecté | – | licence non prise | – | – | – |", self.MD4)
        self.assertEqual(len(re.findall(r"^\| [^|]+ \| Non collecté \|", self.MD4, re.M)), 7)

    def test_limits_come_first_with_causes(self):
        block = self.MD4.split("### Limites des données\n")[1]
        self.assertTrue(block.startswith("- Donnée sous licence, licence non prise (non collecté) : marchés (S&P 500"))

    def test_headlines(self):
        block = self.MD4.split("### Communiqués officiels\n")[1].split("\n###")[0].split("\n## ")[0]
        self.assertIn("- 02/12 14h15 · **Banque centrale fictive** — EXAMPLE ONLY: Fictitious Council keeps its "
                      "demonstration rates unchanged (en) [", block)
        self.assertIn("Titres dans leur langue d'origine, sans interprétation", block)
        number = re.search(r"unchanged \(en\) \[(\d+)\]", block).group(1)
        self.assertRegex(self.MD4.split("### Sources consultées")[1],
                         r"- \[" + number + r"\] \*\*Banque centrale fictive\*\*")

    def test_badges(self):
        self.assertIn("Établi · **Actions.** EXEMPLE FICTIF", self.MD5)
        self.assertIn("Non réalisé · **Attentes.** EXEMPLE FICTIF", self.MD5)
        self.assertIn("Attribué · LECTURE ATTRIBUÉE — EXEMPLE FICTIF", self.MD5)
        self.assertIn("_Établi : publication officielle", self.MD5)
        self.assertIn("— EXAMPLE ONLY: a fictitious governor says the demonstration rates are at the right level (en)",
                      self.MD5)

    def test_ai_line(self):
        self.assertIn("- IA : 46 appels · coût 0,82" + NB + "$", self.MD5)
        self.assertNotIn("IA : ", self.MD4.split("### Production de l'édition")[1])

    def test_failed(self):
        md = render_markdown(FAILED)
        self.assertTrue(md.startswith("MARKET INTELLIGENCE — 2026-12-03 — 08:00 Europe/Paris\n"))
        self.assertIn("> **ÉDITION EN ÉCHEC**", md)
        self.assertIn("## Diagnostic d'échec", md)
        self.assertIn("validation des données : en échec — EXEMPLE FICTIF : UST 10Y : observation après cutoff", md)
        self.assertIn("échec — https://example.org/statistique-energie-fictive/stocks", md)
        for absent in ("marchés suivis", "Régime de marché", "Sources consultées", "## 1.", "Registres"):
            self.assertNotIn(absent, md)
        self.assertLess(len(md.split("\n")), 40)

    def test_failed_without_a_failed_stage(self):
        snapshot = failed_edition()
        production(snapshot)["stages"][-1]["status"] = "ok"
        self.assertIn("aucune valeur de marché collectée", render_markdown(build_report(snapshot)))


def cells(flowables):
    """Every table of a story, tables inside tables included."""
    for fl in flowables:
        content = getattr(fl, "_content", None)
        if content:
            yield from cells(content)
        if isinstance(fl, Table):
            yield fl


class TestPdf(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "report.pdf"

    def tearDown(self):
        self.tmp.cleanup()

    def fills(self, report, fonts):
        """Share of the frame each page uses, read from the drawn flowables."""
        doc_fill = {}

        class Probe(pdf._Doc):
            def afterFlowable(self, flowable):
                super().afterFlowable(flowable)
                if self.frame is not None and not isinstance(flowable, (Spacer, PageBreak, CondPageBreak)):
                    doc_fill[self.page] = max(doc_fill.get(self.page, 0), 1 - (self.frame._y - self.frame._y1p) / FRAME_H)
        with mock.patch.object(pdf, "_Doc", Probe):
            info = render_pdf(report, self.out, fonts=fonts)
        return info, doc_fill

    def test_degraded_pages_look_deliberate(self):
        for fonts in FONTS:
            with self.subTest(font=fonts.family):
                info, fill = self.fills(DEGRADED, fonts)
                self.assertEqual(list(info["sections"]), list(PART_TITLES))
                self.assertFalse(dashboard_overflows(info))
                self.assertEqual(info["pages"], _pages(self.out))
                self.assertLessEqual(info["pages"], 4)
                for page in range(1, info["pages"]):
                    self.assertGreater(fill[page], 0.70, (page, fill))
                self.assertGreater(fill[info["pages"]], 0.30, fill)

    def test_complete_pages(self):
        for fonts in FONTS:
            with self.subTest(font=fonts.family):
                info = render_pdf(COMPLETE, self.out, fonts=fonts)
                self.assertEqual(list(info["sections"]), list(PART_TITLES))
                self.assertEqual(info["sections"]["Intelligence macroéconomique"], 2)
                self.assertFalse(dashboard_overflows(info))

    def test_degraded_but_nearly_complete_fits_page_one(self):
        """A single block missing: the banner joins a full dashboard, set denser when needed."""
        snapshot = copy.deepcopy(DEMO_V5)
        snapshot["sectors"] = []
        production(snapshot).update(mode="degraded", missing=[{"block": "sectors", "reason": "not_licensed"}])
        report = build_report(snapshot)
        for fonts in FONTS:
            with self.subTest(font=fonts.family):
                info = render_pdf(report, self.out, fonts=fonts)
                self.assertFalse(dashboard_overflows(info))
                self.assertEqual(info["sections"]["Intelligence macroéconomique"], 2)

    def test_banner_on_page_one(self):
        builder = _Builder(V4, F)
        texts = _texts(builder.dashboard())
        self.assertEqual(texts[1], "ÉDITION DÉGRADÉE")
        self.assertNotIn("Autres explications possibles", "\n".join(_texts(build_story(V4, F))))
        self.assertTrue(texts[2].startswith("Blocs absents : marchés (7 instruments)"))
        self.assertNotIn("ÉDITION DÉGRADÉE", _texts(_Builder(V5, F).dashboard()))

    def test_every_page_says_degraded(self):
        for fonts in FONTS:
            c = RecordingCanvas()
            draw_later_page(c, SimpleNamespace(pagesize=(210 * mm, 297 * mm), page=2), V4, fonts)
            self.assertIn("ÉDITION DÉGRADÉE", c.texts)
            c = RecordingCanvas()
            draw_first_page(c, SimpleNamespace(pagesize=(210 * mm, 297 * mm), page=1), V4, fonts)
            self.assertIn(V4["safety"], c.texts)
            self.assertFalse([t for t in c.texts if t.endswith("…")], fonts.family)

    def test_banner_lines_do_not_overlap(self):
        for fonts in FONTS:
            box = _Builder(V4, fonts).degraded()[0]
            title, line = box._cellvalues[0][1]
            self.assertTrue(line.getPlainText().startswith("Blocs absents"))
            dense = _Builder(V4, fonts, dense=True).degraded()[0]._cellvalues[0][1]
            self.assertEqual(len(dense), 1)                                     # one paragraph when room is short
            self.assertTrue(dense[0].getPlainText().startswith("ÉDITION DÉGRADÉE"))
            size = float(re.search(r'size="([\d.]+)"', title.text).group(1)) if 'size="' in title.text else title.style.fontSize
            self.assertGreaterEqual(title.style.leading, 1.2 * size)

    def test_not_collected_tiles_hold_with_every_font(self):
        for fonts in FONTS:
            with self.subTest(font=fonts.family):
                story = build_story(V4, fonts)
                tiles = [fl for fl in _flatten(story) if isinstance(fl, Tiles)]
                self.assertEqual([len(t.tiles) for t in tiles], [4, 4, 4])
                drawn = _drawn([fl for fl in _flatten(story) if not isinstance(fl, Timeline)])
                self.assertEqual(drawn.count("Non collecté"), 7 + 4)                 # 7 tiles, 4 weather chips
                self.assertEqual(drawn.count("licence non prise"), 7)
                self.assertFalse([t for t in drawn if t.endswith("…")])

    def test_long_reasons_hold_too(self):
        for reason in REASONS:
            snapshot = copy.deepcopy(DEMO_V4)
            production(snapshot)["missing"][0]["reason"] = reason
            production(snapshot)["missing"] = [e for e in production(snapshot)["missing"]
                                               if e is production(snapshot)["missing"][0] or e["block"] != "markets"]
            drawn = _drawn(build_story(build_view(build_report(snapshot)), WIDE))
            self.assertEqual(drawn.count(REASON_SHORT[reason]), 7, reason)

    def test_no_empty_title(self):
        for view in (V4, V5):
            flat = [fl for fl in _flatten(build_story(view, F)) if not isinstance(fl, (Spacer, CondPageBreak, PageBreak))]
            for i, fl in enumerate(flat):
                if isinstance(fl, Paragraph) and fl.style.name in ("h2", "h2t", "h3", "label"):
                    nxt = flat[i + 1]
                    self.assertFalse(isinstance(nxt, Paragraph) and nxt.style.name in ("h1", "h1s", "h2", "h2t"),
                                     fl.getPlainText())
        heads = _headings(build_story(V4, F))
        for absent in ("Analyse par zone et par thème", "Mouvements du jour", "Lectures cross-asset", "Secteurs",
                       "Hypothèses de marché"):
            self.assertNotIn(absent, heads)
        self.assertIn("Communiqués officiels", heads)
        self.assertIn("Production de l'édition", heads)

    def test_headlines_table(self):
        joined = "\n".join(_texts(build_story(V4, F)))
        for needle in ("02/12 14h15", "Banque centrale fictive", "NUR BEISPIEL: Haushaltsstatistik der Demonstration",
                       "01/12, heure inconnue", "[1]"):
            self.assertIn(needle, joined)

    def test_badges_have_colour_and_word(self):
        builder = _Builder(V5, F)
        for category, word in CATEGORY_LABELS.items():
            markup = builder.badge(category)
            self.assertIn(word, markup)
            self.assertIn("color=", markup)
        self.assertEqual(builder.badge(None), "")
        joined = re.sub(" {2,}", " ", "\n".join(_texts(build_story(V5, F))).replace("●" + NB, "● "))
        for needle in ("● Établi Actions.", "● Non réalisé Attentes.", "● Attribué LECTURE ATTRIBUÉE",
                       "● Non réalisé HYPOTHÈSE", "Établi : publication officielle", "IA : 46 appels"):
            self.assertIn(needle, joined)

    def test_failed_edition_is_one_short_page(self):
        for fonts in FONTS:
            info = render_pdf(FAILED, self.out, fonts=fonts)
            self.assertEqual((info["pages"], _pages(self.out)), (1, 1))
            self.assertFalse(dashboard_overflows(info))
        joined = "\n".join(_texts(build_story(build_view(FAILED), F)))
        self.assertIn("ÉDITION EN ÉCHEC", joined)
        self.assertIn("observation après cutoff", joined)
        self.assertNotIn("MARCHÉS SUIVIS", joined)

    def test_long_failure_flows_on(self):
        snapshot = failed_edition()
        production(snapshot)["stages"][-1]["note"] = "EXEMPLE FICTIF : " + "cause très détaillée " * 120
        snapshot["edition"]["collection"]["log"] = [
            {"url": "https://example.org/page-%d" % n, "at": "2026-12-03T08:01:00+01:00", "status": "failed",
             "note": "EXEMPLE FICTIF : délai dépassé"} for n in range(90)]
        info = render_pdf(build_report(snapshot), self.out)
        self.assertGreaterEqual(info["pages"], 1)

    def test_many_headlines_split_over_pages(self):
        snapshot = copy.deepcopy(DEMO_V4)
        base = snapshot["headlines"][2]
        snapshot["headlines"] = [dict(base, title=base["title"] + " %d" % n) for n in range(30)]
        render_pdf(build_report(snapshot), self.out, fonts=WIDE)
        self.assertGreater(_pages(self.out), 4)

    def test_escaping(self):
        snapshot = copy.deepcopy(DEMO_V4)
        snapshot["headlines"][0]["title"] = "EXAMPLE ONLY: A & B <c> 中文"
        production(snapshot)["stages"][0]["note"] = "a < b & c"
        render_pdf(build_report(snapshot), self.out)
        joined = "\n".join(_texts(build_story(build_view(build_report(snapshot)), F)))
        self.assertIn("A & B <c>", joined)
        self.assertIn("a < b & c", joined)


class TestOlderEditions(unittest.TestCase):
    def test_views_gain_only_empty_blocks(self):
        for demo in (strip_v02(DEMO), DEMO, DEMO_V3_FULL):
            view = build_view(build_report(copy.deepcopy(demo)))
            self.assertFalse(view["degraded"] or view["headlines"] or view["production"] or view["category_legend"])

    def test_unavailable_wording_stays(self):
        self.assertEqual(tile(build_view(finished(DEMO_V3_FULL)), "WTI")["value_text"], "Indisponible")
        self.assertEqual(NOT_COLLECTED, "Non collecté")


if __name__ == "__main__":
    unittest.main()
