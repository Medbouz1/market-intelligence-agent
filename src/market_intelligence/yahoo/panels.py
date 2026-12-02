"""Panels of index members: closes and volumes of every member, with the coverage they give to the breadth.

Each member is read once, whatever the number of indices it belongs to. A member in another currency or without
the last session of its index is not covered; under the configured share of members the breadth of the index is
marked partial. Closes are adjusted for splits, not for dividends.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import timedelta

from ..fmt import PARIS
from ..schema_v2 import find_advice
from . import constituents, documents, guards
from .client import YahooError
from .documents import french_day, quote_url, stamp
from .sessions import completed
from .specs import sessions

COLLECTOR = "yahoo"
FIELDS = {"close": "clôtures", "volume": "volumes"}
_SHOWN = 8                                  # members named in a note
_WORD = re.compile(r"[a-z0-9]+")
_COMMON = {"the", "inc", "incorporated", "corp", "corporation", "company", "companies", "co", "plc", "ltd", "limited",
           "group", "groupe", "holdings", "holding", "sa", "se", "ag", "nv", "spa", "class", "a", "b", "c", "and", "of",
           "de", "n", "v", "s", "international"}


@dataclass
class Outcome:
    """What the stage gives to the bundle."""
    series: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    notes: list = field(default_factory=list)


@dataclass
class _Panel:
    """Members of one index: rows of those that can be used, reason of the others."""
    index: str
    conf: dict
    listing: object
    session: object
    rows: dict = field(default_factory=dict)
    reasons: dict = field(default_factory=dict)
    renamed: list = field(default_factory=list)
    retrieved: object = None


# --- names --------------------------------------------------------------------------------

def _words(name):
    text = unicodedata.normalize("NFKD", name or "")
    plain = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return set(_WORD.findall(plain)) - _COMMON


def same_company(expected, names):
    """True when a name Yahoo gives shares a significant word with the expected one."""
    wanted = _words(expected)
    return any(wanted & _words(name) for name in names if name)


# --- one index ------------------------------------------------------------------------------

def _add_member(panel, member, quote, asof, first):
    """Completed sessions of a member, or the reason why it is left out."""
    if isinstance(quote, YahooError):
        panel.reasons[member.ticker] = "introuvable" if quote.status == "not_found" else str(quote)
        return
    if quote.currency != panel.conf["currency"]:
        panel.reasons[member.ticker] = "devise inattendue : " + str(quote.currency)
        return
    rows, _notes = guards.clean(quote.bars)
    kept, _left = completed(rows, panel.session, asof, quote.retrieved_at, quote.market_time)
    kept = [row for row in kept if row["date"] >= first]
    if not kept:
        panel.reasons[member.ticker] = "aucune séance terminée"
        return
    panel.rows[member.ticker] = kept
    panel.retrieved = max(quote.retrieved_at, panel.retrieved or quote.retrieved_at)
    if not same_company(member.name, (quote.short_name, quote.long_name)):
        panel.renamed.append(member.ticker + " (" + str(quote.short_name or quote.long_name) + ")")


def _reference_day(panel):
    """Last session of the panel: the date most members end on."""
    ends = Counter(rows[-1]["date"] for rows in panel.rows.values())
    return max(ends, key=lambda day: (ends[day], day))


def _coverage(panel, day, minimum, asof):
    members, read = [m.ticker for m in panel.listing.members], panel.listing.retrieved
    covered = [t for t in members if any(row["date"] == day for row in panel.rows.get(t, [])[-3:])]
    missing = [t for t in members if t not in set(covered)]
    pct = round(100 * len(covered) / len(members), 1)
    return {"date": day, "members": len(members), "covered": len(covered), "pct": pct, "partial": pct < minimum,
            "missing": missing, "list_date": read.isoformat(),
            "list_note": "liste des membres lue le " + read.strftime("%d/%m/%Y") + ", après l'heure d'arrêt"
            if read > asof.astimezone(PARIS).date() else None}


def _header(panel, coverage, name, asof):
    listing = panel.listing
    source = (listing.source + ", consultée le " + listing.retrieved.strftime("%d/%m/%Y") + ", "
              + listing.licence.split(" (")[0])
    return {"indice": panel.index, "champ": name, "devise": panel.conf["currency"], "fuseau": panel.session.tz,
            "cloture": panel.session.close, "consulte": stamp(panel.retrieved), "arret": stamp(asof),
            "membres": coverage["members"], "couverts": coverage["covered"], "liste": source}


def _entry(panel, name, coverage, sha):
    return {"instrument": None, "ticker": panel.conf["ticker"], "name": panel.index + ", " + FIELDS[name] + " des membres",
            "role": "panel", "kind": "panel", "field": name, "unit": "", "currency": panel.conf["currency"],
            "data_type": "close", "tz": panel.session.tz, "close_time": panel.session.close, "contract": None,
            "sector": None, "index": panel.index, "document": sha, "collector": COLLECTOR, "coverage": coverage}


def _archive(panel, name, coverage, archive, asof):
    values = {ticker: {row["date"]: row[name] for row in rows if row[name] is not None}
              for ticker, rows in panel.rows.items()}
    text = documents.panel(values, _header(panel, coverage, name, asof))
    return archive.put(text, url=quote_url(panel.conf["ticker"], "components"),
                       title=panel.index + ", " + FIELDS[name] + " des membres", retrieved_at=panel.retrieved,
                       published_at=panel.session.known_at(coverage["date"]))


# --- notes ------------------------------------------------------------------------------------

def _named(texts):
    return ", ".join(texts[:_SHOWN]) + (" et " + str(len(texts) - _SHOWN) + " autre(s)" if len(texts) > _SHOWN else "")


def _report_coverage(panel, coverage, out):
    if coverage["list_note"]:
        out.notes.append(panel.index + " : " + coverage["list_note"])
    if not coverage["missing"]:
        return
    late = "sans la séance du " + french_day(coverage["date"])
    missing = _named([t + " (" + panel.reasons.get(t, late) + ")" for t in coverage["missing"]])
    if coverage["partial"]:
        out.errors.append(panel.index + " : largeur partielle (" + str(coverage["covered"]) + " membres sur "
                          + str(coverage["members"]) + ", " + str(coverage["pct"]).replace(".", ",") + " %) : " + missing)
    else:
        out.notes.append(panel.index + " : " + str(len(coverage["missing"])) + " membre(s) sans donnée : " + missing)


def _report_moves(panel, day, limit, out):
    found = []
    for ticker, rows in panel.rows.items():
        moves = guards.large_moves(rows[-2:], limit)
        if moves and moves[0][0] == day:
            found.append(ticker + " (" + "{:+.2f}".format(moves[0][1]).replace(".", ",") + " %)")
    if found:
        out.notes.append(panel.index + " : variation(s) de plus de " + "{:g}".format(limit) + " % le " + french_day(day)
                         + ", à vérifier : " + _named(found))


def _report_list(panel, asof, limit, out):
    age = (asof.astimezone(PARIS).date() - panel.listing.retrieved).days
    if age > limit:
        out.notes.append(panel.index + " : liste des membres du " + panel.listing.retrieved.strftime("%d/%m/%Y")
                         + ", plus de " + str(limit) + " jours")
    if panel.renamed:
        out.notes.append(panel.index + " : noms à vérifier : " + _named(panel.renamed))


# --- the stage ----------------------------------------------------------------------------------

def _open(cfg, out):
    """Panels of the configuration whose list can be read."""
    conf, known, found = cfg["yahoo"]["panels"], sessions(cfg["yahoo"]), []
    for index, entry in conf["indices"].items():
        try:
            found.append(_Panel(index, entry, constituents.load(entry["file"], conf.get("dir", "")),
                                known[entry["session"]]))
        except (ValueError, KeyError) as exc:
            out.errors.append(index + " : " + str(exc))
    return found


def _quotes(opened, client, period):
    """{ticker: quote or YahooError}, each member asked once."""
    tickers = list(dict.fromkeys(m.ticker for panel in opened for m in panel.listing.members))
    return dict(zip(tickers, client.map(lambda t: client.history(t, period=period, interval="1d"), tickers)))


def _close_panel(panel, cfg, archive, asof, out):
    conf = cfg["yahoo"]["panels"]
    if not panel.rows:
        out.errors.append(panel.index + " : aucun membre lu (" + _named(
            [t + " : " + reason for t, reason in panel.reasons.items()]) + ")")
        return
    coverage = _coverage(panel, _reference_day(panel), conf["min_coverage_pct"], asof)
    for name in FIELDS:
        out.series.append(_entry(panel, name, coverage, _archive(panel, name, coverage, archive, asof)))
    _report_coverage(panel, coverage, out)
    _report_moves(panel, coverage["date"], cfg["yahoo"]["max_move"]["stock"], out)
    _report_list(panel, asof, conf["max_list_age_days"], out)


def collect(cfg, client, archive, asof, now):
    """Outcome of the panels stage; ``now`` is part of the common signature of the stages."""
    out = Outcome()
    opened = _open(cfg, out)
    quotes = _quotes(opened, client, cfg["yahoo"]["history_period"])
    first = (asof - timedelta(days=cfg["yahoo"]["panels"]["history_days"])).date().isoformat()
    for panel in opened:
        for member in panel.listing.members:
            _add_member(panel, member, quotes[member.ticker], asof, first)
        _close_panel(panel, cfg, archive, asof, out)
    out.notes = ["détail retiré (formulation interdite)" if find_advice(text) else text for text in out.notes]
    out.errors = ["détail retiré (formulation interdite)" if find_advice(text) else text for text in out.errors]
    return out
