"""Relative value: the multiples of the company against its peers and against its own history.

Each multiple gives the value the share would have at the reference multiple, as a ratio to the price. Only part of
the gap is taken as a mispricing (the rest is a difference of growth, risk or quality): ``[equity.relative]``.
Multiples are recomputed from the archived figures, converted when the accounts are in another currency.
"""
from __future__ import annotations

import bisect
import math
from datetime import date, datetime, timedelta

from . import fundamentals as fu
from .dataset import add_year
from .forecast import eps_consensus
from .maths import clamp, median, percentile_of, quantile, ratio
from .universe import BALANCE_SHEET_KINDS, settings

LABELS = {"pe_forward": "PER prévisionnel", "pe_trailing": "PER sur douze mois", "ev_ebitda": "VE / EBITDA",
          "ev_sales": "VE / chiffre d'affaires", "price_book": "Cours / valeur comptable",
          "pe_own": "PER sur douze mois, histoire du titre"}


# --- multiples of one company ---------------------------------------------------------------------------

def _positive(value, high):
    return value if value is not None and 0 < value <= high else None


def multiples(company, cfg, *, price=None, forward_eps=None):
    """{multiple: value} of a company, in its quoting currency; a figure without meaning is None."""
    conf, sheet, fx = settings(cfg)["relative"], company.sheet, company.fx
    value = sheet.get("marketCap")
    if price is not None and fu.share_count(company)[0]:
        value = price * fu.share_count(company)[0]
    cash, debt, revenue, ebitda = (None if sheet.get(key) is None or fx is None else sheet[key] * fx
                                   for key in ("totalCash", "totalDebt", "totalRevenue", "ebitda"))
    ev = None if value is None or cash is None or debt is None else value + debt - cash
    book = sheet.get("bookValue") if company.accounts_currency == company.currency else None
    quoted = price if price is not None else (sheet.get("currentPrice") or 0.0) * company.scale or None
    trailing = _positive(sheet.get("trailingPE"), conf["max_multiple"])
    if price is not None and sheet.get("trailingEps"):
        trailing = _positive(price / sheet["trailingEps"], conf["max_multiple"])
    forward = _positive(sheet.get("forwardPE"), conf["max_multiple"])
    if price is not None and forward_eps:
        forward = _positive(price / forward_eps, conf["max_multiple"])
    return {"market_value": value, "ev": ev, "pe_forward": forward, "pe_trailing": trailing,
            "ev_ebitda": _positive(ratio(ev, ebitda), conf["max_multiple"]),
            "ev_sales": _positive(ratio(ev, revenue), conf["max_multiple"]),
            "price_book": _positive(ratio(quoted, book), conf["max_multiple"]),
            "operating_margin": sheet.get("operatingMargins"), "roe": sheet.get("returnOnEquity"),
            "revenue_growth": sheet.get("revenueGrowth")}


# --- own history -------------------------------------------------------------------------------------------

def _reported(ds):
    """[(day when known, trailing earnings per share)] from the quarterly announcements, oldest first.

    An announcement counts from the next day on: its time of day is not always given."""
    rows = [row for row in ds.earnings if row.get("reported") is not None]
    if len(rows) < 8:
        return []
    out = []
    for i in range(3, len(rows)):
        last = rows[i - 3:i + 1]
        span = datetime.fromisoformat(last[-1]["at"]) - datetime.fromisoformat(last[0]["at"])
        if timedelta(days=200) <= span <= timedelta(days=330):
            day = datetime.fromisoformat(last[-1]["at"]).date() + timedelta(days=1)
            out.append((day.isoformat(), sum(row["reported"] for row in last)))
    return out


def _annual(ds, cfg):
    """[(day when known, earnings per share)] from the annual accounts, with an assumed publication delay."""
    out, delay = [], timedelta(days=settings(cfg)["annual_lag_days"])
    for row in ds.company.annual:
        shares = row.get("shares_diluted") or row.get("shares")
        if row.get("net_income") is not None and shares and ds.company.fx is not None:
            out.append(((date.fromisoformat(row["end"]) + delay).isoformat(),
                        row["net_income"] * ds.company.fx / shares))
    return out


def _coherent(points, ds, conf):
    """True when the last earnings per share of the series has the scale of the one of the sheet."""
    declared = ds.company.sheet.get("trailingEps")
    if not points or not declared or declared <= 0:
        return bool(points)
    return 1 / conf["eps_scale_tolerance"] <= points[-1][1] / declared <= conf["eps_scale_tolerance"]


def own_history(ds, cfg):
    """Price over trailing earnings since they are known, and its place today; None under a year of history."""
    conf = settings(cfg)["relative"]
    label, points = "bénéfices trimestriels publiés (ajustés, Yahoo)", _reported(ds)
    timing = "Chaque résultat compte à partir du lendemain de sa publication."
    if not _coherent(points, ds, conf):
        label, points = "résultats annuels publiés", _annual(ds, cfg)
        timing = "Chaque exercice compte " + str(settings(cfg)["annual_lag_days"]) + " jours après sa clôture (délai supposé)."
        if not _coherent(points, ds, conf):
            return None
    days, series = [day for day, _ in points], []
    for row in ds.company.prices:
        place = bisect.bisect_right(days, row["date"]) - 1
        if place >= 0 and points[place][1] > 0:
            series.append((row["date"], row["close"] / points[place][1]))
    start = add_year(ds.price_date, -conf["own_years"])
    values = [v for day, v in series if day >= start and v <= conf["max_multiple"]]
    if len(values) < conf["own_min_sessions"] or not series or series[-1][0] != ds.price_date:
        return None
    current = series[-1][1]
    return {"label": label, "timing": timing, "series": series, "current": current, "median": median(values),
            "p25": quantile(values, 0.25), "p75": quantile(values, 0.75), "percentile": percentile_of(values, current),
            "start": max(start, series[0][0])}


# --- value ---------------------------------------------------------------------------------------------------

def _equity_ratio(name, level, own, net_debt):
    """Value of the share over its price if the multiple took the reference level."""
    if name.startswith("ev_"):
        ev, value = own["ev"], own["market_value"]
        return None if not ev or not value else (ev * level / own[name] - net_debt) / value
    return level / own[name]


def names_for(kind, loss_making):
    """Multiples that make sense for a kind of company."""
    if loss_making:
        return ("ev_sales",)
    if kind in BALANCE_SHEET_KINDS:
        return ("pe_forward", "pe_trailing")
    return ("pe_forward", "ev_ebitda")


def _against_peers(names, own, peers, net_debt, conf):
    out = []
    for name in names:
        values = [row[name] for row in peers if row[name] is not None]
        if own[name] is None or len(values) < conf["min_peers"]:
            continue
        level = median(values)
        found = _equity_ratio(name, level, own, net_debt)
        if found is not None and found > 0:
            out.append({"multiple": name, "label": LABELS[name] + ", médiane de " + str(len(values)) + " pairs",
                        "own": own[name], "reference": level, "ratio": found,
                        "bounded": clamp(found, 1 / conf["ratio_cap"], conf["ratio_cap"])})
    return out


def dispersion(history, loss_making, conf):
    """Half the log distance between the quartiles of the own multiple: what the market has paid for the same profit."""
    if loss_making:
        return conf["dispersion_loss"]
    if history is None or not history["p25"] or history["p25"] <= 0:
        return conf["dispersion_default"]
    return clamp(0.5 * math.log(history["p75"] / history["p25"]), conf["dispersion_min"], conf["dispersion_max"])


def _bounds(eps, loss_making):
    """{scenario: factor on the earnings} from the range of the consensus of the next year."""
    row = eps.get("+1y") or {}
    if loss_making or not row.get("avg") or row["avg"] <= 0:
        return {"bear": 1.0, "base": 1.0, "bull": 1.0}
    return {"bear": clamp(row.get("low", row["avg"]) / row["avg"], 0.5, 1.0), "base": 1.0,
            "bull": clamp(row.get("high", row["avg"]) / row["avg"], 1.0, 1.5)}


def at_price(found, price, conf):
    """Relative value of each scenario if the share were quoted at ``price``, everything else unchanged."""
    own, factor = found["own"], price / found["price"]
    value = own["market_value"] * factor
    parts = []
    for part in found["parts"]:
        level = part["reference"] / (part["own"] * factor)
        if part["multiple"].startswith("ev_"):
            ev = value + found["net_debt"]
            if ev <= 0:
                continue
            level = ((own["ev"] * part["reference"] / part["own"]) - found["net_debt"]) / value
        parts.append(clamp(level, 1 / conf["ratio_cap"], conf["ratio_cap"]) if level > 0 else 1 / conf["ratio_cap"])
    if not parts:
        return None
    gap = math.exp(sum(math.log(level) for level in parts) / len(parts))
    base = price * gap ** conf["gap_weight"]
    return {name: base * s["earnings_factor"] * s["multiple_factor"] for name, s in found["scenarios"].items()}


def build(ds, kind, loss_making, cfg):
    """Relative value of each scenario, with every multiple that entered it; {"reason"} when none can be used."""
    conf, eps = settings(cfg)["relative"], eps_consensus(ds)
    own = multiples(ds.company, cfg, price=ds.price, forward_eps=(eps.get("+1y") or {}).get("avg"))
    peers = [multiples(p, cfg) | {"ticker": p.ticker, "name": p.name} for p in ds.peers]
    net_debt = 0.0 if own["ev"] is None else own["ev"] - own["market_value"]
    history = None if loss_making else own_history(ds, cfg)
    parts = _against_peers(names_for(kind, loss_making), own, peers, net_debt, conf)
    if history:
        found = history["median"] / history["current"]
        since = " (médiane depuis " + history["start"][5:7] + "/" + history["start"][:4] + ")"
        parts.append({"multiple": "pe_own", "label": LABELS["pe_own"] + since, "own": history["current"],
                      "reference": history["median"], "ratio": found,
                      "bounded": clamp(found, 1 / conf["ratio_cap"], conf["ratio_cap"])})
    out = {"own": own, "peers": peers, "history": history, "parts": parts, "weight": conf["gap_weight"],
           "price": ds.price, "net_debt": net_debt}
    if not parts:
        return out | {"reason": "aucun multiple comparable (pairs ou histoire insuffisants)"}
    gap = math.exp(sum(math.log(part["bounded"]) for part in parts) / len(parts))
    spread, earnings = dispersion(history, loss_making, conf), _bounds(eps, loss_making)
    base = ds.price * gap ** conf["gap_weight"]
    sign = {"bear": -1, "base": 0, "bull": 1}
    out["scenarios"] = {name: {"per_share": base * earnings[name] * math.exp(sign[name] * spread),
                               "earnings_factor": earnings[name], "multiple_factor": math.exp(sign[name] * spread)}
                        for name in sign}
    return out | {"gap": gap, "dispersion": spread, "base": base}
