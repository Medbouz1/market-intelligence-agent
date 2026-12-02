"""The rating: BUY, HOLD or SELL by a written rule, its confidence, and the levels at which it would change.

Two price lines (expected return against the required one; price against the fair range) must agree to leave HOLD.
Then gates: quality, deterioration and risk can only refuse a BUY; a SELL on price needs a confirmation in the
accounts or in the market. A previous rating is kept while the price stays inside a margin (hysteresis). The prose of
the report is written after the rating and can never change it.
"""
from __future__ import annotations

from datetime import date, timedelta

from . import signals as sg
from . import valuation as va
from .maths import solve
from .universe import BALANCE_SHEET_KINDS, settings

BUY, HOLD, SELL, NOT_RATED = "BUY", "HOLD", "SELL", "NR"
FRENCH = {BUY: "achat", HOLD: "conserver", SELL: "vente", NOT_RATED: "non noté"}
FAVOURABLE, NEUTRAL, ADVERSE, OPEN, CLOSED = "favorable", "neutre", "défavorable", "ouverte", "fermée"
HIGH, MEDIUM, LOW = "élevée", "moyenne", "faible"
_STATE = {BUY: FAVOURABLE, SELL: ADVERSE, HOLD: NEUTRAL}


def _line(ident, label, state, **values):
    return {"id": ident, "label": label, "state": state, "decisive": False} | values


# --- price lines ------------------------------------------------------------------------------------------

def price_votes(fair, price, ke, conf, kept=None):
    """(vote of the expected return, vote of the fair range, expected return, excess). ``kept``: a previous rating whose
    thresholds are loosened by the hysteresis."""
    need, buy_need, sell_need, buy_band, sell_band = conf["excess_return"], 0.0, 0.0, 0.0, 0.0
    if kept == BUY:
        buy_need, buy_band = conf["hysteresis_excess"], conf["hysteresis_price"]
    if kept == SELL:
        sell_need, sell_band = conf["hysteresis_excess"], conf["hysteresis_price"]
    expected = va.expected_return(fair["central"], price, ke, conf["convergence"])
    excess = expected - ke
    by_return = BUY if excess >= need - buy_need else SELL if excess <= sell_need - need else HOLD
    by_range = BUY if price <= fair["low"] * (1 + buy_band) else SELL if price >= fair["high"] * (1 - sell_band) else HOLD
    return by_return, by_range, expected, excess


def combined(by_return, by_range):
    return by_return if by_return == by_range else HOLD


def vote_at(valuation, price, cfg, kept=None):
    """Combined vote of the price lines if the share were quoted at ``price``."""
    fair = va.at_price(valuation, price, cfg)
    a, b, _expected, _excess = price_votes(fair, price, valuation["capital"]["ke"], settings(cfg)["rating"], kept)
    return combined(a, b)


def levels(valuation, price, cfg, rated=HOLD):
    """Prices at which the price lines change their vote, accounts and consensus unchanged: ``buy_below`` and
    ``sell_above`` to enter, ``keep`` for the price up to (down to) which the present BUY (SELL) is kept."""
    def boundary(target, kept=None):
        return solve(lambda p: 1.0 if vote_at(valuation, p, cfg, kept) == target else -1.0, 0.02 * price, 8.0 * price,
                     tolerance=price * 1e-5)
    return {"buy_below": boundary(BUY), "sell_above": boundary(SELL),
            "keep": boundary(rated, rated) if rated in (BUY, SELL) else None}


# --- gates --------------------------------------------------------------------------------------------------

def quality_gate(ctx, conf):
    """Quality and balance sheet scores high enough, profits that exist."""
    q, b = ctx["scores"]["quality"], ctx["scores"]["balance"]
    reasons = []
    if ctx["valuation"]["loss_making"]:
        reasons.append("société en perte (" + ctx["valuation"]["loss_reason"] + ")")
    for score, floor in ((q, conf["quality_min"]), (b, conf["balance_min"])):
        if score["score"] is None or score["coverage"] < conf["gate_coverage"]:
            reasons.append("score « " + score["label"] + " » non vérifiable (données manquantes)")
        elif score["score"] < floor:
            reasons.append("score « " + score["label"] + " » inférieur à " + _fr(floor))
    return _line("quality", "Porte qualité", CLOSED if reasons else OPEN, reasons=reasons,
                 values={"quality": q["score"], "balance": b["score"], "quality_min": conf["quality_min"],
                         "balance_min": conf["balance_min"]})


def deterioration_gate(ctx, conf):
    found = sg.active(ctx["signs"])
    unknown = [s["label"] for s in ctx["signs"] if s["state"] == sg.UNKNOWN]
    closed = len(found) >= conf["deterioration_max"]
    return _line("deterioration", "Porte dégradation", CLOSED if closed else OPEN,
                 reasons=[s["label"] for s in found], unknown=unknown,
                 values={"active": len(found), "limit": conf["deterioration_max"], "known": len(ctx["signs"]) - len(unknown)})


def risk_gate(ctx, conf):
    """Balance-sheet danger, turmoil of the share, or data that stop the study."""
    t, reasons = ctx["technical"], []
    risk = ctx["scores"]["risk"]
    if risk["score"] is not None and risk["score"] < conf["risk_min"]:
        reasons.append("score « " + risk["label"] + " » inférieur à " + _fr(conf["risk_min"]))
    vol, usual = t["vol60"], t["vol60_median"]
    if vol is not None and usual is not None and vol >= conf["turmoil_volatility"] and vol >= conf["turmoil_ratio"] * usual:
        reasons.append("volatilité sur 60 séances de " + _fr(100 * vol, 0) + " %, " + _fr(vol / usual, 1)
                       + " fois sa médiane de trois ans : le prix n'est pas stabilisé")
    if ctx["valuation"]["kind"] not in BALANCE_SHEET_KINDS:
        by = {c["id"]: c["value"] for c in ctx["scores"]["balance"]["criteria"]}
        if by.get("net_debt") is not None and by["net_debt"] > conf["leverage_max"]:
            reasons.append("dette nette supérieure à " + _fr(conf["leverage_max"]) + " fois l'EBITDA")
        if by.get("coverage") is not None and by["coverage"] < conf["coverage_min"]:
            reasons.append("résultat opérationnel inférieur à " + _fr(conf["coverage_min"]) + " fois les intérêts")
    return _line("risk", "Porte risque", CLOSED if reasons else OPEN, reasons=reasons,
                 values={"score": risk["score"], "vol60": vol, "vol60_median": usual})


def sell_confirmation(ctx, conf):
    """A SELL on price alone is not enough: weak quality, signs of deterioration or a weak trend must confirm it."""
    reasons = []
    quality, momentum = ctx["scores"]["quality"]["score"], ctx["scores"]["momentum"]["score"]
    if quality is not None and quality < conf["sell_quality"]:
        reasons.append("qualité inférieure à " + _fr(conf["sell_quality"]))
    if len(sg.active(ctx["signs"])) >= conf["sell_signs"]:
        reasons.append(str(len(sg.active(ctx["signs"]))) + " signe(s) de dégradation")
    if momentum is not None and momentum < conf["sell_momentum"]:
        reasons.append("tendance et momentum inférieurs à " + _fr(conf["sell_momentum"]))
    return _line("confirmation", "Confirmation d'une vente", OPEN if reasons else CLOSED, reasons=reasons,
                 values={"quality": quality, "momentum": momentum, "signs": len(sg.active(ctx["signs"]))})


def _fr(x, decimals=1):
    return ("{:." + str(decimals) + "f}").format(x).replace(".", ",")


# --- decision ---------------------------------------------------------------------------------------------------

def previous_rating(entries, ticker, day, conf):
    """Last rating of the company recorded before ``day`` and recent enough to be kept, or None."""
    limit = (date.fromisoformat(day) - timedelta(days=conf["hysteresis_days"])).isoformat()
    found = [e for e in entries if e["ticker"] == ticker and limit <= e["price_date"] < day and e["rating"] in (BUY, HOLD, SELL)]
    return found[-1] if found else None


def decide(ctx, cfg, previous=None):
    """The decision and everything that explains it. ``ctx``: valuation, scores, signs, technical, price."""
    conf, valuation, price = settings(cfg)["rating"], ctx["valuation"], ctx["price"]
    if valuation["fair"] is None or ctx["blocking"]:
        reasons = [c["text"] for c in ctx["blocking"]] or ["aucune méthode de valorisation applicable : "
                                                          + str(valuation["intrinsic"].get("reason"))]
        return {"rating": NOT_RATED, "lines": [], "reasons": reasons, "levels": None, "previous": previous,
                "confidence": {"level": LOW, "points": 0, "reasons": reasons}}
    kept = previous["rating"] if previous else None
    fair, ke = valuation["fair"], valuation["capital"]["ke"]
    by_return, by_range, expected, excess = price_votes(fair, price, ke, conf, kept)
    plain = combined(*price_votes(fair, price, ke, conf)[:2])
    vote = combined(by_return, by_range)
    lines = [_line("return", "Rendement attendu contre rendement exigé", _STATE[by_return],
                   values={"expected": expected, "required": ke, "excess": excess, "need": conf["excess_return"]}),
             _line("range", "Cours contre fourchette de juste valeur", _STATE[by_range],
                   values={"price": price, "low": fair["low"], "central": fair["central"], "high": fair["high"],
                           "margin": 1 - price / fair["central"] if fair["central"] else None})]
    gates = [quality_gate(ctx, conf), deterioration_gate(ctx, conf), risk_gate(ctx, conf)]
    lines += gates
    confirmation = sell_confirmation(ctx, conf)
    rating, decisive = _apply(vote, lines, gates, confirmation, fair, price, conf)
    if vote == SELL or rating == SELL:
        lines.append(confirmation)
    for line in lines:
        line["decisive"] = line["id"] in decisive
    return {"rating": rating, "vote": vote, "lines": lines, "previous": previous,
            "kept_by_hysteresis": bool(kept) and kept == vote and plain != vote and rating == vote,
            "levels": levels(valuation, price, cfg, rating),
            "expected_return": expected, "required_return": ke, "excess_return": excess}


def _apply(vote, lines, gates, confirmation, fair, price, conf):
    """(rating, ids of the lines that decided)."""
    closed = [g["id"] for g in gates if g["state"] == CLOSED]
    signs = next(g for g in gates if g["id"] == "deterioration")["values"]["active"]
    if signs >= conf["deterioration_sell"] and price >= fair["central"]:
        return SELL, ["deterioration", "range"]
    if vote == BUY:
        return (HOLD, closed) if closed else (BUY, ["return", "range"])
    if vote == SELL:
        return (SELL, ["return", "range", "confirmation"]) if confirmation["state"] == OPEN else (HOLD, ["confirmation"])
    neutral = [line["id"] for line in lines[:2] if line["state"] == NEUTRAL]
    return HOLD, neutral or ["return", "range"]


# --- confidence -----------------------------------------------------------------------------------------------------

def _disagreement(centres, rated, price, conf):
    """Doubts raised by two methods that do not say the same thing."""
    own, rel = centres.get("intrinsic"), centres.get("relative")
    if not own or not rel:
        return
    spread = max(own, rel) / min(own, rel)
    for points, limit in ((2, conf["disagreement_strong"]), (1, conf["disagreement"])):
        if spread > limit:
            yield points, "Les deux méthodes s'écartent de plus de " + _fr(100 * (limit - 1), 0) + " %."
            break
    if (rated == BUY and min(own, rel) < price) or (rated == SELL and max(own, rel) > price):
        yield 1, "L'une des deux méthodes place la valeur de l'autre côté du cours."


def confidence(ctx, decision, cfg):
    """(level, points of doubt, reasons): each doubt is a rule, each point lowers the confidence."""
    conf, v = settings(cfg)["rating"], ctx["valuation"]
    doubts = []

    def doubt(points, text):
        doubts.append({"points": points, "text": text})
    for check in ctx["checks"]:
        if check["id"] in conf["doubt_checks"] and check["status"] in ("warning", "missing"):
            doubt(1, check["text"])
    own, rel = v["intrinsic"], v["relative"]
    if own["method"] is None:
        doubt(2, "Valeur intrinsèque non applicable : " + str(own.get("reason")) + ".")
    elif own.get("instead_of"):
        doubt(1, "Flux de trésorerie non applicables (" + own["instead_of"] + ") : résultat résiduel à la place.")
    if "scenarios" not in rel:
        doubt(1, "Valeur relative non calculée : " + str(rel.get("reason")) + ".")
    if v.get("loss_making"):
        doubt(1, "Société en perte : valeur fondée sur le seul chiffre d'affaires comparé.")
    for points, text in _disagreement(v.get("centres") or {}, decision["rating"], ctx["price"], conf):
        doubt(points, text)
    first = next(iter(v["scenarios"].values()))
    if first["factor"] is not None and abs(first["factor"] - 1) > 1e-9:
        doubt(2, "Valeur intrinsèque ramenée à la borne de plausibilité (entre la moitié et le double du cours).")
    if own["method"] == va.DCF and (own["scenarios"]["base"]["value"]["terminal_share"] or 0) > conf["terminal_share"]:
        doubt(1, "Plus de " + _fr(100 * conf["terminal_share"], 0) + " % de la valeur d'entreprise vient d'après l'horizon.")
    fair = v["fair"]
    width = (fair["bull"] - fair["bear"]) / fair["central"] if fair["central"] else 9.9
    if width > conf["wide_range"]:
        doubt(1, "Scénarios très écartés : (Bull − Bear) / juste valeur = " + _fr(100 * width, 0) + " %.")
    covered = min(s["coverage"] for s in ctx["scores"].values())
    if covered < conf["coverage_doubt"]:
        doubt(1, "Un score au moins repose sur moins de " + _fr(100 * conf["coverage_doubt"], 0) + " % de ses critères.")
    near = [p for p in (decision["levels"] or {}).values() if p and abs(p / ctx["price"] - 1) < conf["near_level"]]
    if near:
        doubt(1, "Cours à moins de " + _fr(100 * conf["near_level"], 0) + " % d'un seuil de changement de note.")
    points = sum(d["points"] for d in doubts)
    level = HIGH if points <= conf["confidence_high"] else MEDIUM if points <= conf["confidence_medium"] else LOW
    return {"level": level, "points": points, "reasons": doubts, "high": conf["confidence_high"],
            "medium": conf["confidence_medium"]}


# --- what would change the view ---------------------------------------------------------------------------------------

def invalidation(ctx):
    """Fundamental conditions, each with its figure, that would invalidate the scenarios behind the rating."""
    v, out = ctx["valuation"], []
    eps = ctx["eps"].get("+1y") or {}
    if eps.get("avg") and eps.get("low"):
        out.append({"id": "eps", "text": "consensus de bénéfice de l'exercice suivant sous sa borne basse actuelle",
                    "value": eps["low"], "now": eps["avg"], "unit": "devise/action"})
    own = v["intrinsic"]
    if own["method"] == va.DCF:
        margin = own["inputs"]["margin"]
        out.append({"id": "margin", "text": "marge opérationnelle sous la marge de long terme du scénario Bear",
                    "value": margin["bear"], "now": ctx["operating_margin"], "unit": "%"})
        covered = own["inputs"]["covered"][0]
        if covered.get("low") is not None:
            out.append({"id": "growth", "text": "croissance de l'exercice en cours sous la borne basse du consensus",
                        "value": covered["low"], "now": covered["avg"], "unit": "%"})
    if own["method"] == va.RESIDUAL:
        out.append({"id": "roe", "text": "ROE publié inférieur au coût des fonds propres", "value": v["capital"]["ke"],
                    "now": own["inputs"]["roe_start"], "unit": "%"})
    limit = ctx["deterioration_max"]
    out.append({"id": "signs", "text": "au moins " + str(limit) + " signes de dégradation", "value": limit,
                "now": len(sg.active(ctx["signs"])), "unit": "signes"})
    return out
