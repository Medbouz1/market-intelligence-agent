"""Cost of equity and cost of capital: CAPM with a documented beta, cost of debt read in the accounts.

The equity premium is what separates the long-run return expected from the market (stable, a parameter) from the
ten-year rate of the day (observed), with a floor: when rates rise the premium narrows. Every choice is a parameter
of ``[equity.capm]``; the result carries its inputs, so that each can be printed.
"""
from __future__ import annotations

from . import returns as rt
from .maths import clamp, known, mean, median, ratio
from .universe import settings


def _tax(profile, rate, conf):
    found = profile["history"]["tax_median"]
    return clamp(found, conf["tax_min"], conf["tax_max"]) if found is not None else rate.get("tax", conf["tax_default"])


def beta(ds, conf):
    """Beta used: mean of the Blume-adjusted beta of the company and of the raw beta of its sector fund."""
    if ds.benchmark is None:
        return {"raw": None, "blume": None, "sector": None, "used": conf["beta_default"], "weeks": 0,
                "note": "indice de référence absent : bêta par défaut"}
    market = rt.series(ds.benchmark.prices)
    own = rt.beta(rt.series(ds.company.prices), market, conf["beta_years"], conf["beta_min_weeks"])
    fund = rt.beta(rt.series(ds.sector_etf.prices), market, conf["beta_years"], conf["beta_min_weeks"]) \
        if ds.sector_etf else None
    blume = None if own is None else conf["blume_weight"] * own["beta"] + 1 - conf["blume_weight"]
    sector = None if fund is None else fund["beta"]
    parts = known([blume, sector])
    found = clamp(mean(parts), conf["beta_min"], conf["beta_max"]) if parts else conf["beta_default"]
    note = None
    if blume is None:
        note = "historique du titre trop court : bêta du secteur" if sector is not None else "bêta par défaut"
    elif sector is None:
        note = "pas de fonds sectoriel : bêta du titre seul"
    return {"raw": None if own is None else own["beta"], "blume": blume, "sector": sector, "used": found,
            "weeks": 0 if own is None else own["weeks"], "r2": None if own is None else own["r2"], "note": note}


def cost_of_debt(ds, rf, conf):
    """(cost before tax, label): interest of the last year over its average debt, kept within a spread over the rate."""
    low, high = rf + conf["debt_spread_min"], rf + conf["debt_spread_max"]
    rows = ds.company.annual
    if len(rows) >= 2 and rows[-1].get("interest_expense") and rows[-1].get("debt") and rows[-2].get("debt"):
        found = rows[-1]["interest_expense"] / mean([rows[-1]["debt"], rows[-2]["debt"]])
        kept = clamp(found, low, high)
        return kept, "charges d'intérêts / dette moyenne" + (" (bornée)" if kept != found else "")
    return rf + conf["debt_spread_default"], "taux sans risque + écart par défaut (intérêts ou dette absents)"


def cost_of_capital(ds, profile, cfg):
    """{rf, beta, erp, ke, kd, tax, weights, wacc, ...}; None without a risk-free rate."""
    if ds.rate is None:
        return None
    conf = settings(cfg)["capm"]
    rf = ds.rate["value"]
    erp = max(conf["erp_min"], ds.rate["market_return"] - rf)
    b = beta(ds, conf)
    ke = rf + b["used"] * erp
    tax = _tax(profile, ds.rate, conf)
    kd, kd_label = cost_of_debt(ds, rf, conf)
    debt = profile["balance"]["debt"]
    value = profile["shares"][0] * ds.price if profile["shares"][0] else None
    debt = debt * ds.company.fx if debt is not None and ds.company.fx is not None else None
    weight = ratio(debt, debt + value) if debt is not None and value else 0.0
    weight = clamp(weight, 0.0, conf["debt_weight_max"])
    return {"rf": rf, "beta": b, "erp": erp, "market_return": ds.rate["market_return"], "ke": ke,
            "kd": kd, "kd_label": kd_label, "tax": tax, "debt_weight": weight, "wacc": (1 - weight) * ke + weight * kd * (1 - tax),
            "formula": "prime de risque = rendement attendu du marché − taux sans risque ; Ke = taux sans risque + bêta × "
                       "prime ; CMPC = (1 − d) × Ke + d × Kd × (1 − impôt)"}


def peers_operating_margin(ds):
    """Median of the last operating margins of the peers, None without any."""
    return median([ratio(p.annual[-1].get("operating_income"), p.annual[-1].get("revenue"))
                   for p in ds.peers if p.annual])
