"""Instruments, extra titles, sectors and styles: calls, guards, series and observations.

An index is its last completed close. A currency, the dollar index and a future are the last 5-minute bar
that was ended AND public at the cutoff (Yahoo's delay included: what was not readable at 8:00 is not used).
A future is its exact contract, never the continuous series, whose changes cross the rolls. Every change has
for reference the previous completed daily close of the same ticker or contract.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import timedelta, timezone

from ..fmt import PARIS
from ..schema_v2 import find_advice
from . import documents, fx, guards
from .client import Quote, YahooError
from .documents import archived, figure, quote_url, stamp
from .sessions import completed

MINUTES, HOURS = "5m", "60m"
COLLECTOR = "yahoo"
_CONTRACT = re.compile(r"([A-Z0-9]+)([FGHJKMNQUVXZ])(\d{2})\.([A-Z]{3})")
_MONTH_CODES = "FGHJKMNQUVXZ"
_MONTH_NAMES = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_NAMED_MONTH = re.compile(r"\b(" + "|".join(_MONTH_NAMES) + r")[ -](?:20)?(\d{2})\b")
_EXCHANGES = {"NYM": "NYMEX", "CMX": "COMEX", "CME": "CME", "CBT": "CBOT", "NYB": "ICE Futures US"}
_BAR_COLUMNS = ("debut", "fin", "open", "high", "low", "close", "volume")
_MAX_INCOHERENT = 0.10                      # share of closes outside their day that rejects a series
_RECENT_DAYS = 30                           # window where a missing session is looked for
_GROUP = 3                                  # tickers of one session needed to know its dates


class Rejected(Exception):
    """Why a ticker is not usable (French text)."""


@dataclass
class Outcome:
    """What the stage gives to the bundle."""
    archive: documents.Archive
    observations: list = field(default_factory=list)
    series: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    stale: set = field(default_factory=set)


@dataclass(frozen=True)
class Fetched:
    """What the calls gave for one ticker; ``daily`` holds hourly bars for a currency."""
    daily: Quote
    minutes: Quote | None = None
    trouble: str | None = None              # why the 5-minute bars are missing
    contract: dict | None = None
    expires: str | None = None
    delay_minutes: int | None = None


@dataclass
class Built:
    """One usable ticker: its completed sessions, its series entry, its latest figure."""
    spec: object
    ticker: str
    rows: list
    lines: dict
    entry: dict
    contract: dict | None
    last: dict | None = None
    flags: list = field(default_factory=list)


@dataclass(frozen=True)
class _Job:
    client: object
    archive: documents.Archive
    section: dict
    asof: datetime
    now: object


# --- contracts ----------------------------------------------------------------------------

def contract_of(symbol):
    """{month, exchange, symbol} of an exact contract (« CLF27.NYM »), or None."""
    found = _CONTRACT.fullmatch(symbol) if isinstance(symbol, str) else None
    if not found or found.group(4) not in _EXCHANGES:
        return None
    month = _MONTH_CODES.index(found.group(2)) + 1
    return {"month": "20" + found.group(3) + "-{:02d}".format(month), "exchange": _EXCHANGES[found.group(4)],
            "symbol": symbol}


def _month_issue(quote, contract):
    """Why the name of a contract contradicts its month, or None (a truncated name says nothing)."""
    found = _NAMED_MONTH.search(quote.short_name or "")
    if not found:
        return None
    named = "20" + found.group(2) + "-{:02d}".format(_MONTH_NAMES.index(found.group(1)) + 1)
    if named == contract["month"]:
        return None
    return "échéance différente entre le contrat (" + contract["month"] + ") et son nom (" + named + ")"


# --- calls --------------------------------------------------------------------------------

def _minutes(ticker, client):
    """(5-minute bars, None), or (None, why they are missing)."""
    try:
        return client.history(ticker, period="5d", interval=MINUTES, prepost=True), None
    except YahooError as exc:
        return None, str(exc)


def _future(spec, client, period):
    info = client.info(spec.ticker)
    contract = contract_of(info.get("underlyingSymbol"))
    if contract is None:
        raise YahooError("contrat exact inconnu (underlyingSymbol : " + str(info.get("underlyingSymbol")) + ")",
                         "not_found")
    symbol, delay = contract["symbol"], info.get("exchangeDataDelayedBy")
    daily = client.history(symbol, period=period, interval="1d")
    minutes, trouble = _minutes(symbol, client)
    expires = str(info.get("expireIsoDate") or "")[:10] or None
    return Fetched(daily, minutes, trouble, contract, expires, delay if isinstance(delay, int) else None)


def _fetch(spec, client, period):
    """Every call for one ticker."""
    if spec.kind == "future":
        return _future(spec, client, period)
    if spec.kind == "fx":
        daily = client.history(spec.ticker, period=period, interval=HOURS, prepost=True)
    else:
        daily = client.history(spec.ticker, period=period, interval="1d")
    if spec.kind in ("fx", "spot"):
        return Fetched(daily, *_minutes(spec.ticker, client))
    return Fetched(daily)


# --- daily series -------------------------------------------------------------------------

def _check(spec, found, rows, minimum):
    """Reject what is not the expected series."""
    if len(rows) < minimum:
        raise Rejected("historique insuffisant (" + str(len(rows)) + " séance(s) terminée(s), " + str(minimum)
                       + " requises)")
    issue = guards.level_issue(rows[-1]["close"], spec.limits)
    if issue:
        raise Rejected(issue)
    incoherent = guards.outside_range(rows)
    if len(incoherent) > _MAX_INCOHERENT * len(rows):
        raise Rejected("clôtures hors de l'intervalle du jour (" + str(len(incoherent)) + " séances sur "
                       + str(len(rows)) + ")")


def _check_identity(spec, found):
    issue = guards.identity_issue(found.daily, spec.identity)
    if issue is None and found.contract:
        issue = _month_issue(found.daily, found.contract)
    if issue:
        raise Rejected(issue)


def _rows(spec, found, job):
    """(completed sessions, French notes)."""
    if spec.kind == "fx":
        rows, notes = fx.days(found.daily.bars), []
    else:
        rows, notes = guards.clean(found.daily.bars)
    market_time = None if spec.kind == "fx" else found.daily.market_time
    kept, left = completed(rows, spec.session, job.asof, found.daily.retrieved_at, market_time)
    return kept, notes, left


def _header(spec, quote, job, **more):
    """First lines of a document: what it holds and when it was read."""
    out = {"ticker": quote.ticker, "nom": spec.label + " ; " + (quote.long_name or quote.short_name or ""),
           "devise": quote.currency, "fuseau": quote.timezone, "consulte": stamp(quote.retrieved_at),
           "arret": stamp(job.asof)}
    return out | {key: value for key, value in more.items() if value}


def _archive_hours(spec, found, job):
    """Document of the hourly bars a currency day is computed from."""
    ended = [bar for bar in found.daily.bars if bar.close is not None and bar.start + timedelta(hours=1) <= job.asof]
    rows = [[bar.start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")]
            + [figure(v) for v in (bar.open, bar.high, bar.low, bar.close)] for bar in ended]
    text, _lines = documents.table("barres horaires", _header(spec, found.daily, job),
                                   ("debut_utc", "open", "high", "low", "close"), rows)
    return job.archive.put(text, url=quote_url(spec.ticker), title=spec.label + " (" + spec.ticker + "), barres horaires",
                           retrieved_at=found.daily.retrieved_at, published_at=ended[-1].start + timedelta(hours=1))


def _archive_days(spec, found, rows, left, job):
    """(document, {date: line}) of the daily rows."""
    rule = None
    if spec.kind == "fx":
        rule = ("clôtures à " + spec.session.close + " (" + spec.session.tz + ") calculées par le code depuis les barres "
                "horaires, document " + _archive_hours(spec, found, job))
    contract = found.contract["symbol"] + " (" + found.contract["month"] + ")" if found.contract else None
    header = _header(spec, found.daily, job, cloture=spec.session.close + " " + spec.session.tz, contrat=contract,
                     calcul=rule, ecartees=left)
    text, lines = documents.ohlcv(rows, header)
    ticker = found.daily.ticker
    sha = job.archive.put(text, url=quote_url(ticker, "history"),
                          title=spec.label + " (" + ticker + "), séances quotidiennes",
                          retrieved_at=found.daily.retrieved_at, published_at=spec.session.known_at(rows[-1]["date"]))
    return sha, lines


def _entry(spec, found, sha):
    """Series entry of the bundle."""
    out = {"instrument": spec.code, "ticker": found.daily.ticker, "name": spec.label, "role": spec.role, "kind": "ohlcv",
           "field": None, "unit": spec.unit, "currency": spec.currency, "data_type": spec.data_type,
           "tz": spec.session.tz, "close_time": spec.session.close, "contract": found.contract, "sector": spec.sector,
           "index": None, "document": sha, "collector": COLLECTOR, "flags": []}
    return out | ({"benchmark": spec.benchmark} if spec.benchmark else {})


# --- figures ------------------------------------------------------------------------------

def _close_type(spec):
    """Type of a daily close: the settlement for a future (checked against its 5-minute bars)."""
    return "settlement" if spec.kind == "future" else "close"


def _reference(built, row):
    """The close a change is measured from."""
    return {"value": row["close"], "date": row["date"], "observed_at": built.spec.session.closed_at(row["date"]).isoformat(),
            "data_type": _close_type(built.spec), "document": built.entry["document"], "extract": built.lines[row["date"]]}


def _at_close(built, n):
    """Figure of the n-th completed session."""
    row, session = built.rows[n], built.spec.session
    return {"value": row["close"], "data_type": _close_type(built.spec), "contract": built.contract,
            "observed_at": session.closed_at(row["date"]).isoformat(), "asof_precision": "convention",
            "published_at": session.known_at(row["date"]).isoformat(), "published_precision": "exact",
            "vintage": row["date"], "document": built.entry["document"], "extract": built.lines[row["date"]],
            "delay_minutes": session.delay_minutes,
            "reference": _reference(built, built.rows[n - 1]) if n > 0 else None, "flags": []}


def last_bar(bars, asof, retrieved_at, delay, length, grace):
    """(end, bar) of the last bar ended and public at the cutoff (``delay`` of the feed included), or None.
    A bar ended less than ``grace`` before it was read may still change: it does not count."""
    best = None
    for bar in bars:
        end = bar.start + length
        usable = bar.close is not None and bar.close > 0 and end + delay <= asof and end + delay + grace <= retrieved_at
        if usable and (best is None or end > best[0]):
            best = end, bar
    return best


def _paris(moment):
    return moment.astimezone(PARIS).isoformat(timespec="seconds")


def _bar_cells(bar, length):
    volume = int(bar.volume) if bar.volume is not None else None
    return [_paris(bar.start), _paris(bar.start + length)] + [figure(v) for v in (bar.open, bar.high, bar.low, bar.close,
                                                                                  volume)]


def _archive_minutes(spec, quote, end, delay, length, job):
    """(document, {end: line}) of the 5-minute bars known at the cutoff."""
    first = job.asof - timedelta(hours=job.section["intraday_keep_hours"])
    bars = [b for b in quote.bars if b.close is not None and b.close > 0 and b.start + length <= end
            and (b.start >= first or b.start + length == end)]
    header = _header(spec, quote, job, retard=str(int(delay.total_seconds() // 60)) + " min", heures="Europe/Paris")
    text, lines = documents.table("barres de 5 minutes", header, _BAR_COLUMNS, [_bar_cells(b, length) for b in bars])
    sha = job.archive.put(text, url=quote_url(quote.ticker), title=spec.label + " (" + quote.ticker
                          + "), barres de 5 minutes", retrieved_at=quote.retrieved_at, published_at=end + delay)
    return sha, lines[-1]


def _last_price(built, found, job):
    """Figure of the last 5-minute bar, or of the last close (flagged) when there is none."""
    section, quote = job.section, found.minutes
    length = timedelta(minutes=section["bar_minutes"])
    minutes = found.delay_minutes if found.delay_minutes is not None else built.spec.session.delay_minutes
    delay = timedelta(minutes=minutes)
    best = quote and last_bar(quote.bars, job.asof, quote.retrieved_at, delay, length,
                              timedelta(seconds=section["grace_s"]))
    if not best:
        out = _at_close(built, len(built.rows) - 1)
        out["flags"].append("barres de 5 minutes indisponibles (" + (found.trouble or "aucune avant l'arrêt")
                            + ") : dernière clôture")
        return out
    end, bar = best
    sha, line = _archive_minutes(built.spec, quote, end, delay, length, job)
    out = {"value": archived(bar.close), "data_type": built.spec.data_type, "contract": built.contract,
           "observed_at": _paris(end), "asof_precision": "exact", "published_at": _paris(end + delay),
           "published_precision": "exact", "vintage": end.astimezone(PARIS).date().isoformat(), "document": sha,
           "extract": line, "delay_minutes": minutes, "reference": _reference(built, built.rows[-1]), "flags": []}
    if job.asof - end > timedelta(hours=section["intraday_max_age_hours"]):
        out["flags"].append("dernier cours ancien (" + end.astimezone(PARIS).strftime("%d/%m/%Y %H:%M") + ")")
    return out


# --- one ticker -----------------------------------------------------------------------------

def _latest(built, found, job):
    """Latest figure, its earlier closes when it is itself a close."""
    if built.spec.kind in ("index", "etf"):
        return _at_close(built, len(built.rows) - 1)
    return _last_price(built, found, job)


def _earlier(built, job):
    """The closes of the last ``observation_days`` before the latest one."""
    first = (job.asof - timedelta(days=job.section["observation_days"])).date().isoformat()
    return [_at_close(built, n) for n, row in enumerate(built.rows[:-1]) if row["date"] >= first]


def _build(spec, found, job, out):
    """Guards, archive and figures of one ticker."""
    _check_identity(spec, found)
    rows, notes, left = _rows(spec, found, job)
    _check(spec, found, rows, job.section["min_sessions"])
    sha, lines = _archive_days(spec, found, rows, left, job)
    built = Built(spec, found.daily.ticker, rows, lines, _entry(spec, found, sha), found.contract)
    built.last = _latest(built, found, job)
    issue = guards.level_issue(built.last["value"], spec.limits)
    if issue:
        raise Rejected(issue)
    out.notes += [spec.where + " : " + note for note in notes]
    if found.trouble:
        out.errors.append(spec.where + " : barres de 5 minutes : " + found.trouble)
    return built


# --- flags ------------------------------------------------------------------------------------

def _percent(value):
    return "{:+.2f}".format(value).replace(".", ",") + " %"


def _cross(built, job):
    """Cross-check of the last daily move with the second series of the configuration."""
    ticker = built.spec.cross
    if not ticker:
        return "aucune seconde série"
    try:
        second = guards.clean(job.client.history(ticker, period="1mo", interval="1d").bars)[0]
    except YahooError as exc:
        return "recoupement impossible avec " + ticker + " (" + str(exc) + ")"
    return guards.cross_note(built.rows, second, ticker)


def _flag_moves(built, job, out):
    limit, spec = built.spec.max_move, built.spec
    moves = guards.large_moves(built.rows, limit)
    latest = built.rows[-1]["date"]
    past = [day + " (" + _percent(move) + ")" for day, move in moves if day != latest]
    if past:
        out.notes.append(spec.where + " : variation(s) quotidienne(s) de plus de " + "{:g}".format(limit) + " % : "
                         + ", ".join(past[-3:]) + (" et " + str(len(past) - 3) + " autre(s)" if len(past) > 3 else ""))
    reference = built.last["reference"]
    move = guards.change_pct(reference["value"], built.last["value"]) if reference else 0
    if abs(move) > limit:
        at_close = built.last["data_type"] in ("close", "settlement")
        built.flags.append("variation inhabituelle (" + _percent(move) + ", limite " + "{:g}".format(limit) + " %) ; "
                           + (_cross(built, job) if at_close else "recoupement impossible en séance"))


def _flag_stale(built, job, out):
    note = guards.stale_note(built.rows, job.asof.astimezone(PARIS).date(), job.section["stale_business_days"])
    if note:
        built.flags.append(note)
        out.stale.add(built.ticker)


def _majority(group):
    """Dates where most tickers of a session have a row."""
    counts = {}
    for built in group:
        for row in built.rows:
            counts[row["date"]] = counts.get(row["date"], 0) + 1
    return sorted(day for day, n in counts.items() if 2 * n > len(group))


def _references(all_built):
    """{ticker: dates its exchange was open}: those of its peer, else of the tickers of the same session."""
    by_ticker = {built.ticker: built for built in all_built}
    groups = {}
    for built in all_built:
        groups.setdefault(built.spec.session_name, []).append(built)
    majorities = {name: _majority(group) for name, group in groups.items() if len(group) >= _GROUP}
    out = {}
    for built in all_built:
        peer = by_ticker.get(built.spec.peer)
        dates = [row["date"] for row in peer.rows] if peer else majorities.get(built.spec.session_name)
        if dates:
            out[built.ticker] = dates
    return out


def _flag_missing(built, reference, job, out):
    """Sessions of the last month the exchange had and the series has not."""
    first = (job.asof - timedelta(days=_RECENT_DAYS)).date().isoformat()
    own = [row["date"] for row in built.rows]
    missing = [day for day in guards.missing_sessions(own, reference) if day >= first]
    late = [documents.french_day(day) for day in missing if day > own[-1]]
    if late:
        built.flags.append("séance(s) absente(s) chez Yahoo, place ouverte : " + ", ".join(late))
    past = [documents.french_day(day) for day in missing if day < own[-1]]
    if past:
        out.notes.append(built.spec.where + " : séance(s) absente(s) chez Yahoo, place ouverte : " + ", ".join(past))


def _flag(all_built, job, out):
    references = _references(all_built)
    for built in all_built:
        _flag_moves(built, job, out)
        _flag_stale(built, job, out)
        if built.ticker in references:
            _flag_missing(built, references[built.ticker], job, out)
        for text in built.flags + built.last["flags"]:
            out.notes.append(built.spec.where + " : " + text)
        built.last["flags"] = built.flags + built.last["flags"]
        built.entry["flags"] = list(built.last["flags"])


# --- the stage ----------------------------------------------------------------------------------

def _archive_contracts(chosen, fetched, job):
    """Document that proves which contract each future is."""
    found = [(spec, f) for spec, f in zip(chosen, fetched) if isinstance(f, Fetched) and f.contract]
    if not found:
        return
    rows = [[spec.ticker, f.contract["symbol"], f.contract["month"], f.contract["exchange"],
             "" if f.delay_minutes is None else f.delay_minutes, f.expires or ""] for spec, f in found]
    text, _lines = documents.table("contrats", {"consulte": stamp(job.now()), "arret": stamp(job.asof)},
                                   ("continu", "contrat", "echeance", "place", "retard_min", "expiration"), rows)
    job.archive.put(text, url=documents.SITE + "/markets/commodities/", title="contrats à terme de référence",
                    retrieved_at=job.now())


def _observation(built, figure_):
    return {"instrument": built.spec.code, "unit": built.spec.unit, **figure_, "ticker": built.ticker,
            "collector": COLLECTOR}


def _publish(built, job, out):
    """Add one ticker to the outcome."""
    out.series.append(built.entry)
    if built.spec.code is None:
        if built.spec.kind not in ("index", "etf"):
            built.entry["last"] = built.last
        return
    if built.spec.kind == "index":
        out.observations += [_observation(built, earlier) for earlier in _earlier(built, job)]
    out.observations.append(_observation(built, built.last))


def _safe(text):
    """A note without the words the collection log refuses (company or fund names may hold them)."""
    return "détail retiré (formulation interdite)" if find_advice(text) else text


def collect(chosen, client, archive, section, asof, now):
    """Outcome of the markets stage for the specs ``chosen``; one failing ticker never stops the others."""
    job, out = _Job(client, archive, section, asof, now), Outcome(archive)
    fetched = client.map(lambda spec: _fetch(spec, client, section["history_period"]), chosen)
    _archive_contracts(chosen, fetched, job)
    all_built = []
    for spec, found in zip(chosen, fetched):
        try:
            if isinstance(found, YahooError):
                raise Rejected(str(found))
            all_built.append(_build(spec, found, job, out))
        except Rejected as exc:
            (out.notes if spec.optional else out.errors).append(spec.where + " : " + str(exc))
    _flag(all_built, job, out)
    for built in all_built:
        _publish(built, job, out)
    out.errors, out.notes = [_safe(text) for text in out.errors], [_safe(text) for text in out.notes]
    return out
