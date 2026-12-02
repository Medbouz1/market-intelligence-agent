"""Controls of the data of a study: identity, units, currencies, coherence, age. Nothing is corrected here.

Each control is ``{"id", "status", "text", "values"}`` with a status ok, warning, missing or blocking, and a French
text that can be printed. A blocking control stops the valuation, never silently.
"""
from __future__ import annotations

from ..fmt import number as fr
from . import fundamentals as fu
from .dataset import convert
from .universe import days_between, settings

OK, WARNING, MISSING, BLOCKING = "ok", "warning", "missing", "blocking"
EXTREME_MOVE, MARKET_MOVE = 0.20, 0.03


def _item(ident, status, text, **values):
    return {"id": ident, "status": status, "text": text, "values": values}


def _pct(x, decimals=1):
    return fr(100 * x, decimals, sign=True) + " %"


def market_value(ds, cfg):
    """Price times shares against Yahoo's market value: a wrong unit or share count (ADR) shows here."""
    conf, shares, declared = settings(cfg)["checks"], fu.share_count(ds.company)[0], ds.company.sheet.get("marketCap")
    if not shares or not declared:
        return _item("market_value", MISSING, "Capitalisation : nombre d'actions ou capitalisation absent de la fiche.")
    sheet_price = ds.company.sheet.get("currentPrice") or ds.company.sheet.get("regularMarketPrice")
    price = sheet_price * ds.company.scale if sheet_price else ds.price
    gap = price * shares / declared - 1
    status = BLOCKING if abs(gap) > conf["marketcap_blocking"] else WARNING if abs(gap) > conf["marketcap_warning"] else OK
    return _item("market_value", status, "Cours × nombre d'actions comparé à la capitalisation de Yahoo : écart "
                 + _pct(gap) + ".", price=price, shares=shares, declared=declared, gap=gap)


def currencies(ds):
    """Accounts in another currency than the quotation (ADR, dual listing): a rate must be archived."""
    own = ds.company
    if own.accounts_currency == own.currency:
        return _item("currency", OK, "Comptes et cours dans la même devise (" + own.currency + ").")
    if own.fx is None:
        return _item("currency", BLOCKING, "Comptes en " + own.accounts_currency + ", cours en " + own.currency
                     + " : aucun taux de change archivé, valorisation impossible.")
    return _item("currency", WARNING, "Comptes en " + own.accounts_currency + ", cours en " + own.currency
                 + " : tous les montants sont convertis au dernier taux (" + fr(own.fx, 5) + ").", fx=own.fx)


def estimate_currency(ds):
    """Currency of the estimates: converted when a rate exists, left out otherwise."""
    out = []
    for name, label in (("eps_estimate", "bénéfice par action"), ("revenue_estimate", "chiffre d'affaires")):
        codes = {row.get("currency") for row in ds.estimates.get(name, {}).values() if row.get("currency")}
        for code in sorted(codes - {ds.company.currency, ds.company.accounts_currency}):
            known = convert(code, ds.company.currency, ds.fx) is not None
            out.append(_item("estimate_currency", WARNING if known else MISSING, "Consensus de " + label + " en " + code
                             + (" : converti." if known else " : aucun taux archivé, consensus écarté.")))
    return out


def trailing_revenue(ds, cfg):
    """Twelve months of the statements against those of the information sheet, when both cover the same quarter."""
    quarters, declared = fu.last_quarters(ds.company), ds.company.sheet.get("totalRevenue")
    ttm = fu.trailing(ds.company)
    if not quarters or not declared or ttm["basis"] != "quarters":
        return None
    gap = ttm["revenue"] / declared - 1
    status = WARNING if abs(gap) > settings(cfg)["checks"]["revenue_warning"] else OK
    return _item("trailing_revenue", status, "Chiffre d'affaires sur douze mois : tableaux comparés à la fiche, écart "
                 + _pct(gap) + ".", statements=ttm["revenue"], sheet=declared, gap=gap)


def consensus_base(ds, cfg):
    """Base of the consensus (year ago) against the last reported year: same definition, same fiscal year?"""
    row = ds.estimates.get("revenue_estimate", {}).get("0y") or {}
    if not row.get("yearAgoRevenue") or not ds.company.annual:
        return _item("consensus_base", MISSING, "Consensus de chiffre d'affaires absent ou sans base de comparaison.")
    factor = convert(row.get("currency") or ds.company.accounts_currency, ds.company.accounts_currency, ds.fx)
    if factor is None:
        return _item("consensus_base", MISSING, "Consensus de chiffre d'affaires dans une devise sans taux archivé.")
    reported = ds.company.annual[-1]["revenue"]
    gap = row["yearAgoRevenue"] * factor / reported - 1
    status = WARNING if abs(gap) > settings(cfg)["checks"]["consensus_base_warning"] else OK
    text = "Base du consensus comparée au dernier exercice publié : écart " + _pct(gap)
    text += "." if status == OK else " ; définitions différentes du chiffre d'affaires, ou exercices décalés."
    return _item("consensus_base", status, text, consensus=row["yearAgoRevenue"] * factor, reported=reported, gap=gap)


def analysts(ds, cfg):
    row = ds.estimates.get("eps_estimate", {}).get("+1y") or {}
    count = row.get("numberOfAnalysts")
    if not count:
        return _item("analysts", MISSING, "Aucun consensus de bénéfice par action pour l'exercice suivant.")
    thin = count < settings(cfg)["checks"]["thin_consensus"]
    return _item("analysts", WARNING if thin else OK, "Consensus de bénéfice de l'exercice suivant : "
                 + str(int(count)) + " analyste(s).", count=count)


def statement_age(ds, cfg):
    """Age of the latest figures at the cutoff."""
    ttm = fu.trailing(ds.company)
    if ttm["end"] is None:
        return _item("statement_age", BLOCKING, "Aucun compte publié chez Yahoo : étude impossible.")
    age = days_between(ttm["end"], ds.asof.date().isoformat())
    status = WARNING if age > settings(cfg)["checks"]["stale_statement_days"] else OK
    return _item("statement_age", status, "Derniers comptes utilisés : " + ttm["end"][8:] + "/" + ttm["end"][5:7] + "/"
                 + ttm["end"][:4] + " (" + str(age) + " jours), " + ttm["note"] + ".", end=ttm["end"], age=age)


def eps_coherence(ds):
    """Yahoo's trailing earnings per share against net income over shares."""
    ttm, shares, declared = fu.trailing(ds.company), fu.share_count(ds.company)[0], ds.company.sheet.get("trailingEps")
    if ttm.get("net_income") is None or not shares or not declared or ds.company.fx is None:
        return None
    own = ttm["net_income"] * ds.company.fx / shares
    gap = own / declared - 1 if declared > 0 else None
    if gap is None:
        return None
    return _item("eps", WARNING if abs(gap) > 0.25 else OK, "Résultat net sur douze mois / actions comparé au bénéfice "
                 "par action de Yahoo : écart " + _pct(gap) + ".", own=own, declared=declared, gap=gap)


def price_jumps(ds):
    """Daily moves beyond 20 %: confirmed by the market of the day, or to be checked."""
    rows, market = ds.company.prices, {}
    if ds.benchmark:
        for before, row in zip(ds.benchmark.prices, ds.benchmark.prices[1:]):
            market[row["date"]] = row["close"] / before["close"] - 1
    found = []
    for before, row in zip(rows, rows[1:]):
        move = row["close"] / before["close"] - 1
        if abs(move) > EXTREME_MOVE:
            found.append({"date": row["date"], "move": move,
                          "confirmed": abs(market.get(row["date"], 0.0)) > MARKET_MOVE})
    if not found:
        return _item("price_jumps", OK, "Aucune variation quotidienne au-delà de 20 % sur l'historique.")
    last = found[-1]
    return _item("price_jumps", WARNING, str(len(found)) + " variation(s) quotidienne(s) au-delà de 20 % ; la dernière le "
                 + last["date"][8:] + "/" + last["date"][5:7] + "/" + last["date"][:4] + " (" + _pct(last["move"])
                 + "). À rapprocher d'une annonce ; les divisions sont déjà ajustées.", moves=found)


def history_depth(ds, cfg):
    years, sessions = len(ds.company.annual), len(ds.company.prices)
    short = years < 3 or sessions < settings(cfg)["min_sessions"]
    return _item("history", WARNING if short else OK, str(years) + " exercices et " + str(sessions)
                 + " séances disponibles.", years=years, sessions=sessions)


def peers(ds):
    if not ds.peers:
        return _item("peers", MISSING, "Aucune société comparable : la valeur relative s'appuie sur la seule histoire du titre.")
    return _item("peers", OK if len(ds.peers) >= 3 else WARNING, str(len(ds.peers)) + " sociétés comparables ("
                 + ds.peers_origin + ").", tickers=[p.ticker for p in ds.peers])


def rate(ds):
    if ds.rate is None:
        reason = next((m["reason"] for m in ds.missing if m["id"].endswith("/rate")), "taux absent")
        return _item("rate", BLOCKING, "Taux sans risque : " + reason + ".")
    text = "Taux sans risque " + ds.rate["instrument"] + " : " + fr(100 * ds.rate["value"], 2) + " % ("
    text += ds.rate["source"] + ")" + (" ; " + ds.rate["note"] if ds.rate.get("note") else "") + "."
    return _item("rate", WARNING if ds.rate.get("note") else OK, text, value=ds.rate["value"], date=ds.rate["date"])


def run(ds, cfg):
    """Every control of a study, in the order of the report."""
    found = [market_value(ds, cfg), currencies(ds), *estimate_currency(ds), rate(ds), statement_age(ds, cfg),
             history_depth(ds, cfg), trailing_revenue(ds, cfg), eps_coherence(ds), consensus_base(ds, cfg),
             analysts(ds, cfg), peers(ds), price_jumps(ds)]
    return [item for item in found if item is not None]


def blocking(found):
    return [item for item in found if item["status"] == BLOCKING]
