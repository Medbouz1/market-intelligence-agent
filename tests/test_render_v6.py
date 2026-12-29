"""Final edition (0.6) in Markdown and PDF: complete, data only, incomplete and long editions. Fictitious data only."""
import copy
import io
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from reportlab.lib.units import mm
from reportlab.platypus import CondPageBreak, HRFlowable, KeepTogether, Paragraph, Spacer, Table

from market_intelligence import pdf, pdf_final
from market_intelligence.engine import MARKETS, build_report, validate
from market_intelligence.fmt import NB
from market_intelligence.fonts import register_fonts
from market_intelligence.markdown import render_markdown
from market_intelligence.pdf import ROOM, dashboard_overflows, make_doc, render_pdf
from market_intelligence.pdf_base import MUTED
from market_intelligence.pdf_final import MIN_FILL, MIN_WATCH, PAGES, FinalBuilder, fit_dashboard, fitted, measured
from market_intelligence.pdf_widgets import Tiles
from market_intelligence.schema_v6 import prose_ids
from market_intelligence.view import build_view

from tests.helpers import DEMO_V6, data_only, wide_fonts
from tests.test_pdf import RecordingCanvas, _flatten, _headings, _texts
from tests.test_pdf_charts import Recording

F, WIDE, HELVETICA = register_fonts(), wide_fonts(), register_fonts(candidates=[])
FONTS = (F, WIDE, HELVETICA)
PART_BREAK = 70 * mm
HEADINGS = ("h1", "h1s", "h2", "h2t", "h3", "label")
SUB_BLOCKS = ("horizons", "sparklines", "curves", "rotation", "styles", "breadth", "movers", "ideas", "volatility",
              "correlations",
              "technicals", "earnings")


def finished(snapshot):
    """The report as the CLI leaves it."""
    report = build_report(copy.deepcopy(snapshot))
    report.update(generated_at=snapshot["edition"]["date"] + "T08:16:10+01:00", code_version="0.1.0")
    return report


def long_texts(snapshot, factor=3):
    """The demo with written texts as long as those of a real edition (the figures and the sources unchanged)."""
    new, tail = copy.deepcopy(snapshot), " Ce texte fictif prolonge la phrase pour mesurer la mise en page." * factor
    for block in ("summary", "macro"):
        for item in new[block]:
            item["text"] += tail
    for risk in new["risks"]:
        for scenario in risk["scenarios"].values():
            scenario["hypothesis"] += tail
            scenario["impacts"] += tail
    for sector in new["sectors"]:
        sector["nature_rationale"] += tail
    for reading in new["cross_asset"]["readings"]:
        reading["text"] += tail
    return new


class Recorder(pdf._Doc):
    """Document that remembers each flowable with its page."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.trace = []

    def afterFlowable(self, flowable):
        super().afterFlowable(flowable)
        self.trace.append((self.page, flowable))


def written(builder):
    """The document ``builder`` gives."""
    with mock.patch.object(pdf, "_Doc", Recorder):
        doc = make_doc(io.BytesIO(), "2026-12-03")
        doc.build(builder.story(PART_BREAK))
    return doc


_TRACED = {}


def traced(name, fonts):
    """(builder, document) of an edition of ``VIEWS``, as it is written; each once."""
    key = (name, fonts.family)
    if key not in _TRACED:
        builder = fitted(VIEWS[name], fonts, PART_BREAK)
        _TRACED[key] = (builder, written(builder))
    return _TRACED[key]


def orphans(doc):
    """Headings that are the last thing of their page."""
    last = {}
    for page, fl in doc.trace:
        if not isinstance(fl, (Spacer, CondPageBreak, HRFlowable)) and type(fl).__name__ != "PageBreak":
            last[page] = fl
    return [(page, fl.getPlainText()) for page, fl in last.items() if isinstance(fl, Paragraph)
            and fl.style.name in HEADINGS]


REPORT, BARE = finished(DEMO_V6), finished(data_only())
VIEW, BARE_VIEW = build_view(copy.deepcopy(REPORT)), build_view(copy.deepcopy(BARE))
VIEWS = {"complete": VIEW, "data only": BARE_VIEW, "long": build_view(finished(long_texts(DEMO_V6)))}
TEXT, BARE_TEXT = render_markdown(copy.deepcopy(REPORT)), render_markdown(copy.deepcopy(BARE))


class TestDemo(unittest.TestCase):
    def test_validates_with_its_four_warnings(self):
        warnings = validate(copy.deepcopy(DEMO_V6))
        self.assertEqual(len(warnings), 4, warnings)
        self.assertEqual(sum("consensus non daté" in w for w in warnings), 3)
        self.assertLessEqual(set(validate(data_only())), set(warnings))

    def test_entirely_fictitious(self):
        self.assertIs(DEMO_V6["synthetic"], True)
        for source in DEMO_V6["sources"]:
            self.assertTrue(source["url"].startswith("https://example.org/"), source["id"])
            self.assertIn("EXEMPLE FICTIF", source["title"])


class TestMarkdown(unittest.TestCase):
    def test_parts_and_blocks_in_order(self):
        self.assertEqual(re.findall(r"^## (.+)$", TEXT, re.M), [
            "1. Tableau de bord", "2. Intelligence macroéconomique", "3. Analyse cross-asset",
            "4. Risques et scénarios",
            "5. Secteurs, valeurs et portefeuille", "6. Agenda, sources et limites"])
        part3 = TEXT[TEXT.index("## 3."):TEXT.index("## 4.")]
        self.assertEqual(re.findall(r"^### (.+)$", part3, re.M), [
            "Mouvements du jour", "Courbes de taux, pentes et écarts", "Marchés", "Rotation sectorielle",
            "Styles (écart de performance)",
            "Largeur de marché", "Plus fortes variations", "Indicateurs techniques", "Volatilité et corrélations",
            "Co-mouvements",
            "Lectures cross-asset"])

    def test_same_blocks_as_the_pdf(self):
        heads = {h for h in _headings(FinalBuilder(VIEW, F).story(PART_BREAK)) if not re.match(r"\d", h)}
        lines = set(re.findall(r"^#{3,4} (.+)$", TEXT, re.M))
        for head in heads - {"CE MATIN AVANT 8H00 (FOURNISSEUR DE COTATIONS FICTIF)", "Tableau de bord"}:
            self.assertIn(head, lines)

    def test_no_empty_heading(self):
        for text in (TEXT, BARE_TEXT):
            lines = [line for line in text.splitlines() if line.strip()]
            for line, after in zip(lines, lines[1:] + ["## fin"]):
                level, next_level = len(line) - len(line.lstrip("#")), len(after) - len(after.lstrip("#"))
                if level and next_level:
                    self.assertGreater(next_level, level, line)

    def test_one_figure_one_place(self):
        """The level of a market of the twelve is printed once, in the tiles."""
        for tile in VIEW["tiles"]:
            self.assertEqual(len(re.findall(r"(?<![\d,])" + re.escape(tile["value_text"]) + r"(?![\d,])", TEXT)), 1,
                             tile["label"])

    def test_no_internal_id_nor_placeholder(self):
        for text in (TEXT, BARE_TEXT):
            for sid in prose_ids(DEMO_V6["sources"]):
                self.assertNotIn(sid, text)
            self.assertNotIn("citation en langue originale", text)
            self.assertNotIn("[…]", text)

    def test_heavy_words_are_gone(self):
        self.assertNotIn("indice (50 = seuil) (calculé)", TEXT)
        self.assertNotIn("non calculés : MM", TEXT)
        self.assertEqual(TEXT.count("Historique insuffisant (nombre de séances)"), 1)

    def test_signs_and_words(self):
        part3 = TEXT[TEXT.index("### Rotation sectorielle"):TEXT.index("### Styles")]
        rows = [line for line in part3.splitlines() if line.startswith("| ") and "Quadrant" not in line]
        self.assertEqual(len(rows), 11 + 19 + 2)
        for row in rows:
            cells = [c.strip() for c in row.strip("|").split("|")]
            self.assertIn(cells[-1], ("En tête", "S'améliore", "Faiblit", "En retard", "référence"))
            for cell in cells[1:-1]:
                self.assertRegex(cell, r"^(–|[+−]\d+,\d+\s%|0,0+\s%)$")

    def test_tables_are_well_formed(self):
        for text in (TEXT, BARE_TEXT):
            width = None
            for line in text.splitlines():
                if line.startswith("|"):
                    cells = line.count("|") - line.count("\\|")
                    self.assertEqual(width or cells, cells, line)
                    width = cells
                else:
                    width = None

    def test_data_only(self):
        self.assertIn("> **ÉDITION DÉGRADÉE**", BARE_TEXT)
        self.assertIn("Partie 4 non publiée.", BARE_TEXT)
        self.assertNotIn("## 4.", BARE_TEXT)
        self.assertIn("### Trading ideas", BARE_TEXT)
        self.assertIn("### Registres", BARE_TEXT)

    def test_shorter_than_the_standard_layout(self):
        self.assertLess(len(BARE_TEXT.splitlines()), len(TEXT.splitlines()))


class TestPdfPages(unittest.TestCase):
    def test_ten_to_twelve_pages_without_a_near_empty_one(self):
        for fonts in FONTS:
            with self.subTest(fonts=fonts.family):
                _builder, doc = traced("complete", fonts)
                self.assertTrue(PAGES[0] <= doc.page <= PAGES[1], doc.page)
                self.assertGreaterEqual(doc.fills[doc.page], MIN_FILL)
                for page in range(1, doc.page):
                    self.assertGreater(doc.fills[page], 0.6, page)

    def test_page_one_is_the_dashboard(self):
        for fonts in FONTS:
            with self.subTest(fonts=fonts.family):
                builder, doc = traced("complete", fonts)
                self.assertLessEqual(builder.dashboard_height(), ROOM)
                self.assertEqual(doc.sections["Tableau de bord"], 1)
                self.assertEqual(doc.sections["Intelligence macroéconomique"], 2)

    def test_no_heading_at_the_bottom_of_a_page(self):
        for name in VIEWS:
            for fonts in FONTS:
                with self.subTest(name=name, fonts=fonts.family):
                    self.assertEqual(orphans(traced(name, fonts)[1]), [])

    def test_no_heading_at_the_bottom_of_a_page_at_any_size(self):
        for scale in sorted(pdf_final.SCALES)[::3]:
            self.assertEqual(orphans(written(FinalBuilder(VIEW, WIDE, 1, scale))), [], scale)

    def test_data_only_edition_is_short_and_deliberate(self):
        for fonts in FONTS:
            with self.subTest(fonts=fonts.family):
                builder, doc = traced("data only", fonts)
                self.assertLessEqual(doc.page, 9)
                self.assertGreaterEqual(doc.fills[doc.page], MIN_FILL)
                self.assertEqual(list(doc.sections), ["Tableau de bord", "Intelligence macroéconomique",
                                                      "Analyse cross-asset", "Secteurs, valeurs et portefeuille",
                                                      "Agenda, sources et limites"])
                self.assertEqual(doc.sections["Intelligence macroéconomique"], 1)     # it follows on page 1
                texts = " ".join(_texts(builder.story(PART_BREAK)))
                self.assertIn("ÉDITION DÉGRADÉE", texts)
                self.assertNotIn("Registre non fourni", texts)

    def test_long_texts_stay_within_the_limits(self):
        for fonts in FONTS:
            with self.subTest(fonts=fonts.family):
                _builder, doc = traced("long", fonts)
                self.assertLessEqual(doc.page, PAGES[1] + 1)
                self.assertEqual(doc.sections["Intelligence macroéconomique"], 2)

    def test_written_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "final.pdf"
            info = render_pdf(copy.deepcopy(REPORT), path, fonts=F)
            self.assertTrue(path.read_bytes().startswith(b"%PDF"))
            self.assertTrue(PAGES[0] <= info["pages"] <= PAGES[1])
            self.assertFalse(dashboard_overflows(info))
            self.assertEqual(list(info["sections"]), [p["title"] for p in VIEW["parts"]])


class TestFitted(unittest.TestCase):
    def builder_for(self, results):
        """Scale chosen when the sizes give ``results`` ({scale: (pages, fill)})."""
        with mock.patch.object(pdf_final, "measured", lambda builder, _break: results.get(builder.scale, (20, 1, 1))):
            return fitted(VIEW, F, PART_BREAK).scale

    def test_the_usual_size_when_it_fits(self):
        self.assertEqual(self.builder_for({1.0: (11, 0.9, 0.8)}), 1.0)

    def test_another_size_rather_than_a_near_empty_last_page(self):
        self.assertEqual(self.builder_for({1.0: (11, 1, 0.1), 1.02: (11, 1, 0.3), 0.98: (10, 1, 0.9)}), 0.98)

    def test_fewer_pages_rather_than_a_blank_one(self):
        self.assertEqual(self.builder_for({1.0: (9, 0.6, 0.9), 1.02: (9, 0.9, 0.7), 1.04: (10, 0.6, 0.9)}), 1.02)

    def test_larger_rather_than_too_short(self):
        self.assertEqual(self.builder_for({1.0: (9, 1, 0.9), 1.02: (9, 1, 0.95), 0.98: (9, 1, 0.8), 1.04: (10, 1, 0.5)}), 1.04)

    def test_a_page_short_rather_than_two_lines_alone_on_the_last_one(self):
        self.assertEqual(self.builder_for({s: (10, 0.9, 0.05) for s in pdf_final.SCALES} | {1.0: (9, 0.9, 0.72)}), 1.0)

    def test_never_more_than_twelve_pages_when_a_size_allows_it(self):
        self.assertEqual(self.builder_for({1.0: (13, 1, 0.9), 1.02: (13, 1, 0.9), 0.98: (13, 1, 0.2), 0.92: (12, 1, 0.9)}),
                         0.92)

    def test_at_worst_the_fewest_defects(self):
        self.assertEqual(self.builder_for({}), 1.0)
        self.assertEqual(self.builder_for({0.96: (12, 1, 0.1)}), 0.96)

    def test_measured(self):
        pages, emptiest, last = measured(FinalBuilder(BARE_VIEW, F), PART_BREAK)
        self.assertGreater(pages, 1)
        self.assertTrue(0 < emptiest <= 1 and 0 < last <= 1)


class TestFirstRealEdition(unittest.TestCase):
    """Defects seen on the first real edition, one test per fix."""

    def test_watch_rows_go_to_part_5_when_page_1_is_full(self):
        kept = set()
        for sentences in (1, 18, 24, 30, 60):
            report = copy.deepcopy(REPORT)
            report["key_event"] = None
            report["diagnostic"]["text"] = "EXEMPLE FICTIF : " + "les marchés évoluent sans tendance nette. " * sentences
            view = build_view(report)
            dense, rows = fit_dashboard(view, WIDE)
            builder = FinalBuilder(view, WIDE, dense, watch=rows)
            texts = _texts(builder.story(PART_BREAK))
            for w in VIEW["watchlist"]:
                self.assertEqual(texts.count(w["name"]), 1, w["name"])              # nothing lost, nothing twice
            self.assertEqual("Valeurs à suivre (suite)" in texts, rows < 6)
            self.assertEqual(builder.dashboard_height() > ROOM, sentences == 60)    # the warning only when even that fails
            kept.add(rows)
        self.assertEqual(kept, {6, 5, 4, MIN_WATCH})
        self.assertIn("VALEURS À SUIVRE AUJOURD'HUI · séance du 02/12", _texts(FinalBuilder(VIEW, F).dashboard()))

    def test_a_risk_table_is_never_split(self):
        for name in ("complete", "long"):
            for fonts in FONTS:
                doc = traced(name, fonts)[1]
                self.assertEqual(sum(hasattr(fl, "mi_scenarios") for _page, fl in doc.trace), 3)

    def test_sectors_in_full_their_sources_small_and_grey(self):
        builder = FinalBuilder(VIEWS["long"], WIDE)
        for s in builder.v["sectors"]:
            card = builder.sector(s)
            self.assertLessEqual({pdf_final._tight(t).strip() for _head, texts in s["lines"] for t in texts},
                                 set(_texts([card])))
            for frag in card._cellvalues[0][0].frags:
                if frag.text.startswith("["):
                    self.assertEqual((frag.textColor.hexval(), frag.fontSize), (MUTED.hexval(), 6))

    def test_chips_of_the_claims(self):
        builder = FinalBuilder(VIEW, F)
        texts = {b["theme"]: re.sub(r"\s+", " ", builder.claim(b).getPlainText()) for b in VIEW["summary"]}
        for theme, chip in (("Actions", "Établi"), ("Inflation", "Lecture attribuée"), ("Volatilité et crédit", "Données")):
            self.assertTrue(texts[theme].startswith("● " + chip + " " + theme + "."), texts[theme])
            self.assertIn(chip + " · **" + theme + ".** ", TEXT)
        self.assertIn("HYPOTHÈSE Lecture d'ensemble.", texts["Lecture d'ensemble"])
        self.assertIn("Données : cours collectés et calculs de l'édition", TEXT)
        self.assertTrue(any("Données" + NB + ": cours collectés" in t for t in _texts(builder.story(PART_BREAK))))

    def test_one_table_for_the_agenda(self):
        table = next(fl for fl in FinalBuilder(VIEW, F).agenda_rows() if isinstance(fl, Table))
        rows = {"".join(_texts(r[2]))[:24]: tuple("".join(_texts(c)) for c in r[3:5]) for r in table._cellvalues}
        self.assertEqual((rows["Rendez-vous"], rows["Créations d'emplois non "]), (("Consensus", "Précédent"), ("90", "142")))
        self.assertNotIn("Publications à venir", _headings(FinalBuilder(VIEW, F).story(PART_BREAK)))
        self.assertNotIn("Publications à venir", TEXT)

    def test_reconstituted_edition_on_page_1(self):
        report, line = copy.deepcopy(REPORT), "Édition reconstituée : collecte 15h52–15h55, données publiées après 8h00 écartées"
        report["edition"]["collection"].update(started_at="2026-12-03T15:52:00+01:00", ended_at="2026-12-03T15:55:00+01:00")
        builder = FinalBuilder(build_view(copy.deepcopy(report)), WIDE)
        self.assertIn(line.replace(" :", NB + ":"), _texts(builder.dashboard()))
        self.assertIn(line, render_markdown(report))
        self.assertNotIn("reconstituée", TEXT)

    def test_the_trading_ideas_in_the_pdf_and_in_the_text(self):
        texts = " ".join(_texts(FinalBuilder(VIEW, F).ideas()))
        markdown = render_markdown(finished(DEMO_V6))
        for text in ("Trading ideas", "États-Unis · séance du 02/12 · 7 valeurs franchissent le seuil", "Société M (fictive)",
                     "carnet de commandes en recul", "résultats le 03/12", "En cours.", "Bilan, en écart avec la moyenne des valeurs.", "aucune nouvelle idée",
                     "ni conseil ni ordre"):
            self.assertIn(text, texts.replace("\u202f", " ").replace("\xa0", " "))
            self.assertIn(text, markdown.replace("\xa0", " "))
        for level in ("84,20", "96,12", "75,78"):
            self.assertTrue(level in texts and level in markdown, level)

    def test_reason_of_a_mover_on_its_own_line(self):
        builder, row = FinalBuilder(VIEW, F), next(r for r in VIEW["movers"][0]["up"] if r["reason"])
        self.assertTrue(any(getattr(f, "lineBreak", False) for f in builder.mover([row], 0)[0].frags))
        self.assertFalse(any(getattr(f, "lineBreak", False) for f in builder.mover([dict(row, reason=None)], 0)[0].frags))

    def test_curve_notes_on_one_line_and_markets_low_on_a_page(self):
        view = dict(VIEW, curves=dict(VIEW["curves"], missing="Non calculés : X. Points absents : Y."))
        self.assertEqual(sum("Points absents" in t for t in _texts(FinalBuilder(view, F).curves())), 1)
        table = next(fl for fl in FinalBuilder(VIEW, F).markets_table() if isinstance(fl, Table))
        self.assertLessEqual(table.mi_first, 5)

    def test_header_words_never_break(self):
        for fonts in FONTS:
            for fl in FinalBuilder(VIEW, fonts, 2, max(pdf_final.SCALES)).story(PART_BREAK):
                for table in fl._content if isinstance(fl, KeepTogether) else [fl]:
                    for row in table._cellvalues if isinstance(table, Table) else []:
                        for width, cell in zip(table._colWidths, row):
                            for p in _flatten(cell if isinstance(cell, (list, tuple)) else [cell]):
                                if isinstance(p, Paragraph) and p.style.name in ("tcellh", "numh", "fieldh"):
                                    self.assertLessEqual(p.minWidth(), width - 8, p.getPlainText())

    def test_last_session_in_the_tile_and_in_the_text(self):
        self.assertIn("Séance du 02/12 : ▲ +4,81" + NB + "%", TEXT)
        row = next(r for r in VIEW["tile_rows"] if any(t["code"] == "Brent" for t in r["tiles"]))
        canvas = Recording()
        tiles = Tiles(row["tiles"], pdf.W, F, cols=4)
        tiles.canv = canvas
        tiles.draw()
        lines = [y for _x, y, text in canvas.texts if text.startswith("Séance du 02/12 : ")]
        self.assertEqual(len(lines), 4)
        self.assertGreater(min(y for _x, y, _r in canvas.circles), max(lines) + 5)         # the sparkline is above it


class TestPdfBlocks(unittest.TestCase):
    def drawn(self, flowable):
        canvas = RecordingCanvas()
        flowable.canv = canvas
        flowable.wrap(pdf.W, 800)
        flowable.draw()
        return [text for text, *_ in canvas.drawn] if hasattr(canvas, "drawn") else canvas.texts

    def test_sparklines_add_no_digit(self):
        row = VIEW["tile_rows"][0]
        with_spark = Tiles(row["tiles"], pdf.W, F, cols=4)
        bare = Tiles([dict(t, spark=None) for t in row["tiles"]], pdf.W, F, cols=4)
        self.assertTrue(with_spark.spark)
        self.assertEqual(self.drawn(with_spark), self.drawn(bare))

    def test_headings_of_part_3(self):
        builder = FinalBuilder(VIEW, F)
        heads = _headings(builder.blocks(VIEW["parts"][2]))
        self.assertEqual([h for h in heads if not h.startswith(("Secteurs", "S&P", "CAC", "Nasdaq"))], [
            "Mouvements du jour", "Courbes de taux, pentes et écarts", "Marchés", "Rotation sectorielle",
            "Styles (écart de performance)",
            "Largeur de marché", "Plus fortes variations", "Indicateurs techniques", "Volatilité et corrélations",
            "Co-mouvements",
            "Lectures cross-asset"])

    def test_core_levels_only_in_the_tiles(self):
        builder = FinalBuilder(VIEW, F)
        for part in VIEW["parts"][1:]:
            texts = _texts(builder.blocks(part))
            for tile in VIEW["tiles"]:
                for text in texts:
                    self.assertNotRegex(text, r"(?<![\d,])" + re.escape(tile["value_text"]) + r"(?![\d,])")

    def test_heat_comes_with_a_sign(self):
        """No tinted cell without a signed figure or an arrow."""
        builder = FinalBuilder(VIEW, F)
        for part in VIEW["parts"][2:3]:
            for fl in builder.blocks(part):
                if not isinstance(fl, Table):
                    continue
                for command in getattr(fl, "_bkgrndcmds", []):
                    name, (c, r), _end, color = command[0], command[1], command[2], command[3]
                    if name == "BACKGROUND" and r >= 1 and c >= 1 and hasattr(color, "red") and color.red < 0.999 and color.green < 0.999:
                        cell = fl._cellvalues[r][c]
                        if isinstance(cell, Paragraph):
                            self.assertRegex(cell.getPlainText(), r"^([+−▲▼=].*|0.*)$")

    def test_scenarios_in_three_columns(self):
        builder = FinalBuilder(VIEW, F)
        cards = [kept._content[0] for kept in builder.scenarios() if isinstance(kept, KeepTogether)]
        self.assertEqual(len(cards), 3)
        for card, risk in zip(cards, VIEW["scenarios"]):
            self.assertEqual(len(card._cellvalues[0]), 4)                    # the name of the field, three scenarios
            fields = {head for s in risk["scenarios"] for head, _text in s["fields"]}
            self.assertLessEqual(len(fields), 6)
            self.assertEqual(len(card._cellvalues), 2 + len(fields) + 1)
        self.assertIn("55" + NB + "%", _texts([cards[0]]))

    def test_probability_not_estimated_is_said(self):
        texts = _texts([fl for fl in FinalBuilder(VIEW, F).scenarios() if isinstance(fl, KeepTogether)][1:2])
        self.assertIn("Probabilité non estimée", texts)

    def test_technicals_others_on_one_line(self):
        texts = _texts(FinalBuilder(VIEW, F).technicals())
        self.assertEqual(sum(text.startswith("Historique insuffisant") for text in texts), 1)

    def test_notes_are_rows_of_their_table(self):
        """A note never starts a page alone."""
        builder = FinalBuilder(VIEW, F)
        table = next(fl for fl in builder.markets_table() if isinstance(fl, Table))
        self.assertIn("12 marchés suivis", " ".join(_texts([p for p in table._cellvalues[-1][0]])))
        last = len(table._cellvalues) - 1
        self.assertIn(("NOSPLIT", (0, last - 3), (-1, last)), table._nosplitCmds)

    def test_annexes_are_compact(self):
        builder = FinalBuilder(VIEW, F)
        part6 = builder.blocks(VIEW["parts"][5])
        texts = _texts(part6)
        self.assertEqual(sum("1 échec (example.org)" in t for t in texts), 1)
        self.assertTrue(any(t.startswith("Agrégateurs, pour recoupement — Fournisseur de cotations fictif" + NB
                                         + "[24]") for t in texts))
        self.assertTrue(any("Consensus non daté (3)" in t for t in texts))

    def test_links_name_each_organisation_once(self):
        """Two pages of one organisation: its name once, then the numbers of the pages in part 6."""
        builder = FinalBuilder(VIEW, F)
        ids = [s["id"] for s in DEMO_V6["sources"]]
        one, two, other = (next(i for i in ids if i.startswith(p)) for p in ("PRESSE-03", "PRESSE-04", "PRESSE-01"))
        links = [{"id": i, "label": i, "org": org, "url": "https://example.org/" + i}
                 for i, org in ((one, "Agence Bêta"), (other, "Agence Alpha"), (two, "Agence Bêta"))]
        text = Paragraph(builder.links(links, prefix="Sources : "), builder.st["annex"]).getPlainText()
        numbers = " ".join("[%d]" % VIEW["numbers"][i] for i in (one, two))
        self.assertEqual(text, "Sources" + NB + ": Agence Bêta" + NB + numbers + " · Agence Alpha")
        self.assertEqual(builder.links([]), "")

    def test_references_wrap_between_numbers_and_are_capped(self):
        builder = FinalBuilder(VIEW, F)
        links = [{"id": s["id"], "url": s["url"]} for s in DEMO_V6["sources"][:9]]
        text = Paragraph(builder.refs(links), builder.st["annex"]).getPlainText()
        self.assertEqual(text.count("["), pdf_final.MAX_REFS)
        self.assertTrue(text.endswith("…"))
        self.assertNotIn("]" + NB + "[", text)

    def test_sector_notes_stay_with_the_last_card(self):
        last = [fl for fl in FinalBuilder(VIEW, F).sectors() if not isinstance(fl, Spacer)][-1]
        self.assertTrue(any(t.startswith("[n]") for t in _texts([last])))
        self.assertTrue(any(t.startswith("Industrie") for t in _texts([last])))

    def test_french_spacing(self):
        tight = pdf_final._tight
        self.assertEqual(tight("étape : terminée"), "étape" + NB + ": terminée")
        self.assertEqual(tight("dit « oui » ; puis"), "dit «" + NB + "oui" + NB + "»" + NB + "; puis")
        self.assertEqual(tight("S&P 500"), "S&P 500")
        self.assertEqual(tight("(6 connues sur 6)"), "(6 connues sur 6)".replace(" ", NB))

    def test_rows_that_stay_together(self):
        self.assertEqual(pdf_final._tied_rows([(0, 3), (5, 7)]), 4)
        self.assertEqual(pdf_final._tied_rows([(0, 3), (3, 7), (9, 9)]), 8)

    def test_no_heading_for_an_absent_block(self):
        for name in SUB_BLOCKS:
            report = copy.deepcopy(REPORT)
            report["quant"].pop(name)
            with self.subTest(block=name):
                self.assertEqual(orphans(written(FinalBuilder(build_view(report), WIDE, 1))), [])
                render_markdown(report)

    def test_without_quant(self):
        report = copy.deepcopy(REPORT)
        report["quant"] = None
        self.assertEqual(orphans(written(FinalBuilder(build_view(report), WIDE, 1))), [])
        self.assertNotIn("### Rotation sectorielle", render_markdown(report))

    def test_every_block_of_the_layout_has_its_renderers(self):
        from market_intelligence.markdown import RENDER
        from market_intelligence.markdown_final import RENDER_FINAL
        from market_intelligence.view_final import PART_BLOCKS
        methods = FinalBuilder(VIEW, F).methods()
        for names in PART_BLOCKS:
            for name in names:
                if name != "stamp":                                          # in the banner and in the header
                    self.assertIn(name, methods)
                if name not in ("stamp", "degraded"):
                    self.assertIn(name, RENDER | RENDER_FINAL)

    def test_long_morning_and_watchlist_hold_on_page_one(self):
        report = copy.deepcopy(REPORT)
        report["watchlist"] = report["watchlist"] + copy.deepcopy(report["watchlist"][:1])
        for w in report["watchlist"]:
            w["name"] = w["name"].replace(" (fictive)", "")
            w["reason"] = "EXEMPLE FICTIF : relève ses prévisions annuelles après ses résultats."
        report["diagnostic"]["text"] += " La phrase fictive de plus allonge le diagnostic d'une ligne entière, pour la mesure."
        for fonts in FONTS:
            view = build_view(copy.deepcopy(report))
            dense, rows = fit_dashboard(view, fonts)
            self.assertLessEqual(FinalBuilder(view, fonts, dense, watch=rows).dashboard_height(), ROOM, fonts.family)

    def test_the_densest_part_1_keeps_every_figure(self):
        """The line of the sectors, repeated in part 5, is the only block the tightest setting leaves out."""
        loose, tight = (set(_texts(FinalBuilder(VIEW, F, n).dashboard())) for n in (0, 2))
        self.assertEqual({t[:21] for t in loose - tight}, {"SECTEURS À SURVEILLER"})


class TestOlderEditions(unittest.TestCase):
    def test_the_twelve_are_all_there(self):
        self.assertEqual([t["code"] for t in VIEW["tiles"]], list(MARKETS))


if __name__ == "__main__":
    unittest.main()
