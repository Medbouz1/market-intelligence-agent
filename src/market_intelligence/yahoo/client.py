"""Thin wrapper over yfinance: bounded calls, retries, a time budget, plain Python rows.

yfinance (and pandas with it) is imported on first use and nowhere else in the project: everything
downstream takes the dataclasses and dicts below. Each call is spaced from the previous one, retried with a
growing pause when Yahoo limits the rate, abandoned when the budget of the run is spent, and logged.
"""
from __future__ import annotations

import logging
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import datetime, timezone

from ..fmt import PARIS

PAGE = 100                                  # rows of one calendar page (limit of Yahoo)
MAX_PAGES = 12
ENGLISH = "en-US"
SEARCH = "https://query2.finance.yahoo.com/v1/finance/search"       # another edition: yfinance only offers the English one
_NOT_FOUND = ("YFPricesMissingError", "YFTzMissingError", "YFTickerMissingError", "YFInvalidPeriodError")
_PRICES = ("open", "high", "low", "close", "adj close", "volume")
_EVENT_COLUMNS = {"event": ("event",), "region": ("country code", "region"), "time": ("event time",),
                  "period": ("for",), "actual": ("actual",), "expected": ("market expectation", "expected"),
                  "last": ("prior to this", "last"), "revised": ("revised from", "revised")}
_EARNING_COLUMNS = {"ticker": ("symbol",), "company": ("company", "company name"),
                    "marketcap": ("marketcap", "market cap (intraday)"), "start": ("event start date",),
                    "timing": ("timing",), "eps_estimate": ("eps estimate",), "eps_reported": ("reported eps",),
                    "surprise_pct": ("surprise(%)", "surprise (%)")}


class YahooError(Exception):
    """A call that gave nothing; ``status`` is a status of the collection log (``provenance.LOG_STATUSES``)."""

    def __init__(self, message, status="failed"):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Bar:
    """One bar; ``start`` is aware (midnight of the exchange for a daily bar). An absent figure is None."""
    start: datetime
    open: float | None
    high: float | None
    low: float | None
    close: float | None
    adj_close: float | None = None
    volume: float | None = None


@dataclass(frozen=True)
class Quote:
    """Bars of one ticker and what Yahoo says it is."""
    ticker: str
    bars: tuple
    currency: str | None = None
    short_name: str | None = None
    long_name: str | None = None
    timezone: str | None = None
    exchange: str | None = None
    market_time: datetime | None = None
    retrieved_at: datetime | None = None


@dataclass(frozen=True)
class Call:
    """One line of the log of calls."""
    kind: str
    ticker: str
    status: str
    rows: int
    seconds: float
    at: datetime
    note: str | None = None


def load_library(cache_dir=""):
    """The yfinance module, silent and raising its errors; ``YahooError`` (French) when it is not installed."""
    try:
        import yfinance
    except ImportError as exc:
        raise YahooError("bibliothèque yfinance absente : installer l'extra « market » "
                         "(pip install \"market-intelligence-agent[market]\")") from exc
    return yfinance


# --- values ---------------------------------------------------------------------------------

def _number(value):
    """Finite float, or None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _moment(value):
    """Aware datetime of a timestamp or of an ISO text, or None."""
    if hasattr(value, "to_pydatetime"):
        value = value.to_pydatetime()
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return value if isinstance(value, datetime) and value.utcoffset() is not None else None


def _text(value):
    """Text with single spaces, or None when empty or not a text."""
    text = " ".join(value.split()) if isinstance(value, str) else ""
    return text or None


def _records(frame):
    """[(index value, {lower-case column: cell})] of a table."""
    data = frame.to_dict("split")
    names = [str(name).lower() for name in data["columns"]]
    return [(index, dict(zip(names, row))) for index, row in zip(data["index"], data["data"])]


def _bars(frame):
    bars = []
    for stamp, row in _records(frame):
        start = _moment(stamp)
        if start is None:
            raise YahooError("horodatage sans fuseau horaire")
        bars.append(Bar(start, *(_number(row.get(name)) for name in _PRICES)))
    if not bars:
        raise YahooError("aucune ligne", "not_found")
    return tuple(bars)


def _with_last_close(bars, meta, market_time):
    """Bars whose last one, left empty by Yahoo overnight (shares and funds of Europe), takes the last price of the day.

    Only a share or a fund, and only when that price was traded on the day of the bar. The volume stays empty: the one of
    the quote is sometimes wrong."""
    last, price = bars[-1], _number(meta.get("regularMarketPrice"))
    if last.close is not None or not price or market_time is None or meta.get("instrumentType") not in ("EQUITY", "ETF") \
            or market_time.astimezone(last.start.tzinfo).date() != last.start.date():
        return bars
    return bars[:-1] + (replace(last, close=price, adj_close=price),)


def _pick(index, row, columns):
    """Cells of a calendar row by our names; the ticker or the event may be the index of the table."""
    out = {}
    for key, names in columns.items():
        found = next((row[name] for name in names if name in row), None)
        out[key] = index if found is None and key in ("event", "ticker") and isinstance(index, str) else found
    return out


def _event(index, row):
    out = _pick(index, row, _EVENT_COLUMNS)
    return {"event": _text(out["event"]), "region": _text(out["region"]), "time": _moment(out["time"]),
            "period": _text(out["period"])} | {key: _number(out[key]) for key in ("actual", "expected", "last", "revised")}


def _earning(index, row):
    out = _pick(index, row, _EARNING_COLUMNS)
    figures = {key: _number(out[key]) for key in ("eps_estimate", "eps_reported", "surprise_pct")}
    return {"ticker": _text(out["ticker"]), "company": _text(out["company"]), "marketcap": _number(out["marketcap"]),
            "start": _moment(out["start"]), "timing": _text(out["timing"])} | figures


def _article(raw):
    content = raw.get("content") or raw
    link = (content.get("canonicalUrl") or content.get("clickThroughUrl") or {}).get("url")
    published = _moment(content.get("pubDate"))
    return {"title": _text(content.get("title")), "provider": _text((content.get("provider") or {}).get("displayName")),
            "type": _text(content.get("contentType")), "url": link, "published_at": published,
            "updated_at": _moment(content.get("displayTime")) or published}


def _found(raw):
    """A title given by the search: as ``_article``, with the tickers it is about."""
    seconds = _number(raw.get("providerPublishTime"))
    published = datetime.fromtimestamp(seconds, timezone.utc) if seconds else None
    return {"title": _text(raw.get("title")), "provider": _text(raw.get("publisher")), "type": _text(raw.get("type")),
            "url": raw.get("link"), "published_at": published, "updated_at": published,
            "tickers": list(raw.get("relatedTickers") or [])}


# --- client ---------------------------------------------------------------------------------

def _classify(exc):
    """(YahooError, worth another try, rate limit) for an exception of a call."""
    if isinstance(exc, YahooError):
        return exc, False, False
    name, text = type(exc).__name__, " ".join(str(exc).split())[:160]
    if name == "YFRateLimitError" or "429" in text or "Too Many Requests" in text:
        return YahooError("limite de débit de Yahoo", "blocked"), True, True
    if name in _NOT_FOUND or "404" in text:
        return YahooError("introuvable (" + (text or name) + ")", "not_found"), False, False
    if "401" in text or "403" in text:
        return YahooError("accès refusé (" + text + ")", "blocked"), False, False
    return YahooError(name + " : " + text), True, False


class YahooClient:
    """Calls to Yahoo through yfinance. ``settings``: the ``[yahoo]`` section of the configuration."""

    def __init__(self, settings, *, module=None, sleep=time.sleep, clock=time.monotonic, now=None):
        self._settings, self._sleep, self._clock = settings, sleep, clock
        self._now = now or (lambda: datetime.now(PARIS))
        self._module = module if module is not None else load_library()
        self._configure()
        self.version = str(getattr(self._module, "__version__", "inconnue"))
        self.calls, self.rate_limited = [], 0
        self._lock = threading.Lock()
        self._started = clock()
        self._next = self._resume = self._started

    def _configure(self):
        """Silence the library (its errors are logged here) and make it raise them."""
        logging.getLogger("yfinance").setLevel(logging.CRITICAL)
        if self._settings.get("cache_dir"):
            self._module.set_tz_cache_location(self._settings["cache_dir"])
        debug = getattr(getattr(self._module, "config", None), "debug", None)
        if debug is not None:
            debug.hide_exceptions = False

    # --- one call ---

    def _wait(self):
        """Space the starts of the calls and hold them all while Yahoo limits the rate."""
        while True:
            with self._lock:
                moment = self._clock()
                at = max(self._next, self._resume)
                if max(at, moment) - self._started > self._settings["budget_s"]:
                    raise YahooError("budget de temps épuisé (" + str(self._settings["budget_s"]) + " s)")
                if at <= moment:
                    self._next = moment + self._settings["min_interval_s"]
                    return
            self._sleep(at - moment)

    def _pause(self, attempt):
        """No call starts again before this pause, three times longer at each attempt."""
        with self._lock:
            self._resume = max(self._resume, self._clock() + self._settings["backoff_s"] * 3 ** attempt)

    def _log(self, kind, ticker, status, rows, started, attempts, note=None):
        tries = str(attempts) + " essais" if attempts > 1 else None
        text = " ; ".join(part for part in (note, tries) if part) or None
        call = Call(kind, ticker, status, rows, round(self._clock() - started, 3), self._now(), text)
        with self._lock:
            self.calls.append(call)

    def _do(self, kind, ticker, function, size=len):
        """Result of ``function``, retried when it is worth it; the outcome is logged."""
        started, attempt = self._clock(), 0
        while True:
            try:
                self._wait()
                result = function()
            except Exception as exc:           # whatever the library raises, the call fails and the run goes on
                error, again, limited = _classify(exc)
                self.rate_limited += limited
                if again and attempt < self._settings["retries"]:
                    self._pause(attempt)
                    attempt += 1
                    continue
                self._log(kind, ticker, error.status, 0, started, attempt + 1, str(error))
                raise error from exc
            self._log(kind, ticker, "ok", size(result), started, attempt + 1)
            return result

    def map(self, function, items):
        """Results of ``function`` in order, at most ``max_workers`` at a time; a failure is its YahooError."""
        def guarded(item):
            try:
                return function(item)
            except YahooError as exc:
                return exc
            except Exception as exc:           # a fault on one item never stops the others
                return YahooError("erreur interne : " + type(exc).__name__ + " : " + str(exc))
        with ThreadPoolExecutor(max_workers=self._settings["max_workers"]) as pool:
            return list(pool.map(guarded, items))

    # --- prices ---

    def history(self, ticker, *, period="2y", interval="1d", prepost=False):
        """Bars of a ticker, not adjusted for dividends (splits are), with the identity Yahoo gives it."""
        def call():
            handle = self._module.Ticker(ticker)
            frame = handle.history(period=period, interval=interval, prepost=prepost, auto_adjust=False, actions=False,
                                   timeout=self._settings["timeout_s"])
            bars, meta = _bars(frame), handle.history_metadata or {}
            market_time = _moment(meta.get("regularMarketTime"))
            if interval == "1d":
                bars = _with_last_close(bars, meta, market_time)
            return Quote(ticker, bars, _text(meta.get("currency")), _text(meta.get("shortName")),
                         _text(meta.get("longName")), _text(meta.get("exchangeTimezoneName")),
                         _text(meta.get("exchangeName")), market_time, self._now())
        return self._do("history " + interval, ticker, call, lambda quote: len(quote.bars))

    def info(self, ticker):
        """Description of a ticker (contract of a future, delay of the exchange)."""
        def call():
            found = self._module.Ticker(ticker).info
            if not found:
                raise YahooError("fiche vide", "not_found")
            return dict(found)
        return self._do("info", ticker, call)

    # --- calendars and news ---

    def _calendars(self, start, end, regions):
        """A calendar of the library that keeps the figures as received and asks for some countries only.

        Both hooks are private to yfinance: without them, the calendar is the public one (every country,
        a published 0 read as missing).
        """
        query = getattr(getattr(self._module, "calendars", None), "CalendarQuery", None)

        class Raw(self._module.Calendars):
            def _cleanup_df(self, calendar_type, frame):
                return frame

            def _get_startdatetime_operators(self, *args, **kwargs):
                window = super()._get_startdatetime_operators(*args, **kwargs)
                if query is not None:
                    window.append(query("or", [query("eq", ["country_code", region]) for region in regions]))
                return window
        return Raw(start=start, end=end)

    def events(self, start, end, regions):
        """Economic events between two dates (ISO texts), page by page."""
        calendars, out = self._calendars(start, end, regions), []
        for page in range(MAX_PAGES):
            def call(offset=page * PAGE):
                frame = calendars.get_economic_events_calendar(limit=PAGE, offset=offset)
                return [_event(index, row) for index, row in _records(frame)]
            rows = self._do("events", "calendar", call)
            out += rows
            if len(rows) < PAGE:
                break
        return out

    def earnings(self, start, end, market_cap):
        """Earnings announced between two dates (ISO texts) by the large companies listed in the United States."""
        def call():
            frame = self._module.Calendars(start=start, end=end).get_earnings_calendar(
                market_cap=market_cap, filter_most_active=False, limit=PAGE)
            return [_earning(index, row) for index, row in _records(frame)]
        return self._do("earnings", "calendar", call)

    def news(self, ticker, count):
        """Titles published about a ticker, newest first."""
        def call():
            return [_article(raw) for raw in self._module.Ticker(ticker).get_news(count=count) or []]
        return self._do("news", ticker, call)

    def search(self, name, count, lang=ENGLISH):
        """Titles that a search by name gives in one edition of Yahoo (« fr-FR »), with the tickers each one is about."""
        def call():
            if lang == ENGLISH:
                return [_found(raw) for raw in self._module.Search(name, max_results=1, news_count=count, lists_count=0,
                                                                   timeout=self._settings["timeout_s"]).news or []]
            params = {"q": name, "quotesCount": 1, "newsCount": count, "listsCount": 0, "newsQueryId": "news_cie_vespa",
                      "lang": lang, "region": lang[3:]}
            found = self._module.data.YfData().get(url=SEARCH, params=params, timeout=self._settings["timeout_s"])
            return [_found(raw) for raw in found.json().get("news") or []]
        return self._do("search", name + " " + lang, call)
