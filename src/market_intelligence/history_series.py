"""One local history per (instrument, data type, contract month), beside the plain files of ``history``.

Files of an instrument:
- ``<CODE>.csv``: the plain file of ``history``, read and written as before. It keeps the series it already
  holds (the one of its last row), or the first daily series of a new instrument;
- ``<CODE>.<data type>.csv`` and ``<CODE>.<data type>.<AAAA-MM>.csv``: any other series. A price in session
  (``IN_SESSION``) and a futures contract always have their own file: the daily closes of an archived
  series never mix with the 8:00 snapshots of older editions, nor one contract with the next.

No file is moved or rewritten; the rules are those of ``history``: append-only, an existing value is kept and
the conflict reported (one line per series here). ``load`` reads one series, ``load_edition`` the series each
market of a snapshot shows. No network access.
"""
from __future__ import annotations

from pathlib import Path

from . import history
from .config import instrument_spec
from .fmt import _round
from .normalize_base import CLOSES_OF, CONTRACT_MONTH, IN_SESSION, edition_config, month_of
from .provenance import DATA_TYPES

_MEASURES = ("high", "low", "volume")
_MANY = 2                                              # above it, the conflicts of a series make one line


# --- names and files --------------------------------------------------------------------

def name(code, data_type, contract=None):
    """Name of a series, accepted as a code by ``history``: « EUR/USD.spot », « WTI.future_last.2027-01 »."""
    if data_type not in DATA_TYPES or not (contract is None or CONTRACT_MONTH.fullmatch(contract)):
        raise ValueError("Série inconnue : " + str(code) + " " + str(data_type) + " " + str(contract))
    return code + "." + data_type + ("." + contract if contract else "")


def keys(code, directory):
    """[(data type, contract month or None)] of the series of ``code`` that have their own file."""
    stem, out = history.file_for(code, directory).stem, []
    for path in sorted(Path(directory).glob(stem + ".*.csv")):
        data_type, _, contract = path.stem[len(stem) + 1:].partition(".")
        if data_type in DATA_TYPES and (not contract or CONTRACT_MONTH.fullmatch(contract)):
            out.append((data_type, contract or None))
    return out


def _key(row):
    return row.get("data_type"), row.get("contract") or None


# --- reading ------------------------------------------------------------------------------

def load(code, data_type, directory, contract=None):
    """Rows of one series, by date: its own file, completed by the plain rows of the same series on other dates.

    The plain rows of a type in session (8:00 snapshots) only serve when the series has no file of its own."""
    data_type = CLOSES_OF.get(data_type, data_type)
    own = history.load(name(code, data_type, contract), directory)
    dates = {row["date"] for row in own}
    mixed = data_type in IN_SESSION and own
    plain = [] if mixed else [row for row in history.load(code, directory)
                              if _key(row) == (data_type, contract or None) and row["date"] not in dates]
    return history._mark_breaks(sorted(own + plain, key=lambda row: row["date"]))


def load_all(code, directory):
    """Every row known for ``code``, each series once: what ``normalize`` selects its series from."""
    own = keys(code, directory)
    rows = [row for row in history.load(code, directory) if _key(row) not in own]
    for data_type, contract in own:
        rows += load(code, data_type, directory, contract)
    return sorted(rows, key=lambda row: (row["date"], str(row["data_type"]), str(row["contract"])))


def _read(code, read, unreadable):
    """Rows given by ``read``; with a list ``unreadable``, a broken file is named there and gives no row."""
    try:
        return read()
    except ValueError as exc:
        if unreadable is None:
            raise
        unreadable.append(code + " (" + str(exc) + ")")
        return []


def load_codes(codes, directory, unreadable=None):
    """{code: ``load_all``} of the instruments that have a history."""
    rows = {code: _read(code, lambda: load_all(code, directory), unreadable) for code in codes}
    return {code: found for code, found in rows.items() if found}


def latest(code, directory):
    """Rows of the series known up to the latest date (the longest one on a tie); [] without any."""
    found = [load(code, data_type, directory, contract) for data_type, contract in keys(code, directory)]
    found.append(history.load(code, directory))
    return max((rows for rows in found if rows), key=lambda rows: (rows[-1]["date"], len(rows)), default=[])


def _since_04(snapshot):
    parts = str(snapshot.get("schema_version") or "").split(".")
    return all(part.isdigit() for part in parts) and tuple(int(part) for part in parts) >= (0, 4)


def _shown(item, directory):
    """Rows of the series a market of a 0.4 snapshot shows; the latest series when it has no value."""
    if item.get("value") is None:
        return latest(item["instrument"], directory)
    if item.get("data_type") not in DATA_TYPES:              # read before the validation, which says why
        return []
    return load(item["instrument"], item["data_type"], directory, month_of(item.get("contract")))


def load_edition(snapshot, directory, cfg, unreadable=None):
    """{code: rows} of the configured markets of a snapshot that have a history; None without the folder.

    From 0.4 on, each market reads the series it shows (data type and contract); older editions read the
    plain files, as before."""
    if not Path(directory).is_dir():
        return None
    cfg, typed, out = edition_config(cfg), _since_04(snapshot), {}
    for block in ("markets", "markets_ext"):
        for item in snapshot.get(block) if isinstance(snapshot.get(block), list) else []:
            code = item.get("instrument") if isinstance(item, dict) else None
            if isinstance(code, str) and instrument_spec(code, cfg):
                out[code] = _read(code, lambda: _shown(item, directory) if typed else history.load(code, directory),
                                  unreadable)
    return {code: rows for code, rows in out.items() if rows}


# --- writing --------------------------------------------------------------------------------

def _target(code, key, directory, typed):
    """Code under which ``history`` stores a series: its own name, or the instrument (plain file)."""
    if key[0] is None:
        return code
    own = name(code, *key)
    if typed or key[0] in IN_SESSION or history.file_for(own, directory).is_file():
        return own
    stored = [row for row in history.load(code, directory) if row.get("data_type")]
    return code if not stored or _key(stored[-1]) == key else own


def _prepared(row, old, decimals):
    """(row to merge, number of measures the source revised): a close that shows the same figure is the stored
    close, and a stored high, low or volume is never compared again."""
    row, revised = dict(row), 0
    if decimals is not None and _round(old["close"], decimals) == _round(row["close"], decimals):
        row["close"] = old["close"]
    for key in _MEASURES:
        if old.get(key) is not None:
            revised += row.get(key) is not None and float(row[key]) != old[key]
            row[key] = None
    return row, revised


def _conflict_lines(target, conflicts, revised):
    lines = list(conflicts)
    if len(conflicts) > _MANY:
        lines = [target + " : " + str(len(conflicts)) + " valeurs de la série différentes de l'historique, valeurs "
                 "existantes conservées ; dernière : " + conflicts[-1]]
    if revised:
        lines.append(target + " : " + str(revised) + " plus haut, plus bas ou volume révisé(s) par la source, valeurs "
                     "existantes conservées")
    return lines


def _append(target, rows, directory, decimals):
    stored, revised, prepared = {row["date"]: row for row in history.load(target, directory)}, 0, []
    for row in rows:
        old = stored.get(row.get("date"))
        if old is not None and isinstance(row.get("close"), (int, float)):
            row, count = _prepared(row, old, decimals)
            revised += count
        prepared.append(row)
    out = history.append_rows(target, prepared, directory)
    return out | {"conflicts": _conflict_lines(target, out["conflicts"], revised)}


def append(code, rows, directory, typed=False, decimals=None):
    """Merge collected rows (``history.COLUMNS``) of one or several series of ``code``, each in its own place.

    ``typed``: own file even when the plain one could hold the series. ``decimals``: displayed decimals of the
    instrument; two closes that show the same figure are the same. Every row is checked before anything is
    written. Returns the dict of ``history.append_rows``."""
    groups = {}
    for row in rows:
        history.check_row(code, row)
        groups.setdefault(_key(row), []).append(row)
    total = {"added": 0, "skipped": 0, "enriched": 0, "conflicts": [], "new_break": False}
    targets = {key: _target(code, key, directory, typed) for key in groups}
    for key, members in groups.items():
        out = _append(targets[key], members, directory, decimals)
        for field in ("added", "skipped", "enriched"):
            total[field] += out[field]
        total["conflicts"] += out["conflicts"]
        total["new_break"] = total["new_break"] or out["new_break"]
    return total


def append_edition(incoming, directory, result):
    """Record the checked observations of an automated edition (``history.append_from_report``): a daily value
    follows its series; a price in session is left out, the closes come from the archived series."""
    in_session = []
    for code, rows in incoming.items():
        daily = [row for row in rows if row["data_type"] not in IN_SESSION]
        if len(daily) < len(rows):
            in_session.append(code)
        out = append(code, daily, directory)
        for field in ("added", "skipped", "enriched"):
            result[field] += out[field]
        result["conflicts"] += out["conflicts"]
        result["breaks"] += [code] if out["new_break"] else []
    if in_session:
        result["excluded"].append("Cours en séance non enregistrés (l'historique garde les clôtures des séries "
                                  "archivées) : " + ", ".join(in_session))
    return result
