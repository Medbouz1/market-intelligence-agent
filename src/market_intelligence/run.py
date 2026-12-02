"""One command for one edition: collect, normalise, (extract), check, analyse, (write), check, render, record.

Works without any AI: the edition is then degraded, with its data, its calculations and the list of what is
missing. In CLOUD mode the AI is a Claude session: the command writes its orders, stops with the outcome
« waiting » (exit code 10) and is run again once the answers are there.

Idempotent: a finished edition is not made again, an interrupted one is resumed, a failed one is tried again
in a new run folder; nothing is overwritten. No broker connection, no order.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path

from . import __version__, cli, history_series, quant, schema_v4
from .ai import edition as ai_edition
from .ai.engine import build_engine
from .collect.bundle import load_bundle, save_bundle, validate_bundle
from .collect.run import collect
from .collect.store import RawStore
from .config import load_config
from .engine import build_report, data_report, validate
from .fmt import PARIS
from .normalize import edition_config, normalize, seed_history
from .runstate import (DONE, FAILED, OK, PARTIAL, SKIPPED, WAITING, EditionLock, EditionLocked, open_run,
                       read_json, write_json)

REPORT = cli.REPORT
DEFAULT_DIRS = {"runs": "runs", "raw": "raw", "reports": "reports", "ai_calls": "ai_calls", "deliver": ""}
EXIT = {"complete": 0, "degraded": 0, "failed": 1, "locked": 3, "waiting": 10}


class Waiting(Exception):
    """The AI session has orders to answer before the edition can go on."""

    def __init__(self, pending):
        super().__init__("réponses attendues de la session : " + ", ".join(pending))
        self.pending = list(pending)


@dataclass(frozen=True)
class Folders:
    """Where a run reads and writes; everything is outside git."""
    runs: Path
    raw: Path
    reports: Path
    ai_calls: Path
    history: Path
    ledger: Path
    deliver: Path | None


def folders_from(cfg, root, env):
    """Folders of the configuration (``[run]``), relative to ``root``; MI_DELIVER_DIR sets the delivery folder."""
    section = {**DEFAULT_DIRS, **{k.removesuffix("_dir"): v for k, v in cfg.get("run", {}).items()
                                  if k.endswith("_dir")}}

    def path(value):
        value = Path(value)
        return value if value.is_absolute() else Path(root) / value
    deliver = env.get("MI_DELIVER_DIR") or section["deliver"]
    return Folders(path(section["runs"]), path(section["raw"]), path(section["reports"]), path(section["ai_calls"]),
                   path(cfg["history"]["dir"]), path(cfg["ledger"]["dir"]), path(deliver) if deliver else None)


def edition_asof(day, cutoff):
    """Cutoff of the edition in Paris time (DST handled by zoneinfo)."""
    return datetime.combine(day, cutoff, tzinfo=PARIS)


def extra_collectors(cfg):
    """Collectors of other packages that the configuration enables (Yahoo Finance through yfinance)."""
    if not cfg.get("yahoo", {}).get("enabled"):
        return ()
    from .yahoo.collect import collect_yahoo
    return (collect_yahoo,)


class Edition:
    """The nine stages of one edition, resumable one by one."""

    def __init__(self, day, cutoff, cfg, folders, env, *, now, use_ai=True, wait=True, fetcher=None, extra=None):
        self.day, self.asof, self.folders, self.env = day, edition_asof(day, cutoff), folders, env
        self.cfg = edition_config(cfg)
        self.now, self.use_ai, self.wait, self.fetcher = now, use_ai, wait, fetcher
        self.extra = extra_collectors(self.cfg) if extra is None else extra
        self.name = day.isoformat() + "_" + cutoff.strftime("%H%M")
        self.dir = folders.runs / self.name
        self.store = RawStore(folders.raw)
        self.lines, self._redo, self._engine, self._engine_built = [], False, None, False

    # --- helpers ----------------------------------------------------------------------------------

    def file(self, name):
        return self.state.folder / name

    def engine(self, bundle):
        """The AI engine, built once; None when disabled, without key or without provider."""
        if not self._engine_built:
            self._engine_built = True
            if self.use_ai:
                self._engine = build_engine(self.cfg, self.env, journal_dir=self.folders.ai_calls,
                                            bundle_id=bundle["bundle_id"], now=self.now,
                                            exchange_dir=self.file("ai"), wait=self.wait)
        return self._engine

    def rows(self, snapshot):
        return cli._load_history(snapshot, self.folders.history, self.cfg)

    def ledger(self, snapshot):
        return cli._ledger_block(snapshot, (self.folders.history, self.folders.ledger), self.cfg)

    def step(self, name, produce):
        """Run a stage unless it is already done; a stage run again makes every later one run again."""
        if not self._redo and self.state.done(name):
            return
        self._redo = True
        self.state.start(name)
        try:
            status, note, artefacts = produce()
        except Waiting as exc:
            self.state.end(name, WAITING, note=str(exc))
            raise
        except Exception as exc:
            self.state.end(name, FAILED, note=str(exc) or type(exc).__name__)
            raise
        self.state.end(name, status, note=note, artefacts=artefacts)

    def earlier_bundles(self, limit=10):
        """Bundles of the earlier editions, newest first: what was known before this one."""
        found = []
        for path in sorted(self.folders.runs.glob("*/run-*/bundle.json"), reverse=True):
            if path.parent.parent.name < self.name and len(found) < limit:
                found.append(load_bundle(path))
        return found

    @staticmethod
    def period_start(earlier):
        """Cutoff of the previous edition; None (the previous business day) without any."""
        return earlier[0]["edition"]["asof"] if earlier else None

    # --- stages -----------------------------------------------------------------------------------

    def collect(self):
        options = {} if self.fetcher is None else {"fetcher": self.fetcher}
        bundle = collect(self.day, self.asof, self.cfg, self.store, now=self.now, extra_collectors=self.extra,
                         **options)
        warnings = validate_bundle(bundle, self.store, self.cfg)
        save_bundle(bundle, self.file("bundle.json"))
        failed = [c["id"] for c in bundle["collectors"] if c["status"] not in ("ok", "skipped")]
        if not bundle["observations"]:
            raise ValueError("aucune valeur de marché collectée")
        note = "; ".join((["collecteurs en échec : " + ", ".join(failed)] if failed else []) + warnings) or None
        return PARTIAL if failed else OK, note, ["bundle.json"]

    def normalize(self):
        bundle = load_bundle(self.file("bundle.json"))
        seed_history(bundle, self.cfg, self.folders.history, store=self.store)
        codes = {item["instrument"] for key in ("observations", "series") for item in bundle.get(key, [])
                 if item.get("instrument")}
        rows = history_series.load_codes(sorted(codes), self.folders.history) or None
        earlier = self.earlier_bundles()
        snapshot = normalize(bundle, self.cfg, history=rows, store=self.store, previous_bundles=earlier,
                             period_start=self.period_start(earlier), now=self.now())
        block = quant.build(bundle, snapshot, self.cfg, store=self.store, history=rows)
        if block:
            snapshot["quant"], snapshot["schema_version"] = block, "0.6"
        write_json(self.file("snapshot.data.json"), snapshot)
        return OK, None, ["snapshot.data.json"]

    def extract(self):
        snapshot, bundle = read_json(self.file("snapshot.data.json")), load_bundle(self.file("bundle.json"))
        engine = self.engine(bundle)
        report = None
        if engine is not None:                     # the research dossier also holds the computed regime and spreads
            report = data_report(snapshot, self.cfg, history=self.rows(snapshot), ledger=self.ledger(snapshot))
        result = ai_edition.extract(snapshot, bundle, self.store, engine, self.cfg, report=report)
        if result.get("pending"):
            raise Waiting(result["pending"])
        write_json(self.file("snapshot.extracted.json"), result["snapshot"])
        write_json(self.file("facts.json"), {"facts": result["facts"], "missing": result["missing"]})
        status = SKIPPED if engine is None else PARTIAL if result["missing"] else OK
        return status, None, ["snapshot.extracted.json", "facts.json"]

    def validate_data(self):
        snapshot = read_json(self.file("snapshot.extracted.json"))
        validate(snapshot, self.cfg, stage="data")
        if not any(m.get("value") is not None for m in snapshot["markets"]):
            raise ValueError("aucune valeur de marché exploitable à l'heure d'arrêt")
        return OK, None, []

    def analyse(self):
        snapshot = read_json(self.file("snapshot.extracted.json"))
        report = data_report(snapshot, self.cfg, history=self.rows(snapshot), ledger=self.ledger(snapshot))
        write_json(self.file("report.data.json"), report)
        return OK, None, ["report.data.json"]

    def write(self):
        snapshot, bundle = read_json(self.file("snapshot.extracted.json")), load_bundle(self.file("bundle.json"))
        facts = read_json(self.file("facts.json"))
        engine = self.engine(bundle)
        result = ai_edition.write(snapshot, read_json(self.file("report.data.json")), facts["facts"], engine, self.cfg)
        if result.get("pending"):
            raise Waiting(result["pending"])
        snapshot = result["snapshot"]
        for entry in facts["missing"] + result["missing"]:
            if not schema_v4.present(snapshot, entry["block"]):
                schema_v4.mark_missing(snapshot, entry["block"], entry["reason"], entry.get("items"))
        write_json(self.file("snapshot.written.json"), snapshot)
        return SKIPPED if engine is None else PARTIAL if result["missing"] else OK, None, ["snapshot.written.json"]

    def _report(self, snapshot):
        schema_v4.finalize_mode(snapshot)
        report = build_report(snapshot, self.cfg, history=self.rows(snapshot), ledger=self.ledger(snapshot))
        report["generated_at"], report["code_version"] = self.now().isoformat(timespec="seconds"), __version__
        return report

    def final_check(self):
        snapshot = read_json(self.file("snapshot.written.json"))
        self._stages(snapshot)
        note = None
        try:
            report = self._report(snapshot)
        except ValueError as exc:
            # The written blocks are refused, never repaired silently: they leave the edition, with the cause.
            note = "blocs rédigés refusés : " + str(exc)
            snapshot = self._without_written_blocks(snapshot)
            report = self._report(snapshot)
        write_json(self.file("snapshot.json"), snapshot)
        write_json(self.file("report.json"), report)
        return PARTIAL if note else OK, note, ["snapshot.json", "report.json"]

    def _without_written_blocks(self, snapshot):
        data = read_json(self.file("snapshot.extracted.json"))
        data["edition"]["production"] = json.loads(json.dumps(snapshot["edition"]["production"]))
        for block in schema_v4.WRITTEN_BLOCKS:
            if not schema_v4.present(data, block):
                refused = schema_v4.present(snapshot, block)
                schema_v4.mark_missing(data, block, "invalid_output" if refused else self._reason(snapshot, block))
        return data

    @staticmethod
    def _reason(snapshot, block):
        known = [m["reason"] for m in snapshot["edition"]["production"]["missing"] if m["block"] == block]
        return known[0] if known else "input_missing"

    def _stages(self, snapshot):
        """Copy the trace of stages 1 to 6 into edition.production (7 is the one that is running)."""
        snapshot["edition"]["production"]["stages"] = [
            {"name": name, "status": entry["status"], "started_at": entry["started_at"],
             "ended_at": entry["ended_at"], "note": entry["note"]}
            for name, entry in self.state.data["stages"].items()
            if name in ("collect", "normalize", "extract", "validate_data", "analyse", "write")
            and entry["status"] in DONE]

    def render(self):
        report, out = read_json(self.file("report.json")), self.file("report")
        note = None
        try:
            self.lines += cli._write(report, out, self.cfg)
        except Exception as exc:  # the PDF failed: JSON and text are already written and stay deliverable
            if not (out / (REPORT + ".md")).is_file():
                raise
            note = "PDF non produit : " + (str(exc) or type(exc).__name__)
            self.lines.append("AVERTISSEMENT : " + note)
        files = ["report/" + p.name for p in sorted(out.iterdir()) if p.stem == REPORT]
        self._deliver(out, note)
        return PARTIAL if note else OK, note, files

    def _deliver(self, out, note):
        targets = [self.folders.reports / self.day.isoformat()]
        if self.folders.deliver is not None:
            targets.append(self.folders.deliver)
        for number, target in enumerate(targets):
            target.mkdir(parents=True, exist_ok=True)
            for source in sorted(out.iterdir()):
                if source.stem != REPORT or (number and source.suffix == ".json"):
                    continue
                name = source.name if number == 0 else self.day.isoformat() + "_" + source.name
                self._replace(source, target / name)

    def _replace(self, source, target):
        """Deliver a file; a different one already there is kept beside it under a numbered name."""
        if target.is_file() and target.read_bytes() != source.read_bytes():
            number = 1
            while (kept := target.with_name("%s.v%d%s" % (target.stem, number, target.suffix))).exists():
                number += 1
            target.rename(kept)
        shutil.copyfile(source, target)

    def record(self):
        report = read_json(self.file("report.json"))
        lines = cli._record(report, (self.folders.history, self.folders.ledger))
        self.lines += lines
        write_json(self.file("record.json"), {"lines": lines})
        return OK, None, ["record.json"]

    # --- edition ----------------------------------------------------------------------------------

    STAGES = ("collect", "normalize", "extract", "validate_data", "analyse", "write", "final_check", "render",
              "record")

    def run(self, force=False):
        """Outcome of the edition: complete, degraded or failed (the diagnostic is then written)."""
        self.state, resumed = open_run(self.dir, self.name, self.now, force)
        if resumed and self.state.outcome in ("complete", "degraded"):
            self.lines.append("Édition " + self.name + " déjà terminée (" + self.state.folder.name
                              + ") : rien à refaire.")
            return self.state.outcome
        for name in self.STAGES:
            try:
                self.step(name, getattr(self, name))
            except Waiting as exc:
                self.lines.append("EN ATTENTE DE L'IA : " + str(exc) + ". Consigne : "
                                  + str(self.file("ai") / "orders" / "INDEX.md"))
                return "waiting"
            except Exception as exc:
                return self._fail(name, exc)
        outcome = read_json(self.file("report.json"))["edition"]["production"]["mode"]
        self.state.finish(outcome)
        return outcome

    def _fail(self, name, exc):
        # Stored results are kept: a storage problem is resumed at its stage, anything earlier is a failed edition.
        if name == "record":
            self.lines.append("ÉDITION NON TERMINÉE : enregistrement en échec (" + str(exc)
                              + ") ; la prochaine exécution reprendra à cette étape.")
            return "failed"
        self.state.finish(FAILED)
        text = failure_text(self.name, name, exc, self.state)
        self.file("ECHEC.md").write_text(text, encoding="utf-8")
        self.lines.append("ÉCHEC à l'étape « " + name + " » : " + (str(exc) or type(exc).__name__))
        return "failed"


def failure_text(edition, stage, exc, state):
    """Diagnostic of a failed edition: what failed, what was done, nothing invented."""
    done = [n for n, e in state.data["stages"].items() if e["status"] in DONE]
    return ("# ÉDITION EN ÉCHEC — " + edition + "\n\n"
            "Aucun rapport n'est produit : publier une édition non contrôlée serait pire que son absence.\n\n"
            "- Étape en échec : " + stage + "\n"
            "- Cause : " + (str(exc) or type(exc).__name__) + "\n"
            "- Étapes réussies : " + (", ".join(done) or "aucune") + "\n")


def run_edition(day, cutoff, cfg, folders, env, *, now, force=False, use_ai=True, wait=True, fetcher=None,
                extra=None):
    """(outcome, lines, edition) of one edition, under its lock."""
    edition = Edition(day, cutoff, cfg, folders, env, now=now, use_ai=use_ai, wait=wait, fetcher=fetcher, extra=extra)
    minutes = cfg.get("run", {}).get("max_minutes", 45)
    with EditionLock(edition.dir, now, timedelta(minutes=minutes)) as lock:
        if lock.stale is not None:
            edition.lines.append("AVERTISSEMENT : verrou périmé remplacé.")
        outcome = edition.run(force)
    return outcome, edition.lines, edition


def _day(text):
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError("date attendue au format AAAA-MM-JJ") from None


def _cutoff(text):
    try:
        return time.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError("heure attendue au format HH:MM") from None


def _parser():
    parser = argparse.ArgumentParser(description="Une édition complète, de la collecte à l'enregistrement")
    parser.add_argument("--date", type=_day, help="édition (défaut : aujourd'hui, heure de Paris)")
    parser.add_argument("--cutoff", type=_cutoff, default=time(8, 0), help="heure d'arrêt, Paris (défaut : 08:00)")
    parser.add_argument("--force", action="store_true", help="nouvelle exécution ; l'ancienne est conservée")
    parser.add_argument("--no-ai", action="store_true", help="aucun appel d'IA : édition dégradée")
    parser.add_argument("--no-wait", action="store_true",
                        help="n'attend plus la session : les textes sans réponse manquent à l'édition")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--root", type=Path, default=Path.cwd(),
                        help="dossier des données (défaut : dossier courant)")
    return parser


def main(argv=None):
    """0 edition finished (complete or degraded), 1 failed, 2 bad arguments, 3 another run in progress, 10 waiting for
    the session."""
    args = _parser().parse_args(argv)
    cfg = load_config(args.config)

    def now():
        return datetime.now(PARIS)
    day = args.date or now().date()
    if edition_asof(day, args.cutoff) > now():
        cli._say(["ERREUR : l'heure d'arrêt de l'édition n'est pas encore passée."])
        return 2
    try:
        outcome, lines, _ = run_edition(day, args.cutoff, cfg, folders_from(cfg, args.root, os.environ), os.environ,
                                        now=now, force=args.force, use_ai=not args.no_ai,
                                        wait=not args.no_wait)
    except EditionLocked as exc:
        cli._say(["ARRÊT : " + str(exc)])
        return EXIT["locked"]
    cli._say(lines + ["Issue de l'édition : " + {"complete": "complète", "degraded": "dégradée",
                                                 "failed": "échec", "waiting": "en attente de l'IA"}[outcome]])
    return EXIT[outcome]


if __name__ == "__main__":
    sys.exit(main())
