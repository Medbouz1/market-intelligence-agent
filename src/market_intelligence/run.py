"""One command for one edition: collect, normalise, (extract), check, analyse, (write), check, render, record.

Works without any AI: the edition is then degraded, with its data, its calculations and the list of what is
missing. In CLOUD mode the AI is a Claude session: the command writes its orders, stops with the outcome
« waiting » (exit code 10) and is run again once the answers are there. With an API model (``ai.connect``), the
command does everything by itself, in one go.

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
from datetime import date, datetime, time
from pathlib import Path

from . import __version__, alerts, cli, control, history_series, interface, quant, schema_v4
from .ai import connect, leads
from .ai import edition as ai_edition
from .ai.engine import build_engine
from .collect.bundle import load_bundle, save_bundle, validate_bundle
from .collect.fetch import fetch
from .collect.run import collect
from .collect.store import RawStore
from .config import load_config
from .engine import build_report, data_report, validate
from .fmt import PARIS
from .normalize import edition_config, normalize, seed_history
from .runstate import (DONE, FAILED, OK, PARTIAL, SKIPPED, WAITING, EditionLock, EditionLocked, open_run,
                       read_json, write_json)
from .view_production import lost_research

REPORT = cli.REPORT
DEFAULT_DIRS = {"runs": "runs", "raw": "raw", "reports": "reports", "ai_calls": "ai_calls", "deliver": ""}
SEARCH_COUNT, SEARCH_BUDGET_S = 8, 60                       # titles asked per company, seconds for all of them
LOG_EDITIONS = 14                                          # past editions whose page log is read
EXIT = {"complete": 0, "degraded": 0, "failed": 1, "locked": 3, "off": 4, "waiting": 10}


def cause(exc):
    """Text of an error for the traces of the edition: never a local path."""
    return (exc.strerror if isinstance(exc, OSError) else str(exc)) or type(exc).__name__


class Waiting(Exception):
    """The edition cannot go on: the AI session has orders to answer, or its backup gave nothing (``trouble``)."""

    def __init__(self, pending, trouble=None):
        super().__init__("l'IA de secours n'a rien rendu : " + trouble if trouble else "réponses attendues de la session : " + ", ".join(pending))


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


def title_search(cfg, count=SEARCH_COUNT):
    """Search of press titles by company name or subject, in one edition of Yahoo: {words: rows, or the error of that search}.

    None without Yahoo."""
    if not cfg.get("yahoo", {}).get("enabled"):
        return None
    from .yahoo.client import ENGLISH, YahooClient, YahooError

    def search(names, lang=ENGLISH):
        try:
            client = YahooClient(cfg["yahoo"] | {"budget_s": SEARCH_BUDGET_S})
        except YahooError:                                 # no library: the collection has already said so
            return {}
        return dict(zip(names, client.map(lambda name: client.search(name, count, lang), names)))
    return search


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
        self.lines, self.aside, self._redo, self._engine, self._engine_built = [], [], False, None, False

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

    def expect(self, obtained):
        """A backup that gave nothing (key refused, no credit, service down) does not end the run: the session may still answer."""
        if self._engine and self.cfg["ai"].get("backup") and not obtained:
            raise Waiting([], self._engine.trouble)

    def set_aside(self, text):
        """Name a file of the past that cannot be read: it is left out, the edition goes on."""
        if text not in self.aside:
            self.aside.append(text)
            self.lines.append("AVERTISSEMENT : " + text)

    def _note(self, *texts):
        return " ; ".join(text for text in (*texts, *self.aside) if text) or None

    def rows(self, snapshot):
        broken = []
        rows = cli._load_history(snapshot, self.folders.history, self.cfg, unreadable=broken)
        for text in broken:
            self.set_aside("historique illisible, laissé de côté : " + text)
        return rows

    def ledger(self, snapshot):
        try:
            return cli._ledger_block(snapshot, (self.folders.history, self.folders.ledger), self.cfg)
        except ValueError as exc:
            self.set_aside("registre illisible, laissé de côté : " + str(exc))
            return None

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
            self.state.end(name, FAILED, note=cause(exc))
            raise
        self.state.end(name, status, note=note, artefacts=artefacts)

    def _earlier(self, name):
        """Files ``name`` of the runs of earlier editions, newest first."""
        return [path for path in sorted(self.folders.runs.glob("*/run-*/" + name), reverse=True)
                if path.parent.parent.name < self.name]

    def earlier_bundles(self, limit=10):
        """Bundles of the earlier editions, newest first: what was known before this one."""
        found = []
        for path in self._earlier("bundle.json"):
            if len(found) == limit:
                break
            try:
                found.append(load_bundle(path))
            except ValueError as exc:
                self.set_aside("bundle illisible, laissé de côté : " + path.parent.parent.name + " ("
                               + str(exc).partition(" : ")[0] + ")")
        return found

    def period_start(self):
        """Cutoff of the last edition that came out; None (the previous business day) without any."""
        for path in self._earlier("state.json"):
            try:
                if read_json(path).get("outcome") in ("complete", "degraded"):
                    return load_bundle(path.with_name("bundle.json"))["edition"]["asof"]
            except (OSError, ValueError):
                continue
        return None

    def page_log(self):
        """Pages that the last editions opened, or could not open."""
        log = []
        for path in self._earlier("snapshot.extracted.json")[:LOG_EDITIONS]:
            try:
                log += read_json(path)["edition"]["collection"]["log"]
            except (OSError, ValueError, KeyError):
                continue
        return log

    def leads(self, snapshot, bundle):
        """Leads of the research, gathered once: resumed after an answer, the run must write the same order."""
        path = self.file("leads.json")
        if not path.is_file():
            write_json(path, {"titles": leads.gather(snapshot, bundle, self.asof, title_search(self.cfg)),
                              "closed_sites": leads.closed_sites(self.page_log())})
        return read_json(path)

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
        broken = seed_history(bundle, self.cfg, self.folders.history, store=self.store)["unreadable"]
        codes = {item["instrument"] for key in ("observations", "series") for item in bundle.get(key, [])
                 if item.get("instrument")}
        rows = history_series.load_codes(sorted(codes), self.folders.history, unreadable=broken) or None
        for text in broken:
            self.set_aside("historique illisible, laissé de côté : " + text)
        start = self.period_start()
        snapshot = normalize(bundle, self.cfg, history=rows, store=self.store, previous_bundles=self.earlier_bundles(),
                             period_start=start, now=self.now())
        if start is None:
            snapshot["edition"]["previous_edition"] = False
        block = quant.build(bundle, snapshot, self.cfg, store=self.store, history=rows)
        if block:
            snapshot["quant"], snapshot["schema_version"] = block, "0.6"
        write_json(self.file("snapshot.data.json"), snapshot)
        return PARTIAL if self.aside else OK, self._note(), ["snapshot.data.json"]

    def extract(self):
        snapshot, bundle = read_json(self.file("snapshot.data.json")), load_bundle(self.file("bundle.json"))
        engine = self.engine(bundle)
        report = found = None
        if engine is not None:                     # the research dossier also holds the computed regime and spreads
            report = data_report(snapshot, self.cfg, history=self.rows(snapshot), ledger=self.ledger(snapshot))
            found = self.leads(snapshot, bundle)
        problem = None
        try:
            result = ai_edition.extract(snapshot, bundle, self.store, engine, self.cfg, report=report, leads=found,
                                        search=title_search(self.cfg), get=self.fetcher or fetch)
            if engine is not None and not result.get("pending"):
                validate(result["snapshot"], self.cfg, stage="data")
        except Exception as exc:       # whatever the answer of the model broke, the collected data go on without it
            problem = "recherche abandonnée : " + cause(exc)
            result = ai_edition.extract(snapshot, bundle, self.store, None, self.cfg)
        if result.get("pending"):
            raise Waiting(result["pending"])
        self.expect(not result.get("lost") or engine.answered)
        problem = problem or lost_research(result.get("lost"))
        write_json(self.file("snapshot.extracted.json"), result["snapshot"])
        write_json(self.file("facts.json"), {"facts": result["facts"], "missing": result["missing"]})
        status = SKIPPED if engine is None else PARTIAL if result["missing"] or problem else OK
        return status, self._note(problem), ["snapshot.extracted.json", "facts.json"]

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
        report, problem = read_json(self.file("report.data.json")), None
        try:
            result = ai_edition.write(snapshot, report, facts["facts"], engine, self.cfg)
        except Exception as exc:
            problem = "rédaction abandonnée : " + cause(exc)
            result = ai_edition.write(snapshot, report, facts["facts"], None, self.cfg)
            result["missing"] = [entry | {"reason": "invalid_output"} for entry in result["missing"]]
        if result.get("pending"):
            raise Waiting(result["pending"])
        snapshot = result["snapshot"]
        self.expect(any(schema_v4.present(snapshot, block) for block in ai_edition.WRITTEN))
        for entry in facts["missing"] + result["missing"]:
            if not schema_v4.present(snapshot, entry["block"]):
                schema_v4.mark_missing(snapshot, entry["block"], entry["reason"], entry.get("items"))
        write_json(self.file("snapshot.written.json"), snapshot)
        status = SKIPPED if engine is None else PARTIAL if result["missing"] or problem else OK
        return status, problem, ["snapshot.written.json"]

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
            snapshot["edition"]["production"]["stages"].append(
                {"name": "final_check", "status": PARTIAL, "started_at": self.state.stage("final_check")["started_at"],
                 "ended_at": None, "note": note})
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
            note = "PDF non produit : " + cause(exc)
            self.lines.append("AVERTISSEMENT : " + note)
        files = ["report/" + p.name for p in sorted(out.iterdir()) if p.stem == REPORT]
        problems = self._deliver(out)
        return PARTIAL if note or problems else OK, "; ".join([note] * bool(note) + problems) or None, files

    def _deliver(self, out):
        """Copy the report to its folders; the problems in French: the edition is made, its copy can be retried."""
        targets, problems = [self.folders.reports / self.day.isoformat()], []
        if self.folders.deliver is not None:
            targets.append(self.folders.deliver)
        for number, target in enumerate(targets):
            for source in sorted(out.iterdir()):
                if source.stem != REPORT or (number and source.suffix == ".json"):
                    continue
                name = source.name if number == 0 else self.day.isoformat() + "_" + source.name
                try:
                    target.mkdir(parents=True, exist_ok=True)
                    self._replace(source, target / name)
                except OSError as exc:
                    problems.append("livraison impossible de " + name + " : " + cause(exc))
        frozen = []
        try:
            report = read_json(self.file("report.json"))
            frozen = alerts.frozen(report, self.cfg)
            interface.publish(report, self.folders.reports, self.now(), self.cfg)
        except Exception as exc:  # the edition is delivered: another application will read the one before
            problems.append("interface de lecture non écrite : " + cause(exc))
        self.lines += ["AVERTISSEMENT : " + text for text in problems + frozen]
        return problems

    def _replace(self, source, target):
        """Deliver a file; a different one already there is kept beside it under a numbered name, or keeps its own
        name when another program holds it open: the new one then takes the numbered name."""
        if target.is_file():
            if target.read_bytes() == source.read_bytes():
                return
            number = 1
            while (free := target.with_name("%s.v%d%s" % (target.stem, number, target.suffix))).exists():
                number += 1
            try:
                target.rename(free)
            except PermissionError:
                target = free
                self.lines.append("AVERTISSEMENT : fichier ouvert ailleurs, livré sous le nom " + free.name)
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
            self._deliver(self.file("report"))                       # only what a first delivery could not copy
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
        self.lines.append("ÉCHEC à l'étape « " + name + " » : " + cause(exc))
        return "failed"


def failure_text(edition, stage, exc, state):
    """Diagnostic of a failed edition: what failed, what was done, nothing invented."""
    done = [n for n, e in state.data["stages"].items() if e["status"] in DONE]
    return ("# ÉDITION EN ÉCHEC — " + edition + "\n\n"
            "Aucun rapport n'est produit : publier une édition non contrôlée serait pire que son absence.\n\n"
            "- Étape en échec : " + stage + "\n"
            "- Cause : " + cause(exc) + "\n"
            "- Étapes réussies : " + (", ".join(done) or "aucune") + "\n")


def run_edition(day, cutoff, cfg, folders, env, *, now, force=False, use_ai=True, wait=True, fetcher=None,
                extra=None):
    """(outcome, lines, edition) of one edition, under its lock."""
    edition = Edition(day, cutoff, cfg, folders, env, now=now, use_ai=use_ai, wait=wait, fetcher=fetcher, extra=extra)
    with EditionLock(folders.runs):                 # one edition at a time: history, ledger and raw store are shared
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
    parser.add_argument("--backup", action="store_true",
                        help="le modèle branché en secours répond à la place de la session (ai.connect)")
    parser.add_argument("--auto", action="store_true",
                        help="exécution planifiée : rien si la newsletter automatique est désactivée (control/)")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--root", type=Path, default=Path.cwd(),
                        help="dossier des données (défaut : dossier courant)")
    return parser


def main(argv=None):
    """0 edition finished (complete or degraded), 1 failed, 2 bad arguments, 3 another run in progress, 4 automatic
    edition switched off, 10 waiting for the session."""
    args = _parser().parse_args(argv)
    try:
        return _main(args, connect.with_choice(load_config(args.config), args.root, args.backup))
    except EditionLocked as exc:
        cli._say(["ARRÊT : " + str(exc) + ". L'IA de secours écrit peut-être l'édition : attendre dix minutes avant de relancer."])
        return EXIT["locked"]
    except (OSError, ValueError) as exc:
        cli._say(["ERREUR : " + str(exc)])
        return 2


def _main(args, cfg):
    def now():
        return datetime.now(PARIS)
    day = args.date or now().date()
    on, why = control.newsletter_on(args.root, day) if args.auto else (True, None)
    if not on:
        cli._say(["ÉDITION NON LANCÉE : " + why + "."])
        return EXIT["off"]
    if edition_asof(day, args.cutoff) > now():
        cli._say(["ERREUR : l'heure d'arrêt de l'édition n'est pas encore passée."])
        return 2
    env = connect.environment()
    outcome, lines, _ = run_edition(day, args.cutoff, cfg, folders_from(cfg, args.root, os.environ), env,
                                    now=now, force=args.force, use_ai=not args.no_ai, wait=not args.no_wait)
    if outcome in ("complete", "degraded") and day == now().date() and env.get("MI_PING_URL"):
        problem = alerts.ping(env["MI_PING_URL"])
        lines += ["AVERTISSEMENT : " + problem] if problem else []
    cli._say(lines + ["Issue de l'édition : " + {"complete": "complète", "degraded": "dégradée",
                                                 "failed": "échec", "waiting": "en attente de l'IA"}[outcome]])
    return EXIT[outcome]


if __name__ == "__main__":
    sys.exit(main())
