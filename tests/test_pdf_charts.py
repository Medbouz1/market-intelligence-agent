"""Charts of the final edition: sparklines, yield curves, correlation heatmap, rising / falling bar. Fictitious figures."""
import io
import unittest

from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas

from market_intelligence import pdf_charts as charts
from market_intelligence.fmt import NB
from market_intelligence.fonts import register_fonts
from market_intelligence.pdf_base import FALL, RISE, heat_color, mix

from tests.helpers import wide_fonts

FONTS = (register_fonts(), wide_fonts(), register_fonts(candidates=[]))


class Recording(Canvas):
    """Canvas that keeps the strings, the circles and the filled rectangles it draws."""

    def __init__(self):
        super().__init__(io.BytesIO())
        self.texts, self.circles, self.fills = [], [], []

    def drawString(self, x, y, text, *a, **k):
        self.texts.append((x, y, text))
        return super().drawString(x, y, text, *a, **k)

    def drawRightString(self, x, y, text, *a, **k):
        self.texts.append((x, y, text))
        return super().drawRightString(x, y, text, *a, **k)

    def drawCentredString(self, x, y, text, *a, **k):
        self.texts.append((x, y, text))
        return super().drawCentredString(x, y, text, *a, **k)

    def circle(self, x, y, r, *a, **k):
        self.circles.append((x, y, r))
        return super().circle(x, y, r, *a, **k)

    def rect(self, x, y, w, h, *a, **k):
        self.fills.append((x, y, w, h))
        return super().rect(x, y, w, h, *a, **k)

    def roundRect(self, x, y, w, h, *a, **k):
        self.fills.append((x, y, w, h))
        return super().roundRect(x, y, w, h, *a, **k)


def drawn(flowable):
    canvas = Recording()
    flowable.canv = canvas
    flowable.wrap(500, 800)
    flowable.draw()
    return canvas


def panel(**extra):
    years = ((0.25, "3" + NB + "mois"), (2, "2" + NB + "ans"), (5, "5" + NB + "ans"), (10, "10" + NB + "ans"),
             (20, "20" + NB + "ans"),
             (30, "30" + NB + "ans"))
    return {"title": "États-Unis", "latest": [(y, t, 3.0 + n / 10) for n, (y, t) in enumerate(years)],
            "before": [(y, t, 2.9 + n / 10) for n, (y, t) in enumerate(years)], "latest_label": "02/12",
            "before_label": "un mois plus tôt"} | extra


class TestScale(unittest.TestCase):
    def test_round_ticks_cover_the_values(self):
        self.assertEqual(charts.nice_ticks(2.83, 3.44), [2.8, 3.0, 3.2, 3.4, 3.6])
        for low, high in ((0.9, 2.4), (-0.5, 3.1), (3.0, 3.0), (4.51, 5.41)):
            ticks = charts.nice_ticks(low, high)
            self.assertLessEqual(ticks[0], low + 1e-9)
            self.assertGreaterEqual(ticks[-1], high - 1e-9)
            self.assertLessEqual(len(ticks), 7)

    def test_two_balanced_lines(self):
        self.assertEqual(charts.balanced("Euro Stoxx 50"), ["Euro", "Stoxx 50"])
        self.assertEqual(charts.balanced("Treasury 10 ans"), ["Treasury", "10 ans"])


class TestSparkline(unittest.TestCase):
    def test_no_text_and_one_marked_point(self):
        canvas = drawn(charts.Sparkline([1, 3, 2, 5, 4], 20 * mm))
        self.assertEqual((canvas.texts, len(canvas.circles)), ([], 1))

    def test_flat_or_too_short_series(self):
        self.assertEqual(len(drawn(charts.Sparkline([2, 2, 2], 20 * mm)).circles), 1)
        self.assertEqual(drawn(charts.Sparkline([2], 20 * mm)).circles, [])

    def test_stays_in_its_box(self):
        x, y, r = drawn(charts.Sparkline(list(range(60)), 20 * mm, 4 * mm)).circles[0]
        self.assertLessEqual(x + r, 20 * mm)
        self.assertLessEqual(y + r, 4 * mm + 0.5)


class TestSplitBar(unittest.TestCase):
    def test_shares_fill_the_width(self):
        canvas = drawn(charts.SplitBar((0.5, 0.1, 0.4), 100))
        self.assertEqual(len(canvas.fills), 3)
        self.assertAlmostEqual(canvas.fills[-1][0] + canvas.fills[-1][2], 100, places=3)

    def test_an_empty_share_is_not_drawn(self):
        self.assertEqual(len(drawn(charts.SplitBar((1.0, 0, 0), 100)).fills), 1)


class TestCurvePanel(unittest.TestCase):
    def test_direct_labels_and_no_figure_on_the_points(self):
        for fonts in FONTS:
            texts = [t for _x, _y, t in drawn(charts.CurvePanel(panel(), 89 * mm, fonts)).texts]
            for text in ("États-Unis", "02/12", "un mois plus tôt"):
                self.assertIn(text, texts)
            self.assertNotIn("3,1" + NB + "%", texts)

    def test_first_and_last_maturities_are_always_named(self):
        for fonts in FONTS:
            canvas = drawn(charts.CurvePanel(panel(), 89 * mm, fonts))
            texts = [t for _x, _y, t in canvas.texts]
            self.assertIn("3" + NB + "mois", texts)
            self.assertIn("30" + NB + "ans", texts)
            self.assertNotIn("20" + NB + "ans", texts)                  # no room beside 30 years
            axis = sorted((x, t) for x, y, t in canvas.texts if t.endswith(("mois", "ans")))
            self.assertEqual(len(axis), len({t for _x, t in axis}))

    def test_labels_of_close_ends_do_not_overlap(self):
        close = panel(before=[(y, t, v - 0.001) for y, t, v in panel()["latest"]])
        canvas = drawn(charts.CurvePanel(close, 89 * mm, FONTS[1]))
        ys = [y for _x, y, t in canvas.texts if t in ("02/12", "un mois plus tôt")]
        self.assertGreaterEqual(abs(ys[0] - ys[1]), 7)

    def test_without_the_month_before(self):
        texts = [t for _x, _y, t in drawn(charts.CurvePanel(panel(before=[]), 89 * mm, FONTS[0])).texts]
        self.assertNotIn("un mois plus tôt", texts)
        self.assertIn("02/12", texts)

    def test_labels_stay_in_the_panel(self):
        for fonts in FONTS:
            for x, _y, text in drawn(charts.CurvePanel(panel(), 89 * mm, fonts)).texts:
                self.assertLess(x, 89 * mm, text)


class TestHeatmap(unittest.TestCase):
    LABELS = ["S&P 500", "Nasdaq 100", "Treasury 10 ans", "Or"]
    MATRIX = [[None] * 4, [0.93, None, None, None], [-0.4, 0.0, None, None], [None, 0.12, -0.05, None]]

    def test_every_cell_has_its_signed_figure(self):
        texts = [t for _x, _y, t in drawn(charts.Heatmap(self.LABELS, self.MATRIX, 112 * mm, FONTS[0])).texts]
        for text in ("+0,93", "−0,40", "0,00", "+0,12", "−0,05", "–"):
            self.assertIn(text, texts)

    def test_long_names_in_two_lines(self):
        labels = self.LABELS + ["Brent", "VIX", "EUR/USD", "Euro Stoxx 50"]
        matrix = [[0.1 if j < i else None for j in range(8)] for i in range(8)]
        texts = [t for _x, _y, t in drawn(charts.Heatmap(labels, matrix, 112 * mm, FONTS[1])).texts]
        self.assertIn("Treasury", texts)
        self.assertIn("10 ans", texts)

    def test_tint_follows_the_sign_and_the_size(self):
        strong, weak = mix(charts.TOGETHER, 0.5), mix(charts.TOGETHER, 0.1)
        self.assertLess(strong.red, weak.red)


class TestHeat(unittest.TestCase):
    def test_colours_by_sign_and_step(self):
        self.assertIsNone(heat_color(0))
        self.assertLess(heat_color(3).red, heat_color(1).red)
        self.assertGreater(heat_color(2).green, heat_color(2).red)
        self.assertGreater(heat_color(-2).red, heat_color(-2).green)
        self.assertEqual((heat_color(9).red, heat_color(-9).red), (heat_color(3).red, heat_color(-3).red))
        self.assertNotEqual(RISE, FALL)


if __name__ == "__main__":
    unittest.main()
