import copy
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from market_intelligence import cli
from market_intelligence.engine import build_report
from market_intelligence.markdown import render_markdown

from tests.helpers import DEMO, strip_v02

NB, M = " ", "−"
R = build_report(DEMO)


class TestMarkdown(unittest.TestCase):
    def test_first_line(self):
        self.assertEqual(render_markdown(R).splitlines()[0], "MARKET INTELLIGENCE — 2026-11-16 — 08:00 Europe/Paris")

    def test_header_lines(self):
        lines = render_markdown(R).splitlines()
        self.assertEqual(lines[2], "Lundi 16 novembre 2026 · heure de Paris")
        self.assertEqual(lines[3], "Données arrêtées à 8h00")          # no collection window in 0.2
        self.assertIn("Recherche terminée à 8h20", lines)
        self.assertNotIn("édition de 8h00", "\n".join(lines))
        self.assertIn("Période couverte : depuis l'édition du vendredi 13 novembre (8h00)", lines)
        self.assertIn("> DONNÉES FICTIVES — démonstration", lines)
        real = copy.deepcopy(R)
        real["synthetic"] = False
        self.assertNotIn("DONNÉES FICTIVES", render_markdown(real))

    def test_parts_in_order(self):
        md = render_markdown(R)
        heads = ["## 1. Tableau de bord", "### Diagnostic du matin", "### Météo des marchés",
                 "### Les 12 marchés suivis", "### Ce matin avant 8h00", "### Le rendez-vous clé du jour",
                 "### Valeurs à suivre aujourd'hui",
                 "## 2. Intelligence macroéconomique", "### Analyse par zone et par thème",
                 "## 3. Analyse cross-asset", "### Mouvements du jour",
                 "## 4. Risques et scénarios", "## 5. Secteurs, valeurs et portefeuille", "### Registres",
                 "### Portefeuille", "## 6. Agenda, sources et limites", "### Agenda",
                 "### Provenance des marchés", "### Sources consultées", "### Limites des données",
                 "### Calendrier de l'édition"]
        positions = [md.index("\n" + h + "\n") for h in heads]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("\n#### États-Unis\n", md)
        self.assertIn("\n#### Autres faits\n", md)
        self.assertIn("\n### 4.1 Inflation\n", md)
        self.assertNotIn("Contrôles automatiques", md)
        self.assertEqual(md.count("| S&P 500 | 1" + NB + "000,00 |"), 1)      # one level, one place

    def test_arrows_and_signs(self):
        md = render_markdown(R)
        self.assertIn("- Actions US : ▲ Hausse\n", md)
        self.assertIn("- Or : – Indisponible", md)
        self.assertIn("- Nikkei 225 : ▲ +1,50" + NB + "% — 38" + NB + "000 · Tokyo, en séance", md)
        self.assertIn("| S&P 500 | 1" + NB + "000,00 | ▲ +0,65" + NB + "% (+6,46" + NB + "pts) | Clôture 13/11 | "
                      "13/11 22h00 | – | [Agrégateur fictif](https://example.org/quotes) |", md)
        self.assertIn("| WTI | Indisponible | – | Non vérifié | – | – | – |", md)
        self.assertIn("- **Société B (fictive)** ▼ " + M + "3,1" + NB + "% vendredi — EXEMPLE FICTIF : avertissement sur ses marges.",
                      md)
        self.assertIn("- ▼ Scénario défavorable : Nouvelle surprise haussière", md)

    def test_blocks(self):
        md = render_markdown(R)
        self.assertIn("**Actions.** EXEMPLE FICTIF : le S&P 500", md)
        self.assertIn("LECTURE ATTRIBUÉE — EXEMPLE FICTIF : selon l'agence", md)
        self.assertIn("HYPOTHÈSE — _EXEMPLE : si l'inflation", md)
        self.assertIn("**progressé vendredi**", md)
        self.assertIn("- Quand : aujourd'hui · heure à vérifier", md)
        self.assertIn("- À regarder (hypothèse) : EXEMPLE : une surprise", md)
        self.assertIn("- **16 nov.** Inflation fictive de la zone euro (EXEMPLE) — heure à vérifier", md)
        self.assertIn("- **18 nov.** Ventes au détail fictives aux États-Unis (EXEMPLE) — 14h30 (heure de Paris)", md)
        self.assertIn("Autres rendez-vous : Production industrielle fictive (EXEMPLE) (17/11) · "
                      "Indice fictif des directeurs d'achat (EXEMPLE) (01/12)", md)
        self.assertIn("#### Sources officielles\n- **Banque centrale fictive** — "
                      "[Communiqué de démonstration](https://example.org/official)", md)
        self.assertIn("| EXEMPLE FICTIF : valeur du matin", md)               # note in the provenance table
        self.assertIn("Signal transversal à surveiller (hypothèse) : EXEMPLE : si le dollar", md)
        self.assertIn("contrat de décembre\n\nSources : [Agrégateur fictif](https://example.org/quotes)\n", md)

    def test_fixed_sentences(self):
        md = render_markdown(R)
        self.assertIn("_Points de vigilance, pas des recommandations._", md)
        self.assertIn("Portefeuille IBKR non accessible pour cette édition", md)

    def test_v01_markdown(self):
        md = render_markdown(build_report(strip_v02(DEMO)))
        self.assertIn("\n## 3. Analyse cross-asset\n\n### Mouvements du jour\n", md)
        self.assertIn("\n## 1. Tableau de bord\n\n### Les 12 marchés suivis\n", md)
        self.assertEqual(md.count("| S&P 500 | 1" + NB + "000,00 |"), 1)
        for absent in ("### Diagnostic du matin", "### Météo des marchés", "### Ce matin avant 8h",
                       "rendez-vous clé", "### Valeurs à suivre"):
            self.assertNotIn(absent, md)
        self.assertNotIn("\n\n\n", md)

    def test_pipe_escaped(self):
        r = copy.deepcopy(R)
        next(m for m in r["markets"] if m["instrument"] == "EUR/USD")["status_label"] = "A | B"
        self.assertIn("A \\| B", render_markdown(r))

    def test_warnings_section(self):
        snap = copy.deepcopy(DEMO)
        next(m for m in snap["markets"] if m["instrument"] == "S&P 500")["change_value"] = 65
        md = render_markdown(build_report(snap))
        self.assertIn("\n### Contrôles automatiques\n- S&P 500 : variation inhabituelle", md)

    def test_cli_writes_three_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            demo = Path(__file__).parent.parent / "examples/demo_snapshot.json"
            argv = ["market-intelligence", "--input", str(demo), "--out", tmp, "--allow-synthetic"]
            out = io.StringIO()
            with mock.patch.object(sys, "argv", argv), redirect_stdout(out):
                cli.main()
            for name in ("market_intelligence.json", "market_intelligence.pdf", "market_intelligence.md"):
                self.assertGreater((Path(tmp) / name).stat().st_size, 0, name)
            self.assertIn("market_intelligence.md", out.getvalue())
            text = (Path(tmp) / "market_intelligence.md").read_text(encoding="utf-8")
            self.assertTrue(text.startswith("MARKET INTELLIGENCE — 2026-11-16"))


class TestCliReviewFixes(unittest.TestCase):
    def _run(self, snapshot, tmp, patch_pdf=None):
        path = Path(tmp) / "snap.json"
        path.write_text(json.dumps(snapshot, ensure_ascii=False), encoding="utf-8")
        argv = ["market-intelligence", "--input", str(path), "--out", str(Path(tmp) / "out"), "--allow-synthetic"]
        out = io.StringIO()
        with mock.patch.object(sys, "argv", argv), redirect_stdout(out):
            if patch_pdf:
                with mock.patch.object(cli, "render_pdf", side_effect=patch_pdf):
                    cli.main()
            else:
                cli.main()
        return out.getvalue()

    def test_text_written_even_if_pdf_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError):
                self._run(DEMO, tmp, patch_pdf=RuntimeError("boom"))
            self.assertGreater((Path(tmp) / "out" / "market_intelligence.md").stat().st_size, 0)

    def test_cli_warns_when_page_one_overflows(self):
        snap = copy.deepcopy(DEMO)
        snap["watchlist"] = [{"name": "Société %d" % i, "move_text": "+1 %", "direction": 1,
                              "reason": "raison détaillée " * 16, "source_ids": ["DEMO-PRESS"]} for i in range(6)]
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIn("page 1 déborde", self._run(snap, tmp))
        with tempfile.TemporaryDirectory() as tmp:
            self.assertNotIn("page 1 déborde", self._run(DEMO, tmp))


if __name__ == "__main__":
    unittest.main()
