"""Command line entry point: the reports, then the local history and the ledger of a real edition.

The only stage that touches files. It reads the snapshot, the local history and the forecast ledger,
writes the reports (JSON, Markdown, then PDF) and, for a real edition of schema 0.3 or later
(``synthetic`` false, not failed), adds it to the history and to the ledger once validated. The ledger
and the history are read as of the edition's cutoff. ``generated_at`` and ``code_version`` are set
here, never typed in the snapshot. No network, no IBKR connection, no order.
"""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from . import __version__, history, learning
from .config import instrument_spec, load_config
from .engine import at_least, build_report, config_for
from .fmt import MINUS, NB, PARIS, edition_day
from .markdown import render_markdown
from .pdf import dashboard_overflows, render_pdf
from .schema_v4 import is_failed

REPORT = "market_intelligence"


def _parser():
    parser = argparse.ArgumentParser(description="Market Intelligence PDF+JSON generator")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--out", type=Path, default=Path("reports"))
    parser.add_argument("--allow-synthetic", action="store_true",
                        help="publie une édition fictive (jamais enregistrée dans l'historique ni le registre)")
    parser.add_argument("--config", type=Path, help="configuration fusionnée avec celle par défaut")
    parser.add_argument("--history-dir", type=Path, help="historique local (défaut : [history] dir)")
    parser.add_argument("--ledger-dir", type=Path, help="registre des anticipations (défaut : [ledger] dir)")
    parser.add_argument("--no-record", action="store_true", help="n'alimente ni l'historique ni le registre")
    return parser


def _now():
    return datetime.now(PARIS)


def _folders(cfg, args):
    """(history folder, ledger folder): the options, else the configuration, relative to the current folder."""
    ledger = Path(args.ledger_dir if args.ledger_dir is not None else cfg["ledger"]["dir"])
    return history.directory_from(cfg, args.history_dir), ledger if ledger.is_absolute() else Path.cwd() / ledger


def _codes(snapshot, cfg):
    """Configured instrument codes of markets and markets_ext (the snapshot is not validated yet)."""
    items = [item for key in ("markets", "markets_ext") if isinstance(snapshot.get(key), list)
             for item in snapshot[key]]
    codes = [item.get("instrument") for item in items if isinstance(item, dict)]
    return list(dict.fromkeys(c for c in codes if isinstance(c, str) and instrument_spec(c, cfg)))


def _load_history(snapshot, folder, cfg):
    """{code: rows} of the edition's instruments that have a local history; None without the folder."""
    if not folder.is_dir():
        return None
    rows = {code: history.load(code, folder) for code in _codes(snapshot, cfg)}
    return {code: found for code, found in rows.items() if found}


def _edition_day(snapshot):
    """Paris day of the edition, or None when the snapshot does not give it (the validation says why)."""
    try:
        return edition_day(snapshot["edition"]["asof"])
    except (KeyError, TypeError, AttributeError, ValueError):
        return None


def _ledger_block(snapshot, folders, cfg):
    """Due forecasts, scores and hypothetical returns of the ledger as of the edition's cutoff; None without
    the ledger folder."""
    history_dir, ledger_dir = folders
    if _edition_day(snapshot) is None or not ledger_dir.is_dir():
        return None
    return learning.block(ledger_dir, history_dir, cfg, snapshot["edition"]["asof"])


def _build(snapshot, cfg, folders):
    """Validated report; the history and the ledger are read from schema 0.3 on only."""
    current = at_least(snapshot.get("schema_version"), "0.3")
    rows = _load_history(snapshot, folders[0], cfg) if current else None
    ledger = _ledger_block(snapshot, folders, cfg) if current else None
    report = build_report(snapshot, cfg, history=rows, ledger=ledger)
    report["generated_at"] = _now().isoformat(timespec="seconds")
    report["code_version"] = __version__
    return report


def _write(report, out, cfg=None):
    """JSON, Markdown (kept even if the PDF fails), then PDF; returns the report lines to print."""
    out.mkdir(parents=True, exist_ok=True)
    (out / (REPORT + ".json")).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                          encoding="utf-8")
    text = out / (REPORT + ".md")
    text.write_text(render_markdown(report, cfg=cfg), encoding="utf-8")
    output = out / (REPORT + ".pdf")
    layout = render_pdf(report, output, cfg=cfg)
    lines = ["Rapport généré : " + str(output), "Version texte : " + str(text)]
    if dashboard_overflows(layout):
        lines.append("AVERTISSEMENT : la page 1 déborde sur la page suivante ; raccourcir le diagnostic, "
                     "la bande du matin ou les valeurs à suivre")
    if report["quality_warnings"]:
        lines.append("AVERTISSEMENTS : " + "; ".join(report["quality_warnings"]))
    return lines


def _skip_reason(report, no_record):
    """Why the edition is not recorded, or None when it is."""
    if report["synthetic"]:
        return "Édition fictive : historique et registre non alimentés."
    if not at_least(report["schema_version"], "0.3"):
        return ("Édition au schéma " + report["schema_version"]
                + " : historique et registre réservés au schéma 0.3.")
    if is_failed(report):
        return "Édition en échec : historique et registre non alimentés."
    if no_record:
        return "--no-record : historique et registre non alimentés."
    return None


def _history_lines(result, folder):
    lines = ["Historique local (" + str(folder) + ") : " + str(result["added"]) + " ligne(s) ajoutée(s), "
             + str(result["enriched"]) + " complétée(s), " + str(result["skipped"]) + " inchangée(s)."]
    if result["breaks"]:
        lines.append("Rupture de série : " + ", ".join(result["breaks"]) + ".")
    return lines + ["Conflit : " + note for note in result["conflicts"]] + result["excluded"]


def _ledger_lines(result, resolutions, folder):
    return ["Registre (" + str(folder) + ") : " + str(result["forecasts_added"]) + " anticipation(s) ajoutée(s) ("
            + str(result["forecasts_existing"]) + " déjà enregistrée(s)), " + str(result["hypotheses_added"])
            + " hypothèse(s) de marché ajoutée(s) (" + str(result["hypotheses_existing"])
            + " déjà enregistrée(s)), " + str(resolutions) + " résolution(s) ajoutée(s)."]


def _record(report, folders):
    """Add a validated real 0.3 edition to the history, then to the ledger (both idempotent)."""
    history_dir, ledger_dir = folders
    lines = _history_lines(history.append_from_report(report, history_dir), history_dir)
    forecasts = learning.record(report, ledger_dir)
    return lines + _ledger_lines(forecasts, learning.record_resolutions(report, ledger_dir), ledger_dir)


def _say(lines):
    """Print the lines; on a console that cannot encode them, plain minus and spaces stand in."""
    text = "\n".join(lines)
    encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
    try:
        text.encode(encoding)
    except UnicodeEncodeError:
        text = text.replace(MINUS, "-").replace(NB, " ").encode(encoding, "replace").decode(encoding)
    print(text)


def _run(snapshot, args):
    cfg = config_for(snapshot.get("schema_version"), load_config(args.config))
    folders = _folders(cfg, args)
    report = _build(snapshot, cfg, folders)
    _say(_write(report, args.out, cfg))
    skipped = _skip_reason(report, args.no_record)
    _say([skipped] if skipped else _record(report, folders))


def _snapshot(path, parser):
    try:
        snapshot = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        parser.exit(1, "ERREUR : snapshot illisible : " + str(exc) + "\n")
    if not isinstance(snapshot, dict):
        parser.exit(1, "ERREUR : snapshot : objet JSON attendu\n")
    return snapshot


def main(argv=None):
    """Generate the reports and record a real edition (0.3 and later); returns 0. A refusal exits with status 2
    (fictitious data without --allow-synthetic) or 1 (« ERREUR : » invalid snapshot, history or ledger)."""
    parser = _parser()
    args = parser.parse_args(argv)
    snapshot = _snapshot(args.input, parser)
    if snapshot.get("synthetic") and not args.allow_synthetic:
        parser.error("DONNÉES FICTIVES : publication refusée sans --allow-synthetic")
    try:
        _run(snapshot, args)
    except ValueError as exc:
        parser.exit(1, "ERREUR : " + str(exc) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
