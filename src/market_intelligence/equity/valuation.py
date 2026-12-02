"""Value of a share: which methods apply to the company, what each gives, and the range that the rating uses.

Intrinsic value (discounted cash flows, or residual income when the balance sheet is the business) and relative
value (multiples), per scenario, then their mean with the weights of the configuration. A method that makes no sense
for the company is not forced: it is named, with the reason, and the other one is used alone.
"""
from __future__ import annotations

from . import capm, dcf, forecast, relative, residual
from .maths import cagr, clamp, ratio
from .universe import BALANCE_SHEET_KINDS, FINANCIAL, REIT, STANDARD, settings

DCF, RESIDUAL = "dcf", "residual"
METHODS = {DCF: "flux de trésorerie actualisés", RESIDUAL: "résultat résiduel (fonds propres + profits excédentaires)",
           "relative": "multiples comparés"}


def refine_kind(kind, profile, cfg):
    """A financial company that is not a bank nor an insurer is treated as a standard one when its equity is a large
    share of its assets (payment networks, asset managers): its debt is not its raw material."""
    share = ratio(profile["balance"]["row"].get("equity"), profile["balance"]["row"].get("assets"))
    if kind == FINANCIAL and share is not None and share >= settings(cfg)["kinds"]["financial_equity_share"]:
        return STANDARD
    return kind


def is_loss_making(ds, profile, kind):
    """(True when profits cannot be prolonged nor compared, French reason)."""
    margin, income = profile["operating_margin"][0], profile["ttm"].get("net_income")
    forward = (forecast.eps_consensus(ds).get("+1y") or {}).get("avg")
    if kind not in BALANCE_SHEET_KINDS and margin is not None and margin <= 0:
        return True, "résultat opérationnel négatif sur les derniers comptes"
    if income is not None and income <= 0 and (forward is None or forward <= 0):
        return True, "résultat net négatif et aucun bénéfice attendu pour l'exercice suivant"
    return False, None


# --- intrinsic value -----------------------------------------------------------------------------------

def _dcf(ds, profile, capital, cfg):
    conf, found, b = settings(cfg)["scenarios"], forecast.build(ds, profile, capital, cfg), dcf.bridge(ds, profile)
    if "reason" in found:
        return {"method": None, "reason": found["reason"]}
    if b is None:
        return {"method": None, "reason": "bilan, nombre d'actions ou taux de change absent"}
    values = {name: dcf.value(s, capital["wacc"], b) for name, s in found["scenarios"].items()}
    if any(v is None for v in values.values()):
        return {"method": None, "reason": "coût du capital trop proche de la croissance à long terme"}
    base = found["scenarios"]["base"]
    years, kept = base["years"], sum(1 for year in base["years"] if year["source"] == "consensus")
    implied = {
        "return": dcf.implied_return(base, b), "covered_until": years[kept - 1]["end"] if kept else None,
        "growth": dcf.implied_growth(base, capital["wacc"], b, found["inputs"]["base_revenue"], kept),
        "base_growth": cagr(years[kept - 1]["revenue"] if kept else found["inputs"]["base_revenue"],
                            years[-1]["revenue"], len(years) - kept),
        "margin": dcf.implied_margin(base, capital["wacc"], b), "base_margin": years[-1]["margin"],
        "history_growth": profile["history"]["revenue_cagr"]}
    scenarios = {name: found["scenarios"][name] | {"value": values[name], "per_share": max(0.0, values[name]["per_share"]),
                                                   "implied_return": dcf.implied_return(found["scenarios"][name], b)}
                 for name in found["scenarios"]}
    return {"method": DCF, "scenarios": scenarios, "inputs": found["inputs"], "bridge": b.__dict__, "implied": implied,
            "sensitivity": dcf.sensitivity(base, capital["wacc"], b, conf["sensitivity_wacc"],
                                           conf["sensitivity_growth"])}


def _residual(ds, profile, capital, cfg):
    conf, found = settings(cfg)["residual"], residual.build(ds, profile, capital, cfg)
    if "reason" in found:
        return {"method": None, "reason": found["reason"]}
    ke = capital["ke"]
    scenarios = {}
    for name, scenario in found["scenarios"].items():
        value = residual.value(scenario, ke, ds.price_date)
        scenarios[name] = scenario | {"value": value, "per_share": value["per_share"]}
    growth = forecast.terminal_growth(ds.rate, settings(cfg)["scenarios"])["base"]
    inputs = found["inputs"]
    implied = {"roe": residual.implied_roe(inputs["book"], ke, growth, ds.price), "growth_used": growth,
               "roe_history": inputs["roe_history"], "roe_start": inputs["roe_start"],
               "price_book": ds.price / inputs["book"]}
    return {"method": RESIDUAL, "scenarios": scenarios, "inputs": inputs, "implied": implied,
            "sensitivity": residual.sensitivity(scenarios["base"], ke, ds.price_date, conf["sensitivity_ke"],
                                                conf["sensitivity_persistence"])}


def _price_needs(ds, profile, capital, cfg):
    """For a loss-making company: operating margin that the price needs in ten years on the consensus revenue path."""
    years, b = forecast.revenue_only(ds, profile, cfg), dcf.bridge(ds, profile)
    if years is None or b is None:
        return None
    conf = settings(cfg)["scenarios"]
    growth = forecast.terminal_growth(ds.rate, conf)["base"]
    conversion = forecast.terminal_conversion("base", growth, capital["wacc"], None, conf)
    tax = ds.rate.get("tax", capital["tax"])
    return {"margin": dcf.ramp_margin(years, capital["wacc"], growth, b, conversion, tax),
            "peers_margin": capm.peers_operating_margin(ds), "margin_now": years[0]["margin"],
            "revenue_last": years[-1]["revenue"], "years": len(years)}


def intrinsic(ds, profile, capital, kind, loss, cfg):
    """Intrinsic value of each scenario, or the reason why the method is not applied."""
    if kind in BALANCE_SHEET_KINDS:
        return _residual(ds, profile, capital, cfg)
    if kind == REIT:
        return {"method": None, "reason": "foncière : l'amortissement comptable n'est pas une dépense, les flux de "
                "trésorerie actualisés ne sont pas appliqués"}
    if loss:
        return {"method": None, "reason": loss + " : aucun flux positif à actualiser",
                "price_needs": _price_needs(ds, profile, capital, cfg)}
    found = _dcf(ds, profile, capital, cfg)
    if found["method"] is None and settings(cfg)["residual"]["fallback"]:
        other = _residual(ds, profile, capital, cfg)
        if other["method"]:
            return other | {"instead_of": found["reason"]}
    return found


# --- the range ---------------------------------------------------------------------------------------------

def bound_factor(values, price, conf):
    """Factor that brings the probability-weighted intrinsic value within the bounds of the configuration around the
    price: beyond them, the gap says more about the model than about the market. 1 when it is within."""
    centre = sum(p * v for p, v in values)
    if centre <= 0:
        return 1.0
    return clamp(centre / price, conf["intrinsic_min"], conf["intrinsic_max"]) * price / centre


def _combine(own, rel, conf, weight, price):
    """{scenario: {"intrinsic", "relative", "value", "probability", ...}} with the methods available."""
    out, probabilities = {}, conf["scenarios"]["probabilities"]
    raw = {name: own["scenarios"][name]["per_share"] for name in probabilities} if own["method"] else None
    factor = bound_factor([(probabilities[n], raw[n]) for n in raw], price, conf["weights"]) if raw else None
    for name, probability in probabilities.items():
        a = raw[name] * factor if raw else None
        b = rel["scenarios"][name]["per_share"] if "scenarios" in rel else None
        if a is None and b is None:
            return None
        share = weight if a is not None and b is not None else 1.0 if a is not None else 0.0
        out[name] = {"probability": probability, "intrinsic": a, "relative": b, "intrinsic_raw": raw[name] if raw else None,
                     "factor": factor, "value": share * (a or 0.0) + (1 - share) * (b or 0.0), "intrinsic_weight": share}
    return out


def fair_range(scenarios):
    """Low, central and high fair value: mid-points between the scenarios, and their probability-weighted mean."""
    bear, base, bull = (scenarios[name]["value"] for name in ("bear", "base", "bull"))
    low, high = sorted((0.5 * (bear + base), 0.5 * (base + bull)))
    return {"low": low, "high": high, "central": sum(s["probability"] * s["value"] for s in scenarios.values()),
            "bear": bear, "base": base, "bull": bull}


def _method_centre(scenarios, key):
    if any(s[key] is None for s in scenarios.values()):
        return None
    return sum(s["probability"] * s[key] for s in scenarios.values())


def evaluate(ds, profile, cfg):
    """Everything about the value of the share; ``fair`` is None when no method can be applied."""
    conf = settings(cfg)
    capital = capm.cost_of_capital(ds, profile, cfg)
    if capital is None or ds.company.fx is None:
        reason = "taux sans risque absent" if capital is None else "taux de change absent"
        return {"kind": ds.kind, "loss_making": False, "capital": capital, "fair": None, "scenarios": None,
                "intrinsic": {"method": None, "reason": reason}, "relative": {"reason": reason, "parts": []}}
    kind = refine_kind(ds.kind, profile, cfg)
    loss, why = is_loss_making(ds, profile, kind)
    own = intrinsic(ds, profile, capital, kind, why if loss else None, cfg)
    rel = relative.build(ds, profile, kind, loss, cfg)
    weight = conf["weights"]["intrinsic_fallback" if own.get("instead_of") else "intrinsic"]
    scenarios = _combine(own, rel, conf, weight, ds.price)
    out = {"kind": kind, "loss_making": loss, "loss_reason": why, "capital": capital, "intrinsic": own, "relative": rel,
           "scenarios": scenarios, "weight": weight, "fair": fair_range(scenarios) if scenarios else None}
    if scenarios:
        out["centres"] = {"intrinsic": _method_centre(scenarios, "intrinsic"),
                          "relative": _method_centre(scenarios, "relative")}
    return out


def at_price(valuation, price, cfg):
    """Fair range if the share were quoted at ``price``, accounts and consensus unchanged (the cost of capital is kept)."""
    rel, known_scenarios = valuation["relative"], valuation["scenarios"]
    levels = relative.at_price(rel, price, settings(cfg)["relative"]) if "scenarios" in rel else None
    raw = [(s["probability"], s["intrinsic_raw"]) for s in known_scenarios.values()]
    factor = bound_factor(raw, price, settings(cfg)["weights"]) if raw[0][1] is not None else None
    scenarios = {}
    for name, s in known_scenarios.items():
        a = None if factor is None else s["intrinsic_raw"] * factor
        b, w = None if levels is None else levels[name], s["intrinsic_weight"]
        scenarios[name] = {"probability": s["probability"], "value": w * (a or 0.0) + (1 - w) * (b or 0.0)}
    return fair_range(scenarios)


def expected_return(value, price, ke, convergence):
    """Expected total return over twelve months when a share of the gap to fair value closes: (1 + Ke) × (1 + c × gap) − 1."""
    return (1 + ke) * (1 + convergence * (value / price - 1)) - 1
