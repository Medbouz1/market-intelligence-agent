"""Six scores from 0 to 10, every criterion with its formula, its figure and its bounds. Nothing typed by hand.

A criterion is linear between the figure worth 0 and the figure worth 10 (``[equity.scores]``). A score is the weighted
mean of its known criteria; what is missing lowers ``coverage``, hence the confidence, and never the score itself.
"""
from __future__ import annotations

from . import events
from .maths import cagr, change, mean, median, ratio, scale, stdev
from .universe import BALANCE_SHEET_KINDS, settings

ORDER = ("quality", "growth", "valuation", "balance", "momentum", "risk")
LABELS = {"quality": "Qualité", "growth": "Croissance", "valuation": "Valorisation", "balance": "Bilan",
          "momentum": "Tendance et momentum", "risk": "Risque (10 = faible)"}


def criterion(conf, group, ident, label, value, unit, formula):
    """One criterion with the bounds and the weight of the configuration."""
    zero, ten, weight = conf[group][ident]
    return {"id": ident, "label": label, "value": value, "unit": unit, "formula": formula, "zero": zero, "ten": ten,
            "weight": weight, "score": scale(value, zero, ten)}


def total(name, criteria):
    """Weighted mean of the known criteria, and the share of the weights they carry."""
    known = [c for c in criteria if c["score"] is not None]
    weight, full = sum(c["weight"] for c in known), sum(c["weight"] for c in criteria)
    return {"name": name, "label": LABELS[name], "criteria": criteria, "coverage": weight / full if full else 0.0,
            "score": sum(c["score"] * c["weight"] for c in known) / weight if weight else None,
            "missing": [c["label"] for c in criteria if c["score"] is None]}


def _minus(a, b):
    return None if a is None or b is None else a - b


# --- quality ---------------------------------------------------------------------------------------------

def quality(ctx):
    rows, v, c = ctx.profile["annual"], ctx.valuation, ctx.criterion("quality")
    if v["kind"] in BALANCE_SHEET_KINDS:
        roe = median([r["roe"] for r in rows])
        return [c("roe_spread", "ROE médian − coût des fonds propres", _minus(roe, ctx.capital("ke")), "pts",
                  "médiane des ROE annuels − Ke"),
                c("roa", "Rentabilité des actifs", median([r["roa"] for r in rows]), "%", "résultat net / actifs moyens"),
                c("roe_stability", "Stabilité du ROE", stdev([r["roe"] for r in rows]), "écart", "écart-type des ROE annuels"),
                c("dilution", "Nombre d'actions", _share_change(ctx), "%/an", "variation annuelle du nombre d'actions")]
    roic = median([r["roic"] for r in rows])
    margins = [r["operating_margin"] for r in rows]
    return [c("roic_spread", "ROIC médian − coût du capital", _minus(roic, ctx.capital("wacc")), "pts",
              "médiane des ROIC annuels − CMPC"),
            c("margin_peers", "Marge opérationnelle − médiane des pairs",
              _minus(ctx.profile["operating_margin"][0], ctx.peers_margin), "pts", "dernière marge − médiane des pairs"),
            c("conversion", "Bénéfice encaissé", median([r["ocf_to_income"] for r in rows][-3:]), "x",
              "médiane sur 3 ans du flux d'exploitation / résultat net"),
            c("accruals", "Bénéfice non encaissé", rows[-1]["accruals"] if rows else None, "%",
              "(résultat net − flux d'exploitation) / actif moyen, dernier exercice"),
            c("margin_stability", "Stabilité de la marge", stdev(margins), "écart", "écart-type des marges opérationnelles"),
            c("dilution", "Nombre d'actions", _share_change(ctx), "%/an", "variation annuelle du nombre d'actions"),
            c("stock_pay", "Rémunération en actions", rows[-1]["sbc_share"] if rows else None, "%",
              "rémunération en actions / chiffre d'affaires")]


def _share_change(ctx):
    rows = [r for r in ctx.profile["annual"] if r["shares"]]
    return cagr(rows[0]["shares"], rows[-1]["shares"], len(rows) - 1) if len(rows) >= 2 else None


# --- growth --------------------------------------------------------------------------------------------------

def growth(ctx):
    history, c = ctx.profile["history"], ctx.criterion("growth")
    eps, revenue = ctx.eps, ctx.ds.estimates.get("revenue_estimate", {})
    first, second = revenue.get("0y") or {}, revenue.get("+1y") or {}
    expected = change(second.get("avg"), first.get("yearAgoRevenue"))
    return [c("revenue_history", "Chiffre d'affaires, rythme annuel passé", history["revenue_cagr"], "%",
              "taux annuel composé sur les exercices disponibles"),
            c("revenue_last", "Chiffre d'affaires, dernière publication", ctx.sign("revenue"), "%", "variation sur un an"),
            c("revenue_expected", "Chiffre d'affaires attendu, par an sur deux exercices",
              None if expected is None or expected <= -1 else (1 + expected) ** 0.5 - 1, "%",
              "consensus de l'exercice suivant / base publiée, taux annuel"),
            c("eps_expected", "Bénéfice par action attendu, exercice suivant", (eps.get("+1y") or {}).get("growth"), "%",
              "consensus de l'exercice suivant / exercice en cours − 1"),
            c("income_history", "Résultat net, rythme annuel passé", history["income_cagr"], "%", "taux annuel composé"),
            c("revisions", "Révision du consensus en 90 jours", ctx.revisions.get("+1y"), "%",
              "bénéfice attendu de l'exercice suivant / il y a 90 jours − 1")]


# --- valuation -------------------------------------------------------------------------------------------------

def valuation(ctx):
    v, c, price = ctx.valuation, ctx.criterion("valuation"), ctx.ds.price
    fair = v["fair"] or {}
    relative = {p["multiple"]: p for p in v["relative"].get("parts", [])}
    history = v["relative"].get("history")
    implied = (v["intrinsic"].get("implied") or {})
    out = [c("fair_gap", "Juste valeur centrale / cours − 1", change(fair.get("central"), price), "%",
             "moyenne des scénarios pondérée par leurs probabilités / cours − 1"),
           c("pe_peers", "PER des pairs / PER du titre", (relative.get("pe_forward") or {}).get("ratio"), "x",
             "médiane des PER prévisionnels des pairs / PER prévisionnel du titre"),
           c("own_percentile", "Place du PER dans son histoire", None if history is None else history["percentile"], "%",
             "part des séances des 5 dernières années où le PER était plus bas")]
    if v["kind"] in BALANCE_SHEET_KINDS:
        out.append(c("implied_roe", "ROE supposé par le cours − ROE actuel",
                     _minus(implied.get("roe"), implied.get("roe_start")), "pts", "ROE durable implicite − dernier ROE"))
        return out
    out.append(c("implied_return", "Rendement implicite − coût du capital",
                 _minus(implied.get("return"), ctx.capital("wacc")), "pts", "taux qui égalise le scénario central au cours − CMPC"))
    out.append(c("fcf_yield", "Rendement du flux disponible − taux sans risque", ctx.fcf_yield_gap(), "pts",
                 "(flux disponible après rémunération en actions, dernier exercice) / capitalisation − taux sans risque"))
    return out


# --- balance sheet --------------------------------------------------------------------------------------------------

def balance(ctx):
    rows, c, profile = ctx.profile["annual"], ctx.criterion("balance"), ctx.profile
    row = profile["balance"]["row"]
    if ctx.valuation["kind"] in BALANCE_SHEET_KINDS:
        return [c("equity_assets_bank", "Fonds propres / total du bilan", ratio(row.get("equity"), row.get("assets")), "%",
                  "dernier bilan"),
                c("capital_ratio", "Ratio de fonds propres réglementaire", None, "%", "non fourni par Yahoo"),
                c("equity_growth", "Fonds propres, rythme annuel", cagr(rows[0]["equity"], rows[-1]["equity"], len(rows) - 1)
                  if len(rows) >= 2 else None, "%", "taux annuel composé des fonds propres")]
    ebitda = profile["ttm"].get("ebitda") or (ctx.ds.company.annual[-1].get("ebitda") if ctx.ds.company.annual else None)
    debt = profile["balance"]["net_debt"]
    return [c("net_debt", "Dette nette / EBITDA", ratio(debt, ebitda) if ebitda and ebitda > 0 else None, "x",
              "(dette − trésorerie) / EBITDA sur douze mois"),
            c("coverage", "Couverture des intérêts", rows[-1]["coverage"] if rows else None, "x",
              "résultat opérationnel / charges d'intérêts, dernier exercice"),
            c("current", "Liquidité générale", ratio(row.get("current_assets"), row.get("current_liabilities")), "x",
              "actifs courants / passifs courants"),
            c("equity_assets", "Fonds propres / total du bilan", ratio(row.get("equity"), row.get("assets")), "%",
              "dernier bilan"),
            c("fcf_margin", "Flux disponible après rémunération en actions / chiffre d'affaires",
              ratio(rows[-1]["fcf_after_sbc"], rows[-1]["revenue"]) if rows else None, "%", "dernier exercice")]


# --- market ------------------------------------------------------------------------------------------------------------

def momentum(ctx):
    t, c = ctx.technical, ctx.criterion("momentum")
    return [c("trend", "Tendance sur trois unités de temps (0 à 4)", mean([x["score"] for x in t["trends"]]), "",
              "moyenne des scores journalier, hebdomadaire et mensuel"),
            c("momentum", "Momentum 12 mois sans le dernier", t["momentum_12_1"], "%", "rendement, dividendes compris"),
            c("vs_market", "Contre l'indice sur un an", t["vs_market_1y"], "pts", "rendement du titre − rendement de l'indice"),
            c("vs_sector", "Contre le secteur sur trois mois", t["vs_sector_3m"], "pts",
              "rendement du titre − rendement du fonds sectoriel"),
            c("gap_200", "Écart à la moyenne 200 séances", t["gap_200"], "%", "cours / moyenne − 1"),
            c("revision_balance", "Révisions du consensus sur 30 jours", ctx.revisions.get("balance"), "",
              "(hausses − baisses) / total, exercices en cours et suivant")]


def risk(ctx):
    r, c = ctx.risk, ctx.criterion("risk")
    fair = ctx.valuation["fair"]
    width = (fair["bull"] - fair["bear"]) / fair["central"] if fair and fair["central"] > 0 else None
    reactions = events.summary(ctx.reactions)
    return [c("volatility", "Volatilité sur un an", r["performance"].get(1, {}).get("volatility"), "%", "annualisée"),
            c("beta", "Bêta retenu", ctx.beta, "", "voir le coût du capital"),
            c("drawdown", "Baisse maximale sur cinq ans", r["performance"].get(5, {}).get("max_drawdown"), "%",
              "depuis un plus haut de la période"),
            c("shortfall", "Perte moyenne des 5 % pires séances", (r["var"] or {}).get("expected_shortfall"), "%", "sur cinq ans"),
            c("reaction", "Réaction moyenne aux résultats", None if reactions is None else reactions["absolute"], "%",
              "valeur absolue de la variation du lendemain"),
            c("width", "Écart entre scénarios Bear et Bull", width, "%", "(Bull − Bear) / juste valeur centrale"),
            c("liquidity", "Capitaux échangés par jour", _log10(ctx.technical["traded_value"]), "log10",
              "moyenne sur 60 séances, en devise de cotation")]


def _log10(value):
    from math import log10
    return log10(value) if value and value > 0 else None


# --- the six -------------------------------------------------------------------------------------------------------------

class Context:
    """What the criteria read."""

    def __init__(self, ds, profile, valuation_, technical, risk_, signs, reactions, peers_margin, eps, revisions, cfg):
        self.ds, self.profile, self.valuation, self.technical, self.risk = ds, profile, valuation_, technical, risk_
        self.signs, self.reactions, self.peers_margin, self.eps = signs, reactions, peers_margin, eps
        self.revisions, self._conf = revisions, settings(cfg)["scores"]

    def criterion(self, group):
        return lambda ident, *rest: criterion(self._conf, group, ident, *rest)

    def capital(self, key):
        return (self.valuation["capital"] or {}).get(key)

    @property
    def beta(self):
        found = self.valuation["capital"]
        return None if found is None else found["beta"]["used"]

    def sign(self, ident):
        return next((s["value"] for s in self.signs if s["id"] == ident), None)

    def fcf_yield_gap(self):
        rows, shares = self.profile["annual"], self.profile["shares"][0]
        if not rows or rows[-1]["fcf_after_sbc"] is None or not shares or self.ds.rate is None or self.ds.company.fx is None:
            return None
        return rows[-1]["fcf_after_sbc"] * self.ds.company.fx / (shares * self.ds.price) - self.ds.rate["value"]


def evaluate(ctx):
    """{name: score}: the six, in order."""
    builders = {"quality": quality, "growth": growth, "valuation": valuation, "balance": balance, "momentum": momentum,
                "risk": risk}
    return {name: total(name, builders[name](ctx)) for name in ORDER}
