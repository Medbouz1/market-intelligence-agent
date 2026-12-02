"""Three scenarios by rule: revenue, margin, tax and cash conversion over ten fiscal years.

Revenue: growth of the consensus for the years it covers, then a fade to the long-term growth, faster when growth is
high. Margin: the last published margin, moved by half of what the consensus implies, then a straight line to the
company's own median (the peers' when its history is too short). Bear and Bull differ from Base by the dispersion of
the consensus and of the company's own growth and margins. No figure is typed by hand: ``[equity.scenarios]``.
"""
from __future__ import annotations

import math

from .capm import peers_operating_margin
from .dataset import add_year, convert
from .maths import clamp, known, median, stdev
from .universe import settings

SCENARIOS = ("bear", "base", "bull")
BOUND = {"bear": "low", "base": "avg", "bull": "high"}


# --- consensus ---------------------------------------------------------------------------------------

def _gap(row, bound, limit):
    """Relative gap of a bound of a consensus row to its mean, on its own side and within the limit."""
    if row.get(bound) is None or not row.get("avg") or row["avg"] <= 0:
        return None
    found = row[bound] / row["avg"] - 1
    return clamp(found, -limit, 0.0) if bound == "low" else clamp(found, 0.0, limit)


def _bounds(row, eps, conf):
    """{bound: factor to the mean}: the smaller of the gaps of the revenue and earnings consensus (a wide range of revenue
    often comes from definitions, not from disagreement); a documented step when too few analysts answer."""
    if (row.get("numberOfAnalysts") or 0) < conf["thin_consensus"]:
        return {"low": 1 - conf["thin_consensus_offset"], "high": 1 + conf["thin_consensus_offset"]}
    out = {}
    for bound in ("low", "high"):
        gaps = known([_gap(row, bound, conf["consensus_gap_max"]), _gap(eps, bound, conf["consensus_gap_max"])])
        out[bound] = 1 + min(gaps, key=abs) if gaps else 1.0
    return out


def revenue_consensus(ds, cfg):
    """[{"period", "low", "avg", "high", "analysts"}] of growth, first year not yet reported first.

    Growth is taken over the consensus' own base, so that a different definition of revenue (or a currency) does not
    move the path; when the base is the year before the last reported one, that consensus year is already published.
    Each bound grows from the same bound of the year before: the second year never leaves the range of the consensus."""
    conf, earnings = settings(cfg)["scenarios"], ds.estimates.get("eps_estimate", {})
    rows = ds.estimates.get("revenue_estimate", {})
    first, second = rows.get("0y"), rows.get("+1y")
    if not ds.company.annual or not first or not first.get("yearAgoRevenue"):
        return []
    factor = convert(first.get("currency") or ds.company.accounts_currency, ds.company.accounts_currency, ds.fx)
    if factor is None:
        return []
    tolerance, reported = settings(cfg)["checks"]["consensus_base_shift"], ds.company.annual[-1]["revenue"]
    published = abs(first["yearAgoRevenue"] * factor / reported - 1) > tolerance \
        and first.get("avg") and abs(first["avg"] * factor / reported - 1) <= tolerance
    before = dict.fromkeys(("low", "avg", "high"), first["avg"] if published else first["yearAgoRevenue"])
    out = []
    for period, row in (("0y", first), ("+1y", second)):
        if not row or not row.get("avg") or not before["avg"] or (published and period == "0y"):
            continue
        factors = {"avg": 1.0} | _bounds(row, earnings.get(period) or {}, conf)
        level = {bound: row["avg"] * factors[bound] for bound in ("low", "avg", "high")}
        out.append({"period": period, "analysts": row.get("numberOfAnalysts")}
                   | {bound: level[bound] / before[bound] - 1 for bound in level})
        before = level
    return out


def eps_consensus(ds):
    """{"0y"|"+1y": {"low", "avg", "high", "growth", "analysts"}} in the quoting currency."""
    out = {}
    for period in ("0y", "+1y"):
        row = ds.estimates.get("eps_estimate", {}).get(period)
        if not row or row.get("avg") is None:
            continue
        factor = convert(row.get("currency") or ds.company.currency, ds.company.currency, ds.fx)
        if factor is None:
            continue
        base = row.get("yearAgoEps")
        out[period] = {key: row[key] * factor for key in ("low", "avg", "high") if row.get(key) is not None} | {
            "growth": row["avg"] / base - 1 if base and base > 0 else None, "analysts": row.get("numberOfAnalysts")}
    return out


# --- parameters ----------------------------------------------------------------------------------------

def persistence(excess, conf, shift=0.0):
    """Share of the growth in excess of the long term that remains a year later: lower when growth is higher."""
    low, high = conf["persistence_low"], conf["persistence_high"]
    return clamp(low + (high - low) * math.exp(-abs(excess) / conf["persistence_scale"]) + shift, 0.0, 0.95)


def growth_dispersion(history, conf):
    """Dispersion of the company's own annual growth, within the bounds of the configuration."""
    found = stdev(history["growths"])
    return clamp(found, conf["growth_sigma_min"], conf["growth_sigma_max"]) if found is not None \
        else conf["growth_sigma_default"]


def margin_target(ds, profile, conf):
    """{"base", "bear", "bull", "sigma", "label"}: long-term operating margin of each scenario, None without anchor."""
    own = profile["history"]["operating_margins"]
    current = profile["operating_margin"][0]
    peers = peers_operating_margin(ds)
    if len(own) >= conf["margin_min_years"] and median(own) >= conf["margin_floor"]:
        weight = conf["margin_history_weight"]
        base = weight * median(own) + (1 - weight) * current
        label = "retour de " + str(round(100 * weight)) + " % vers la médiane des " + str(len(own)) + " derniers exercices"
    elif peers is not None and peers > 0:
        base, label = peers, "médiane des pairs (historique du titre trop court ou négatif)"
    else:
        return None
    spread = stdev(own)
    sigma = clamp(spread if spread is not None else conf["margin_sigma_max"], conf["margin_sigma_min"],
                  min(conf["margin_sigma_max"], conf["margin_sigma_share"] * base))
    best = max(known(own + [current, base]))
    return {"base": base, "bear": base - sigma, "bull": min(base + sigma, best), "sigma": sigma, "label": label,
            "peers": peers}


def covered_margins(profile, revenue, eps, conf):
    """Operating margin of the years covered by the consensus: last year's, moved by part of the implied change."""
    rows = profile["annual"]
    last = rows[-1]["operating_margin"] if rows else None
    current = profile["operating_margin"][0]
    if last is None or last <= 0:
        return [current for _ in revenue]
    out, margin = [], last
    for year in revenue:
        growth = (eps.get(year["period"]) or {}).get("growth")
        if growth is not None and year["avg"] > -1 and growth > -1:
            implied = clamp((1 + growth) / (1 + year["avg"]), conf["implied_margin_min"], conf["implied_margin_max"])
            margin *= 1 + conf["implied_margin_weight"] * (implied - 1)
        out.append(margin)
    return out


def cash_conversion(ds, conf):
    """(median of free cash flow of the firm after stock compensation over after-tax operating profit, years used)."""
    found = []
    for row in ds.company.annual:
        operating, tax = row.get("operating_income"), row.get("tax_rate")
        fcf = row.get("fcf") if row.get("fcf") is not None else (
            row["ocf"] + row["capex"] if row.get("ocf") is not None and row.get("capex") is not None else None)
        if operating is None or operating <= 0 or tax is None or fcf is None:
            continue
        interest = ((row.get("interest_expense") or 0.0) - (row.get("interest_income") or 0.0)) * (1 - tax)
        found.append((fcf - (row.get("sbc") or 0.0) + interest) / (operating * (1 - tax)))
    if not found:
        return conf["conversion_default"], 0
    return clamp(median(found), conf["conversion_min"], conf["conversion_max"]), len(found)


def terminal_conversion(scenario, growth, wacc, roic, conf):
    """Share of the profit that is cash in the long run: 1 − g / return on new capital."""
    excess = max(0.0, (roic if roic is not None else wacc) - wacc)
    weight = conf["new_capital_excess"][scenario]
    new_capital = wacc + min(weight * excess, weight * conf["new_capital_excess_cap"])
    return clamp(1 - growth / new_capital, conf["conversion_min"], 1.0) if new_capital > 0 else conf["conversion_min"]


def terminal_growth(rate, conf):
    """{scenario: growth}: the ten-year rate less a term premium (what it says of nominal growth), capped, ± a step."""
    base = min(rate["value"] - conf["terminal_growth_gap"], rate["growth_cap"])
    step = conf["terminal_growth_step"]
    return {"bear": max(0.0, base - step), "base": max(0.0, base), "bull": max(0.0, base + step)}


# --- paths -----------------------------------------------------------------------------------------------

def _line(start, end, steps):
    """``steps`` values on the straight line that leaves ``start`` and reaches ``end`` at the last one."""
    return [start + (end - start) * (i + 1) / steps for i in range(steps)]


def fade_start(growths, past, target):
    """Growth from which the fade starts: median of the last covered year, of the mean of the covered years and of the
    past pace, never farther from the long term than the last covered year."""
    last = growths[-1]
    found = median([last, sum(growths) / len(growths)] + ([past] if past is not None else []))
    return clamp(found, min(last, target), max(last, target))


def growth_path(scenario, covered, target, sigma, conf, past=None):
    """Growth of every year: covered years, then the fade; the bear shock falls on the first uncovered year."""
    out = [year.get(BOUND[scenario], year["avg"]) for year in covered]
    current = fade_start(out, past, target) if out else target
    while len(out) < conf["horizon"]:
        excess = current - target
        value = target + persistence(excess, conf, conf["persistence_shift"][scenario]) * excess
        if len(out) == len(covered):
            value += conf["growth_shock"][scenario] * sigma
        current = max(value, conf["growth_floor"])
        out.append(current)
    return out


def start_growth(profile, target, conf):
    """Growth used as a start when there is no consensus: the company's own annual growth, shrunk and bounded."""
    found = profile["history"]["revenue_cagr"]
    if found is None:
        return target
    return target + conf["no_consensus_weight"] * (clamp(found, -conf["no_consensus_cap"], conf["no_consensus_cap"])
                                                   - target)


def build(ds, profile, capital, cfg):
    """{"scenarios": {name: {...}}, "inputs": {...}}, or {"reason"} when a path of cash flows makes no sense."""
    conf = settings(cfg)["scenarios"]
    current = profile["operating_margin"][0]
    if not ds.company.annual or current is None:
        return {"reason": "comptes insuffisants (chiffre d'affaires ou résultat opérationnel absent)"}
    if current <= 0:
        return {"reason": "résultat opérationnel négatif : aucun flux à prolonger"}
    flows = known([row["fcf_after_sbc"] for row in profile["annual"]])
    if flows and sum(1 for flow in flows if flow <= 0) >= len(flows) / 2:
        return {"reason": "flux de trésorerie disponible négatif au moins un exercice sur deux (investissement lourd ou "
                "financement des clients) : sa conversion n'est pas mesurable"}
    target = margin_target(ds, profile, conf)
    if target is None or target["base"] <= 0:
        return {"reason": "aucune marge de long terme positive, ni dans l'histoire du titre, ni chez les pairs"}
    covered, eps = revenue_consensus(ds, cfg), eps_consensus(ds)
    growths, sigma = terminal_growth(ds.rate, conf), growth_dispersion(profile["history"], conf)
    conversion, conversion_years = cash_conversion(ds, conf)
    margins = covered_margins(profile, covered, eps, conf)
    if not covered:
        start, step = start_growth(profile, growths["base"], conf), conf["thin_consensus_offset"]
        covered = [{"period": "sans consensus", "avg": start, "low": start - step, "high": start + step, "analysts": 0}]
        margins = [current]
    first_end = add_year(ds.company.annual[-1]["end"])
    out = {}
    for name in SCENARIOS:
        path = growth_path(name, covered, growths[name], sigma, conf, profile["history"]["revenue_cagr"])
        n, done = conf["horizon"], len(covered)
        margin = margins + _line(margins[-1], target[name], n - done)
        tax = _line(capital["tax"], max(capital["tax"], ds.rate.get("tax", capital["tax"])), n)
        last = terminal_conversion(name, growths[name], capital["wacc"], profile["history"]["roic_median"], conf)
        cash = _line(conversion, last, n)
        out[name] = {"name": name, "probability": conf["probabilities"][name], "terminal_growth": growths[name],
                     "margin_target": target[name], "terminal_conversion": last,
                     "years": _years(ds.company.annual[-1], first_end, path, margin, tax, cash, done)}
    return {"scenarios": out, "inputs": {
        "covered": covered, "eps": eps, "growth_sigma": sigma, "margin": target, "conversion": conversion,
        "conversion_years": conversion_years, "has_consensus": bool(revenue_consensus(ds, cfg)),
        "base_revenue": ds.company.annual[-1]["revenue"], "base_end": ds.company.annual[-1]["end"]}}


def revenue_only(ds, profile, cfg):
    """Base revenue path at the present margin, for a company whose profits cannot be prolonged (what the price needs)."""
    conf = settings(cfg)["scenarios"]
    if not ds.company.annual or ds.rate is None:
        return None
    covered, growths = revenue_consensus(ds, cfg), terminal_growth(ds.rate, conf)
    covered = covered or [{"period": "sans consensus", "avg": start_growth(profile, growths["base"], conf), "analysts": 0}]
    path = growth_path("base", covered, growths["base"], 0.0, conf, profile["history"]["revenue_cagr"])
    n, margin = conf["horizon"], profile["operating_margin"][0]
    if margin is None:
        return None
    return _years(ds.company.annual[-1], add_year(ds.company.annual[-1]["end"]), path, [margin] * n, [0.0] * n,
                  [1.0] * n, len(covered))


def _years(base, first_end, growths, margins, taxes, conversions, covered):
    rows, revenue, end = [], base["revenue"], first_end
    for i, (growth, margin, tax, conversion) in enumerate(zip(growths, margins, taxes, conversions)):
        revenue *= 1 + growth
        profit = revenue * margin * (1 - tax)
        rows.append({"end": end, "growth": growth, "revenue": revenue, "margin": margin, "tax": tax,
                     "conversion": conversion, "profit": profit, "fcff": profit * conversion,
                     "source": "consensus" if i < covered else "décroissance"})
        end = add_year(end)
    return rows

