"""Residual income of a bank, an insurer or another company whose balance sheet is its business.

Value of a share = book value + present value of the profits in excess of the cost of equity. Earnings follow the
consensus while it lasts, then the excess return on equity fades every year (documented persistence). There is no
enterprise value and no free cash flow here: debt is the raw material of such companies.
"""
from __future__ import annotations

from .dataset import add_year
from .dcf import YEAR_DAYS
from .forecast import BOUND, SCENARIOS, eps_consensus
from .maths import clamp, known, median, ratio, stdev
from .universe import days_between, settings


def book_value(ds, profile):
    """(book value per share in the quoting currency, date, label), from the sheet, else from the balance sheet."""
    own, row = ds.company, profile["balance"]["row"]
    if own.fx is None:
        return None, None, "taux de change absent"
    if own.sheet.get("bookValue") and own.accounts_currency == own.currency:
        return own.sheet["bookValue"], profile["balance"]["end"], "valeur comptable par action (fiche Yahoo)"
    shares = profile["shares"][0]
    if row.get("equity") and shares:
        return row["equity"] * own.fx / shares, row.get("end"), "capitaux propres / actions"
    return None, None, "valeur comptable absente"


def payout(ds, profile, conf):
    """(share of the profit paid out, label): the sheet, else the last accounts, within bounds."""
    found, label = ds.company.sheet.get("payoutRatio"), "taux de distribution de la fiche Yahoo"
    if not found:
        found, label = profile["annual"][-1]["payout"] if profile["annual"] else None, "dividendes / résultat net"
    if not found:
        return conf["payout_default"], "taux de distribution par défaut"
    return clamp(found, conf["payout_min"], conf["payout_max"]), label


def roe_dispersion(profile, conf):
    found = stdev(known([row["roe"] for row in profile["annual"]]))
    return clamp(found, conf["roe_sigma_min"], conf["roe_sigma_max"]) if found is not None else conf["roe_sigma_default"]


def path(params, ke, persistence):
    """Yearly rows: book value at the start, return on equity, earnings, profit in excess of the cost of equity."""
    rows, end, book, roe = [], params["first_end"], params["book"], params["start"]
    for i in range(params["horizon"]):
        if i < len(params["covered"]):
            roe = params["covered"][i] / book
            source = "consensus"
        else:
            roe = ke + persistence * (roe - ke) + (params["shock"] if i == len(params["covered"]) else 0.0)
            source = "décroissance"
        profit = roe * book
        rows.append({"end": end, "book": book, "roe": roe, "eps": profit, "residual": profit - ke * book,
                     "source": source})
        book += profit * (1 - params["payout"]) if profit > 0 else profit
        end = add_year(end)
    return rows


def build(ds, profile, capital, cfg):
    """{"scenarios": {...}, "inputs": {...}} or {"reason"}: paths of return on equity by rule."""
    conf = settings(cfg)["residual"]
    book, day, label = book_value(ds, profile)
    if not book or book <= 0:
        return {"reason": label if book is None else "valeur comptable négative"}
    eps, trailing = eps_consensus(ds), ratio(profile["ttm"].get("net_income"), profile["shares"][0])
    start = ratio(None if trailing is None else trailing * ds.company.fx, book)
    if start is None and profile["annual"]:
        start = profile["annual"][-1]["roe"]
    if not eps and start is None:
        return {"reason": "ni consensus de bénéfice, ni bénéfice publié"}
    paid, paid_label = payout(ds, profile, conf)
    sigma = roe_dispersion(profile, conf)
    first_end = add_year(ds.company.annual[-1]["end"]) if ds.company.annual else add_year(ds.price_date)
    out = {}
    for name in SCENARIOS:
        params = {"book": book, "covered": [eps[p].get(BOUND[name], eps[p]["avg"]) for p in ("0y", "+1y") if p in eps],
                  "start": start, "payout": paid, "shock": conf["roe_shock"][name] * sigma, "first_end": first_end,
                  "horizon": conf["horizon"]}
        out[name] = {"name": name, "probability": settings(cfg)["scenarios"]["probabilities"][name], "params": params,
                     "persistence": conf["persistence"][name],
                     "years": path(params, capital["ke"], conf["persistence"][name])}
    return {"scenarios": out, "inputs": {
        "book": book, "book_date": day, "book_label": label, "payout": paid, "payout_label": paid_label,
        "roe_sigma": sigma, "roe_history": median([row["roe"] for row in profile["annual"]]), "eps": eps,
        "roe_start": start, "has_consensus": bool(eps)}}


def value(scenario, ke, price_date, persistence=None):
    """{"per_share", "book", "residuals", "terminal", "rows"}: book value plus discounted excess profits.

    The year under way counts for the part of it that remains; after the horizon the excess profit keeps fading."""
    w = scenario["persistence"] if persistence is None else persistence
    years = path(scenario["params"], ke, w)
    first = days_between(price_date, years[0]["end"]) / YEAR_DAYS
    rows, total = [], 0.0
    for i, year in enumerate(years):
        share = clamp(first, 0.0, 1.0) if i == 0 else 1.0
        t = max(0.0, first / 2 if i == 0 else first + i - 0.5)
        present = year["residual"] * share * (1 + ke) ** -t
        total += present
        rows.append(year | {"share": share, "time": t, "present": present})
    horizon = max(0.0, first + len(years) - 1)
    terminal = years[-1]["residual"] * w / (1 + ke - w) * (1 + ke) ** -horizon
    book = scenario["params"]["book"]
    found = book + total + terminal
    return {"per_share": max(0.0, found), "book": book, "residuals": total, "terminal": terminal, "wacc": ke,
            "terminal_share": terminal / found if found > 0 else None, "rows": rows}


def sensitivity(scenario, ke, price_date, ke_steps, persistence_steps):
    """Value per share for each cost of equity (rows) and persistence of the excess return (columns)."""
    kes = [ke + step for step in ke_steps]
    levels = [clamp(scenario["persistence"] + step, 0.0, 0.95) for step in persistence_steps]
    return {"waccs": kes, "growths": levels,
            "values": [[value(scenario, k, price_date, level)["per_share"] for level in levels] for k in kes]}


def implied_roe(book, ke, growth, price):
    """Lasting return on equity that gives the price: price / book = (ROE − g) / (Ke − g); None without meaning."""
    if ke - growth < 0.01 or book <= 0:
        return None
    return growth + price / book * (ke - growth)
