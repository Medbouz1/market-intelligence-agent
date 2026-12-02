"""Income statement of one period as a flow diagram (Sankey): nodes in columns, and the links between them.

From the revenue down to the net income, by kind of company. Every amount comes from the accounts; a label ending in
« (solde) » is the difference of two published lines. Any loss on the way changes the layout: what came in, what was spent.
"""
from __future__ import annotations

import re

from .dataset import reporting_months
from .fundamentals import year_before
from .maths import change, known
from .universe import BANK, FINANCIAL, INSURER, REIT, STANDARD

SMALL = 0.002                               # of the revenue: smaller amounts are not drawn
SEGMENTS = (0.90, 1.02)                     # sum of the published segments over the revenue, outside it they are left out
_NUMBER = r"(\d[\d\s]*(?:,\d+)?)\s*(Md|M)\s?[^\s;]{1,4}"
_SEGMENT = re.compile(r"^([^:]{2,40}?)\s*:\s*" + _NUMBER + r"(?:\s*;\s*un an avant\s*:\s*" + _NUMBER + r")?\s*\.?$")


# --- amounts of a period -------------------------------------------------------------------------------------
# A step is (result, moves): result = (id, label, amount), move = (id, label of a cost, label of a gain, amount, parts).
# The amount of a move is positive for a cost and negative for a gain; parts = [(id, label, amount)].

def _closing(row, start):
    """Last step, from a result to the net income."""
    net, pretax, tax = row["net_income"], row.get("pretax"), row.get("tax")
    if pretax is None or tax is None:
        moves = [("rest", "Impôt, intérêts et autres (solde)", "Autres produits (solde)", start - net, ())]
    else:
        moves = [("financial", "Intérêts et autres (solde)", "Autres produits (solde)", start - pretax, ()),
                 ("tax", "Impôt", "Crédit d'impôt", tax, ()),
                 ("rest", "Minoritaires et autres (solde)", "Autres après impôt (solde)", pretax - tax - net, ())]
    return ("net", "Résultat net", net), moves


def _standard(row, kind):
    """Company or property company: gross profit, operating income, net income, when they are published."""
    steps, start = [], row["revenue"]
    gross, cost = ("Revenus nets des immeubles", "Charges des immeubles") if kind == REIT else ("Marge brute", "Coût des ventes")
    if row.get("gross_profit") is not None:
        steps.append((("gross", gross, row["gross_profit"]), [("cost", cost, cost, start - row["gross_profit"], ())]))
        start = row["gross_profit"]
    if row.get("operating_income") is not None:
        parts = [("rnd", "Recherche et développement", row.get("rnd")),
                 ("sga", "Frais commerciaux et généraux", row.get("sga"))]
        steps.append((("operating", "Résultat opérationnel", row["operating_income"]),
                      [("opex", "Charges opérationnelles", "Autres produits opérationnels", start - row["operating_income"], parts)]))
        start = row["operating_income"]
    return steps + [_closing(row, start)]


def _bank(row):
    places = known([row.get(key) for key in ("occupancy", "professional", "amortisation")])
    parts = [("staff", "Personnel et administration", row.get("sga")),
             ("places", "Locaux, prestataires, amortissements", sum(places) if places else None),
             ("other_costs", "Autres frais", row.get("other_noninterest"))]
    found = known([amount for _, _, amount in parts])
    opex, pretax = row.get("opex", sum(found) if found else None), row["pretax"]
    moves = [] if opex is None else [("opex", "Frais de fonctionnement", "Frais de fonctionnement", opex, parts)]
    moves.append(("risk", "Coût du risque et autres (solde)" if moves else "Frais et coût du risque (solde)",
                  "Autres produits (solde)", row["revenue"] - (opex or 0.0) - pretax, ()))
    return [(("pretax", "Résultat avant impôt", pretax), moves), _closing(row, pretax)]


def _insurer(row):
    claims, pretax, total = row["claims"], row["pretax"], row.get("total_expenses")
    other = None if total is None else total - claims
    moves = [("claims", "Prestations et sinistres", "Prestations et sinistres", claims, ())]
    if other is not None:
        moves.append(("expenses", "Frais et autres charges (solde)", "Autres produits (solde)", other, ()))
    moves.append(("other", "Autres charges (solde)", "Autres produits (solde)",
                  row["revenue"] - claims - (other or 0.0) - pretax, ()))
    return [(("pretax", "Résultat avant impôt", pretax), moves), _closing(row, pretax)]


def _steps(row, kind):
    """Steps of a period, None without a revenue and a net income. A missing line leads to a shorter cascade."""
    if not row.get("revenue") or row["revenue"] <= 0 or row.get("net_income") is None:
        return None
    if row.get("pretax") is not None:
        if kind == INSURER and row.get("claims") is not None:
            return _insurer(row)
        if kind in (BANK, INSURER) or kind == FINANCIAL and row.get("operating_income") is None:
            return _bank(row)
    return _standard(row, kind)


def _sources(row, kind):
    """Two origins of the revenue of a bank."""
    interest = row.get("net_interest_income")
    if kind not in (BANK, FINANCIAL) or interest is None or not 0 < interest < row["revenue"]:
        return []
    return [("interest", "Marge nette d'intérêts", interest),
            ("fees", "Commissions et autres (solde)", row["revenue"] - interest)]


def _parts(cost, parts):
    """Known parts of a cost with their rest, [] when they exceed it or when only one thing is known."""
    found = [part for part in parts if part[2] is not None and part[2] > 0]
    rest = cost - sum(amount for _, _, amount in found)
    if not found or rest < -0.005 * cost:
        return []
    if rest > 0.005 * cost:
        found.append(("rest_of_opex", "Autres charges (solde)", rest))
    return found if len(found) > 1 else []


def _amounts(row, kind):
    """{id: signed amount} of a period, {} when it cannot be read: the base of the changes over one year."""
    steps = _steps(row, kind)
    if steps is None:
        return {}
    out = {"revenue": row["revenue"]} | {i: amount for i, _, amount in _sources(row, kind)}
    for result, moves in steps:
        out[result[0]] = result[2]
        for i, _, _, amount, parts in moves:
            out[i] = amount
            out |= {p: value for p, _, value in _parts(amount, parts)}
    return out


# --- diagram ---------------------------------------------------------------------------------------------------

class _Diagram:
    def __init__(self, before):
        self.before, self.nodes, self.links = before, [], []

    def add(self, ident, label, value, column, tone, order, sign=1):
        base = self.before.get(ident)
        self.nodes.append({"id": ident, "label": label, "value": value, "column": column, "tone": tone, "order": order,
                           "growth": None if base is None else change(value, sign * base)})
        return ident, value

    def match(self, sources, targets):
        """Links that pour the sources into the targets, in order."""
        left = [list(source) for source in sources]
        for target, need in targets:
            while left and need > 0:
                taken = min(need, left[0][1])
                if taken > 0:
                    self.links.append([left[0][0], target, taken])
                need -= taken
                left[0][1] -= taken
                if left[0][1] <= 0:
                    left.pop(0)

    def done(self, layout):
        self.nodes.sort(key=lambda node: (node["column"], node["order"]))
        return {"layout": layout, "nodes": self.nodes, "links": self.links}


def _cascade(row, kind, steps, before):
    """Every result is positive: revenue, then one column per result, its costs under it."""
    d, floor = _Diagram(before), SMALL * row["revenue"]
    previous = d.add("revenue", "Chiffre d'affaires" if kind == STANDARD else "Revenus", row["revenue"], 0,
                     "revenue", 1)
    for i, label, amount in _sources(row, kind):
        d.match([d.add(i, label, amount, -1, "revenue", 1)], [("revenue", amount)])
    for k, ((ident, label, amount), moves) in enumerate(steps, 1):
        moves = [m for m in moves if abs(m[3]) >= floor]
        gains = [d.add(i, gain, -value, k - 1, "profit", 0, -1) for i, _, gain, value, _ in moves if value < 0]
        costs = [(d.add(i, cost, value, k, "cost", 2), parts) for i, cost, _, value, parts in moves if value > 0]
        result = d.add(ident, label, amount, k, "profit", 1)
        d.match([previous] + gains, [cost for cost, _ in costs] + [result])
        for cost, parts in costs:
            d.match([cost], [d.add(i, name, value, k + 1, "cost", 3) for i, name, value in _parts(cost[1], parts)])
        previous = result
    return d.done("cascade")


def _two_sides(row, kind, steps, before):
    """A loss on the way: what came in (revenue, gains, net loss) and what was spent."""
    d, floor, net = _Diagram(before), SMALL * row["revenue"], row["net_income"]
    came = [d.add("revenue", "Chiffre d'affaires", row["revenue"], 0, "revenue", 0)]
    spent = [("net", "Résultat net", net, "profit")] if net > 0 else []
    for _result, moves in steps:
        for i, cost, gain, value, parts in moves:
            if value <= -floor:
                came.append(d.add(i, gain, -value, 0, "profit", 1, -1))
            elif value >= floor:
                spent += [(p, name, part, "cost") for p, name, part in _parts(value, parts)] or [(i, cost, value, "cost")]
    if net < 0:
        came.append(d.add("net", "Perte nette", -net, 0, "cost", 2, -1))
    total = sum(value for _, _, value, _ in spent)
    middle = d.add("total", "Total dépensé" if net < 0 else "Total", total, 1, "revenue", 0)
    d.match(came, [middle])
    d.match([middle], [d.add(i, label, value, 2, tone, n) for n, (i, label, value, tone) in enumerate(spent)])
    return d.done("two_sides")


def build(row, before, kind):
    """Diagram of a period, None without a revenue and a net income."""
    steps = _steps(row, kind)
    if steps is None:
        return None
    positive = all(result[2] > 0 for result, _ in steps)
    return (_cascade if positive else _two_sides)(row, kind, steps, _amounts(before or {}, kind))


def statement(company, kind):
    """Diagram of the latest published period: the last quarter when Yahoo holds quarters, else the last year."""
    years = company.annual[-1:]
    quarters = company.quarterly[-1:] if reporting_months(company) == 3 else []
    for rows, table, basis in ((quarters, company.quarterly, "quarter"), (years, company.annual, "year")):
        if not rows or basis == "quarter" and years and rows[0]["end"] < years[0]["end"]:
            continue
        before = year_before(table, rows[0])
        found = build(rows[0], before, kind)
        if found:
            return found | {"end": rows[0]["end"], "basis": basis, "before": before["end"] if before else None,
                            "currency": company.accounts_currency, "segments": None}
    return None


# --- segments ------------------------------------------------------------------------------------------------------

def _amount(number, unit):
    return round(float(re.sub(r"\s", "", number).replace(",", ".")) * {"Md": 1e9, "M": 1e6}[unit])


def segment(text):
    """(label, amount, amount a year before or None) of « Produits : 1,07 Md$ ; un an avant : 384 M$ », else None."""
    found = _SEGMENT.match(text)
    if not found:
        return None
    label, now, unit, past, past_unit = found.groups()
    return label.strip(), _amount(now, unit), _amount(past, past_unit) if past else None


def with_segments(flow, items):
    """Diagram whose revenue is split by the published segments, when their sum is close to it."""
    parts = [found for found in (segment(item["text"]) for item in items or ()) if found]
    if flow is None or len(parts) < 2:
        return flow
    revenue = next(node["value"] for node in flow["nodes"] if node["id"] == "revenue")
    total = sum(amount for _, amount, _ in parts)
    if not SEGMENTS[0] <= total / revenue <= SEGMENTS[1]:
        return flow | {"segments": "refused"}
    if revenue - total > 0.005 * revenue:
        parts.append(("Autres (solde)", revenue - total, None))
    d = _Diagram({})
    d.nodes = [node for node in flow["nodes"] if node["column"] >= 0]
    d.links = [link for link in flow["links"] if link[1] != "revenue"]
    fit = min(1.0, revenue / total)
    for n, (label, amount, past) in enumerate(parts):
        d.add("segment" + str(n), label, amount, -1, "revenue", n)
        d.nodes[-1]["growth"] = change(amount, past)
        d.links.append(["segment" + str(n), "revenue", amount * fit])
    return flow | d.done(flow["layout"]) | {"segments": "published"}
