"""Members of the indices, from lists archived in the package (``data/constituents_*.csv``).

The lists come from Wikipedia (CC BY-SA 4.0), each with its page, revision and date of reading; they age and
are refreshed by ``wikipedia.main``. No network here.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from importlib import resources
from pathlib import Path

COLUMNS = ["ticker", "name", "sector"]


@dataclass(frozen=True)
class Member:
    ticker: str                             # symbol usable on Yahoo
    name: str
    sector: str                             # as written by the source


@dataclass(frozen=True)
class Constituents:
    index: str
    retrieved: date
    source: str
    licence: str
    members: tuple


def _text(file, directory):
    if directory:
        path = Path(directory) / file
    else:
        path = resources.files("market_intelligence").joinpath("data", file)
    if not path.is_file():
        raise ValueError("Liste de membres introuvable : " + file)
    return path.read_text(encoding="utf-8")


def _comments(lines):
    """{key: value} of the « # key;value » lines."""
    found = (line[1:].partition(";") for line in lines if line.startswith("#"))
    return {key.strip(): value.strip() for key, _sep, value in found}


def _members(lines, where):
    rows = [line.split(";") for line in lines if line.strip() and not line.startswith("#")]
    if len(rows) < 2 or rows[0] != COLUMNS:
        raise ValueError(where + " : liste vide ou colonnes inattendues")
    out, seen = [], set()
    for cells in rows[1:]:
        if len(cells) != len(COLUMNS) or not all(cells):
            raise ValueError(where + " : " + str(len(COLUMNS)) + " champs attendus (" + cells[0] + ")")
        if cells[0] in seen:
            raise ValueError(where + " : symbole en double (" + cells[0] + ")")
        seen.add(cells[0])
        out.append(Member(*cells))
    return tuple(out)


def load(file, directory=""):
    """The list of a file of the package, or of ``directory`` when given; ``ValueError`` (French) otherwise."""
    lines, where = _text(file, directory).splitlines(), "Liste " + file
    notes = _comments(lines)
    try:
        retrieved = date.fromisoformat(notes["consulte"])
    except (KeyError, ValueError) as exc:
        raise ValueError(where + " : date de lecture (consulte) absente ou invalide") from exc
    return Constituents(notes.get("index", ""), retrieved, notes.get("source", ""), notes.get("licence", ""),
                        _members(lines, where))


def members(cfg):
    """{index: {ticker: {"name", "sector"}}} for the quantitative engine, sectors in French when known."""
    conf, labels = cfg["yahoo"]["panels"], cfg["yahoo"].get("sector_labels", {})
    out = {}
    for index, entry in conf["indices"].items():
        found = load(entry["file"], conf.get("dir", ""))
        out[index] = {m.ticker: {"name": m.name, "sector": labels.get(m.sector, m.sector)} for m in found.members}
    return out
