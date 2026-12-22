"""Companies a study may cover, found as one types a name, the start of a ticker or an ISIN: shares, funds on request.

Personal use of Yahoo's public search, as for the prices (docs/YAHOO_FINANCE.md). The search ranks by relevance; its
equity lookup completes it when funds crowd a common word (« total ») and finds a share from its ISIN. Each suggestion
says the last rating of the ledger, if any; the preview says whether Yahoo has the figures a study needs first; the
history gives the closes that Alpha Lab draws.
"""
from __future__ import annotations

import re
import time
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from ..yahoo import client as yahoo
from ..yahoo.sessions import completed
from . import ledger
from .universe import session_of

OTC = {"PNK", "OQX", "OQB", "OEM", "OTC", "OBB"}                 # over-the-counter codes of Yahoo
NEEDED = ("totalRevenue", "ebitda", "freeCashflow", "sharesOutstanding", "beta", "sector")
FIGURES = {"previous_close": "regularMarketPreviousClose", "day_high": "dayHigh", "day_low": "dayLow",
           "volume": "volume", "year_high": "fiftyTwoWeekHigh", "year_low": "fiftyTwoWeekLow", "pe": "trailingPE"}
CURVES = {"quotidien": (320, date.toordinal), "hebdo": (270, lambda day: day.isocalendar()[:2]),
          "mensuel": (1300, lambda day: (day.year, day.month))}       # most points, period of a day
EPOCH = date(1970, 1, 1).toordinal()
ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]")
PLACES = {"NYQ": "NYSE", "NMS": "NASDAQ", "NGM": "NASDAQ", "NCM": "NASDAQ", "ASE": "NYSE American", "PAR": "Paris",
          "AMS": "Amsterdam", "BRU": "Bruxelles", "LIS": "Lisbonne", "GER": "XETRA", "FRA": "Francfort",
          "LSE": "Londres", "MIL": "Milan", "MCE": "Madrid", "EBS": "Zurich", "VIE": "Vienne", "STO": "Stockholm",
          "CPH": "Copenhague", "HEL": "Helsinki", "OSL": "Oslo", "TOR": "Toronto", "TYO": "Tokyo", "HKG": "Hong Kong",
          "PCX": "NYSEArca", "BTS": "BATS Trading"}


def kept(seconds):
    """Answers kept ``seconds`` per text: typing the same letters again asks Yahoo nothing."""
    def wrap(read):
        found = {}

        def cached(text):
            now = time.monotonic()
            if text not in found or now - found[text][0] >= seconds:
                if len(found) >= 512:
                    found.clear()
                found[text] = (now, read(text))
            return found[text][1]
        return cached
    return wrap


def _text(value):
    """A text given by Yahoo, or None: pandas leaves NaN where Yahoo gave nothing."""
    return value if isinstance(value, str) and value else None


@kept(600)
def _search(text):
    import yfinance as yf
    return tuple(yf.Search(text, max_results=20, news_count=0).quotes)


def _rows(frame):
    """Rows of a lookup, shaped like the quotes of the search."""
    if frame is None or frame.empty:
        return ()
    return tuple({"symbol": symbol, "quoteType": str(row.get("quoteType")).upper(),
                  "exchange": _text(row.get("exchange")), "exchDisp": PLACES.get(_text(row.get("exchange"))),
                  "shortname": _text(row.get("shortName")), "sectorDisp": _text(row.get("industryName"))}
                 for symbol, row in frame.iterrows())


@kept(600)
def _lookup(text):
    import yfinance as yf
    return _rows(yf.Lookup(text).get_stock(count=20))


@kept(600)
def _lookup_all(text):
    import yfinance as yf
    return _rows(yf.Lookup(text).get_all(count=100))      # deep: « OR.PA » comes after thirty others for « or »


def _info(symbol):
    import yfinance as yf
    return yf.Ticker(symbol).info or {}


def _daily(symbol):
    """Daily bars since the listing (``Quote``), adjusted for splits and not for dividends; YahooError when empty."""
    import yfinance as yf
    handle = yf.Ticker(symbol)
    bars = yahoo._bars(handle.history(period="max", auto_adjust=False, actions=False))
    meta = handle.history_metadata or {}
    traded = yahoo._moment(meta.get("regularMarketTime"))
    return yahoo.Quote(symbol, yahoo._with_last_close(bars, meta, traded), timezone=meta.get("exchangeTimezoneName"),
                       market_time=traded, retrieved_at=datetime.now(timezone.utc))


def _moment(epoch, zone):
    """ISO 8601 time of the price, with the offset of its exchange (UTC when the zone is unknown), or None."""
    if not isinstance(epoch, (int, float)):
        return None
    try:
        place = ZoneInfo(zone) if zone else timezone.utc
    except (KeyError, ValueError):
        place = timezone.utc
    return datetime.fromtimestamp(epoch, place).isoformat(timespec="seconds")


def valid_isin(text):
    """True when the check digit of a 12-character ISIN is right (Luhn on the letters as numbers)."""
    if not ISIN.fullmatch(text):
        return False
    digits = "".join(str(int(c, 36)) for c in text)
    total = 0
    for i, d in enumerate(reversed(digits)):
        n = int(d) * (2 if i % 2 else 1)
        total += n // 10 + n % 10
    return total % 10 == 0


def suggest(query, entries, search=_search, lookup=_lookup, limit=8, kinds=("EQUITY",)):
    """Up to ``limit`` titles of these ``kinds``, the exact ticker first (« AIR » is AIR, then AIR.PA), then the search,
    then the lookup; ValueError for a wrong ISIN."""
    text = str(query).strip()
    if not 1 <= len(text) <= 40:
        return []
    isin = ISIN.fullmatch(text.upper())
    if isin and not valid_isin(text.upper()):
        raise ValueError("ISIN invalide : sa clé de contrôle est fausse")
    last, out, seen = ledger.latest(entries), [], set()
    for source in (search, lookup):
        for quote in source(text.upper() if isin else text.lower()):
            symbol, place = _text(quote.get("symbol")), _text(quote.get("exchDisp")) or _text(quote.get("exchange")) or ""
            if not symbol or symbol in seen or quote.get("quoteType") not in kinds or quote.get("exchange") in OTC \
                    or "OTC" in place:
                continue
            seen.add(symbol)
            rated = last.get(symbol)
            out.append({"symbol": symbol, "name": _text(quote.get("longname")) or _text(quote.get("shortname")) or symbol,
                        "type": quote["quoteType"], "exchange": place,
                        "sector": _text(quote.get("sectorDisp")) or _text(quote.get("sector")),
                        "last_rating": {"rating": rated["rating"], "date": rated["price_date"]} if rated else None})
        if len(out) >= limit:
            break
    out.sort(key=lambda s: (s["symbol"] != text.upper(), s["symbol"].split(".")[0] != text.upper()))
    return out[:limit]


def preview(symbol, entries, info=_info):
    """What to know before asking for a study; LookupError when Yahoo does not know the symbol."""
    data = info(symbol)
    if not data.get("quoteType"):
        raise LookupError(symbol)
    missing = [key for key in NEEDED if data.get(key) in (None, "")]
    return {"source": "Yahoo", "price_time": _moment(data.get("regularMarketTime"), data.get("exchangeTimezoneName")),
            "symbol": symbol, "name": data.get("longName") or data.get("shortName") or symbol,
            "type": data["quoteType"], "exchange": data.get("fullExchangeName") or data.get("exchange"),
            "currency": data.get("currency"), "price": data.get("regularMarketPrice") or data.get("currentPrice"),
            "market_cap": data.get("marketCap"), "sector": data.get("sector"), "industry": data.get("industry"),
            "country": data.get("country"), "coverage": "partial" if missing else "full", "missing": missing,
            "ratings": [{k: e[k] for k in ("price_date", "rating", "confidence", "price", "fair_central")}
                        for e in entries if e["ticker"] == symbol][-10:]} | {
        name: data[key] if isinstance(data.get(key), (int, float)) else None for name, key in FIGURES.items()}


def history(symbol, cfg, daily=_daily, info=_info):
    """Closes of the finished sessions, by day, week and month (the last session of each); LookupError as ``preview``."""
    try:
        quote = daily(symbol)
    except yahoo.YahooError:
        if info(symbol).get("quoteType"):               # Yahoo knows the symbol: its prices failed
            raise
        raise LookupError(symbol) from None
    closes = {bar.start.date().isoformat(): bar.close for bar in quote.bars if bar.close and bar.close > 0}
    rows, _note = completed([{"date": day, "close": closes[day]} for day in sorted(closes)],
                            session_of(quote.timezone, cfg), quote.retrieved_at, quote.retrieved_at, quote.market_time)
    points = [(date.fromisoformat(row["date"]), float(format(row["close"], ".6g"))) for row in rows]

    def curve(most, period):
        last = list({period(day): (day, close) for day, close in points}.values())[-most:]
        return {"d": [day.toordinal() - EPOCH for day, _close in last], "c": [close for _day, close in last]}
    return {"symbol": symbol, "source": "Yahoo"} | {name: curve(*CURVES[name]) for name in CURVES}
