"""Signs of deterioration, each with its rule, its two figures and its threshold. They close the gate of a purchase.

A sign compares the latest figures with a year earlier (or with the last reported years); a sign whose figures are
missing is « inconnu », never counted as good nor as bad.
"""
from __future__ import annotations

from . import events
from . import fundamentals as fu
from .maths import change, median, ratio
from .universe import BALANCE_SHEET_KINDS, settings

YES, NO, UNKNOWN = "oui", "non", "inconnu"


def _sign(ident, label, rule, now, before, value, threshold, worse_below=True, counts=True):
    """A sign: on when ``value`` is at or beyond the threshold, on the bad side. ``counts``: False at a harmless level."""
    state = UNKNOWN
    if value is not None:
        state = YES if counts and (value <= threshold if worse_below else value >= threshold) else NO
    return {"id": ident, "label": label, "rule": rule, "now": now, "before": before, "value": value, "state": state}


def _latest_pair(ds):
    """(latest period, the same one a year before, periods a year) of the quarterly table, else of the annual one."""
    quarters = [row for row in ds.company.quarterly if row.get("revenue") is not None]
    if quarters and fu.reporting_months(ds.company) == 3:
        before = fu.year_before(quarters, quarters[-1])
        if before is not None:
            return quarters[-1], before, 4
    if len(ds.company.annual) >= 2:
        return ds.company.annual[-1], ds.company.annual[-2], 1
    return {}, {}, 1


def revenue(ds, profile, conf):
    """Latest growth of revenue, the sheet when it knows a more recent quarter."""
    last, before, _ = _latest_pair(ds)
    found, derived = change(last.get("revenue"), before.get("revenue")), ds.company.sheet.get("revenueGrowth")
    if profile["ttm"]["basis"] == "sheet" and derived is not None:
        found = derived
    return _sign("revenue", "Chiffre d'affaires en baisse", "variation sur un an de la dernière période publiée",
                 None, None, found, conf["revenue"])


def margin(ds, profile, conf):
    """Operating margin against the mean of the two reports before."""
    now, rows = profile["operating_margin"][0], [r["operating_margin"] for r in profile["annual"]]
    quarters = fu.last_quarters(ds.company)
    reference = rows[-1] if quarters and rows else rows[-2] if len(rows) >= 2 else None
    value = None if now is None or reference is None else now - reference
    return _sign("margin", "Marge opérationnelle en recul", "points de marge sur le dernier exercice",
                 now, reference, value, conf["margin"])


def conversion(ds, profile, conf):
    """Operating cash flow over net income: weak, and weaker than the company's own median."""
    quarters = fu.last_quarters(ds.company)
    ocf, income = (fu._sum(quarters, key) for key in ("ocf", "net_income")) if quarters else (None, None)
    rows = [r["ocf_to_income"] for r in profile["annual"]]
    now = ratio(ocf, income) if income and income > 0 else rows[-1] if rows else None
    usual = median(rows)
    value = None if now is None or usual is None else now - usual
    return _sign("conversion", "Bénéfice moins bien encaissé", "flux d'exploitation / résultat net : sous "
                 + str(conf["conversion_level"]).replace(".", ",") + " et sous la médiane du titre",
                 now, usual, value, conf["conversion_drop"], counts=value is not None and now < conf["conversion_level"])


def _days(pair, balance, flow):
    """(days of the balance item, the same a year before)."""
    last, before, per_year = pair
    found = [ratio(row.get(balance), row.get(flow)) for row in (last, before)]
    return [None if x is None else 365.0 / per_year * x for x in found]


def receivables(ds, profile, conf):
    now, then = _days(_latest_pair(ds), "receivables", "revenue")
    return _sign("receivables", "Créances qui s'allongent", "délai de paiement des clients sur un an",
                 now, then, change(now, then), conf["receivables"], worse_below=False)


def inventory(ds, profile, conf):
    now, then = _days(_latest_pair(ds), "inventory", "cost_of_revenue")
    return _sign("inventory", "Stocks qui s'accumulent", "délai d'écoulement des stocks sur un an",
                 now, then, change(now, then), conf["inventory"], worse_below=False)


def leverage(ds, profile, conf):
    rows = profile["annual"]
    ebitda = profile["ttm"].get("ebitda") or (ds.company.annual[-1].get("ebitda") if ds.company.annual else None)
    debt = profile["balance"]["net_debt"]
    now = ratio(debt, ebitda) if ebitda and ebitda > 0 and debt is not None else None
    before = rows[-1]["net_debt_to_ebitda"] if rows and profile["balance"]["end"] != rows[-1]["end"] else (
        rows[-2]["net_debt_to_ebitda"] if len(rows) >= 2 else None)
    value = None if now is None or before is None else now - before
    return _sign("leverage", "Dette nette qui monte", "dette nette / EBITDA : au-dessus de "
                 + str(conf["leverage_level"]).replace(".", ",") + " et en hausse", now, before, value,
                 conf["leverage_rise"], worse_below=False, counts=value is not None and now > conf["leverage_level"])


def dilution(ds, profile, conf):
    rows = [row for row in ds.company.annual if row.get("shares")]
    now, before = (rows[-1]["shares"], rows[-2]["shares"]) if len(rows) >= 2 else (None, None)
    return _sign("dilution", "Nombre d'actions en hausse", "nombre d'actions sur un an", now, before,
                 change(now, before), conf["dilution"], worse_below=False)


def estimates(ds, conf):
    found = events.revisions(ds)
    return _sign("revisions", "Consensus abaissé", "bénéfice attendu de l'exercice suivant, sur 90 jours", None, None,
                 found.get("+1y"), conf["revisions"])


def profitability(ds, profile, conf):
    """Return on equity of a company whose balance sheet is its business."""
    rows = [r["roe"] for r in profile["annual"] if r["roe"] is not None]
    now, before = (rows[-1], rows[-2]) if len(rows) >= 2 else (None, None)
    return _sign("roe", "Rentabilité des fonds propres en recul", "points de ROE sur le dernier exercice", now, before,
                 None if now is None else now - before, conf["roe"])


def solvency(ds, profile, conf):
    rows = [r["equity_to_assets"] for r in profile["annual"] if r["equity_to_assets"] is not None]
    now, before = (rows[-1], rows[-2]) if len(rows) >= 2 else (None, None)
    return _sign("solvency", "Fonds propres en recul par rapport au bilan", "fonds propres / total du bilan, sur un an",
                 now, before, change(now, before), conf["solvency"])


def evaluate(ds, profile, kind, cfg):
    """Every sign that makes sense for the kind of company."""
    conf = settings(cfg)["signals"]
    if kind in BALANCE_SHEET_KINDS:
        return [revenue(ds, profile, conf), profitability(ds, profile, conf), solvency(ds, profile, conf),
                dilution(ds, profile, conf), estimates(ds, conf)]
    return [revenue(ds, profile, conf), margin(ds, profile, conf), conversion(ds, profile, conf),
            receivables(ds, profile, conf), inventory(ds, profile, conf), leverage(ds, profile, conf),
            dilution(ds, profile, conf), estimates(ds, conf)]


def active(signs):
    return [sign for sign in signs if sign["state"] == YES]
