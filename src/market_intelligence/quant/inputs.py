"""What the quantitative engine reads: price series, local history and market items, all known at the cutoff.

Point in time: a session counts only once its close (its date at ``close_time`` in its zone) is not after
``edition.asof``, whatever the loader returns; without a usable close time, sessions count up to the eve of
the edition in Paris. A figure that cannot be founded raises ``Missing``, with the French reason shown to the
reader. Archived documents are read through the injected loaders; nothing here opens a connection.
"""
from __future__ import annotations

import calendar
import math
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from ..config import instrument_spec
from ..crossasset import all_markets
from ..engine import parse_time
from ..fmt import PARIS
from ..horizons import contract_month, last_day, observed_day, series as one_series
from ..normalize_base import (
    edition_config, french_date, is_finite, item_late, published_late, safe_text, source_entry, source_id,
    vintage_key,
)
from ..provenance import CONTRACT_TYPES, agrees
from ..technicals import MAX_GAP_DAYS
from .jumps import last_jump

NO_SERIES = "série absente de la collecte"
NO_SESSION = "aucune séance connue à l'heure d'arrêt"
# Types whose observation is a finished value; a spot or a last price of a future is not a close.
COMPLETED = frozenset({"close", "settlement", "fixing", "reference_rate", "yield_curve", "bond_yield"})
DAILY_CLOSE = {"future_last": "settlement", "spot": "close"}    # type of a daily close, by type of the series
ETF_ROLES = ("sector_us", "sector_eu", "style")
TICKER_SPEC = {"kind": "price", "unit": "", "change_unit": "%", "decimals": 2}
MAX_AGE = 3                         # [instruments.staleness] default_business_days
_SHOWN = 6                          # names listed in a note
_ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")


class Missing(ValueError):
    """Why a figure cannot be computed (French text)."""


# --- dates and changes ----------------------------------------------------------------

def french_dates(text):
    """The text with its ISO dates written JJ/MM/AAAA."""
    return _ISO_DATE.sub(r"\3/\2/\1", text)


def grouped(reasons, labels):
    """« 5 séances, 1 an : historique insuffisant ; … » in the order of ``labels`` ({key: label}); the text alone
    when it holds for every key; None without reasons."""
    if not reasons:
        return None
    by_text = {}
    for key in (k for k in labels if k in reasons):
        by_text.setdefault(reasons[key], []).append(labels[key])
    if len(by_text) == 1 and len(reasons) == len(labels):
        return next(iter(by_text))
    return " ; ".join(", ".join(names) + " : " + text for text, names in by_text.items())


def listed(names):
    """« A, B, C et 4 autres »."""
    head, rest = ", ".join(names[:_SHOWN]), len(names) - _SHOWN
    return head if rest <= 0 else head + " et " + str(rest) + (" autres" if rest > 1 else " autre")


def by_reason(absent):
    """« A, C : série absente ; B : série trop ancienne » of {name: reason}; None when nothing is missing."""
    names = {}
    for name, reason in absent.items():
        names.setdefault(reason, []).append(name)
    return " ; ".join(listed(found) + " : " + reason for reason, found in names.items()) or None


def _clock(entry):
    """(zone, closing time) of a series entry, or None when it does not give them."""
    try:
        return ZoneInfo(entry["tz"]), time.fromisoformat(entry["close_time"])
    except (KeyError, TypeError, ValueError, OSError):        # ZoneInfoNotFoundError is a KeyError
        return None


def session_close(entry, day):
    """Aware time of the close of the session ``day`` (ISO date), or None without a close time."""
    clock = _clock(entry)
    return datetime.combine(date.fromisoformat(day), clock[1], clock[0]) if clock else None


def last_session(entry, cutoff):
    """Last session (ISO date) whose close is known at the cutoff; the Paris eve without a close time."""
    clock = _clock(entry)
    if clock is None:
        return (cutoff.astimezone(PARIS).date() - timedelta(days=1)).isoformat()
    day = cutoff.astimezone(clock[0]).date()
    if datetime.combine(day, clock[1], clock[0]) > cutoff:
        day -= timedelta(days=1)
    return day.isoformat()


def months_before(day, months):
    """Same day ``months`` calendar months earlier, clamped to the end of a shorter month."""
    year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def business_age(day, today):
    """Weekdays after the ISO date ``day`` up to ``today`` included."""
    span = (today - date.fromisoformat(day)).days
    return sum(1 for n in range(span) if (today - timedelta(days=n)).weekday() < 5)


def gap_days(before, after):
    """Calendar days between two ISO dates."""
    return (date.fromisoformat(after) - date.fromisoformat(before)).days


def since_gap(rows):
    """Rows after the last gap longer than MAX_GAP_DAYS."""
    for i in range(len(rows) - 1, 0, -1):
        if gap_days(rows[i - 1]["date"], rows[i]["date"]) > MAX_GAP_DAYS:
            return rows[i:]
    return rows


def exact_change(before, after, spec):
    """Change in the ``change_unit`` of the instrument, exact on decimals and not rounded (rendering rounds);
    None for a return on a price <= 0."""
    a, b, unit = Decimal(str(before)), Decimal(str(after)), spec["change_unit"]
    if unit == "%":
        if a <= 0:
            return None
        raw = (b / a - 1) * 100
    else:
        raw = (b - a) * (100 if unit == "pb" and spec.get("unit") == "%" else 1)
    return float(raw) + 0.0                     # + 0.0 turns -0.0 into 0.0


# --- rows of the documents ---------------------------------------------------------------

def _iso(day):
    if isinstance(day, datetime):
        day = day.date()
    text = day.isoformat() if isinstance(day, date) else str(day)[:10]
    return date.fromisoformat(text).isoformat()


def _bar(raw, day):
    """A clean bar; a high and a low that contradict the close are set aside."""
    out = {"date": day} | {key: float(raw[key]) if is_finite(raw.get(key)) else None
                           for key in ("open", "high", "low", "close", "volume")}
    if out["high"] is None or out["low"] is None or not out["low"] <= out["close"] <= out["high"]:
        out["high"] = out["low"] = None
    return out


def _clean_rows(rows, last):
    """Bars with a close, dated on or before ``last``, ascending; two closes for one date are refused."""
    out = {}
    for raw in rows:
        day = _iso(raw["date"])
        if day > last or not is_finite(raw.get("close")):
            continue
        bar = _bar(raw, day)
        if day in out and out[day]["close"] != bar["close"]:
            raise Missing(french_date(day) + " : deux clôtures différentes dans le document")
        out[day] = bar
    if not out:
        raise Missing(NO_SESSION)
    return [out[day] for day in sorted(out)]


def _clean_points(points, last, dates):
    """(dates, values) of the panel points known at the cutoff; ``dates`` caches the ISO form of each date.
    A line that gives two values for one date is emptied: none of them can be trusted."""
    kept = []
    for raw, value in points:
        day = dates.get(raw)
        if day is None:
            day = dates[raw] = _iso(raw)
        if day <= last and value is not None and math.isfinite(value):
            kept.append((day, value))
    kept.sort()
    days = [day for day, _value in kept]
    if len(set(days)) != len(days):
        return [], []
    return days, [value for _day, value in kept]


# --- completed sessions of an instrument ------------------------------------------------------

@dataclass(frozen=True)
class Track:
    """Completed sessions of one instrument: one data type, one unit, one contract, ascending."""
    code: str
    label: str
    spec: dict                       # kind, unit, change_unit, decimals
    rows: list
    source_ids: tuple
    asof: str                        # close of the last session: ISO time, or its date when the time is unknown
    data_type: str | None = None
    contract: str | None = None
    note: str | None = None
    entry: dict | None = None        # series of the bundle it comes from; None for the local history
    clock: object = None             # (zone, closing time)

    @property
    def dates(self):
        return [row["date"] for row in self.rows]

    @property
    def closes(self):
        return [row["close"] for row in self.rows]

    def close_at(self, day):
        """Aware time of the close of the session ``day``, or None when unknown."""
        return datetime.combine(date.fromisoformat(day), self.clock[1], self.clock[0]) if self.clock else None


class Inputs:
    """Everything the sub-blocks read, and the sources they cite."""

    def __init__(self, bundle, snapshot, cfg, *, store, history, load_ohlcv, load_panel, members):
        self.bundle, self.snapshot, self.cfg, self.store = bundle, snapshot, edition_config(cfg), store
        self.settings = cfg["quant"]
        self.cutoff = parse_time(snapshot["edition"]["asof"])
        self.day = self.cutoff.astimezone(PARIS).date()
        self.items = all_markets(snapshot)
        self.history, self.members = history or {}, members or {}
        self.documents = {doc["sha256"]: doc for doc in bundle.get("documents") or []}
        self.series = [e for e in bundle.get("series") or [] if isinstance(e, dict)]
        self._loaders = {"ohlcv": load_ohlcv, "panel": load_panel}
        self._sources = {item["id"]: item for item in snapshot.get("sources") or []}
        self._read, self._tracks, self._cited, self._observations = {}, {}, {}, None
        self.boards = {}                             # index -> board or Missing (``panels``)
        self.members_issue = None                    # why names and sectors are not known

    def spec(self, code):
        return instrument_spec(code, self.cfg)

    def valued(self, code):
        """The market item of the snapshot when it has a value, else None."""
        item = self.items.get(code)
        return item if item is not None and item.get("value") is not None and item.get("asof") else None

    # --- documents -----------------------------------------------------------------------

    def document(self, entry):
        """Bundle document of a series, public at the cutoff."""
        found = self.documents.get(entry.get("document"))
        if found is None:
            raise Missing("document absent du bundle (" + _name(entry) + ")")
        if published_late(found, self.cutoff):
            raise Missing("document publié après l'heure d'arrêt (" + _name(entry) + ")")
        return found

    def _once(self, entry, read):
        key = id(entry)
        if key not in self._read:
            try:
                self._read[key] = read(entry)
            except Missing as exc:
                self._read[key] = exc
        if isinstance(self._read[key], Missing):
            raise Missing(str(self._read[key]))
        return self._read[key]

    def _load(self, entry, clean):
        self.document(entry)
        try:
            raw = self._loaders[entry["kind"]](entry, self.store, until=self.cutoff)
            return clean(raw, last_session(entry, self.cutoff))
        except Missing:
            raise
        except Exception as exc:         # a broken document must not stop the edition: the reason is published
            raise Missing("série " + _name(entry) + " illisible : "
                          + safe_text(str(exc) or type(exc).__name__)) from exc

    def ohlcv(self, entry):
        """Clean bars of an ``ohlcv`` series, completed and known at the cutoff; a future needs its contract."""
        if entry.get("data_type") in CONTRACT_TYPES and not contract_month(entry):
            raise Missing("contrats successifs sans échéance : aucune variation à travers un changement de contrat")
        return self._once(entry, lambda e: self._load(e, _clean_rows))

    def panel(self, entry):
        """{ticker: (dates, values)} of a ``panel`` series, completed and known at the cutoff."""
        def clean(data, last):
            dates = {}
            return {ticker: _clean_points(points, last, dates) for ticker, points in data.items()}
        return self._once(entry, lambda e: self._load(e, clean))

    # --- citations -----------------------------------------------------------------------

    def cite(self, entry, day=None):
        """Snapshot source id of the document of an entry; ``day``: the session of the series that founds a
        figure, which dates an undated document (None for a calendar, whose dates are those of the events)."""
        found = self.document(entry)
        sid = source_id(found)
        known = self._sources.get(sid)
        if known is not None:
            if known.get("document") not in (None, found["sha256"]):
                raise Missing("deux documents ont le même identifiant de source : " + sid)
            return sid
        source, days = self._cited.setdefault(sid, (source_entry(found), []))
        if source["document"] != found["sha256"]:
            raise Missing("deux documents ont le même identifiant de source : " + sid)
        if day is not None:
            close = session_close(entry, day)
            days.append(close.astimezone(PARIS).date().isoformat() if close else day)
        return sid

    def new_sources(self):
        """Sources to add to the snapshot, in the order of their first citation. A document without a
        publication date takes the Paris day of the last session it founds (precision ``date``)."""
        out = []
        for source, days in self._cited.values():
            dated = source["published_precision"] != "unknown" or not days
            out.append(source if dated else source | {"published_at": max(days), "published_precision": "date"})
        return out

    def use(self, track, day=None):
        """Source ids of a track that founds a figure (its last session, or ``day``)."""
        if track.entry is not None:
            self.cite(track.entry, day or track.rows[-1]["date"])
        return list(track.source_ids)

    # --- tracks --------------------------------------------------------------------------

    def entries(self, code):
        """``ohlcv`` series of an instrument or a ticker, the one of the displayed type and contract first."""
        found = [e for e in self.series if e.get("kind") == "ohlcv" and code in (e.get("instrument"), e.get("ticker"))]
        item = self.valued(code)
        return sorted(found, key=lambda e: item is None or not same_series(e, item))

    def track(self, code):
        """Completed sessions of an instrument or a ticker; ``Missing`` with the reason otherwise."""
        if code not in self._tracks:
            try:
                self._tracks[code] = self._track(code)
            except Missing as exc:
                self._tracks[code] = exc
        if isinstance(self._tracks[code], Missing):
            raise Missing(str(self._tracks[code]))
        return self._tracks[code]

    def _track(self, code):
        reasons = []
        for entry in self.entries(code):
            try:
                return self._series_track(code, entry)
            except Missing as exc:
                reasons.append(str(exc))
        try:
            return self._history_track(code)
        except Missing as exc:
            raise Missing(reasons[0] if reasons else str(exc)) from None

    def _series_track(self, code, entry):
        rows, note, contract = self.ohlcv(entry), None, contract_month(entry)
        if entry.get("role") in ETF_ROLES:
            start = last_jump([row["close"] for row in rows], self.settings["jumps"])
            if start:
                note = ("saut de cours suspect le " + french_date(rows[start]["date"])
                        + " : série reprise à cette date")
                rows = rows[start:]
        self.check_fresh(rows[-1]["date"], code, entry.get("data_type"))
        spec = self.spec(code)
        close = session_close(entry, rows[-1]["date"])
        return Track(code, spec["label"] if spec else entry.get("name") or code, spec or TICKER_SPEC, rows,
                     (source_id(self.document(entry)),), close.isoformat() if close else rows[-1]["date"],
                     entry.get("data_type"), contract, note, entry, _clock(entry))

    def max_age(self, code=None, data_type=None):
        """Largest age of a last session, in business days (``[instruments.staleness]``)."""
        conf = self.cfg["instruments"].get("staleness", {})
        default = conf.get("default_business_days", MAX_AGE)
        return conf.get("instrument", {}).get(code, conf.get("data_type", {}).get(data_type, default))

    def check_fresh(self, day, code=None, data_type=None):
        """``Missing`` when the last session is too old for the edition."""
        if business_age(day, self.day) > self.max_age(code, data_type):
            raise Missing("dernière séance trop ancienne (" + french_date(day) + ")")

    def _history_track(self, code):
        spec, item = self.spec(code), self.items.get(code)
        if spec is None:
            raise Missing(NO_SERIES)
        rows, data_type, contract = self._history_rows(code, spec, item)
        if not rows:
            raise Missing((item or {}).get("notes") or NO_SERIES)
        self.check_fresh(rows[-1]["date"], code, data_type)
        valued = self.valued(code)
        moment = parse_time(valued["asof"]) if valued else None
        closed = valued is not None and rows[-1]["date"] == moment.date().isoformat()
        return Track(code, spec["label"], spec, rows, (valued["source_id"],) if valued else (),
                     valued["asof"] if closed else rows[-1]["date"], data_type, contract,
                     clock=(moment.tzinfo, moment.time()) if closed else None)

    def _history_rows(self, code, spec, item):
        """(rows, data type, contract): those of the observation and up to it, or the last known ones."""
        if self.valued(code):
            data_type, contract = item.get("data_type"), contract_month(item)
            day = observed_day(item["asof"]).isoformat()
            rows = self.earlier_rows(code, spec, data_type, contract, day)
            if data_type in COMPLETED:
                rows = rows + [_stored(day, item["value"])]
            return rows, data_type, contract
        until = last_day(self.cutoff).isoformat()
        known = sorted((r for r in self.history.get(code) or [] if r["date"] <= until), key=lambda r: r["date"])
        if not known:
            return [], None, None
        data_type, contract = known[-1].get("data_type"), known[-1].get("contract")
        kept = one_series(known, data_type, spec["unit"], contract)
        return [_stored(r["date"], r["close"], r) for r in kept], data_type, contract

    def earlier_rows(self, code, spec, data_type, contract, before):
        """Rows of one type, unit and contract dated before ``before``: local history, then the observations
        of the bundle (which win a tie)."""
        kept = one_series(self.history.get(code), data_type, spec["unit"], contract, before=before)
        merged = {r["date"]: _stored(r["date"], r["close"], r) for r in kept}
        merged |= {day: _stored(day, value)
                   for day, value in self._observed(code, spec, data_type, contract, before).items()}
        return [merged[day] for day in sorted(merged)]

    def _observed(self, code, spec, data_type, contract, before):
        """{day: value} of the usable observations of the bundle; a contradicted day is left out."""
        days = {}
        for day, n, obs, document in self._usable().get(code, []):
            if day < before and (obs.get("data_type"), obs.get("unit") or "", contract_month(obs)) == (
                    data_type, spec["unit"] or "", contract):
                days.setdefault(day, []).append((n, obs, document))
        chosen = {day: _chosen(found, spec["unit"], self.cfg) for day, found in days.items()}
        return {day: value for day, value in chosen.items() if value is not None}

    def _usable(self):
        """{instrument: [(day, rank, observation, document)]} of the observations known at the cutoff, read once."""
        if self._observations is None:
            self._observations, late = {}, {}
            for n, obs in enumerate(self.bundle.get("observations") or []):
                document = self.documents.get(obs.get("document"))
                if (document is None or not is_finite(obs.get("value")) or obs.get("asof_precision") == "estimated"
                        or item_late(obs, self.cutoff)):
                    continue
                sha = document["sha256"]
                if sha not in late:
                    late[sha] = published_late(document, self.cutoff)
                if not late[sha]:
                    day = observed_day(obs["observed_at"]).isoformat()
                    self._observations.setdefault(obs.get("instrument"), []).append((day, n, obs, document))
        return self._observations


def _name(entry):
    return str(entry.get("ticker") or entry.get("index") or entry.get("name"))


def _stored(day, close, row=None):
    out = {"date": day, "open": None, "high": None, "low": None, "close": float(close), "volume": None}
    return out | {key: row.get(key) for key in ("high", "low", "volume")} if row else out


def same_series(entry, item):
    """True when a market item belongs to a series: same contract month, and its type or that of its daily closes."""
    types = (entry.get("data_type"), DAILY_CLOSE.get(entry.get("data_type")))
    return item.get("data_type") in types and contract_month(entry) == contract_month(item)


def _chosen(found, unit, cfg):
    """Value of one day: newest vintage of each source, official source first; None when two disagree."""
    newest = {}
    for _n, obs, document in found:
        sid = document["source_id"]
        newest[sid] = max(newest.get(sid, ""), vintage_key(obs.get("vintage")))
    live = [f for f in found if vintage_key(f[1].get("vintage")) == newest[f[2]["source_id"]]]
    best = max(live, key=lambda f: (f[2].get("kind") == "official", -f[0]))[1]["value"]
    return best if all(agrees(f[1]["value"], best, unit, cfg) for f in live) else None


def open_inputs(bundle, snapshot, cfg, *, store=None, history=None, load_ohlcv=None, load_panel=None, members=None):
    """Inputs of an edition; ValueError when the bundle and the snapshot are not those of one edition."""
    if "quant" not in cfg:
        raise ValueError("Configuration : section [quant] absente")
    if parse_time(bundle["edition"]["asof"]) != parse_time(snapshot["edition"]["asof"]):
        raise ValueError("Bundle et snapshot d'éditions différentes")
    return Inputs(bundle, snapshot, cfg, store=store, history=history, load_ohlcv=load_ohlcv, load_panel=load_panel,
                  members=members)
