"""Discounted cash flows of one scenario, its sensitivity, and what the price implies (growth, margin, return).

Flows of the firm after stock compensation, mid-year convention, Gordon-Shapiro terminal value. The flow of the year
under way counts from the date of the balance sheet whose cash and debt are used. Amounts in the currency of the
accounts; the value per share is converted at the archived rate.
"""
from __future__ import annotations

from dataclasses import dataclass

from .maths import clamp, median, solve
from .universe import days_between

YEAR_DAYS = 365.25
MIN_GAP = 0.02                            # discount rate minus long-term growth, at least


@dataclass(frozen=True)
class Bridge:
    """From the value of the firm to a value per share."""
    net_debt: float
    other_claims: float                   # minority interests and preferred shares, book value
    minority_share: float                 # share of the group's profit that belongs to the minorities
    shares: float
    fx: float
    balance_date: str
    valuation_date: str
    price: float


def bridge(ds, profile):
    """``Bridge`` of a study, or None when the balance sheet or the share count is missing."""
    found, shares = profile["balance"], profile["shares"][0]
    if found["net_debt"] is None or not shares or ds.company.fx is None:
        return None
    claims = (found["row"].get("minority") or 0.0) + (found["row"].get("preferred") or 0.0)
    return Bridge(found["net_debt"], claims, minority_share(ds.company.annual), shares, ds.company.fx, found["end"],
                  ds.price_date, ds.price)


def minority_share(annual):
    """Median share of the group's profit that goes to minority interests, between 0 and one half."""
    found = []
    for row in annual:
        taken, own = row.get("minority_income"), row.get("net_income")
        if taken is not None and own is not None and own > 0 and taken < 0:
            found.append(-taken / (own - taken))
    return clamp(median(found), 0.0, 0.5) if found else 0.0


def timing(years, b):
    """[(share of the year's flow counted, years to its middle)], years to the end of the last year."""
    first_end = years[0]["end"]
    left = days_between(b.balance_date, first_end) / YEAR_DAYS
    share = clamp(left, 0.0, 1.0)
    to_end = days_between(b.valuation_date, first_end) / YEAR_DAYS
    start = to_end - share
    out = [(share, max(0.0, (max(start, 0.0) + to_end) / 2 if to_end > 0 else 0.0))]
    out += [(1.0, max(0.0, to_end + i - 0.5)) for i in range(1, len(years))]
    return out, max(0.0, to_end + len(years) - 1)


def value(scenario, wacc, b, growth=None):
    """{"ev", "equity", "per_share", "terminal_share", "rows"} of a scenario at a discount rate; None when the rate is
    too close to the long-term growth."""
    g = scenario["terminal_growth"] if growth is None else growth
    if wacc - g < MIN_GAP:
        return None
    years = scenario["years"]
    moments, last_time = timing(years, b)
    rows, total = [], 0.0
    for year, (share, t) in zip(years, moments):
        factor = (1 + wacc) ** -t
        present = year["fcff"] * share * factor
        total += present
        rows.append(year | {"share": share, "time": t, "factor": factor, "present": present})
    terminal = years[-1]["fcff"] * (1 + g) / (wacc - g) * (1 + wacc) ** -last_time
    ev = total + terminal
    group = ev - b.net_debt
    claims = max(b.other_claims, b.minority_share * group)
    equity = group - claims
    return {"ev": ev, "claims": claims, "equity": equity, "per_share": equity / b.shares * b.fx, "flows": total,
            "terminal": terminal, "terminal_share": terminal / ev if ev > 0 else None, "rows": rows, "wacc": wacc, "growth": g}


def per_share(scenario, wacc, b, growth=None):
    """Value per share, never below zero (limited liability), None when not computable."""
    found = value(scenario, wacc, b, growth)
    return None if found is None else max(0.0, found["per_share"])


def sensitivity(scenario, wacc, b, wacc_steps, growth_steps):
    """{"waccs", "growths", "values"}: value per share for each discount rate (rows) and long-term growth (columns)."""
    waccs = [wacc + step for step in wacc_steps]
    growths = [scenario["terminal_growth"] + step for step in growth_steps]
    return {"waccs": waccs, "growths": growths,
            "values": [[per_share(scenario, w, b, g) for g in growths] for w in waccs]}


# --- what the price implies ----------------------------------------------------------------------------

def _scaled(scenario, factor_of):
    """Scenario whose yearly margin is multiplied by ``factor_of(i)``."""
    years = [year | {"fcff": year["fcff"] * factor_of(i), "margin": year["margin"] * factor_of(i)}
             for i, year in enumerate(scenario["years"])]
    return scenario | {"years": years}


def implied_return(scenario, b):
    """Discount rate that gives the price if the scenario comes true (internal return), or None."""
    return solve(lambda w: (per_share(scenario, w, b) or 0.0) - b.price, scenario["terminal_growth"] + MIN_GAP + 1e-6,
                 0.60)


def with_growth(scenario, growth, base_revenue, kept=0):
    """The scenario with a constant revenue growth after its first ``kept`` years (margins, tax, conversion kept)."""
    years, revenue = [], base_revenue
    for i, year in enumerate(scenario["years"]):
        rate = year["growth"] if i < kept else growth
        revenue *= 1 + rate
        profit = revenue * year["margin"] * (1 - year["tax"])
        years.append(year | {"growth": rate, "revenue": revenue, "profit": profit, "fcff": profit * year["conversion"]})
    return scenario | {"years": years}


def implied_growth(scenario, wacc, b, base_revenue, kept=0):
    """Constant growth of revenue after the first ``kept`` years that gives the price, or None."""
    return solve(lambda g: (per_share(with_growth(scenario, g, base_revenue, kept), wacc, b) or 0.0) - b.price,
                 -0.50, 1.00)


def implied_margin(scenario, wacc, b):
    """Long-term operating margin that gives the price, the factor applied growing with the year, or None."""
    n, target = len(scenario["years"]), scenario["years"][-1]["margin"]

    def found(level):
        return per_share(_scaled(scenario, lambda i: 1 + (level - 1) * (i + 1) / n), wacc, b) or 0.0
    level = solve(lambda x: found(x) - b.price, 0.0, 6.0)
    return None if level is None else level * target


def ramp_margin(years, wacc, growth, b, conversion, tax):
    """Long-term margin that a loss-making company needs for its price: margin rising in a straight line from its
    present level on the given revenue path. None when no level between 0 and 100 % gives the price."""
    n, start = len(years), years[0]["margin"]

    def found(target):
        path = []
        for i, year in enumerate(years):
            margin = start + (target - start) * (i + 1) / n
            profit = year["revenue"] * margin * (1 - tax if margin > 0 else 1)
            path.append(year | {"fcff": profit * (conversion if margin > 0 else 1), "margin": margin})
        return per_share({"terminal_growth": growth, "years": path}, wacc, b) or 0.0
    return solve(lambda x: found(x) - b.price, 0.0, 1.0)
