"""Collection of one company through yfinance: everything read is archived, everything absent is named.

Prices stop at the last session closed at the cutoff. Statements, estimates and information sheets are those
Yahoo gives at the moment of the call: they are dated by the call, never back-dated. A cutoff in the past
(« retrospective » study) therefore leaves the estimates out.
"""
from __future__ import annotations

import math
from datetime import timedelta

from ..collect.fetch import fetch
from ..yahoo.client import YahooError
from ..yahoo.guards import clean
from ..yahoo.sessions import completed
from . import bundle as bd
from . import rates
from .client import ESTIMATE_NAMES, STATEMENT_NAMES, EquityClient
from .documents import read_rows
from .universe import currency_table, kind_of, major, region_of, region_table, sector_etf, session_of, settings

MIN_RATE = 0.1                            # an archived rate has four decimals: below it, the inverse pair is read
_LIVE_WINDOW = timedelta(days=2)


def _attempt(client, function, jobs):
    """[(job, result or YahooError)] of calls made in parallel, in order."""
    return list(zip(jobs, client.map(function, jobs)))


# --- prices -----------------------------------------------------------------------------------

def add_prices(builder, ticker, found, label=None):
    """Archive the completed sessions of a ticker; the number of sessions kept."""
    quote = found.quote
    session = session_of(quote.timezone, builder.cfg)
    rows, notes = clean(quote.bars)
    rows, note = completed(rows, session, builder.asof, quote.retrieved_at, quote.market_time)
    if not rows:
        builder.missing(ticker, "prices", "aucune séance terminée à l'arrêt")
        return 0
    builder.add_prices(ticker, rows, quote.retrieved_at, zone=quote.timezone, currency=quote.currency, label=label,
                       notes=notes + ([note] if note else []))
    limit = rows[-1]["date"]
    builder.add_actions(ticker, [a for a in found.dividends if a["date"] <= limit],
                        [a for a in found.splits if a["date"] <= limit], quote.retrieved_at)
    return len(rows)


def _collect_prices(builder, client, tickers, period):
    for ticker, found in _attempt(client, lambda t: client.prices(t, period), tickers):
        if isinstance(found, YahooError):
            builder.missing(ticker, "prices", str(found))
        else:
            add_prices(builder, ticker, found)


# --- company and peers ---------------------------------------------------------------------------

def _collect_company(builder, client, ticker, estimates):
    """Statements, then (unless the study looks back) the estimates and the dates of results."""
    for name, found in _attempt(client, lambda n: client.statement(ticker, n), list(STATEMENT_NAMES)):
        if isinstance(found, YahooError):
            builder.missing(ticker, name, str(found))
        else:
            builder.add_statement(ticker, name, found, builder.now())
    if not estimates:
        for name in list(ESTIMATE_NAMES):
            builder.missing(ticker, name, "estimations non datées : écartées d'une étude rétrospective")
        return
    for name, found in _attempt(client, lambda n: client.estimates(ticker, n), list(ESTIMATE_NAMES)):
        if isinstance(found, YahooError):
            builder.missing(ticker, name, str(found))
        else:
            builder.add_estimates(ticker, name, found, builder.now())


def _collect_earnings(builder, client, ticker):
    try:
        rows = client.earnings_dates(ticker)
    except YahooError as exc:
        builder.missing(ticker, "earnings_dates", str(exc))
        return
    if builder.mode == bd.RETROSPECTIVE:
        rows = [row for row in rows if row["at"] <= builder.asof.isoformat()]
    builder.add_earnings(ticker, rows, builder.now())


def _yahoo_peers(client, sheet, region, cfg):
    """(candidates of the industry of Yahoo, French note): the largest of each region of the configuration."""
    conf, key = settings(cfg), sheet.get("industryKey")
    if not key:
        return [], "industrie inconnue chez Yahoo"
    out = []
    regions = region_table(region, cfg)["peer_regions"]
    per_region = conf["peer_candidates"] if len(regions) == 1 else conf["peers_per_region"]
    for _region, found in _attempt(client, lambda r: client.industry_companies(key, r), regions):
        if not isinstance(found, YahooError):
            out += [ticker for ticker, _weight in found[:per_region]]
    return list(dict.fromkeys(out)), "industrie Yahoo « " + str(sheet.get("industry")) + " »"


def closest(sheet, candidates, limit, factors):
    """The candidates of the closest market value (ratio, in the currency of the company), one line per company.

    ``factors``: {currency: factor to the currency of the company}; a currency without rate is left out."""
    own, names, kept = sheet.get("marketCap"), {sheet.get("longName")}, []
    for ticker, found in candidates:
        factor = factors.get(found.get("currency"))
        if found.get("quoteType") == "EQUITY" and found.get("marketCap") and factor                 and found.get("longName") not in names:
            names.add(found.get("longName"))
            kept.append((abs(math.log(found["marketCap"] * factor / own)) if own else 0.0, ticker))
    return [ticker for _distance, ticker in sorted(kept)[:limit]]


def _factors(client, sheet, candidates, cfg):
    """{quoting currency: factor to the currency of the company} for the market values of the candidates."""
    own, out = major(sheet.get("currency"), cfg)[0], {}
    for code in {found.get("currency") for _ticker, found in candidates if found.get("currency")}:
        theirs = major(code, cfg)[0]
        if theirs == own:
            out[code] = 1.0
            continue
        try:
            out[code] = client.prices(theirs + own + "=X", "1mo").quote.bars[-1].close
        except YahooError:
            continue
    return out


def _resolve_peers(client, ticker, sheet, region, cfg, given):
    """(peers asked, origin, candidate tickers of which only the closest are kept)."""
    if given:
        return list(given), "donnés par l'utilisateur", []
    configured = settings(cfg)["peers"].get(ticker)
    if configured:
        return list(configured), "configuration", []
    candidates, note = _yahoo_peers(client, sheet, region, cfg)
    return [], note, [c for c in candidates if c != ticker]


def _collect_peers(builder, client, ticker, sheet, region, cfg, given):
    """Sheets and annual accounts of the peers; {"tickers", "origin"}."""
    peers, origin, candidates = _resolve_peers(client, ticker, sheet, region, cfg, given)
    sheets = {t: found for t, found in _attempt(client, client.sheet, peers or candidates)}
    for symbol in [t for t, found in sheets.items() if isinstance(found, YahooError)]:
        builder.missing(symbol, "sheet", str(sheets.pop(symbol)))
    if not peers:
        near = [(t, found) for t, found in sheets.items() if region_of(found.get("exchangeTimezoneName"), cfg) == region]
        peers = closest(sheet, near, settings(cfg)["max_peers"], _factors(client, sheet, near, cfg))
        origin += ", même région de cotation, capitalisations les plus proches"
    peers = [t for t in peers if t in sheets]
    for symbol in peers:
        builder.add_sheet(symbol, sheets[symbol], builder.now())
    for symbol, found in _attempt(client, lambda t: client.statement(t, "income_annual"), peers):
        if isinstance(found, YahooError):
            builder.missing(symbol, "income_annual", str(found))
        else:
            builder.add_statement(symbol, "income_annual", found, builder.now())
    return {"tickers": peers, "origin": origin}, {t: sheets[t] for t in peers}


# --- currencies and rate -----------------------------------------------------------------------------

def currency_pairs(sheets, builder_items, cfg):
    """Pairs « FROM/TO » needed to express the accounts and estimates of each company in its quoting currency."""
    pairs = set()
    for sheet in sheets:
        quote = major(sheet.get("currency"), cfg)[0]
        for code in {sheet.get("financialCurrency")} | set(builder_items.get(sheet.get("symbol"), ())):
            if code and quote and code != quote:
                pairs.add((code, quote))
    return sorted(pairs)


def _pair(client, source, target):
    """(ticker, from, to, prices) of a pair, taken the other way round when its rate has too few digits."""
    found = client.prices(source + target + "=X", "1mo")
    if found.quote.bars[-1].close >= MIN_RATE:
        return source, target, found
    return target, source, client.prices(target + source + "=X", "1mo")


def _collect_fx(builder, client, pairs):
    """Last daily rate of each pair; an absent one is a missing item."""
    out = []
    for pair, answer in _attempt(client, lambda p: _pair(client, *p), pairs):
        if isinstance(answer, YahooError):
            builder.missing("".join(pair) + "=X", "prices", str(answer))
            continue
        source, target, found = answer
        symbol = source + target + "=X"
        if add_prices(builder, symbol, found):
            out.append({"from": source, "to": target, "ticker": symbol})
    return out


def _rate(builder, client, currency, cfg, store, history_dir, fetcher):
    """(rate, None) or (None, French reason)."""
    def read(ticker):
        quote = client.prices(ticker, "1mo").quote
        rows, _notes = clean(quote.bars)
        rows, _note = completed(rows, session_of(quote.timezone, cfg), builder.asof, quote.retrieved_at,
                                quote.market_time)
        if not rows:
            raise ValueError("aucune séance terminée")
        return rows[-1]["date"], rows[-1]["close"]
    try:
        return rates.risk_free(currency, builder.asof, cfg, store, history_dir=history_dir, fetcher=fetcher,
                               fallback=read), None
    except rates.RateMissing as exc:
        return None, str(exc)


# --- the whole study ------------------------------------------------------------------------------------

def collect(ticker, asof, cfg, store, *, now, client=None, peers=None, history_dir=None, fetcher=fetch):
    """Bundle of a company at ``asof``. ValueError (French) when the company itself cannot be studied."""
    client = client or EquityClient(settings(cfg)["yahoo"], now=now)
    mode = bd.LIVE if now() - asof <= _LIVE_WINDOW else bd.RETROSPECTIVE
    builder = bd.Builder(ticker, asof, cfg, store, now=now, library="yfinance " + client.version, mode=mode)
    try:
        sheet, own = client.sheet(ticker), client.prices(ticker, settings(cfg)["price_period"])
    except YahooError as exc:
        raise ValueError("Titre " + ticker + " : données de Yahoo indisponibles (" + str(exc) + ")") from exc
    if sheet.get("quoteType") != "EQUITY":
        raise ValueError("Titre " + ticker + " : " + str(sheet.get("quoteType")) + ", une action est attendue")
    builder.add_sheet(ticker, sheet, builder.now())
    if not add_prices(builder, ticker, own):
        raise ValueError("Titre " + ticker + " : aucune séance terminée à l'arrêt")
    _collect_company(builder, client, ticker, estimates=mode == bd.LIVE)
    _collect_earnings(builder, client, ticker)
    region = region_of(own.quote.timezone, cfg)
    place, fund = region_table(region, cfg), sector_etf(sheet, region, cfg)
    peer_block, peer_sheets = _collect_peers(builder, client, ticker, sheet, region, cfg, peers)
    others = [place["benchmark"]] + ([fund] if fund else []) + peer_block["tickers"]
    _collect_prices(builder, client, list(dict.fromkeys(others)), settings(cfg)["price_period"])
    estimates = {ticker: _bundle_currencies(builder, store, ticker)}
    fx = _collect_fx(builder, client, currency_pairs([sheet] + list(peer_sheets.values()), estimates, cfg))
    rate, reason = _rate(builder, client, major(sheet.get("currency"), cfg)[0], cfg, store, history_dir, fetcher)
    if rate is None:
        builder.missing(currency_table(major(sheet.get("currency"), cfg)[0], cfg)[0]["rate"], "rate", reason)
    builder.set(region=region, kind=kind_of(sheet, cfg), peers=peer_block, fx=fx, rate=rate,
                benchmark={"ticker": place["benchmark"], "label": place["benchmark_label"]},
                sector_etf={"ticker": fund} if fund else None,
                calls=[{"kind": c.kind, "ticker": c.ticker, "status": c.status, "rows": c.rows, "note": c.note}
                       for c in client.calls])
    return builder.bundle()


def _bundle_currencies(builder, store, ticker):
    """Currencies of the archived estimates of the company."""
    out = set()
    for entry in builder.items:
        if entry["ticker"] == ticker and entry["name"] in ("eps_estimate", "revenue_estimate"):
            rows = read_rows(store.text(entry["document"]))[1]
            out |= {row["currency"] for row in rows if row.get("currency")}
    return out
