"""The report, the command, the session exchange, and the frozen NVDA example through the generic path."""
import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from market_intelligence.collect.fetch import FetchError
from market_intelligence.equity import disclosures, forecast, interface, ledger, lines, markdown, pdf, run, study
from market_intelligence.equity import fundamentals as fu
from market_intelligence.equity import valuation as va
from market_intelligence.provenance import LOG_STATUSES
from test_ai_pages import Site
from test_ai_session import SESSION
from test_ai_support import Model, model_config, needs_jsonschema, only, refused
from test_ai_support import config as ai_config
from test_equity_data import NOW, FakeClient
from test_equity_filings import sec
from test_equity_rating import full_dataset
from test_equity_support import company, config, dataset, drift, estimates, sessions, sheet, years

CFG = config()
EXAMPLE = Path(__file__).resolve().parents[1] / "equity_research" / "examples" / "NVDA_2026-11"


def produced(ds):
    report = study.analyse(ds, CFG) | {"produced_at": "2030-01-10T18:05:00+01:00"}
    return report | {"disclosures": disclosures.build(report, [], CFG)}


def bank():
    own = company(info=sheet(industryKey="banks-regional", bookValue=100.0, payoutRatio=0.5),
                  annual=years([100.0, 110.0, 121.0, 133.1]), prices=sessions(drift(1400, 90.0, 0.0001)))
    return dataset(own, kind="bank", est=estimates(eps={"0y": (11.0, 10.0, 12.0, 10.0, 8), "+1y": (12.0, 11.0, 13.0, 11.0, 8)}))


def loss_making():
    own = company(annual=years([100.0, 110.0, 121.0, 133.1], margin=-0.10), prices=sessions([2.0] * 800),
                  info=sheet(marketCap=200.0, totalCash=0.0, totalDebt=0.0, totalRevenue=133.1))
    peers = [company(ticker=t, info=sheet(symbol=t, longName=t, totalCash=0.0, totalDebt=0.0, totalRevenue=1000.0, marketCap=m),
                     prices=[], annual=[]) for t, m in (("A", 2000.0), ("B", 3000.0), ("C", 4000.0))]
    return dataset(own, peers=peers)


class CyclicalTests(unittest.TestCase):
    def test_a_cyclical_company_is_not_prolonged_at_the_top_of_its_cycle(self):
        rows = [row for revenue, margin, end in ((100.0, 0.10, 2025), (140.0, 0.25, 2026), (90.0, 0.02, 2027), (130.0, 0.20, 2028))
                for row in years([revenue], first=end, margin=margin)]
        ds = dataset(company(annual=rows))
        profile, conf = fu.profile(ds.company), CFG["equity"]["scenarios"]
        margin = forecast.margin_target(ds, profile, conf)
        self.assertAlmostEqual(margin["base"], 0.175)                         # half-way from 20 % to the median, 15 %
        self.assertAlmostEqual(margin["sigma"], 0.04375)                      # 25 % of the margin, under its own dispersion
        self.assertAlmostEqual(margin["bear"], 0.13125)
        self.assertAlmostEqual(forecast.growth_dispersion(profile["history"], conf), 0.30)                  # its bound
        capital = {"tax": 0.25, "wacc": 0.09}
        bear, base = (forecast.build(ds, profile, capital, CFG)["scenarios"][n]["years"] for n in ("bear", "base"))
        self.assertAlmostEqual(base[0]["growth"], 0.03 + 0.5 * (1.3 ** (1 / 3) - 1 - 0.03))   # no consensus: pace, shrunk
        self.assertLess(bear[1]["growth"], -0.25)                              # shock of one deviation of its own growth
        self.assertAlmostEqual(base[-1]["margin"], 0.175)


class ReportTests(unittest.TestCase):
    def test_every_kind_of_company_gets_a_report_that_names_what_is_missing(self):
        without_rate = full_dataset()
        without_rate.rate = None
        for name, ds, expected in (("standard", full_dataset(), "flux de trésorerie actualisés"),
                                   ("bank", bank(), "résultat résiduel"), ("loss", loss_making(), "Ce que le cours exige"),
                                   ("no rate", without_rate, "Pas de note")):
            with self.subTest(name), tempfile.TemporaryDirectory() as folder:
                report = json.loads(json.dumps(produced(ds), allow_nan=False))         # as read back by the command
                text = markdown.render(report)
                self.assertIn("# Société Test SA : " + report["rating"]["rating"], text)
                self.assertIn(expected, text)
                self.assertNotIn("None", text)
                self.assertIn("ni conseil personnalisé", text)
                self.assertTrue(5 <= pdf.render(report, Path(folder) / "r.pdf") <= 14)


def broken(url, **_kw):
    error = FetchError("hors ligne")
    error.status, error.http_status = "failed", None
    raise error


def client():
    """Yahoo tables of a synthetic company (the first Yahoo name of each of our lines)."""
    rows, tables = years([100.0, 110.0, 121.0, 133.1], first=2026), {}
    for name, mapping in (("income", lines.INCOME), ("balance", lines.BALANCE), ("cashflow", lines.CASHFLOW)):
        tables[("TEST", name + "_annual")] = {names[0]: {row["end"]: row[ours] for row in rows}
                                              for ours, names in mapping.items() if ours in rows[0]}
    est = estimates(revenue={"0y": (146.0, 143.0, 149.0, 133.1, 9), "+1y": (160.0, 154.0, 166.0, 146.0, 9)},
                    eps={"0y": (0.22, 0.21, 0.23, 0.20, 9), "+1y": (0.24, 0.22, 0.26, 0.22, 9)})
    info = sheet(marketCap=800.0, currentPrice=8.0, forwardPE=33.0, trailingPE=40.0, trailingEps=0.2, totalCash=13.0,
                 totalDebt=13.0, totalRevenue=133.1, ebitda=32.0, website="https://www.societe.example")
    return FakeClient({"TEST": info}, {"TEST": (drift(1400, 4.0, 0.0005), "USD", "America/New_York"),
                                       "^GSPC": (drift(1400, 1000.0, 0.0003, 0.002), "USD", "America/New_York"),
                                       "^TNX": ([4.0] * 300, "USD", "America/New_York")},
                      tables, {("TEST", name): list(rows.values()) for name, rows in est.items()})


class StudyCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.out = self.dir / "equity" / "TEST" / "2030-01-10"

    def run_study(self, cfg=CFG, force=False, fetcher=broken, **kw):
        item = run.Study("TEST", NOW, cfg, run.folders_of(cfg, self.dir), now=lambda: NOW, client=client(), fetcher=fetcher, **kw)
        return item.run(force), " ".join(item.lines)

    def report(self):
        return json.loads((self.out / "TEST.json").read_text(encoding="utf-8"))


class RunTests(StudyCase):
    def test_a_finished_study_is_also_delivered_with_its_ticker_and_date(self):
        drive = self.dir / "drive"
        folders = run.folders_of(CFG, self.dir, {"MI_EQUITY_DELIVER_DIR": str(drive)})
        run.Study("TEST", NOW, CFG, folders, now=lambda: NOW, client=client(), fetcher=broken, use_ai=False).run()
        names = ["Equity_Research_TEST_" + NOW.date().isoformat() + s for s in (".md", ".pdf")]
        self.assertEqual(sorted(p.name for p in drive.iterdir()), names)
        self.assertEqual((drive / names[1]).read_bytes(), (self.out / "TEST.pdf").read_bytes())
        self.assertIsNone(run.folders_of(CFG, self.dir).deliver)

    def test_the_study_is_complete_recorded_once_and_not_done_twice(self):
        outcome, _ = self.run_study(use_ai=False)
        self.assertEqual(outcome, "degraded")                                  # no text was written
        report = self.report()
        self.assertEqual(report["prose"]["missing"][0], {"block": "thesis", "reason": "ai_disabled"})
        self.assertEqual(report["valuation"]["intrinsic"]["method"], va.DCF)
        self.assertEqual({p.suffix for p in self.out.glob("TEST.*")}, {".json", ".md", ".pdf"})
        self.assertEqual((self.dir / "equity" / ".gitignore").read_text(encoding="utf-8"), "*\n")
        self.assertIn("rien à refaire", self.run_study(use_ai=False)[1])
        self.run_study(use_ai=False, force=True)
        entries = ledger.load(self.dir / "ledger")
        self.assertEqual([(e["ticker"], e["rating"]) for e in entries], [("TEST", report["rating"]["rating"])])
        self.assertEqual(len(self.report()["disclosures"]["history"]), 1)

    def test_another_application_reads_a_short_hashed_list_of_the_studies(self):
        self.run_study(use_ai=False)
        path = self.dir / "equity" / interface.FILE
        text, report = path.read_text(encoding="utf-8"), self.report()
        found = json.loads(text)
        self.assertEqual((found["interface"], found["research_only"]), (interface.VERSION, True))
        one = found["studies"][0]
        self.assertEqual((one["ticker"], one["date"], one["mode"], one["rating"], one["summary"]),
                         ("TEST", "2030-01-10", "live", report["rating"]["rating"], []))      # no text: no summary
        self.assertEqual(one["fair"]["central"], report["valuation"]["fair"]["central"])
        self.assertEqual(set(one["files"]), {"pdf", "md", "json"})
        for entry in one["files"].values():
            self.assertEqual(hashlib.sha256((path.parent / entry["path"]).read_bytes()).hexdigest(), entry["sha256"])
        for name in ("portfolio", "orders", "account"):
            self.assertNotIn('"' + name, text)

    def test_bad_arguments(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(run.main(["--root", str(self.dir)]), 2)
            self.assertEqual(run.main(["--ticker", "X", "--asof", "2099-01-01", "--root", str(self.dir)]), 2)


BLOCKS = {"thesis": 3, "drivers": 2, "changes": 1, "catalysts": 1, "risks": 2, "mind": 2, "segments": 0}


def texts(**changed):
    def item(n):
        return {"kind": "fact", "text": "Le cours de la société se lit avec sa fourchette de valeur, calculée par le code ("
                + "abcde"[n] + ").", "refs": ["QT1"], "alternatives": []}
    return {block: [item(n) for n in range(count)] for block, count in BLOCKS.items()} | changed


@needs_jsonschema
class AgentTests(StudyCase):
    cfg = model_config("plan_research", "read_pages", "write_edition")
    FACT = {"text": "Le chiffre d'affaires vient des produits pour 80 M$ et des services pour 53 M$.", "kind": "fact",
            "category": "established", "attribution": "", "theme": "Entreprises", "section": "États-Unis", "zone": "États-Unis",
            "sector": "", "company": "Société Test", "figures": ["80 M$", "53 M$"],
            "evidence": [{"document": "D1", "extract": "Revenue was $80 million from products and $53 million from services."}]}

    ENOUGH = {"pages": [], "searches": []}

    def study(self, site, *plans):
        found = {"facts": [self.FACT], "consensus": [], "movers": [], "resolutions": []}
        written = texts(changes=[{"kind": "fact", "text": "Les produits rapportent 80 M$, les services 53 M$.", "refs": ["F1"],
                                  "alternatives": []}])
        self.model = Model({"plan_research": [*plans, self.ENOUGH], "read_pages": [found], "write_equity": [written]})
        with only(self.model):
            return self.run_study(self.cfg, fetcher=site)

    def test_a_model_without_browser_reads_the_release_filed_with_the_sec(self):
        outcome, text = self.study(sec(NOW), {"pages": ["HL1"], "searches": []})
        self.assertEqual(outcome, "complete", text)
        source = self.report()["prose"]["sources"][0]
        self.assertEqual((source["kind"], source["origin"]), ("official", "TEST CORP"))
        self.assertTrue(source["url"].endswith("/q4pr.htm"))
        plan = self.model.sent("plan_research")[0][0]
        for expected in ("Derniers résultats publiés", "exercice clos le 31/12/2029", "q4pr.htm"):
            self.assertIn(expected, plan)
        log = json.loads((self.out / "run-01" / "facts.json").read_text(encoding="utf-8"))["log"]
        self.assertEqual([(entry["url"], entry["status"]) for entry in log], [(source["url"], "ok")])

    def test_a_research_that_was_cut_is_said_in_the_study(self):
        self.model = Model({"plan_research": [{"pages": ["HL1"], "searches": []}, self.ENOUGH], "write_equity": [texts()]})
        with only(self.model):
            outcome, text = self.run_study(self.cfg, fetcher=sec(NOW))
        self.assertEqual(outcome, "degraded")
        for shown in (text, (self.out / "TEST.md").read_text(encoding="utf-8")):
            self.assertIn("echerche incomplète : 1 demande à l'IA sans réponse (sortie invalide)", shown)

    def test_a_model_of_a_middle_size_writes_the_study(self):
        with mock.patch.object(Model, "capabilities", lambda self, model, usual=Model.capabilities: replace(usual(self, model), max_output_tokens=16_384)):
            outcome, text = self.study(sec(NOW), {"pages": ["HL1"], "searches": []})
        self.assertEqual(outcome, "complete", text)

    def test_a_crash_of_the_research_or_of_the_writing_leaves_the_figures(self):
        for stage in ("research", "write"):
            with mock.patch("market_intelligence.equity.prose." + stage, side_effect=OverflowError("hors limites")), only(Model({})):
                outcome, text = self.run_study(self.cfg, fetcher=Site({}), force=True)
            self.assertEqual(outcome, "degraded", text)
            state = json.loads((sorted(self.out.glob("run-*"))[-1] / "state.json").read_text(encoding="utf-8"))
            self.assertIn("hors limites", state["stages"][stage]["note"])
            self.assertTrue(self.report()["rating"]["rating"])

    def test_filings_out_of_reach_are_noted_and_the_study_goes_on(self):
        outcome, text = self.study(Site({}), {"pages": [], "searches": []})
        self.assertEqual(outcome, "degraded")                                  # the fact F1 of the texts is unknown
        log = json.loads((self.out / "run-01" / "facts.json").read_text(encoding="utf-8"))["log"]
        self.assertEqual([entry["status"] for entry in log], ["not_found"])
        self.assertTrue(all(entry["status"] in LOG_STATUSES for entry in log))


@needs_jsonschema
class SessionTests(StudyCase):
    cfg = ai_config(SESSION)

    def answer(self, output):
        """Answer the one order that waits; the order."""
        orders = self.out / "run-01" / "ai" / "orders"
        index = (orders / "INDEX.md").read_text(encoding="utf-8")
        order = json.loads(next(p for p in orders.glob("*.json") if p.name in index).read_text(encoding="utf-8"))
        path = Path(order["answer_path"])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"key": order["key"], "input_sha256": order["input_sha256"], "model": "claude-opus-5-5",
                                    "completed_at": "2030-01-10T18:10:00+01:00", "output": output}), encoding="utf-8")
        return order

    def test_texts_come_through_the_session_and_never_change_the_rating(self):
        self.assertEqual(self.run_study(self.cfg)[0], "waiting")
        order = self.answer({"documents": [], "facts": [], "consensus": [], "movers": [], "resolutions": [], "log": []})
        self.assertEqual(order["task"], "research_press")
        self.assertEqual(self.run_study(self.cfg)[0], "waiting")
        wrong = [{"kind": "fact", "text": text, "refs": ["QT1"], "alternatives": []} for text in (
            "La note de la société est BUY, d'après le code de cette étude.",
            "La fourchette de valeur calculée par le code vaut 98 765 euros.",
            "Le cours de la société se lit avec sa fourchette de valeur.")]
        self.assertEqual(self.answer(texts(thesis=wrong))["task"], "write_equity")
        self.assertEqual(self.run_study(self.cfg)[0], "waiting")                # the refused block is asked again
        self.assertTrue(self.answer(texts())["key"].endswith(".repair1"))
        before = json.loads((self.out / "run-01" / "analysis.json").read_text(encoding="utf-8"))["rating"]
        outcome, text = self.run_study(self.cfg)
        self.assertEqual(outcome, "complete", text)
        report = self.report()
        self.assertEqual(report["rating"], before)
        self.assertEqual({b: len(items) for b, items in report["prose"]["blocks"].items()}, BLOCKS)
        self.assertIn("calculée par le code (c)", (self.out / "TEST.md").read_text(encoding="utf-8"))
        summary = json.loads((self.dir / "equity" / interface.FILE).read_text(encoding="utf-8"))["studies"][0]["summary"]
        self.assertEqual(len(summary), BLOCKS["thesis"])
        self.assertTrue(all(s["url"].startswith("https://") for item in summary for s in item["sources"]))

    def test_a_published_split_is_proven_before_it_is_drawn(self):
        self.assertEqual(self.run_study(self.cfg)[0], "waiting")
        document = {"id": "D1", "url": "https://www.societe.example/resultats", "title": "Société Test - EXEMPLE FICTIF",
                    "publisher": "Société Test", "origin": "Société Test", "kind": "official",
                    "published_at": "2029-12-20T08:00:00+01:00", "published_precision": "exact",
                    "retrieved_at": NOW.isoformat(), "read_mode": "browser", "lang": "en"}
        fact = {"text": "Le chiffre d'affaires vient des produits pour 80 M$ et des services pour 53 M$.", "kind": "fact",
                "category": "established", "attribution": "", "theme": "Entreprises", "section": "États-Unis", "zone": "États-Unis",
                "sector": "", "company": "Société Test", "figures": ["80 M$", "53 M$"],
                "evidence": [{"document": "D1", "extract": "Revenue was $80 million from products and $53 million from services."}]}
        order = self.answer({"documents": [document], "facts": [fact], "consensus": [], "movers": [], "resolutions": [],
                             "log": [{"url": document["url"], "at": document["retrieved_at"], "status": "ok", "note": ""}]})
        self.assertIn("exercice clos le 31/12/2029", json.dumps(order, ensure_ascii=False))
        self.assertEqual(self.run_study(self.cfg)[0], "waiting")

        def split(*texts):
            return [{"kind": "fact", "text": text, "refs": ["F1"], "alternatives": []} for text in texts]
        self.answer(texts(segments=split("Produits : 90 M$", "Les services progressent.")))
        self.assertEqual(self.run_study(self.cfg)[0], "waiting")               # a figure that is not proven, a free text
        self.answer(texts(segments=split("Produits : 80 M$", "Services : 53 M$")))
        outcome, text = self.run_study(self.cfg)
        self.assertEqual(outcome, "complete", text)
        report = self.report()
        self.assertEqual([item["text"] for item in report["prose"]["blocks"]["segments"]], ["Produits : 80 M$", "Services : 53 M$"])
        self.assertEqual(report["income_flow"]["segments"], "refused")         # the accounts of the test are in dollars

    def test_a_backup_that_gives_nothing_leaves_the_study_to_the_session(self):
        backup = model_config("plan_research", "read_pages", "write_edition")
        backup["ai"]["backup"] = True
        for output in ({"documents": [], "facts": [], "consensus": [], "movers": [], "resolutions": [], "log": []}, texts()):
            self.assertEqual(self.run_study(self.cfg)[0], "waiting")
            with only(refused()):
                outcome, text = self.run_study(backup)
            self.assertEqual(outcome, "waiting", text)
            self.assertIn("l'IA de secours n'a rien rendu : 401 clé refusée. Consigne", text)
            self.run_study(self.cfg)                                          # the session comes back to the same order
            self.answer(output)
        self.assertEqual(self.run_study(self.cfg)[0], "complete")

    def test_without_waiting_the_texts_are_listed_as_missing(self):
        self.assertEqual(self.run_study(self.cfg)[0], "waiting")
        self.assertEqual(self.run_study(self.cfg, wait=False)[0], "degraded")
        self.assertEqual({m["reason"] for m in self.report()["prose"]["missing"]}, {"provider_unavailable"})


@unittest.skipUnless((EXAMPLE / "data").is_dir(), "exemple figé absent")
class FrozenNvdaTests(unittest.TestCase):
    """The figures of the old study come out again; the rating is the one of the generic method (docs/EQUITY_RESEARCH.md)."""

    def test_the_frozen_example_goes_through_the_generic_path(self):
        old = json.loads((EXAMPLE / "results" / "summary.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(run.main(["--data", str(EXAMPLE / "data"), "--no-ai", "--root", folder]), 0)
            path = next(Path(folder).glob("equity/NVDA/*/NVDA.json"))
            report = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(ledger.load(Path(folder) / "ledger"), [])             # frozen data are never a rating
        self.assertAlmostEqual(report["price"]["value"], old["cours"], places=4)
        self.assertEqual(report["price"]["date"], old["date_derniere_cloture"])
        snapshot, tech = old["tech_snapshot"], report["technical"]
        for key, name in (("rsi", "RSI14"), ("macd", "hist"), ("atr_share", "ATR%"), ("vol60", "HV60"), ("money_flow", "CMF20")):
            self.assertAlmostEqual(tech[key], snapshot[name], places=1 if key == "rsi" else 2, msg=key)
        self.assertAlmostEqual(report["valuation"]["capital"]["rf"], old["wacc"]["rf"], places=5)
        self.assertAlmostEqual(report["fundamentals"]["derived_quarter"]["revenue"] / 1e9, 115.85, places=2)
        self.assertAlmostEqual(report["fundamentals"]["annual"][-1]["net_margin"], 0.556, places=3)
        decision = report["rating"]
        self.assertEqual((decision["rating"], decision["vote"], decision["confidence"]["level"]), ("HOLD", "BUY", "moyenne"))
        self.assertEqual([line["id"] for line in decision["lines"] if line["decisive"]], ["risk"])


if __name__ == "__main__":
    unittest.main()
