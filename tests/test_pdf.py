import copy
import io
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import KeepTogether, Paragraph, Spacer, Table

from market_intelligence.engine import build_report
from market_intelligence.fonts import register_fonts
from market_intelligence.pdf import (
    LEGEND, W, _styles, build_story, draw_first_page, draw_later_page, make_doc, render_pdf,
)
from market_intelligence.pdf_widgets import Bars, Chips, Tiles, Timeline
from market_intelligence.view import build_view

from tests.helpers import DEMO, strip_v02

F = register_fonts()
SECTION_TITLES = ["Synthèse exécutive", "Tableau des marchés", "Analyse macroéconomique et financière",
                  "Trois risques majeurs et scénarios", "Agenda : les rendez-vous qui comptent",
                  "Sources consultées", "Impact sur le portefeuille IBKR"]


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
    return [fl.getPlainText() for fl in _flatten(flowables) if isinstance(fl, Paragraph)]


class RecordingCanvas(Canvas):
    def __init__(self):
        super().__init__(io.BytesIO(), pagesize=(210 * mm, 297 * mm))
        self.texts = []

    def drawString(self, x, y, text, *a, **k):
        self.texts.append(text)
        return super().drawString(x, y, text, *a, **k)

    drawRightString = drawCentredString = drawString


class TestPdf(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "report.pdf"

    def tearDown(self):
        self.tmp.cleanup()

    def assertValidPdf(self, report, fonts=None, min_pages=2):
        info = render_pdf(report, self.out, fonts=fonts)
        self.assertTrue(self.out.read_bytes().startswith(b"%PDF"))
        self.assertGreaterEqual(_pages(self.out), min_pages)
        return info

    def test_pdf_from_demo_v02(self):
        info = self.assertValidPdf(build_report(DEMO), min_pages=4)
        self.assertEqual(list(info["sections"]), SECTION_TITLES)
        self.assertEqual(info["sections"]["Synthèse exécutive"], 2)    # page 1 holds on one page
        self.assertEqual(info["sections"]["Tableau des marchés"], 2)   # no needless page break after a short section
        self.assertLessEqual(info["pages"], 4)
        self.assertEqual(info["pages"], _pages(self.out))

    def test_page1_blocks_in_order(self):
        texts = _texts(build_story(build_view(build_report(DEMO)), F))
        joined = "\n".join(texts)
        for needle in ("Diagnostic du matin", "MÉTÉO", "LES 12 MARCHÉS SUIVIS", "CE MATIN AVANT 8H",
                       "LE RENDEZ-VOUS CLÉ DU JOUR", "VALEURS À SUIVRE AUJOURD'HUI",
                       "Points de vigilance, pas des recommandations."):
            self.assertIn(needle, joined)
        self.assertIn("progressé vendredi", joined)
        self.assertIn("Banque centrale fictive. Points de vigilance, pas des recommandations.", joined)
        self.assertIn("Sources : Calendrier fictif", texts)
        self.assertNotIn("**", joined)
        self.assertIn(LEGEND, texts)

    def test_pdf_from_v01(self):
        report = build_report(strip_v02(DEMO))
        self.assertValidPdf(report)
        joined = "\n".join(_texts(build_story(build_view(report), F)))
        for absent in ("Diagnostic du matin", "MÉTÉO", "CE MATIN AVANT 8H", "RENDEZ-VOUS CLÉ", "VALEURS À SUIVRE"):
            self.assertNotIn(absent, joined)
        self.assertIn("Portefeuille IBKR non accessible pour cette édition", joined)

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
        self.assertIn("DONNÉES FICTIVES", c.texts)
        self.assertNotIn("MAQUETTE", c.texts)
        self.assertIn("Recherche web publique · aucune connexion IBKR · aucun ordre", c.texts)
        self.assertIn("Lundi 16 novembre 2026 · édition de 8h00, heure de Paris", c.texts)
        self.assertIn(view["period_text"], c.texts)
        self.assertIn("Recherche terminée à 8h20", c.texts)
        c = RecordingCanvas()
        draw_later_page(c, SimpleNamespace(pagesize=(210 * mm, 297 * mm), page=3), view, F)
        self.assertIn(" · DONNÉES FICTIVES", c.texts)
        self.assertIn("3", c.texts)
        real = dict(view, synthetic=False)
        c = RecordingCanvas()
        draw_first_page(c, doc, real, F)
        self.assertNotIn("DONNÉES FICTIVES", c.texts)

    def test_frame_width_matches_content_width(self):
        doc = make_doc(self.out, "x")
        doc.build([Spacer(1, 1)])
        frame = doc.pageTemplates[0].frames[0]
        self.assertAlmostEqual(frame._aW, W, places=2)
        self.assertAlmostEqual(frame._x1 + frame._leftPadding, 14 * mm, places=2)

    def test_section_titles_never_orphaned(self):
        story = build_story(build_view(build_report(DEMO)), F)
        groups = [fl for fl in story if isinstance(fl, KeepTogether)
                  and any(getattr(x, "mi_section", None) for x in fl._content)]
        self.assertEqual(len(groups), 7)
        for group in groups:
            titles = [i for i, x in enumerate(group._content) if getattr(x, "mi_section", None)]
            self.assertLess(titles[0] + 2, len(group._content), "titre sans contenu qui suit")
            self.assertFalse(any(isinstance(x, KeepTogether) for x in group._content), "KeepTogether imbriqué")
        styles = _styles(F)
        self.assertTrue(styles["h2"].keepWithNext and styles["label"].keepWithNext)
        self.assertEqual(styles["badge"].autoLeading, "max")

    def test_timeline_in_agenda(self):
        story = list(_flatten(build_story(build_view(build_report(DEMO)), F)))
        self.assertEqual(sum(isinstance(fl, Timeline) for fl in story), 1)


class TestReviewFixes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "report.pdf"

    def tearDown(self):
        self.tmp.cleanup()

    def test_long_watchlist_never_crashes(self):
        snap = copy.deepcopy(DEMO)
        snap["watchlist"] = [{"name": "Société %d" % i, "move_text": "+1 %", "direction": 1,
                              "reason": "raison détaillée " * 16, "source_ids": ["DEMO-PRESS"]} for i in range(6)]
        info = render_pdf(build_report(snap), self.out)
        self.assertGreater(info["sections"]["Synthèse exécutive"], 2)   # page 1 overflowed, reported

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
