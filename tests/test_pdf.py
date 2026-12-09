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
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import CondPageBreak, KeepTogether, PageBreak, Paragraph, Spacer, Table

from market_intelligence import cli, config, pdf
from market_intelligence.config import instrument_spec, load_config, reset_cache
from market_intelligence.engine import build_report
from market_intelligence.fmt import NB, number, typo
from market_intelligence.fonts import register_fonts
from market_intelligence.pdf import (
    LEGEND, ROOM, W, _Builder, _styles, build_story, dashboard_overflows, draw_first_page, draw_later_page,
    make_doc, render_pdf,
)
from market_intelligence.pdf_widgets import Bars, Chips, Tiles, Timeline
from market_intelligence.scenarios import NO_PROBABILITY_NOTE
from market_intelligence.schema_v2 import find_advice
from market_intelligence.view import PART_TITLES, build_view

from tests.helpers import DEMO, DEMO_V3_FULL, strip_v02, wide_fonts

F = register_fonts()
WIDE = wide_fonts()          # Linux widths: what fits here fits on CI and in production
_ENV = mock.patch.dict(os.environ)


def setUpModule():
    _ENV.start()
    os.environ.pop(config.ENV_VAR, None)
    reset_cache()


def tearDownModule():
    _ENV.stop()
    reset_cache()


def full_report():
    """The complete 0.3 demo as the CLI leaves it: generation time and code version set."""
    report = build_report(copy.deepcopy(DEMO_V3_FULL))
    report.update(generated_at="2026-12-01T08:27:10+01:00", code_version="0.1.0")
    return report


def _pages(path):
    return len(re.findall(rb"/Type\s*/Page[^s]", Path(path).read_bytes()))


def _flatten(flowables):
    for fl in flowables:
        if isinstance(fl, KeepTogether):
            yield from _flatten(fl._content)
        elif isinstance(fl, Table):
            for row in fl._cellvalues:
                for cell in row:
                    yield from _flatten(cell if isinstance(cell, (list, tuple)) else [cell])
        else:
            yield fl


def _texts(flowables):
    """Plain text of every paragraph; runs of spaces left at font changes count as one."""
    return [re.sub(" {2,}", " ", fl.getPlainText()) for fl in _flatten(flowables) if isinstance(fl, Paragraph)]


def _headings(flowables):
    return [fl.getPlainText() for fl in _flatten(flowables)
            if isinstance(fl, Paragraph) and fl.style.name in ("h1", "h1s", "h2", "h2t", "h3", "label")]


class RecordingCanvas(Canvas):
    def __init__(self):
        super().__init__(io.BytesIO(), pagesize=(210 * mm, 297 * mm))
        self.texts = []

    def drawString(self, x, y, text, *a, **k):
        self.texts.append(text)
        return super().drawString(x, y, text, *a, **k)

    drawRightString = drawCentredString = drawString


def _drawn(flowables):
    """Strings drawn by the vector widgets (tiles, chips, bars, timeline) of a story."""
    c = RecordingCanvas()
    for fl in _flatten(flowables):
        if isinstance(fl, (Tiles, Chips, Bars, Timeline)):
            fl.wrapOn(c, W, 500 * mm)
            fl.drawOn(c, 0, 0)
    return c.texts


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "report.pdf"

    def tearDown(self):
        self.tmp.cleanup()

    def assertValidPdf(self, report, fonts=None, min_pages=2, cfg=None):
        info = render_pdf(report, self.out, fonts=fonts, cfg=cfg)
        self.assertTrue(self.out.read_bytes().startswith(b"%PDF"))
        self.assertGreaterEqual(_pages(self.out), min_pages)
        self.assertEqual(info["pages"], _pages(self.out))
        return info


class TestPdf(Base):
    def test_pdf_from_demo_v02(self):
        info = self.assertValidPdf(build_report(DEMO), min_pages=4)
        self.assertEqual(list(info["sections"]), list(PART_TITLES))
        self.assertEqual(info["sections"]["Tableau de bord"], 1)
        self.assertEqual(info["sections"]["Intelligence macroéconomique"], 2)   # part 1 holds on page 1
        self.assertFalse(dashboard_overflows(info))
        self.assertLessEqual(info["pages"], 5)

    def test_page1_blocks_in_order(self):
        texts = _texts(build_story(build_view(build_report(DEMO)), F))
        joined = "\n".join(texts)
        needles = ("Tableau de bord", "Diagnostic du matin", "MÉTÉO", "LES 12 MARCHÉS SUIVIS", "CE MATIN AVANT 8H",
                   "LE RENDEZ-VOUS CLÉ DU JOUR", "VALEURS À SUIVRE AUJOURD'HUI",
                   "Points de vigilance, pas des recommandations.", "Intelligence macroéconomique")
        positions = [joined.index(n) for n in needles]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("progressé vendredi", joined)
        self.assertIn("Banque centrale fictive. Points de vigilance, pas des recommandations.", joined)
        self.assertIn("Sources : Calendrier fictif", texts)
        self.assertNotIn("**", joined)
        self.assertIn(typo(LEGEND), texts)                         # « 0,25 % » kept on one line

    def test_pdf_from_v01(self):
        report = build_report(strip_v02(DEMO))
        info = self.assertValidPdf(report)
        self.assertEqual(list(info["sections"]), list(PART_TITLES))
        story = build_story(build_view(report), F)
        joined = "\n".join(_texts(story))
        for absent in ("Diagnostic du matin", "MÉTÉO", "CE MATIN AVANT 8H", "RENDEZ-VOUS CLÉ", "VALEURS À SUIVRE",
                       "RÉGIME DE MARCHÉ", "Statistiques publiées", "Marchés étendus", "Suivi des anticipations",
                       "Hypothèses de marché", "Journal de collecte", "SECTEURS À SURVEILLER"):
            self.assertNotIn(absent, joined)
        self.assertIn("Portefeuille IBKR non accessible pour cette édition", joined)
        self.assertIn("▼ Scénario défavorable", joined)

    def test_pdf_all_markets_unavailable(self):
        snap = copy.deepcopy(DEMO)
        for m in snap["markets"]:
            m.update(value=None, change=None, change_value=None, status="unavailable", comparison_basis=None,
                     source_id=None, asof=None)
            for key in ("change_abs", "change_abs_unit", "change_unit", "status_label", "notes"):
                m.pop(key, None)
        report = build_report(snap)
        self.assertValidPdf(report)
        story = list(_flatten(build_story(build_view(report), F)))
        self.assertFalse(any(isinstance(fl, Bars) for fl in story))
        self.assertEqual([fl for fl in story if isinstance(fl, Chips) and fl.items and
                          fl.items[0]["name"] == "Actions US"], [])
        self.assertTrue(any(isinstance(fl, Tiles) for fl in story))

    def test_pdf_with_helvetica(self):
        self.assertValidPdf(build_report(DEMO), fonts=register_fonts(candidates=[]), min_pages=4)
        self.assertValidPdf(full_report(), fonts=register_fonts(candidates=[]), min_pages=6)

    def test_pdf_escapes_markup(self):
        snap = copy.deepcopy(DEMO)
        snap["summary"][0]["text"] = "a <b> & c > d"
        snap["sources"][1]["title"] = "S&P <x> - titre & <y>"
        snap["sources"][1]["url"] = "https://example.org/a?b=1&c=<2>"
        report = build_report(snap)
        self.assertValidPdf(report)
        joined = "\n".join(_texts(build_story(build_view(report), F)))
        self.assertIn("a <b> & c > d", joined)
        self.assertIn("S&P <x>", joined)

    def test_pdf_long_texts(self):
        snap = copy.deepcopy(DEMO)
        snap["watchlist"][0]["name"] = "Société " + "très " * 39
        next(m for m in snap["markets"] if m["instrument"] == "EUR/USD")["status_label"] = "Fixing " * 17
        snap["events"][0]["title"] = "Événement " + "interminable " * 15
        snap["morning"][0]["label"] = "Indice " + "lointain " * 14
        self.assertValidPdf(build_report(snap))

    def test_pdf_verified_portfolio(self):
        snap = copy.deepcopy(DEMO)
        snap["portfolio"] = {"status": "verified", "nav": 1000, "cash": 100, "asof": "2026-11-16T07:00:00+01:00",
                             "realtime": False, "positions": [
                                 {"ticker": "DEMO", "quantity": 1, "market_value": 900, "currency": "USD",
                                  "sector": "Technology"}]}
        report = build_report(snap)
        self.assertValidPdf(report)
        joined = "\n".join(_texts(build_story(build_view(report), F)))
        self.assertIn("NAV", joined)
        self.assertIn("DEMO", joined)
        self.assertNotIn("non accessible", joined)

    def test_warnings_listed_at_the_end(self):
        snap = copy.deepcopy(DEMO)
        next(m for m in snap["markets"] if m["instrument"] == "S&P 500")["change_value"] = 65
        texts = _texts(build_story(build_view(build_report(snap)), F))
        self.assertIn("Contrôles automatiques", texts)
        self.assertTrue(any("variation inhabituelle" in t for t in texts[texts.index("Contrôles automatiques"):]))
        self.assertNotIn("Contrôles automatiques", _texts(build_story(build_view(build_report(DEMO)), F)))

    def test_banner_texts(self):
        view = build_view(build_report(DEMO))
        doc = SimpleNamespace(pagesize=(210 * mm, 297 * mm), page=1)
        c = RecordingCanvas()
        draw_first_page(c, doc, view, F)
        self.assertIn("MARKET INTELLIGENCE", c.texts)
        self.assertIn("Newsletter", c.texts)
        self.assertIn("DONNÉES FICTIVES", c.texts)
        self.assertNotIn("MAQUETTE", c.texts)
        self.assertIn("Recherche web publique · aucune connexion IBKR · aucun ordre", c.texts)
        self.assertIn("Lundi 16 novembre 2026 · heure de Paris", c.texts)
        self.assertIn("Données arrêtées à 8h00", c.texts)
        self.assertFalse(any("édition de" in t for t in c.texts))
        self.assertIn(view["period_text"], c.texts)
        self.assertIn("Recherche terminée à 8h20", c.texts)
        c = RecordingCanvas()
        draw_later_page(c, SimpleNamespace(pagesize=(210 * mm, 297 * mm), page=3), view, F)
        self.assertIn(" · DONNÉES FICTIVES", c.texts)
        self.assertIn("· Lundi 16 novembre 2026 · données arrêtées à 8h00", c.texts)
        self.assertIn("3", c.texts)
        real = dict(view, synthetic=False)
        c = RecordingCanvas()
        draw_first_page(c, doc, real, F)
        self.assertNotIn("DONNÉES FICTIVES", c.texts)

    def test_banner_stamp_with_collection_window(self):
        view = build_view(full_report())
        for fonts in (F, WIDE):
            with self.subTest(font=fonts.family):
                c = RecordingCanvas()
                draw_first_page(c, SimpleNamespace(pagesize=(210 * mm, 297 * mm), page=1), view, fonts)
                self.assertIn("Données arrêtées à 8h00 · collecte 8h14–8h25 · rapport généré à 8h27", c.texts)
                self.assertIn("Recherche web publique · aucune connexion IBKR · aucun ordre", c.texts)
                self.assertFalse(any(t.startswith("Recherche terminée") for t in c.texts))   # the window says it

    def test_banner_timestamps_are_never_cut(self):
        """A collection across midnight gives the longest stamp: every time stays readable, with any font."""
        view = build_view(full_report())
        long = "Données arrêtées à 8h00 · collecte 30/11 22h14–01/12 07h55 · rapport généré à 01/12 08h27"
        view = dict(view, stamp=dict(view["stamp"], text=long))
        for fonts in (F, WIDE):
            with self.subTest(font=fonts.family):
                c = RecordingCanvas()
                draw_first_page(c, SimpleNamespace(pagesize=(210 * mm, 297 * mm), page=1), view, fonts)
                self.assertIn(long, c.texts)
                self.assertFalse([t for t in c.texts if t.endswith("…")])

    def test_frame_width_matches_content_width(self):
        doc = make_doc(self.out, "x")
        doc.build([Spacer(1, 1)])
        frame = doc.pageTemplates[0].frames[0]
        self.assertAlmostEqual(frame._aW, W, places=2)
        self.assertAlmostEqual(frame._x1 + frame._leftPadding, 14 * mm, places=2)

    def test_part_titles_never_orphaned(self):
        story = build_story(build_view(build_report(DEMO)), F)
        groups = [fl for fl in story if isinstance(fl, KeepTogether)
                  and any(getattr(x, "mi_section", None) for x in fl._content)]
        self.assertEqual(len(groups), 5)                          # parts 2 to 6; part 1 is page 1
        for group in groups:
            titles = [i for i, x in enumerate(group._content) if getattr(x, "mi_section", None)]
            self.assertLess(titles[0] + 2, len(group._content), "titre sans contenu qui suit")
            self.assertFalse(any(isinstance(x, KeepTogether) for x in group._content), "KeepTogether imbriqué")
            self.assertFalse(any(isinstance(x, CondPageBreak) for x in group._content))
        styles = _styles(F)
        self.assertTrue(styles["h2"].keepWithNext and styles["label"].keepWithNext and styles["h3"].keepWithNext)
        self.assertEqual(styles["badge"].autoLeading, "max")

    def test_timeline_in_agenda(self):
        story = list(_flatten(build_story(build_view(build_report(DEMO)), F)))
        self.assertEqual(sum(isinstance(fl, Timeline) for fl in story), 1)


class TestSixParts(Base):
    REPORT = full_report()
    VIEW = build_view(REPORT)
    STORY = build_story(VIEW, F)

    def test_v03_parts_in_order_and_page_one_holds(self):
        info = self.assertValidPdf(self.REPORT, min_pages=6)
        self.assertEqual(list(info["sections"]), list(PART_TITLES))
        self.assertEqual(info["sections"]["Tableau de bord"], 1)
        self.assertEqual(info["sections"]["Intelligence macroéconomique"], 2)
        self.assertFalse(dashboard_overflows(info))
        pages = list(info["sections"].values())
        self.assertEqual(pages, sorted(pages))

    def test_part_and_block_headings_in_order(self):
        heads = ["1 Tableau de bord", "MÉTÉO DES MARCHÉS", "LES 12 MARCHÉS SUIVIS",
                 "CE MATIN AVANT 8H00", "2 Intelligence macroéconomique", "Statistiques publiées",
                 "Analyse par zone et par thème", "Zone euro", "Publications à venir", "3 Analyse cross-asset",
                 "Mouvements du jour", "Marchés étendus", "Écarts calculés", "Simultanéité des observations",
                 "Co-mouvements", "Lectures cross-asset", "Indicateurs techniques", "4 Risques et scénarios",
                 "Suivi des anticipations", "5 Secteurs, valeurs et portefeuille", "Secteurs",
                 "Hypothèses de marché", "Registres", "Portefeuille", "6 Agenda, sources et limites", "Agenda",
                 "Provenance des marchés", "Sources consultées", "Journal de collecte", "Limites des données",
                 "Calendrier de l'édition", "Contrôles automatiques"]
        found, pos = _headings(self.STORY), -1
        for head in heads:                                         # each one after the previous one
            pos = next((i for i in range(pos + 1, len(found)) if found[i].startswith(head)), None)
            self.assertIsNotNone(pos, head)
        joined = "\n".join(_texts(self.STORY))
        needles = ("Diagnostic du matin", "RÉGIME DE MARCHÉ", "LE PROCHAIN RENDEZ-VOUS CLÉ",
                   "VALEURS À SUIVRE AUJOURD'HUI", "SECTEURS À SURVEILLER", "4.1 Politique monétaire américaine",
                   "4.2 Prix de l'énergie", "4.3 Valorisations technologiques")
        positions = [joined.index(n) for n in needles]
        self.assertEqual(positions, sorted(positions))

    def test_every_heading_has_content(self):
        for report in (self.REPORT, build_report(DEMO), build_report(strip_v02(DEMO))):
            flat = [fl for fl in _flatten(build_story(build_view(report), F))
                    if not isinstance(fl, (Spacer, CondPageBreak, PageBreak))]
            for i, fl in enumerate(flat):
                if isinstance(fl, Paragraph) and fl.style.name in ("h2", "h2t", "h3", "label"):
                    self.assertLess(i + 1, len(flat), fl.getPlainText())
                    nxt = flat[i + 1]
                    is_head = isinstance(nxt, Paragraph) and nxt.style.name in ("h1", "h1s", "h2", "h2t")
                    self.assertFalse(is_head, fl.getPlainText())

    def test_part_break_rule_from_the_configuration(self):
        breaks = [fl for fl in self.STORY if isinstance(fl, CondPageBreak)]
        self.assertGreaterEqual(len(breaks), 5)
        cfg = load_config()
        self.assertIn(70 * mm, [b.height for b in breaks])
        cfg["report"]["part_break_min_space_mm"] = 400               # more than a page: every part on a new page
        info = self.assertValidPdf(self.REPORT, cfg=cfg)
        pages = list(info["sections"].values())
        self.assertEqual(len(set(pages)), 6)
        cfg["report"]["part_break_min_space_mm"] = 0
        tight = render_pdf(self.REPORT, self.out, cfg=cfg)
        self.assertLessEqual(tight["pages"], info["pages"])

    def test_one_figure_one_place(self):
        text = "\n".join(_texts(self.STORY) + _drawn(self.STORY))
        cfg = load_config()
        for item in DEMO_V3_FULL["markets"] + DEMO_V3_FULL["markets_ext"]:
            if item["value"] is None:
                continue
            level = number(item["value"], instrument_spec(item["instrument"], cfg)["decimals"])
            found = re.findall(r"(?<![\d,])" + re.escape(level) + r"(?![\d,])", text)
            self.assertEqual(len(found), 1, item["instrument"])
        self.assertEqual(text.count("+0,62" + NB + "%"), 1)         # S&P 500 change: its tile only

    def test_tiles_in_three_titled_rows(self):
        rows = [fl for fl in _flatten(self.STORY) if isinstance(fl, Tiles)]
        self.assertEqual([(r.title, len(r.tiles)) for r in rows],
                         [("Actions", 4), ("Taux", 4), ("Change et matières premières", 4)])
        drawn = _drawn(self.STORY)
        self.assertIn("Clôture 30/11 22h00 · agence", drawn)
        self.assertIn("élevée", drawn)

    def test_scenario_cards_put_the_probability_forward(self):
        cards = [fl for fl in _flatten_tables(self.STORY) if getattr(fl, "mi_scenarios", None)]
        self.assertEqual(len(cards), 3)
        self.assertEqual(len(cards[0]._cellvalues[1]), 3)            # three columns: central, favorable, adverse
        top = [p for cell in cards[0]._cellvalues[1] for p in cell]
        self.assertEqual([p.getPlainText() for p in top],
                         ["Scénario central", "55" + NB + "%", "Scénario favorable", "20" + NB + "%",
                          "Scénario défavorable", "25" + NB + "%"])
        self.assertGreaterEqual(top[1].style.fontSize, 2 * top[0].style.fontSize)   # the probability stands out
        self.assertEqual([p.getPlainText() for cell in cards[2]._cellvalues[1] for p in cell],
                         ["Scénario central", "Probabilité non estimée", "Scénario favorable",
                          "Probabilité non estimée", "Scénario défavorable", "Probabilité non estimée"])
        joined = "\n".join(_texts(self.STORY))
        self.assertIn(NO_PROBABILITY_NOTE, joined)
        self.assertIn("Justification de la probabilité :", joined)

    def test_regime_and_sectors_to_watch(self):
        texts = _texts(self.STORY)
        regime = texts.index("RÉGIME DE MARCHÉ")
        self.assertEqual(texts[regime + 1], "Appétit pour le risque")
        self.assertTrue(texts[regime + 2].startswith("Entrées : S&P 500" + NB + "▲ · Nasdaq 100" + NB + "▲ · VIX"
                                                     + NB + "▼"))          # signs only, never a figure
        self.assertIn("(6 connues sur 6)", texts[regime + 2])
        self.assertTrue(texts[regime + 3].endswith("non prédictive."))
        sectors = next(t for t in texts if t.startswith("SECTEURS À SURVEILLER"))
        self.assertIn("Semi-conducteurs (structurel) · Énergie (conjoncturel)", sectors)

    def test_macro_cross_asset_and_part6_texts(self):
        joined = "\n".join(_texts(self.STORY))
        for needle in ("+0,1" + NB + "pt (calculé)", "consensus non disponible", "historique insuffisant (n = 0)",
                       "Corrélation observée, pas une causalité.", "non collectés : Dow Jones",
                       "CORRÉLATION OBSERVÉE", "Indicateurs techniques : historique insuffisant",
                       "Suivi des anticipations : registre non fourni pour cette génération.",
                       "Hypothèses de marché : aucune.", "Hypothèse de marché, pas une recommandation.",
                       "Recommandation : aucune", "Portefeuille IBKR non accessible pour cette édition",
                       "consultée : 2 · échec : 1", "Version du code\n0.1.0", "origine : Agence Alpha (fictive)",
                       "Données arrêtées (cutoff)\nmardi 1er décembre 2026 à 8h00",
                       "valeur divergente : 2" + NB + "031,80", "recherche terminée après le cutoff"):
            self.assertIn(needle, joined)

    def test_links_show_their_label(self):
        builder = _Builder(self.VIEW, F)
        markup = builder.links([{"id": "a", "org": "Org", "label": "Org (1)", "url": "https://example.org/a"},
                                {"id": "b", "org": "Org", "label": "Org (2)", "url": "https://example.org/b"}])
        self.assertIn("Org (1)", markup)
        self.assertIn("Org (2)", markup)

    def test_texts_added_by_the_pdf_give_no_advice(self):
        for text in (pdf.BADGE_NOTE, pdf.BARS_NOTE, pdf.SURPRISE_NOTE, pdf.PROVENANCE_NOTE, pdf.TECH_NOTE,
                     pdf.DISCLAIMER, "détail en partie 5"):
            self.assertIsNone(find_advice(text), text)


def _flatten_tables(flowables):
    """Every flowable, tables included (``_flatten`` replaces a table by its cells)."""
    for fl in flowables:
        if isinstance(fl, KeepTogether):
            yield from _flatten_tables(fl._content)
        else:
            yield fl


class TestDashboardFit(Base):
    def test_long_diagnostic_is_set_denser_before_overflowing(self):
        base = copy.deepcopy(DEMO_V3_FULL)
        text = base["diagnostic"]["text"]
        for extra in range(1, 12):
            snap = copy.deepcopy(base)
            snap["diagnostic"]["text"] = text + " EXEMPLE FICTIF : phrase supplémentaire." * extra * 2
            view = build_view(build_report(snap))
            if _Builder(view, F).dashboard_height() > ROOM:
                break
        else:
            self.skipTest("le tableau de bord ne déborde jamais avec ces textes")
        self.assertLessEqual(_Builder(view, F, dense=True).dashboard_height(), ROOM)
        info = render_pdf(build_report(snap), self.out)
        self.assertEqual(info["sections"]["Intelligence macroéconomique"], 2)
        self.assertFalse(dashboard_overflows(info))

    def test_watchlist_words_are_never_split(self):
        """« ► Assemblée générale » (0.2 demo): the arrow and the first word fit the move column."""
        for fonts in (F, WIDE):
            for view in (build_view(build_report(copy.deepcopy(DEMO))), build_view(full_report())):
                table = next(fl for fl in _flatten_tables(_Builder(view, fonts).watchlist())
                             if isinstance(fl, Table))
                self.assertAlmostEqual(sum(table._colWidths), 88 * mm)
                for n, row in enumerate(table._cellvalues):
                    for col, cell in enumerate(row):
                        room = table._colWidths[col] - 6       # right padding (the left one is 0)
                        self.assertLessEqual(cell.minWidth(), room, (fonts.family, n, col, cell.getPlainText()))

    def test_long_watchlist_never_crashes_and_is_reported(self):
        snap = copy.deepcopy(DEMO)
        snap["watchlist"] = [{"name": "Société %d" % i, "move_text": "+1 %", "direction": 1,
                              "reason": "raison détaillée " * 16, "source_ids": ["DEMO-PRESS"]} for i in range(6)]
        info = render_pdf(build_report(snap), self.out)
        self.assertGreater(info["sections"]["Intelligence macroéconomique"], 2)   # page 1 overflowed
        self.assertTrue(dashboard_overflows(info))

    def test_cli_warns_only_when_page_one_overflows(self):
        snap = copy.deepcopy(DEMO)
        snap["watchlist"] = [{"name": "Société %d" % i, "move_text": "+1 %", "direction": 1,
                              "reason": "raison détaillée " * 16, "source_ids": ["DEMO-PRESS"]} for i in range(6)]
        lines = cli._write(build_report(snap), Path(self.tmp.name) / "long")
        self.assertTrue(any(line.startswith("AVERTISSEMENT : la page 1 déborde") for line in lines))
        lines = cli._write(full_report(), Path(self.tmp.name) / "demo")
        self.assertFalse(any(line.startswith("AVERTISSEMENT : la page 1") for line in lines))


class TestReviewFixes(Base):
    def test_agenda_overflow_paragraph(self):
        texts = _texts(build_story(build_view(build_report(DEMO)), F))
        self.assertIn("Autres rendez-vous : Indice fictif des directeurs d'achat (EXEMPLE) (01/12)", texts)

    def test_v01_quirks_render(self):
        old = strip_v02(DEMO)
        old["events"][0]["asof"] = "à confirmer"
        old["markets"].append({"instrument": "Stoxx 600", "value": 500, "unit": "points", "change": "+0,1 %",
                               "status": "close", "asof": "2026-11-13T17:35:00+01:00", "source_id": "DEMO-AGG"})
        render_pdf(build_report(old), self.out)
        self.assertTrue(self.out.read_bytes().startswith(b"%PDF"))


if __name__ == "__main__":
    unittest.main()
