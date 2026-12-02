"""Economic calendar (with figures) and earnings to come, filtered by the ``[yahoo.calendar]`` section.

Point in time: what a release brings (its figure, the revision of the previous one) is taken out before anything
is archived when it comes at the cutoff or later, or that day at an unknown time. Yahoo's columns, checked
on real rows before and after their release (2 December 2026): « Last » is the previous figure as first published
and does not move, « Revised » is what it became (and not « revised from », as the name of the field says). An
absent consensus stays None.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import time, timedelta, timezone
from zoneinfo import ZoneInfo

from ..fmt import PARIS
from ..schema_v2 import find_advice
from . import documents
from .client import YahooError
from .documents import PUBLISHER, SITE, figure, stamp

COLLECTOR = "yahoo"
NEW_YORK = ZoneInfo("America/New_York")
ECONOMIC_URL, EARNINGS_URL = SITE + "/calendar/economic/", SITE + "/calendar/earnings/"
_FIGURES = ("actual", "expected", "last", "revised")
_ZERO_IS_ABSENT = ("indice", "milliers", "millions")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_TIMINGS = ("BMO", "AMC")                   # before the open, after the close; the rest gives no moment
_ECONOMIC = ("debut", "region", "periode", "actual", "expected", "last", "revised", "identifiant", "libelle",
             "evenement")
_EARNINGS = ("date", "moment", "symbole", "societe", "capitalisation_usd", "bpa_attendu", "titre")


@dataclass
class Outcome:
    """What the stage gives to the bundle."""
    calendar: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    notes: list = field(default_factory=list)


@dataclass(frozen=True)
class Indicator:
    """One line of the table of indicators."""
    ident: str
    region: str
    pattern: re.Pattern
    label: str
    unit: str
    decimals: int
    importance: str


# --- dates ----------------------------------------------------------------------------------

def window(asof, conf):
    """(first, last) days asked to Yahoo (ISO dates, UTC midnights)."""
    day = asof.astimezone(PARIS).date()
    return (day - timedelta(days=conf["days_back"])).isoformat(), (day + timedelta(days=conf["days_ahead"] + 1)).isoformat()


def next_sessions(asof, count):
    """The day of the cutoff (or the next weekday) and the following weekdays; holidays are not known."""
    out, day = [], asof.astimezone(PARIS).date()
    while len(out) < count:
        if day.weekday() < 5:
            out.append(day)
        day += timedelta(days=1)
    return out


def period_of(text, day):
    """« 2029-12 » or « 2029-Q4 » for « Dec » or « Q4 » published on ``day``; None when Yahoo gives no period."""
    quarter = re.fullmatch(r"Q([1-4])", text or "")
    if quarter:
        number = int(quarter.group(1))
        return str(day.year if 3 * number <= day.month + 1 else day.year - 1) + "-Q" + str(number)
    if text not in _MONTHS:
        return None
    month = _MONTHS.index(text) + 1
    return str(day.year if month <= day.month + 1 else day.year - 1) + "-{:02d}".format(month)


# --- economic events ------------------------------------------------------------------------

def indicators(conf):
    """Table of indicators of the configuration."""
    return [Indicator(ident, region, re.compile("(?:" + name + ")", re.IGNORECASE), label, unit, decimals, importance)
            for ident, region, name, label, unit, decimals, importance in conf["indicators"]]


def _indicator(row, table):
    name = " ".join((row["event"] or "").split()).rstrip("* ")
    return next((i for i in table if i.region == row["region"] and i.pattern.fullmatch(name)), None)


def _when(row):
    """(Paris day, aware time or None): Yahoo writes midnight UTC when it does not know the time."""
    if row["time"].astimezone(timezone.utc).time() == time():
        return row["time"].astimezone(timezone.utc).date(), None
    moment = row["time"].astimezone(PARIS)
    return moment.date(), moment


def _figures(row, indicator):
    """Figures of a row; a zero that Yahoo writes for « absent » is None."""
    hole = indicator is not None and indicator.unit in _ZERO_IS_ABSENT
    return {key: None if hole and row[key] == 0 else row[key] for key in _FIGURES}


def _known(row, asof):
    """The row without what was published from the cutoff on, and True when something was taken out."""
    day, moment = _when(row)
    late = moment >= asof if moment else day >= asof.astimezone(PARIS).date()
    if not late:
        return row, False
    return dict(row, actual=None, revised=None), row["actual"] is not None or row["revised"] is not None


def _cells(row, indicator, figures):
    day, moment = _when(row)
    return [moment.isoformat(timespec="seconds") if moment else day.isoformat(), row["region"], row["period"] or "",
            *(figure(figures[key]) for key in _FIGURES), indicator.ident if indicator else "",
            indicator.label if indicator else "", row["event"]]


def _previous(figures):
    """(previous as first published, what it became or None)."""
    last, revised = figures["last"], figures["revised"]
    return last, revised if last is not None and revised != last else None


def _economic(row, indicator, figures, zones):
    """Calendar entry of the bundle (without its proof)."""
    day, moment = _when(row)
    period = period_of(row["period"], day)
    previous, revised = _previous(figures)
    when = ({"start": moment.isoformat(timespec="seconds"), "time_verified": True} if moment
            else {"date": day.isoformat(), "time_verified": False})
    return {"kind": "economic", "title": documents.field(row["event"]), "label": indicator.label, "publisher": PUBLISHER,
            **when, "zone": zones[row["region"]], "region": row["region"], "importance": indicator.importance,
            "url": ECONOMIC_URL, "lang": "en",
            "event_id": "|".join(filter(None, (indicator.ident, period, day.isoformat()))),
            "period": period, "unit": indicator.unit, "decimals": indicator.decimals, "actual": figures["actual"],
            "expected": figures["expected"], "previous": previous, "revised": revised, "collector": COLLECTOR}


def _day_of(entry):
    return entry.get("date") or entry["start"][:10]


def _once(found):
    """One entry per event (flash and final of one month are two, by their titles); a date-only event Yahoo repeats
    every day until it happens keeps its first date."""
    out = {}
    for entry in sorted(found, key=_day_of):
        key = entry["region"], entry["title"], entry["period"] or _day_of(entry)
        known = out.get(key)
        if known is None:
            out[key] = entry
        elif "date" in known and "date" in entry and entry["date"] > known["date"]:
            known["date_end"] = entry["date"]
        elif "date" in known and "start" in entry:
            out[key] = entry
    return list(out.values())


def _economic_entries(rows, conf, archive, asof, now):
    """(entries, number of mapped rows with a consensus, number of mapped rows)."""
    table, zones = indicators(conf), conf["zones"]
    kept, removed = [], 0
    for row in sorted(rows, key=lambda r: (r["time"], r["region"] or "", r["event"] or "")):
        if row["region"] in zones and row["event"]:
            known, late = _known(row, asof)
            kept.append(known)
            removed += late
    mapped = [(row, _indicator(row, table)) for row in kept]
    figures = [_figures(row, indicator) for row, indicator in mapped]
    header = {"consulte": stamp(now), "arret": stamp(asof), "heures": "Europe/Paris (une date seule : heure inconnue)"}
    if removed:
        header["retirees"] = str(removed) + " publication(s) postérieure(s) à l'arrêt, sans leurs valeurs"
    text, lines = documents.table("calendrier economique", header, _ECONOMIC,
                                  [_cells(row, i, f) for (row, i), f in zip(mapped, figures)], free_last=True)
    sha = archive.put(text, url=ECONOMIC_URL, title="calendrier économique", retrieved_at=now)
    found = [_economic(row, i, f, zones) | {"document": sha, "extract": line}
             for (row, i), f, line in zip(mapped, figures, lines) if i is not None]
    return _once(found), sum(e["expected"] is not None for e in found), len(found)


def _collect_economic(cfg, client, archive, asof, now, out):
    conf = cfg["yahoo"]["calendar"]
    try:
        rows = client.events(*window(asof, conf), list(conf["zones"]))
    except YahooError as exc:
        out.errors.append("calendrier économique : " + str(exc))
        return
    usable = [row for row in rows if row["time"] is not None]
    found, expected, total = _economic_entries(usable, conf, archive, asof, now())
    out.calendar += found
    out.notes.append("calendrier économique : " + str(len(rows)) + " lignes, " + str(len(found)) + " indicateurs suivis")
    if total and not expected:
        out.notes.append("calendrier économique : consensus absent de toutes les lignes chez Yahoo")


# --- earnings ---------------------------------------------------------------------------------

def _largest(rows, conf, days):
    """Results of the next sessions, one per company, the largest companies first."""
    out, seen = [], set()
    for row in sorted(rows, key=lambda r: -(r["marketcap"] or 0)):
        if not row["ticker"] or row["start"] is None or row["start"].astimezone(NEW_YORK).date() not in days:
            continue
        name = (row["company"] or row["ticker"]).casefold()
        if name not in seen:
            seen.add(name)
            out.append(row)
    return out[:conf["earnings_max"]]


def _names(row):
    """(title, name) of a company; its ticker when the name reads like an advice (« Best Buy »)."""
    name = documents.field(row["company"] or row["ticker"])
    title = "Résultats : " + name + (" (" + row["ticker"] + ")" if name != row["ticker"] else "")
    return (title, name) if find_advice(title) is None else ("Résultats : " + row["ticker"], row["ticker"])


def _earning(row):
    title, name = _names(row)
    return {"kind": "earnings", "title": title, "publisher": PUBLISHER,
            "date": row["start"].astimezone(NEW_YORK).date().isoformat(), "time_verified": False, "zone": "États-Unis",
            "importance": "low", "url": EARNINGS_URL, "lang": "en", "ticker": row["ticker"], "name": name,
            "timing": row["timing"] if row["timing"] in _TIMINGS else None, "eps_estimate": row["eps_estimate"],
            "marketcap_usd": row["marketcap"], "collector": COLLECTOR}


def _collect_earnings(cfg, client, archive, asof, now, out):
    conf = cfg["yahoo"]["calendar"]
    days = next_sessions(asof, conf["earnings_sessions"])
    try:
        rows = client.earnings(days[0].isoformat(), (days[-1] + timedelta(days=1)).isoformat(),
                               conf["earnings_min_cap_usd"])
    except YahooError as exc:
        out.errors.append("publications de résultats : " + str(exc))
        return
    entries = [_earning(row) for row in _largest(rows, conf, set(days))]
    if not entries:
        return
    moment = now()
    cells = [[e["date"], e["timing"] or "", e["ticker"], e["name"], figure(e["marketcap_usd"]), figure(e["eps_estimate"]),
              e["title"]] for e in entries]
    text, lines = documents.table("publications de resultats", {"consulte": stamp(moment), "arret": stamp(asof)},
                                  _EARNINGS, cells)
    sha = archive.put(text, url=EARNINGS_URL, title="publications de résultats", retrieved_at=moment)
    out.calendar += [entry | {"document": sha, "extract": line} for entry, line in zip(entries, lines)]
    out.notes.append("publications de résultats : " + str(len(entries)) + " sociétés cotées aux États-Unis")


def collect(cfg, client, archive, asof, now):
    """Outcome of the calendar stage."""
    out = Outcome()
    _collect_economic(cfg, client, archive, asof, now, out)
    _collect_earnings(cfg, client, archive, asof, now, out)
    return out
