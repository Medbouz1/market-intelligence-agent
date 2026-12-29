"""``market-intelligence-equity``: one study of one company, resumable, from the collection to the ledger.

Same machinery as the newsletter (run folders, lock, raw store, session exchange): the stages of a study replace those
of an edition. The rating is computed before any prose and never changes afterwards.
"""
from __future__ import annotations

import argparse
import copy
import os
import sys
from datetime import datetime, time, timedelta
from pathlib import Path

from .. import cli
from ..ai import connect
from ..collect.fetch import fetch
from ..collect.store import RawStore
from ..config import load_config
from ..fmt import PARIS
from ..run import EXIT, Edition, Folders, Waiting, _day, cause, title_search
from ..runstate import OK, PARTIAL, SKIPPED, EditionLock, EditionLocked, open_run, read_json, write_json
from ..view_production import lost_research
from ..yahoo.guards import clean
from . import bundle as bd
from . import collect, dataset, disclosures, flows, frozen, interface, ledger, markdown, pdf, rating, study
from .client import EquityClient
from .texts import pct, points
from .universe import settings

NAME, TITLES = "equity", 40                                 # titles asked per search of a study


def folders_of(cfg, root, env=None):
    """Folders of ``[equity]``, relative to ``root``; MI_EQUITY_DELIVER_DIR sets the delivery folder."""
    conf, deliver = settings(cfg), (env or {}).get("MI_EQUITY_DELIVER_DIR")

    def path(key):
        return Path(root) / conf[key]
    return Folders(path("output_dir"), path("raw_dir"), path("output_dir"), path("ai_calls_dir"), path("history_dir"),
                   path("ledger_dir"), Path(deliver) if deliver else None)


class Study(Edition):
    """Stages of a study; the helpers of ``Edition`` (steps, engine, delivery) are reused as they are."""

    STAGES = ("collect", "analyse", "research", "write", "render", "record")

    def __init__(self, ticker, asof, cfg, folders, *, now, peers=None, data=None, use_ai=True, wait=True, env=None,
                 client=None, fetcher=fetch, resume_command=None):
        self.ticker, self.asof, self.peers, self.data = ticker, asof, peers, data
        self.cfg, self.folders, self.env, self.now = copy.deepcopy(cfg), folders, env or {}, now
        self.use_ai, self.wait, self.client, self.fetcher = use_ai, wait, client, fetcher
        self.name, self.dir = ticker + " " + asof.date().isoformat(), folders.runs / ticker / asof.date().isoformat()
        self.store = RawStore(folders.raw)
        self.lines, self._redo, self._engine, self._engine_built = [], False, None, False
        if resume_command:
            self.cfg.setdefault("ai", {}).setdefault("session", {})["resume_command"] = resume_command

    # --- stages ------------------------------------------------------------------------------------------

    def collect(self):
        if self.data:
            bundle = frozen.collect(self.data, self.cfg, self.store)
        else:
            bundle = collect.collect(self.ticker, self.asof, self.cfg, self.store, now=self.now, client=self.client,
                                     peers=self.peers, history_dir=self.folders.history, fetcher=self.fetcher)
        bd.save(bundle, self.file("bundle.json"))
        missing = ", ".join(m["id"] for m in bundle["missing"])
        return PARTIAL if missing else OK, "non obtenu : " + missing if missing else None, ["bundle.json"]

    def analyse(self):
        ds = dataset.load(bd.load(self.file("bundle.json")), self.store, self.cfg)
        report = study.analyse(ds, self.cfg, ledger.load(self.folders.ledger))
        write_json(self.file("analysis.json"), report)
        return OK, None, ["analysis.json"]

    def _ai(self, report):
        """Engine of the study; none for a study of the past (the pages of today would be look-ahead)."""
        return self.engine({"bundle_id": self.name}) if report["mode"] == bd.LIVE else None

    def research(self):
        report = read_json(self.file("analysis.json"))
        engine, found, problem = self._ai(report), {"facts": [], "sources": [], "log": []}, None
        if engine is not None:
            from .prose import research
            pending = None
            try:
                found, pending = research(report, self.store, engine, self.cfg, search=title_search(self.cfg, TITLES), get=self.fetcher)
            except Exception as exc:       # whatever the answer of the model broke, the figures go on without it
                problem = "recherche abandonnée : " + cause(exc)
            if pending:
                engine.publish_index([pending])
                raise Waiting([pending])
            self.expect(not found.get("lost") or engine.answered)
            problem = problem or lost_research(found.get("lost"))
        write_json(self.file("facts.json"), found | {"problem": problem})
        return SKIPPED if engine is None else PARTIAL if problem else OK, problem, ["facts.json"]

    def write(self):
        report, found = read_json(self.file("analysis.json")), read_json(self.file("facts.json"))
        engine, problem = self._ai(report), None
        if engine is None:
            prose = self._without_texts("ai_disabled")
        else:
            from .prose import write
            pending = None
            try:
                prose, pending = write(report, found["facts"], found["sources"], engine, self.cfg)
            except Exception as exc:
                problem, prose = "rédaction abandonnée : " + cause(exc), self._without_texts("invalid_output")
            if pending:
                engine.publish_index([pending])
                raise Waiting([pending])
            self.expect(prose["blocks"])
            engine.publish_index([])
        write_json(self.file("prose.json"), prose | {"research": found.get("problem")})
        return SKIPPED if engine is None else PARTIAL if prose["missing"] else OK, problem, ["prose.json"]

    @staticmethod
    def _without_texts(reason):
        from .tasks import BLOCKS
        return {"blocks": {}, "missing": [{"block": b, "reason": reason} for b in BLOCKS], "sources": []}

    def render(self):
        report = read_json(self.file("analysis.json")) | {"produced_at": self.now().isoformat(timespec="seconds"),
                                                          "prose": read_json(self.file("prose.json"))}
        report["income_flow"] = flows.with_segments(report.get("income_flow"), report["prose"]["blocks"].get("segments"))
        entry, entries = study.ledger_entry(report, self.now()), ledger.load(self.folders.ledger)
        if entry and not ledger.recorded(entries, entry):
            entries.append(entry)
        report["disclosures"] = disclosures.build(report, entries, self.cfg)
        out = self.file("report")
        write_json(out / (NAME + ".json"), report)
        (out / (NAME + ".md")).write_text(markdown.render(report), encoding="utf-8")
        pages = pdf.render(report, out / (NAME + ".pdf"))
        self.lines.append(report["name"] + " : " + report["rating"]["rating"] + ", confiance "
                          + report["rating"]["confidence"]["level"] + " ; " + str(pages) + " pages.")
        for source in sorted(out.iterdir()):
            self._replace(source, self.dir / (self.ticker + source.suffix))
        return OK, None, ["report/" + p.name for p in sorted(out.iterdir())]

    def record(self):
        entry = study.ledger_entry(read_json(self.file("report") / (NAME + ".json")), self.now())
        note = "étude non enregistrée (pas de note, ou étude du passé)"
        if entry:
            stored, new = ledger.record(self.folders.ledger, entry)
            note = "note " + stored["id"] + (" enregistrée" if new else " déjà au registre")
        self.lines.append(note[0].upper() + note[1:] + ".")
        write_json(self.file("record.json"), {"note": note})
        return OK if entry else SKIPPED, note, ["record.json"]

    def _deliver_study(self):
        """Copy the PDF and the text of a finished study to the delivery folder; a failure is only a warning."""
        if self.folders.deliver is None:
            return
        for suffix in (".pdf", ".md"):
            name = "Equity_Research_" + self.ticker + "_" + self.asof.date().isoformat() + suffix
            try:
                self.folders.deliver.mkdir(parents=True, exist_ok=True)
                self._replace(self.dir / (self.ticker + suffix), self.folders.deliver / name)
            except OSError as exc:
                self.lines.append("AVERTISSEMENT : livraison impossible de " + name + " : " + cause(exc) + ".")

    # --- whole study -----------------------------------------------------------------------------------------

    def run(self, force=False):
        self.state, resumed = open_run(self.dir, self.name, self.now, force)
        if resumed and self.state.outcome in ("complete", "degraded"):
            self.lines.append("Étude " + self.name + " déjà terminée (" + self.state.folder.name + ") : rien à refaire.")
            self._deliver_study()                                    # only what a first delivery could not copy
            return self.state.outcome
        ignore = self.folders.runs / ".gitignore"
        if not ignore.is_file():
            ignore.write_text("*\n", encoding="utf-8")
        for name in self.STAGES:
            try:
                self.step(name, getattr(self, name))
            except Waiting as exc:
                self.lines.append("EN ATTENTE DE L'IA : " + str(exc) + ". Consigne : "
                                  + str(self.file("ai") / "orders" / "INDEX.md"))
                return "waiting"
            except Exception as exc:
                return self._fail(name, exc)
        prose, decision = read_json(self.file("prose.json")), read_json(self.file("analysis.json"))["rating"]
        lost = [note for note in (self.state.stage(name)["note"] for name in ("research", "write")) if note]
        self.lines += [note[0].upper() + note[1:] + "." for note in lost]
        outcome = "degraded" if prose["missing"] or lost or decision["rating"] == rating.NOT_RATED else "complete"
        self.state.finish(outcome)
        self._deliver_study()
        try:
            interface.publish(self.folders.runs, self.now())
        except Exception as exc:  # the study is done: another application will read the list written before
            self.lines.append("AVERTISSEMENT : interface de lecture non écrite : " + cause(exc) + ".")
        return outcome


def scoreboard(folders, today, client):
    """Results of the recorded ratings over the horizons already over, as printed lines."""
    entries, cache = ledger.load(folders.ledger), {}

    def prices(ticker):
        if ticker not in cache:
            cache[ticker] = clean(client.prices(ticker, "2y").quote.bars)[0]
        return cache[ticker]
    board = ledger.scoreboard(entries, prices, today)
    lines = [str(len(entries)) + " note(s) au registre ; horizons échus au " + today + " :"]
    for name, row in board.items():
        lines.append("  " + name + " : " + str(row["count"]) + " note(s), écart moyen à l'indice " + points(row["vs_benchmark"])
                     + ", au secteur " + points(row["vs_sector"]) + ", dans le bon sens " + pct(row["right"], 0))
    return lines if board else lines + ["  aucun horizon échu."]


def _parser():
    parser = argparse.ArgumentParser(description="Étude d'une société cotée : données, valeur, note par règle, rapport")
    parser.add_argument("--ticker", help="symbole Yahoo (NVDA, SU.PA, BNP.PA...)")
    parser.add_argument("--peers", help="sociétés comparables, séparées par des virgules")
    parser.add_argument("--asof", type=_day, help="date de l'étude (aujourd'hui) ; passée : estimations écartées")
    parser.add_argument("--data", type=Path, help="dossier de données figées au lieu d'une collecte")
    parser.add_argument("--score", action="store_true", help="résultats des notes enregistrées, sans nouvelle étude")
    parser.add_argument("--force", action="store_true", help="nouvelle exécution ; l'ancienne est conservée")
    parser.add_argument("--no-ai", action="store_true", help="aucun texte rédigé")
    parser.add_argument("--no-wait", action="store_true", help="n'attend plus la session : ses textes manquent")
    parser.add_argument("--backup", action="store_true", help="le modèle branché en secours répond à la place de la session")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="dossier des données (défaut : dossier courant)")
    return parser


def main(argv=None):
    """0 finished, 1 failed, 2 bad arguments, 3 another run in progress, 10 waiting for the session."""
    argv = sys.argv[1:] if argv is None else argv
    args, cfg = _parser().parse_args(argv), None
    cfg = connect.with_choice(load_config(args.config), args.root, args.backup)
    folders = folders_of(cfg, args.root, os.environ)

    def now():
        return datetime.now(PARIS)
    if args.score:
        yesterday = (now() - timedelta(days=1)).date().isoformat()           # the session of today may be open
        cli._say(scoreboard(folders, yesterday, EquityClient(settings(cfg)["yahoo"])))
        return 0
    ticker = frozen.Folder(args.data).meta["tickers"]["main"] if args.data else args.ticker
    if not ticker or (args.asof and args.asof > now().date()):
        cli._say(["ERREUR : --ticker attendu." if not ticker else "ERREUR : la date de l'étude n'est pas encore passée."])
        return 2
    asof = now() if args.asof in (None, now().date()) else datetime.combine(args.asof, time(23, 59), PARIS)
    asof = frozen.Folder(args.data).read_at.astimezone(PARIS) if args.data else asof
    again = [a for a in argv if a != "--force"] + ([] if args.asof else ["--asof", asof.date().isoformat()])
    item = Study(ticker, asof, cfg, folders, now=now, data=args.data, use_ai=not args.no_ai, wait=not args.no_wait,
                 peers=[p.strip() for p in args.peers.split(",")] if args.peers else None, env=connect.environment(),
                 resume_command="python -m market_intelligence.equity.run " + " ".join(again))
    try:
        with EditionLock(folders.runs):                 # one study at a time: ledger and raw store are shared
            outcome = item.run(args.force)
    except EditionLocked as exc:
        cli._say(["ARRÊT : " + str(exc)])
        return EXIT["locked"]
    cli._say(item.lines + ["Issue de l'étude : " + {"complete": "complète", "degraded": "dégradée", "failed": "échec",
                                                    "waiting": "en attente de la session"}[outcome]])
    return EXIT[outcome]


if __name__ == "__main__":
    sys.exit(main())
