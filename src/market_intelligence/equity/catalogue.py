"""Companies a study may cover, found as one types a name or the start of a ticker: Yahoo's search, shares only.

Personal use of Yahoo's public search, as for the prices (docs/YAHOO_FINANCE.md). Each suggestion says the last rating
of the ledger, if any; the preview says whether Yahoo has the figures a study needs first.
"""
from __future__ import annotations

from functools import lru_cache

from . import ledger

OTC = {"PNK", "OQX", "OQB", "OEM", "OTC", "OBB"}                 # over-the-counter codes of Yahoo
NEEDED = ("totalRevenue", "ebitda", "freeCashflow", "sharesOutstanding", "beta", "sector")


@lru_cache(maxsize=512)
def _search(text):
    import yfinance as yf
    return tuple(yf.Search(text, max_results=20, news_count=0).quotes)


def _info(symbol):
    import yfinance as yf
    return yf.Ticker(symbol).info or {}


def suggest(query, entries, search=_search, limit=8):
    """Up to ``limit`` shares for a typed text, the exact ticker first, then in Yahoo's order."""
    text = str(query).strip()
    if not 1 <= len(text) <= 40:
        return []
    last, out = ledger.latest(entries), []
    for quote in search(text.lower()):
        symbol, place = quote.get("symbol"), quote.get("exchDisp") or quote.get("exchange") or ""
        if not symbol or quote.get("quoteType") != "EQUITY" or quote.get("exchange") in OTC or "OTC" in place:
            continue
        rated = last.get(symbol)
        out.append({"symbol": symbol, "name": quote.get("longname") or quote.get("shortname") or symbol,
                    "exchange": place, "sector": quote.get("sectorDisp") or quote.get("sector"),
                    "last_rating": {"rating": rated["rating"], "date": rated["price_date"]} if rated else None})
    out.sort(key=lambda s: s["symbol"] != text.upper())
    return out[:limit]


def preview(symbol, entries, info=_info):
    """What to know before asking for a study; LookupError when Yahoo does not know the symbol."""
    data = info(symbol)
    if not data.get("quoteType"):
        raise LookupError(symbol)
    missing = [key for key in NEEDED if data.get(key) in (None, "")]
    return {"symbol": symbol, "name": data.get("longName") or data.get("shortName") or symbol,
            "type": data["quoteType"], "exchange": data.get("fullExchangeName") or data.get("exchange"),
            "currency": data.get("currency"), "price": data.get("regularMarketPrice") or data.get("currentPrice"),
            "market_cap": data.get("marketCap"), "sector": data.get("sector"), "industry": data.get("industry"),
            "country": data.get("country"), "coverage": "partial" if missing else "full", "missing": missing,
            "ratings": [{k: e[k] for k in ("price_date", "rating", "confidence", "price", "fair_central")}
                        for e in entries if e["ticker"] == symbol][-10:]}
