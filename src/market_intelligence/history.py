"""Local price history: one CSV file per instrument, kept outside git (``history/``).

Fed by each real edition (``append_from_report``) or by a CSV the user provides
(``import_csv``). A change of contract, data type or unit marks a break, and indicators
never cross a break (``since_break``). Only checked values enter: estimated, contradicted
or unverified observations are excluded and listed. An existing value is never overwritten:
a different close for the same date is reported as a conflict; the same close only fills
the empty fields of the stored row. ``until`` cuts the rows at an edition's date (point in
time), before ``since_break``. Every write goes to a temporary file first, then atomically
replaces the CSV. No network access.
"""
from __future__ import annotations

import argparse
import contextlib
import csv
import math
import os
import re
import sys
import tempfile
from datetime import date
from pathlib import Path

from .config import instrument_spec, load_config
from .engine import parse_time
from .fmt import MINUS, NB, number
from .technicals import CHANGE_UNITS, KINDS, technical_summary

COLUMNS = ["date", "close", "high", "low", "volume", "unit", "data_type",
           "contract", "source", "origin", "collected_at", "break"]
NUMERIC = ("close", "high", "low", "volume")
ORIGINS = ("edition", "user_csv", "official", "series")        # series: daily closes of an archived series
CSV_REQUIRED = ("date", "close")
CSV_OPTIONAL = ("high", "low", "volume")
BREAK_FIELDS = ("contract", "data_type", "unit")
ENRICHABLE = ("high", "low", "volume", "unit", "data_type", "contract")   # filled when empty, never overwritten
STORED_STATUSES = ("confirmed", "single_source")                           # verification.status kept in history
_STATUS_WORDS = {"contradicted": "valeur contredite", "unverified": "valeur non vérifiée",
                 "estimated": "valeur estimée"}

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_NUMBER = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)")
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]")
_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {p + str(i) for p in ("COM", "LPT") for i in range(1, 10)}
_KIND_WORDS = {"price": "prix", "rate": "taux", "spread": "écart de crédit", "vol": "indice de volatilité"}


# --- paths ----------------------------------------------------------------------

def directory_from(cfg, override=None):
    """History folder: ``override`` else ``cfg["history"]["dir"]``, relative to the current folder."""
    path = Path(override if override is not None else cfg["history"]["dir"])
    return path if path.is_absolute() else Path.cwd() / path


def file_for(code, directory):
    """CSV file of an instrument: every character other than ASCII letters, digits, '.', '_' and '-'
    becomes '_' (« S&P 500 » -> S_P_500.csv, « EUR/USD » -> EUR_USD.csv)."""
    name = _UNSAFE.sub("_", code.strip()) if isinstance(code, str) else ""
    if not name.strip("._"):
        raise ValueError("Code d'instrument invalide pour un nom de fichier : " + repr(code))
    if name.split(".")[0].upper() in _RESERVED:
        name = "_" + name
    return Path(directory) / (name + ".csv")


# --- rows -------------------------------------------------------------------------

def _row(**fields):
    """A history row with every column, empty fields as None."""
    row = dict.fromkeys(COLUMNS)
    row.update(fields)
    return row


def _cell(value):
    """CSV text of a value: '' for None, shortest exact text for a float."""
    if value is None:
        return ""
    if isinstance(value, float):
        text = repr(value)
        return text[:-2] if text.endswith(".0") else text
    return str(value)


def _valid_date(text):
    if not _DATE.fullmatch(text):
        return False
    try:
        date.fromisoformat(text)
    except ValueError:
        return False
    return True


def _stored_number(text, key, where):
    """Number read back from a history file (any float text Python wrote), or None when empty."""
    if text == "":
        return None
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not math.isfinite(value):
        raise ValueError(where + " : " + key + " invalide « " + text + " »")
    return value


def _stored_row(fields, where):
    row = _row(**{key: (fields.get(key) or None) for key in COLUMNS})
    if not _valid_date(fields.get("date", "")):
        raise ValueError(where + " : date invalide « " + str(fields.get("date")) + " »")
    for key in NUMERIC:
        row[key] = _stored_number(fields.get(key, ""), key, where)
    if row["close"] is None:
        raise ValueError(where + " : close manquant")
    return row


def load(code, directory):
    """History rows of ``code`` sorted by date ([] when there is no file); numbers as float.

    Only ``date`` and ``close`` are required; absent columns read as None. The break flags are
    recomputed from contract, data type and unit, never taken on trust from the file.
    """
    path = file_for(code, directory)
    if not path.is_file():
        return []
    label = "Historique " + path.name
    try:
        with path.open(encoding="utf-8", newline="") as handle:
            rows = _stored_rows(csv.reader(handle), label)
    except UnicodeDecodeError as exc:
        raise ValueError(label + " : encodage UTF-8 attendu") from exc
    except csv.Error as exc:
        raise ValueError(label + " : fichier illisible (" + str(exc) + ")") from exc
    return _mark_breaks(sorted(rows, key=lambda r: r["date"]))


def _stored_rows(reader, label):
    """Rows of a history file, checked line by line (unsorted)."""
    header = next(reader, None)
    if header is None or "date" not in header or "close" not in header:
        raise ValueError(label + " : colonnes date et close obligatoires")
    rows, seen = [], set()
    for fields in reader:
        if not fields:
            continue
        where = label + ", ligne " + str(reader.line_num)
        if len(fields) != len(header):
            raise ValueError(where + " : " + str(len(fields)) + " champs pour " + str(len(header)) + " colonnes")
        row = _stored_row(dict(zip(header, fields)), where)
        if row["date"] in seen:
            raise ValueError(where + " : date en double " + row["date"])
        seen.add(row["date"])
        rows.append(row)
    return rows


def since_break(rows):
    """Rows from the last break (included) on; all rows when there is no break."""
    start = 0
    for i, row in enumerate(rows):
        if row.get("break") == "1":
            start = i
    return list(rows[start:])


def until(rows, day):
    """Rows dated on or before ``day`` (AAAA-MM-JJ): the history known at an edition's cutoff.

    Apply it before ``since_break``, so that a break after the cutoff cannot hide earlier closes:
    ``since_break(until(load(code, directory), day))``.
    """
    if not isinstance(day, str) or not _valid_date(day):
        raise ValueError("Date de coupure invalide « " + str(day) + " » (AAAA-MM-JJ attendu)")
    return [row for row in rows if row["date"] <= day]


def _last_unit(rows):
    """Last non-empty unit of the rows (in date order), or None."""
    units = [row["unit"] for row in rows if row.get("unit")]
    return units[-1] if units else None


# --- merge and write ----------------------------------------------------------------

def _mark_breaks(rows):
    """Copies of the dated rows, break = '1' when a non-empty contract, data type or unit differs
    from the last non-empty one before it."""
    last = dict.fromkeys(BREAK_FIELDS)
    marked = []
    for row in rows:
        changed = False
        for key in BREAK_FIELDS:
            if row.get(key):
                changed = changed or (last[key] is not None and row[key] != last[key])
                last[key] = row[key]
        marked.append(dict(row, **{"break": "1" if changed else None}))
    return marked


def _conflict(code, old, new, key="close"):
    """French note: the stored value of ``key`` is kept, the incoming one ignored."""
    source = " ignorée (source " + str(new.get("source") or "inconnue") + ")"
    if key == "close":
        return (code + " " + old["date"] + " : valeur existante " + _cell(old["close"]) + " conservée, nouvelle valeur "
                + _cell(new["close"]) + source)
    return (code + " " + old["date"] + " : champ " + key + " existant « " + _cell(old[key])
            + " » conservé, nouvelle valeur « " + _cell(new[key]) + " »" + source)


def _complete(old, new):
    """(copy of ``old`` with its empty ENRICHABLE fields taken from ``new``, non-empty fields that differ)."""
    filled, differing = dict(old), []
    for key in ENRICHABLE:
        if new.get(key) is None:
            continue
        if old.get(key) is None:
            filled[key] = new[key]
        elif old[key] != new[key]:
            differing.append(key)
    return filled, differing


def _merge(code, existing, incoming):
    """(rows, counts, conflicts). A new date is added; the same date and close fills the empty fields
    of the stored row (enriched) or is skipped; another close keeps the stored row (conflict)."""
    by_date = {row["date"]: row for row in existing}
    counts, conflicts = {"added": 0, "skipped": 0, "enriched": 0}, []
    for row in incoming:
        old = by_date.get(row["date"])
        if old is None:
            by_date[row["date"]] = row
            counts["added"] += 1
        elif old["close"] != row["close"]:
            conflicts.append(_conflict(code, old, row))
        else:
            filled, differing = _complete(old, row)
            conflicts += [_conflict(code, old, row, key) for key in differing]
            counts["enriched" if filled != old else "skipped"] += 1
            by_date[row["date"]] = filled
    rows = _mark_breaks(sorted(by_date.values(), key=lambda r: r["date"]))
    return rows, counts, conflicts


def _write(path, rows):
    """Write the CSV through a temporary file in the same folder, then replace it atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(COLUMNS)
            writer.writerows([_cell(row.get(key)) for key in COLUMNS] for row in rows)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _store(code, directory, incoming):
    """Merge ``incoming`` rows into the file of ``code``: (counts, conflicts, new break)."""
    existing = load(code, directory)
    rows, counts, conflicts = _merge(code, existing, incoming)
    if rows != existing:
        _write(file_for(code, directory), rows)
    before = {row["date"] for row in existing if row["break"] == "1"}
    new_break = any(row["break"] == "1" and row["date"] not in before for row in rows)
    return counts, conflicts, new_break


# --- editions -------------------------------------------------------------------------

def _edition_row(item, sources):
    """History row of one valued market observation of a report."""
    code, value = str(item.get("instrument")), item.get("value")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("Historique : valeur non numérique pour " + code)
    if not item.get("asof"):
        raise ValueError("Historique : heure d'observation absente pour " + code)
    try:
        observed = parse_time(item["asof"]).date().isoformat()     # date in the offset as written
    except ValueError as exc:
        raise ValueError("Historique " + code + " : " + str(exc)) from exc
    contract = item.get("contract")
    source = sources.get(item.get("source_id")) or {}
    return _row(date=observed, close=float(value), unit=item.get("unit") or None,
                data_type=item.get("data_type") or None,
                contract=(contract.get("month") if isinstance(contract, dict) else None) or None,
                source=item.get("source_id") or None, origin="edition",
                collected_at=item.get("collected_at") or source.get("retrieved_at") or None)


def _exclusion(item):
    """French reasons why a valued observation stays out of the history ([] when it may enter)."""
    reasons = []
    if item.get("data_type") == "estimate":
        reasons.append("valeur estimée (data_type estimate)")
    if item.get("asof_precision") == "estimated":
        reasons.append("heure d'observation estimée (asof_precision estimated)")
    verification = item.get("verification")
    status = verification.get("status") if isinstance(verification, dict) else None
    if not status:
        reasons.append("statut de vérification absent")
    elif status not in STORED_STATUSES:
        reasons.append(_STATUS_WORDS.get(status, "statut de vérification inconnu")
                       + " (verification.status " + str(status) + ")")
    return reasons


def _report_rows(report):
    """({code: history rows} of the checked valued observations, [French note per excluded one])."""
    sources = {item.get("id"): item for item in report.get("sources") or []}
    incoming, excluded = {}, []
    for item in list(report.get("markets") or []) + list(report.get("markets_ext") or []):
        if item.get("value") is None:
            continue
        code, reasons = str(item.get("instrument")), _exclusion(item)
        if reasons:
            excluded.append(code + " : non enregistré dans l'historique : " + " ; ".join(reasons))
        else:
            incoming.setdefault(code, []).append(_edition_row(item, sources))
    return incoming, excluded


def _automated(report):
    """True for an edition of the automated pipeline (``edition.production``, schema 0.4)."""
    production = (report.get("edition") or {}).get("production")
    return isinstance(production, dict) and production.get("pipeline") == "automated"


def append_from_report(report, directory, allow_synthetic=False):
    """Add the checked valued observations of ``markets`` and ``markets_ext`` to the history.

    Idempotent. Returns {"added", "skipped", "enriched", "conflicts", "breaks" (codes with a new
    break), "excluded" (estimated, contradicted or unverified values, with the reason)}.
    A synthetic report (fictitious data) is refused unless ``allow_synthetic`` is true. An automated
    edition keeps one history per data type (``history_series``).
    """
    if report.get("synthetic") and not allow_synthetic:
        raise ValueError("Données fictives (synthetic) : l'historique n'est alimenté que par des éditions réelles")
    incoming, excluded = _report_rows(report)
    result = {"added": 0, "skipped": 0, "enriched": 0, "conflicts": [], "breaks": [], "excluded": excluded}
    if _automated(report):
        from .history_series import append_edition      # imported here: history_series imports this module
        return append_edition(incoming, directory, result)
    for code, rows in incoming.items():
        counts, conflicts, new_break = _store(code, directory, rows)
        for key, count in counts.items():
            result[key] += count
        result["conflicts"] += conflicts
        if new_break:
            result["breaks"].append(code)
    return result


# --- collected rows -------------------------------------------------------------------------

def check_row(code, row):
    """Refuse a collected row without a valid date, a finite close or a known origin."""
    where, day, close = "Historique " + str(code), row.get("date"), row.get("close")
    if not isinstance(day, str) or not _valid_date(day):
        raise ValueError(where + " : date invalide « " + str(day) + " »")
    if isinstance(close, bool) or not isinstance(close, (int, float)) or not math.isfinite(close):
        raise ValueError(where + " : close invalide au " + day)
    if row.get("origin") not in ORIGINS:
        raise ValueError(where + " : origine inconnue " + repr(row.get("origin")))


def append_rows(code, rows, directory):
    """Merge collected rows (dicts of ``COLUMNS``; date and close required) into the history of ``code``.

    Same rules as an edition: append-only, an existing value is kept and the conflict reported. Returns
    {"added", "skipped", "enriched", "conflicts", "new_break"}; an invalid row raises ValueError before
    anything is written.
    """
    incoming, seen = [], set()
    for row in rows:
        check_row(code, row)
        if row["date"] in seen:
            raise ValueError("Historique " + str(code) + " : date en double « " + row["date"] + " »")
        seen.add(row["date"])
        incoming.append(_row(**{key: row.get(key) for key in COLUMNS}))
    if not incoming:
        return {"added": 0, "skipped": 0, "enriched": 0, "conflicts": [], "new_break": False}
    counts, conflicts, new_break = _store(code, directory, incoming)
    return dict(counts, conflicts=conflicts, new_break=new_break)


# --- user CSV ---------------------------------------------------------------------------

def _csv_columns(header, label):
    columns = [name.strip().lower() for name in header]
    unknown = [name for name in columns if name not in CSV_REQUIRED + CSV_OPTIONAL]
    if unknown:
        raise ValueError(label + " : colonne inconnue : " + ", ".join(unknown)
                         + " (attendu : date, close, et facultativement high, low, volume)")
    absent = [name for name in CSV_REQUIRED if name not in columns]
    if absent:
        raise ValueError(label + " : colonne obligatoire absente : " + ", ".join(absent))
    if len(set(columns)) != len(columns):
        raise ValueError(label + " : colonne en double")
    return columns


def _user_number(text, key, where):
    text = (text or "").strip()
    if not text:
        if key == "close":
            raise ValueError(where + " : close manquant")
        return None
    if not _NUMBER.fullmatch(text):
        raise ValueError(where + " : " + key + " invalide « " + text + " » (nombre avec point décimal attendu)")
    return float(text)


def _user_row(fields, where, origin, source):
    text = fields["date"].strip()
    if not _valid_date(text):
        raise ValueError(where + " : date invalide « " + text + " » (AAAA-MM-JJ attendu)")
    values = {key: _user_number(fields.get(key), key, where) for key in NUMERIC}
    if values["high"] is not None and values["low"] is not None and values["high"] < values["low"]:
        raise ValueError(where + " : plus haut inférieur au plus bas")
    if values["volume"] is not None and values["volume"] < 0:
        raise ValueError(where + " : volume négatif")
    return _row(date=text, source=source, origin=origin, **values)


def _read_rows(reader, columns, label, origin, source):
    rows, seen = [], set()
    for fields in reader:
        if not any(field.strip() for field in fields):
            continue
        where = label + ", ligne " + str(reader.line_num)
        if len(fields) != len(columns):
            raise ValueError(where + " : " + str(len(fields)) + " champs pour " + str(len(columns)) + " colonnes")
        row = _user_row(dict(zip(columns, fields)), where, origin, source)
        if row["date"] in seen:
            raise ValueError(where + " : date en double " + row["date"])
        seen.add(row["date"])
        rows.append(row)
    return rows


def _read_user_csv(path, origin):
    """Validated rows of a user CSV; the whole file is checked before anything is written."""
    label = "CSV " + path.name
    try:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle)
            header = next(reader, None)
            if header is None:
                raise ValueError(label + " : CSV vide")
            rows = _read_rows(reader, _csv_columns(header, label), label, origin, path.name)
    except UnicodeDecodeError as exc:
        raise ValueError(label + " : encodage UTF-8 attendu") from exc
    except csv.Error as exc:
        raise ValueError(label + " : CSV illisible (" + str(exc) + ")") from exc
    if not rows:
        raise ValueError(label + " : CSV vide (aucune ligne de données)")
    return rows


def _csv_unit(unit, rows, label):
    """Unit of the CSV values (None when not given); ValueError when it differs from the history's last unit."""
    if unit is not None and not isinstance(unit, str):
        raise ValueError(label + " : unité invalide " + repr(unit))
    unit = (unit or "").strip() or None
    last = _last_unit(rows)
    if unit and last and unit != last:
        raise ValueError(label + " : unité " + unit + " différente de celle de l'historique (" + last
                         + ") : vérifier les données ou l'unité indiquée")
    return unit


def import_csv(code, path, directory, origin="user_csv", unit=None):
    """Merge a CSV ``date,close[,high,low,volume]`` (dates AAAA-MM-JJ, decimal point) into the history.

    ``unit`` (e.g. '%' or 'pb') is written on every line; it must match the last unit of the history.
    Returns {"added", "skipped", "enriched", "conflicts"}. An invalid line raises ValueError with its number.
    """
    if origin not in ORIGINS:
        raise ValueError("Origine inconnue : " + repr(origin) + " (attendu : " + ", ".join(ORIGINS) + ")")
    path = Path(path)
    if not path.is_file():
        raise ValueError("Fichier CSV introuvable : " + str(path))
    rows = _read_user_csv(path, origin)
    unit = _csv_unit(unit, load(code, directory), "CSV " + path.name)
    counts, conflicts, _ = _store(code, directory, [dict(row, unit=unit) for row in rows])
    return dict(counts, conflicts=conflicts)


# --- command line -------------------------------------------------------------------------

def _parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--instrument", required=True, help="code de l'instrument (ex. « UST 10Y »)")
    common.add_argument("--dir", help="dossier de l'historique (défaut : [history] dir de la configuration)")
    common.add_argument("--config", help="fichier de configuration TOML (défaut : MI_CONFIG, puis la configuration livrée)")
    parser = argparse.ArgumentParser(prog="market-intelligence-history",
                                     description="Historique local des prix, hors git. Aucun accès réseau.")
    sub = parser.add_subparsers(dest="command", required=True)
    imp = sub.add_parser("import", parents=[common], help="importer un CSV date,close[,high,low,volume]")
    imp.add_argument("--csv", required=True, help="fichier CSV (dates AAAA-MM-JJ, point décimal)")
    imp.add_argument("--origin", choices=("user_csv", "official"), default="user_csv",
                     help="origine des données (défaut : user_csv)")
    imp.add_argument("--unit", help="unité des valeurs du CSV, ex. « % » ou « pb » (défaut : celle de "
                                    "l'historique, sinon celle de la configuration)")
    show = sub.add_parser("show", parents=[common], help="résumé de l'historique et indicateurs techniques")
    show.add_argument("--kind", choices=KINDS, help="nature de la série (défaut : celle de la configuration)")
    show.add_argument("--until", help="date de coupure AAAA-MM-JJ : les lignes postérieures sont ignorées")
    return parser


def _num(value, decimals, sign=False):
    """French number with plain ASCII minus and spaces (safe on any console encoding)."""
    return number(value, decimals, sign).replace(MINUS, "-").replace(NB, " ")


def _kind_of(spec, chosen):
    """(kind, note): --kind, else the configured kind, else price with a note."""
    if chosen:
        return chosen, None
    if spec and spec.get("kind") in KINDS:
        return spec["kind"], None
    return "price", "nature non configurée : série traitée comme un prix (préciser avec --kind)"


def _break_line(rows, segment):
    dates = [row["date"] for row in rows if row.get("break") == "1"]
    if not dates:
        return "Ruptures : aucune"
    return ("Ruptures : " + str(len(dates)) + " (" + ", ".join(dates) + ") ; indicateurs calculés depuis le "
            + segment[0]["date"] + " (n = " + str(len(segment)) + ")")


def _indicator_lines(summary, decimals):
    unit = summary["change_unit"]
    lines = ["MM" + str(p) + " : " + _num(v, decimals) + " (" + summary["price_vs_sma"][p] + ")"
             for p, v in summary["sma"].items() if v is not None]
    if summary["rsi14"] is not None:
        lines.append("RSI 14 : " + _num(summary["rsi14"], 1))
    if summary["macd"]:
        m = summary["macd"]
        lines.append("MACD : " + _num(m["macd"], decimals + 1) + " ; signal " + _num(m["signal"], decimals + 1)
                     + " ; histogramme " + _num(m["hist"], decimals + 1))
    if summary["atr14"] is not None:
        lines.append("ATR 14 : " + _num(summary["atr14"], decimals + 1))
    if summary["hv20"] is not None:
        lines.append("Volatilité 20 j : " + _num(summary["hv20"], 1) + " " + unit + " annualisés")
    if summary["momentum20"] is not None:
        lines.append("Momentum 20 j : " + _num(summary["momentum20"], 2, sign=True) + " " + unit)
    if summary["support"] is not None:
        lines.append("Plus bas / plus haut des 20 clôtures précédentes : " + _num(summary["support"], decimals)
                     + " / " + _num(summary["resistance"], decimals))
    return lines


def _show_lines(code, rows, segment, summary, kind, note, decimals):
    lines = ["Historique " + code + " : " + str(len(rows)) + " lignes, du " + rows[0]["date"]
             + " au " + rows[-1]["date"], _break_line(rows, segment),
             "Nature : " + _KIND_WORDS[kind] + " (variations en " + CHANGE_UNITS[kind] + ")"]
    lines += ["Note : " + text for text in ([note] if note else []) + summary["notes"]]
    lines.append("Dernière valeur : " + _num(summary["last"], decimals) + " au " + str(summary["last_date"]))
    lines += _indicator_lines(summary, decimals)
    if summary["missing"]:
        lines += ["Non calculés :"] + ["  - " + reason for reason in summary["missing"]]
    lines.append("Indicateurs descriptifs calculés sur l'historique local : ni prévision, ni signal.")
    return lines


def _import_unit(args, cfg, directory):
    """(unit, where it comes from): --unit, else the history's last unit, else the configured one."""
    if args.unit is not None:
        return args.unit.strip() or None, "indiquée par --unit"
    last = _last_unit(load(args.instrument, directory))
    if last:
        return last, "reprise de l'historique"
    spec = instrument_spec(args.instrument, cfg)
    if spec and spec.get("unit"):
        return spec["unit"], "configuration de l'instrument"
    return None, None


def _cmd_import(args, cfg, directory):
    unit, unit_origin = _import_unit(args, cfg, directory)
    result = import_csv(args.instrument, args.csv, directory, args.origin, unit)
    print("Import " + args.instrument + " : " + str(result["added"]) + " ligne(s) ajoutée(s), "
          + str(result["skipped"]) + " déjà présente(s), " + str(result["enriched"]) + " complétée(s), "
          + str(len(result["conflicts"])) + " conflit(s) ; fichier " + str(file_for(args.instrument, directory)))
    print("Unité : " + unit + " (" + unit_origin + " ; préciser --unit si le fichier est dans une autre unité)"
          if unit else "Unité : non renseignée (préciser --unit)")
    for conflict in result["conflicts"]:
        print("  Conflit : " + conflict)
    return 0


def _cmd_show(args, cfg, directory):
    rows = load(args.instrument, directory)
    if args.until is not None:
        rows = until(rows, args.until)
    if not rows:
        cutoff = " au " + args.until if args.until else ""
        print("Aucun historique pour " + args.instrument + cutoff + " (" + str(file_for(args.instrument, directory))
              + ")", file=sys.stderr)
        return 1
    spec = instrument_spec(args.instrument, cfg)
    kind, note = _kind_of(spec, args.kind)
    decimals = spec["decimals"] if spec and isinstance(spec.get("decimals"), int) else 2
    segment = since_break(rows)
    summary = technical_summary(segment, kind, cfg, until=args.until)
    if args.until:
        print("Date de coupure : " + args.until + " (lignes postérieures ignorées)")
    for line in _show_lines(args.instrument, rows, segment, summary, kind, note, decimals):
        print(line)
    return 0


def main(argv=None):
    """``import`` a user CSV or ``show`` an instrument's history; returns the exit code."""
    args = _parser().parse_args(argv)
    try:
        cfg = load_config(args.config)
        directory = directory_from(cfg, args.dir)
        if args.command == "import":
            return _cmd_import(args, cfg, directory)
        return _cmd_show(args, cfg, directory)
    except ValueError as exc:
        print("Erreur : " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
