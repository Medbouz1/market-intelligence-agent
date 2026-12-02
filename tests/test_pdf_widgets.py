import copy
import io
import unittest

from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

from market_intelligence.engine import build_report
from market_intelligence.fmt import NB
from market_intelligence.fonts import register_fonts
from market_intelligence.pdf_widgets import (
    AMB, CONFIDENCE, Bars, Chips, Tiles, Timeline, assign_lanes, draw_arrow, fit_text, tile_when,
)
from market_intelligence.view import CALCULATED, build_view

from tests.helpers import DEMO, DEMO_V3_FULL, wide_fonts

F = register_fonts()
HELV = register_fonts(candidates=[])
WIDE = wide_fonts()
R = build_report(DEMO)
V = build_view(R)
V3 = build_view(build_report(copy.deepcopy(DEMO_V3_FULL)))
ARROWS = set("▲▼►")


def row(view, title):
    return next(r["tiles"] for r in view["tile_rows"] if r["title"] == title)


class RecordingCanvas(Canvas):
    """Canvas that remembers every string drawn, with its font and size."""

    def __init__(self):
        super().__init__(io.BytesIO())
        self.texts = []

    def _record(self, text):
        self.texts.append((text, self._fontname, self._fontsize))

    def drawString(self, x, y, text, *a, **k):
        self._record(text)
        return super().drawString(x, y, text, *a, **k)

    def drawRightString(self, x, y, text, *a, **k):
        self._record(text)
        return super().drawRightString(x, y, text, *a, **k)

    def drawCentredString(self, x, y, text, *a, **k):
        self._record(text)
        return super().drawCentredString(x, y, text, *a, **k)


def render(flowable, width=182 * mm):
    c = RecordingCanvas()
    flowable.wrapOn(c, width, 500 * mm)
    flowable.drawOn(c, 14 * mm, 20 * mm)
    c.showPage()
    c.save()
    return c.texts


class TestFitText(unittest.TestCase):
    def test_fit_text_shrinks_then_truncates(self):
        t, s = fit_text("Nasdaq 100", F.semibold, 7.4, 100 * mm)
        self.assertEqual((t, s), ("Nasdaq 100", 7.4))
        t, s = fit_text("x" * 200, F.semibold, 7.4, 30 * mm)
        self.assertTrue(t.endswith("…"))
        self.assertLessEqual(stringWidth(t, F.semibold, s), 30 * mm)
        self.assertAlmostEqual(s, 7.4 * 0.82, places=2)

    def test_fit_text_shrinks_without_truncating_when_enough(self):
        text = "Treasury 10 ans"
        width = stringWidth(text, F.semibold, 10) * 0.9
        t, s = fit_text(text, F.semibold, 10, width)
        self.assertEqual(t, text)
        self.assertLess(s, 10)
        self.assertGreaterEqual(s, 8.2)
        self.assertLessEqual(stringWidth(t, F.semibold, s), width + 0.01)

    def test_draw_arrow_width(self):
        c = Canvas(io.BytesIO())
        self.assertEqual(draw_arrow(c, 0, 0, 6, None), 0)
        for d in (1, -1, 0):
            self.assertGreater(draw_arrow(c, 0, 0, 6, d), 6)


class TestLanes(unittest.TestCase):
    def test_assign_lanes(self):
        self.assertEqual(assign_lanes([50, 50], [30, 30]), [0, 2])
        self.assertEqual(assign_lanes([50] * 5, [30] * 5), [0, 2, 1, 3, None])
        self.assertEqual(assign_lanes([10, 100], [30, 30]), [0, 0])

    def test_assign_lanes_respects_gap(self):
        self.assertEqual(assign_lanes([0, 30.5], [30, 30], gap=1 * mm), [0, 2])
        self.assertEqual(assign_lanes([0, 30 + 1 * mm], [30, 30], gap=1 * mm), [0, 0])


class TestTileWhen(unittest.TestCase):
    def test_status_gets_the_paris_observation_time(self):
        self.assertEqual(tile_when({"status_text": "Clôture 30/11", "observed_text": "30/11 22h00"}),
                         "Clôture 30/11 22h00")
        self.assertEqual(tile_when({"status_text": "Fixing BCE 13/11", "observed_text": "13/11 22h00"}),
                         "Fixing BCE 13/11 22h00")

    def test_time_never_written_twice(self):
        self.assertEqual(tile_when({"status_text": "Séance 01/12 07:30", "observed_text": "01/12 7h30"}),
                         "Séance 01/12 07:30")
        self.assertEqual(tile_when({"status_text": "Clôture 30/11", "observed_text": "30/11"}), "Clôture 30/11")

    def test_other_day_or_no_time(self):
        self.assertEqual(tile_when({"status_text": "Clôture", "observed_text": "30/11 22h00"}),
                         "Clôture · 30/11 22h00")
        self.assertEqual(tile_when({"status_text": "Non vérifié", "observed_text": None}), "Non vérifié")


class TestTiles(unittest.TestCase):
    def test_row_height_grows_only_for_the_extra_lines(self):
        plain = Tiles(row(V, "Actions"), 182 * mm, F, cols=4)
        self.assertAlmostEqual(plain.wrap(182 * mm, 500 * mm)[1], Tiles.HEIGHT, places=1)
        titled = Tiles(row(V, "Actions"), 182 * mm, F, cols=4, title="Actions")
        self.assertAlmostEqual(titled.wrap(182 * mm, 500 * mm)[1], Tiles.HEIGHT + Tiles.TITLE, places=1)
        extra = Tiles(row(V3, "Actions"), 182 * mm, F, cols=4)          # S&P 500 has 1-week and 1-month changes
        self.assertAlmostEqual(extra.wrap(182 * mm, 500 * mm)[1], Tiles.HEIGHT + Tiles.EXTRA, places=1)
        dense = Tiles(row(V, "Actions"), 182 * mm, F, cols=4, dense=True)
        self.assertLess(dense.wrap(182 * mm, 500 * mm)[1], Tiles.HEIGHT)

    def test_grid_of_twelve_still_supported(self):
        w, h = Tiles(V["tiles"], 182 * mm, F).wrap(182 * mm, 500 * mm)
        self.assertAlmostEqual(h, 3 * Tiles.HEIGHT + 2 * Tiles.GAP, places=1)

    def test_tiles_draw_values_and_vector_arrows(self):
        texts = [t for t, _, _ in render(Tiles(V["tiles"], 182 * mm, F))]
        self.assertIn("Treasury 2 ans", texts)
        self.assertIn("Indisponible", texts)
        self.assertIn("Fixing BCE 13/11 22h00", texts)
        self.assertFalse(any(ARROWS & set(t) for t in texts))

    def test_row_title_drawn(self):
        texts = [t for t, _, _ in render(Tiles(row(V3, "Taux"), 182 * mm, F, cols=4, title="Taux"))]
        self.assertEqual(texts[0], "TAUX")

    def test_confidence_badge_class_time_and_calculated(self):
        texts = [t for t, _, _ in render(Tiles(row(V3, "Actions"), 182 * mm, F, cols=4))]
        self.assertIn("élevée", texts)                                   # S&P 500: two independent origins
        self.assertIn("moyenne", texts)
        self.assertIn("Clôture 30/11 22h00 · agence", texts)
        self.assertIn(CALCULATED, texts)                                 # Euro Stoxx 50 change is computed
        self.assertIn("1 sem. +1,80" + NB + "% · 1 mois +3,10" + NB + "%", texts)
        self.assertEqual(texts.count(CALCULATED), 1)
        self.assertEqual(set(CONFIDENCE), {"élevée", "moyenne", "faible"})

    def test_unavailable_tile_has_no_badge(self):
        texts = [t for t, _, _ in render(Tiles(row(V3, "Change et matières premières"), 182 * mm, F, cols=4))]
        self.assertIn("faible", texts)                                   # Gold: contradicted, gap documented
        self.assertIn("Indisponible", texts)                             # WTI
        self.assertEqual(sum(t in CONFIDENCE for t in texts), 3)              # EUR/USD, Gold, Brent

    def test_long_tile_text_is_truncated(self):
        tiles = copy.deepcopy(V["tiles"])
        tiles[0]["label"] = "Un nom de marché beaucoup trop long pour sa tuile"
        tiles[0]["status_text"] = "Un libellé de statut lui aussi bien trop long pour la place"
        drawn = render(Tiles(tiles, 182 * mm, F))
        tile_w = (182 * mm - 3 * Tiles.GAP) / 4
        long = [(t, f, s) for t, f, s in drawn if t.endswith("…")]
        self.assertEqual(len(long), 2)
        for t, f, s in long:
            self.assertLess(stringWidth(t, f, s), tile_w - 3.4 * mm)

    def test_dashboard_rows_have_four_tiles_at_most(self):
        for view in (V, V3):
            self.assertTrue(all(len(r["tiles"]) <= 4 for r in view["tile_rows"]), view["tile_rows"])

    def test_dashboard_tiles_keep_their_texts_inside(self):
        """Every row as the report draws it, with the system font and with the Linux widths: nothing cut."""
        for fonts in (F, WIDE):
            for view in (V, V3):
                for r in view["tile_rows"]:
                    cols = max(3, len(r["tiles"]))
                    with self.subTest(font=fonts.family, row=r["title"]):
                        drawn = render(Tiles(r["tiles"], 182 * mm, fonts, cols=cols))
                        inner = (182 * mm - (cols - 1) * Tiles.GAP) / cols - Tiles.PAD_L - Tiles.PAD_R
                        for t, f, s in drawn:
                            self.assertLessEqual(stringWidth(t, f, s), inner + 0.01, t)
                        self.assertEqual([t for t, _, _ in drawn if t.endswith("…")], [])


class TestWidgets(unittest.TestCase):
    def test_chips(self):
        chips = Chips(V["weather"], 182 * mm, F)
        self.assertEqual(chips.wrap(182 * mm, 500 * mm), (182 * mm, 12 * mm))   # météo : pas de détail
        self.assertEqual(Chips(V["morning"], 182 * mm, F).wrap(182 * mm, 500 * mm), (182 * mm, 15.5 * mm))
        texts = [t for t, _, _ in render(chips)]
        self.assertIn("Hausse", texts)
        self.assertIn("Indisponible", texts)
        self.assertEqual(Chips([], 182 * mm, F).wrap(182 * mm, 500 * mm), (182 * mm, 0))

    def test_bars(self):
        bars = Bars("Variations en %", V["bars_pct"], 88 * mm, F)
        w, h = bars.wrap(88 * mm, 500 * mm)
        self.assertAlmostEqual(h, 7 * mm + 6 * 5.6 * mm + 2 * mm, places=1)
        texts = [t for t, _, _ in render(bars, 88 * mm)]
        # title and names only: each figure is in the tiles of part 1
        self.assertEqual(texts, ["Variations en %"] + [label for label, _, _ in V["bars_pct"]])
        zero = Bars("Taux", [("Bund 2 ans", 0, 0)], 88 * mm, F)
        self.assertEqual([t for t, _, _ in render(zero, 88 * mm)], ["Taux", "Bund 2 ans"])

    def test_timeline_draws_and_summarises_overflow(self):
        tl = V["timeline"]
        texts = [t for t, _, _ in render(Timeline(tl["days"], tl["items"], 182 * mm, F, tl["outside"]))]
        self.assertIn("Aujourd'hui", texts)
        crowded = [{"day": 3, "title": "Événement %d" % i, "sub": "heure à vérifier", "key": i == 0}
                   for i in range(6)]
        texts = [t for t, _, _ in render(Timeline(tl["days"], crowded, 182 * mm, F))]
        self.assertIn("Événement 0", texts)          # the key event is always placed

    def test_key_event_dot_drawn_last_on_its_day(self):
        days = V["timeline"]["days"]
        items = [{"day": 0, "title": "Rendez-vous clé", "sub": "heure à vérifier", "key": True},
                 {"day": 0, "title": "Autre rendez-vous du jour", "sub": "heure à vérifier", "key": False}]
        c = RecordingCanvas()
        circles = []
        original = c.circle

        def circle(x, y, r, *a, **k):
            circles.append((round(x, 2), c._fillColorObj.hexval()))
            return original(x, y, r, *a, **k)

        c.circle = circle
        tl = Timeline(days, items, 182 * mm, F)
        tl.wrapOn(c, 182 * mm, 500 * mm)
        tl.drawOn(c, 0, 0)
        self.assertEqual(len(circles), 2)
        self.assertEqual(circles[-1][1], AMB.hexval())

    def test_helvetica_fallback_draws_safe_text(self):
        for flowable in (Tiles(V["tiles"], 182 * mm, HELV), Tiles(row(V3, "Actions"), 182 * mm, HELV, cols=4),
                         Chips(V["weather"], 182 * mm, HELV), Bars("x", V["bars_pb"], 88 * mm, HELV),
                         Timeline(V["timeline"]["days"], V["timeline"]["items"], 182 * mm, HELV)):
            texts = [t for t, _, _ in render(flowable)]
            self.assertFalse(any("−" in t or ARROWS & set(t) for t in texts), flowable)


class TestReviewFixes(unittest.TestCase):
    def test_unavailable_tile_hides_unit(self):
        texts = [t for t, _, _ in render(Tiles(V["tiles"], 182 * mm, F))]
        self.assertEqual(texts.count("$/b"), 1)          # Brent only; WTI is unavailable

    def test_timeline_overflow_listed_not_drawn(self):
        days = V["timeline"]["days"]
        crowded = [{"day": 3, "title": "Événement %d" % i, "sub": "heure à vérifier", "key": i == 0}
                   for i in range(6)]
        tl = Timeline(days, crowded, 182 * mm, F, outside=["Lointain (01/12)"])
        rest = tl.overflow()
        self.assertIn("Événement 4 (" + days[3]["date"][8:10] + "/" + days[3]["date"][5:7] + ")", rest)
        self.assertEqual(rest[-1], "Lointain (01/12)")
        self.assertFalse(any(t.startswith("Autres") for t, _, _ in render(tl)))


if __name__ == "__main__":
    unittest.main()
