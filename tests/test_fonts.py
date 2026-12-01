import tempfile
import unittest
from pathlib import Path

from market_intelligence.fonts import HELVETICA, FontSet, default_candidates, register_fonts, safe_text


def _any_default_font_exists():
    return any(all(p.exists() for p in files.values()) for _, files in default_candidates())


def _missing():
    return {"regular": Path("nope.ttf"), "bold": Path("nope.ttf"),
            "semibold": Path("nope.ttf"), "italic": Path("nope.ttf")}


class TestFonts(unittest.TestCase):
    def test_fallback_to_helvetica(self):
        f = register_fonts(candidates=[("Missing", _missing())])
        self.assertEqual(f.family, "Helvetica")
        self.assertFalse(f.unicode)
        self.assertEqual((f.regular, f.bold, f.semibold, f.italic),
                         ("Helvetica", "Helvetica-Bold", "Helvetica-Bold", "Helvetica-Oblique"))

    def test_corrupt_font_file_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.ttf"
            bad.write_bytes(b"not a font")
            f = register_fonts(candidates=[("Broken", {k: bad for k in _missing()})])
        self.assertEqual(f.family, "Helvetica")

    def test_safe_text_for_helvetica(self):
        f = register_fonts(candidates=[])
        self.assertEqual(safe_text("▲ +0,65 % · −1 pb ●", f), "+ +0,65 % · -1 pb •")
        self.assertEqual(safe_text("▼ ► ≈   x", f), "- = ~   x")

    def test_safe_text_identity_for_unicode(self):
        f = FontSet("X", "a", "b", "c", "d", True)
        self.assertEqual(safe_text("▲ ►", f), "▲ ►")

    @unittest.skipUnless(_any_default_font_exists(), "aucune police Unicode installée")
    def test_non_latin_scripts_are_replaced(self):
        for fonts in (HELVETICA, FontSet("X", "X", "X-B", "X-S", "X-I", True)):
            self.assertEqual(safe_text("NBS \u56fd\u5bb6\u7edf\u8ba1\u5c40 (PMI)", fonts), "NBS […] (PMI)")

    def test_default_finds_unicode_font(self):
        f = register_fonts()
        self.assertTrue(f.unicode)
        self.assertTrue(f.regular.startswith("MI-"))
        self.assertEqual(register_fonts(), f)   # idempotent


if __name__ == "__main__":
    unittest.main()
