"""Accounts of a company turned into ratios: annual and quarterly tables, twelve trailing months, net debt.

Ratios are fractions (0.25 for 25 %). A ratio whose inputs are missing is None. Averages of balance items use
the two ends of the period. Yahoo gives four years, restated: nothing here is as first reported.
"""
from __future__ import annotations

from .dataset import fiscal_years, reporting_months
from .lines import FLOWS
from .maths import cagr, change, known, mean, median, ratio
from .universe import days_between, epoch_day

QUARTER_SPAN = (255, 295)                 # days between the first and the last end of four consecutive quarters
BALANCE_LAG = 45                          # a sheet more recent than the statements by more than this is used


def _average(rows, i, key):
    if i == 0:
        return None
    return mean([rows[i - 1].get(key), rows[i].get(key)]) if len(known(
        [rows[i - 1].get(key), rows[i].get(key)])) == 2 else None


def capital(row):
    """Invested capital: equity, minority interests and gross debt."""
    if row.get("equity") is None or row.get("debt") is None:
        return None
    return row["equity"] + row["debt"] + (row.get("minority") or 0.0)


def _average_capital(rows, i):
    if i == 0 or capital(rows[i - 1]) is None or capital(rows[i]) is None:
        return None
    return (capital(rows[i - 1]) + capital(rows[i])) / 2


def tax_rate(row):
    """Effective rate of the period: Yahoo's own, else tax / pretax income when both make sense."""
    if row.get("tax_rate") is not None:
        return row["tax_rate"]
    found = ratio(row.get("tax"), row.get("pretax"))
    return found if found is not None and 0 <= found <= 1 else None


def _free_cash(row):
    if row.get("fcf") is not None:
        return row["fcf"]
    if row.get("ocf") is None or row.get("capex") is None:
        return None
    return row["ocf"] + row["capex"]


def _minus(a, b):
    return None if a is None or b is None else a - b


def _days(balance, flow, per_year):
    found = ratio(balance, flow)
    return None if found is None else 365.0 / per_year * found


def ratios(rows, per_year=1, lag=1):
    """One dict of ratios per period. ``per_year``: periods in a year; ``lag``: periods back for growth."""
    out = []
    for i, row in enumerate(rows):
        before = rows[i - lag] if i >= lag else {}
        revenue, profit, fcf = row.get("revenue"), row.get("net_income"), _free_cash(row)
        operating, tax, invested = row.get("operating_income"), tax_rate(row), _average_capital(rows, i)
        nopat = None if operating is None or tax is None else operating * (1 - tax)
        ebitda = row.get("ebitda")
        cash_return = -sum(known([row.get("buybacks"), row.get("dividends")])) if known(
            [row.get("buybacks"), row.get("dividends")]) else None
        out.append({
            "end": row["end"], "revenue": revenue, "net_income": profit, "fcf": fcf,
            "revenue_growth": change(revenue, before.get("revenue")),
            "income_growth": change(profit, before.get("net_income")),
            "gross_margin": ratio(row.get("gross_profit"), revenue), "operating_margin": ratio(operating, revenue),
            "ebitda_margin": ratio(ebitda, revenue), "net_margin": ratio(profit, revenue),
            "rnd_share": ratio(row.get("rnd"), revenue), "sbc_share": ratio(row.get("sbc"), revenue),
            "capex_share": ratio(-row["capex"], revenue) if row.get("capex") is not None else None,
            "tax_rate": tax, "eps": ratio(profit, row.get("shares_diluted") or row.get("shares")),
            "roe": _scaled(ratio(profit, _average(rows, i, "equity")), per_year),
            "roa": _scaled(ratio(profit, _average(rows, i, "assets")), per_year),
            "roic": _scaled(ratio(nopat, invested), per_year),
            "fcf_margin": ratio(fcf, revenue), "fcf_after_sbc": _minus(fcf, row.get("sbc") or 0.0) if fcf is not None else None,
            "fcf_to_income": ratio(fcf, profit) if profit and profit > 0 else None,
            "ocf_to_income": ratio(row.get("ocf"), profit) if profit and profit > 0 else None,
            "accruals": ratio(_minus(profit, row.get("ocf")), _average(rows, i, "assets")),
            "dso": _days(row.get("receivables"), revenue, per_year),
            "dio": _days(row.get("inventory"), row.get("cost_of_revenue"), per_year),
            "dpo": _days(row.get("payables"), row.get("cost_of_revenue"), per_year),
            "current_ratio": ratio(row.get("current_assets"), row.get("current_liabilities")),
            "net_debt": _minus(row.get("debt"), row.get("cash")),
            "net_debt_to_ebitda": ratio(_minus(row.get("debt"), row.get("cash")), _scaled(ebitda, per_year))
            if ebitda and ebitda > 0 else None,
            "debt_to_equity": ratio(row.get("debt"), row.get("equity")) if (row.get("equity") or 0) > 0 else None,
            "coverage": ratio(operating, row.get("interest_expense")) if (row.get("interest_expense") or 0) > 0 else None,
            "equity_to_assets": ratio(row.get("equity"), row.get("assets")),
            "payout": ratio(-row["dividends"], profit) if row.get("dividends") is not None and profit and profit > 0 else None,
            "cash_returned_to_fcf": ratio(cash_return, fcf) if fcf and fcf > 0 else None,
            "shares": row.get("shares"), "equity": row.get("equity")})
    return out


def _scaled(value, factor):
    return None if value is None else value * factor


# --- twelve trailing months -------------------------------------------------------------------------

def last_quarters(company, count=4):
    """The last ``count`` consecutive quarters that have a revenue, [] when Yahoo does not hold them."""
    rows = [row for row in company.quarterly if row.get("revenue") is not None]
    if reporting_months(company) != 3 or len(rows) < count:
        return []
    rows = rows[-count:]
    low, high = (QUARTER_SPAN[0] * (count - 1) / 3, QUARTER_SPAN[1] * (count - 1) / 3)
    return rows if low <= days_between(rows[0]["end"], rows[-1]["end"]) <= high else []


def _sum(rows, key):
    values = [row.get(key) for row in rows]
    return None if None in values else sum(values)


def _from_quarters(rows):
    out = {key: _sum(rows, key) for key in FLOWS}
    return {key: value for key, value in out.items() if value is not None} | {
        "end": rows[-1]["end"], "basis": "quarters", "note": "somme des quatre derniers trimestres publiés"}


def _from_sheet(sheet, end):
    revenue = sheet.get("totalRevenue")
    out = {"revenue": revenue, "ebitda": sheet.get("ebitda"), "ocf": sheet.get("operatingCashflow")}
    for ours, theirs in (("gross_profit", "grossMargins"), ("net_income", "profitMargins")):
        if revenue and sheet.get(theirs) is not None:
            out[ours] = revenue * sheet[theirs]
    return {key: value for key, value in out.items() if value is not None} | {
        "end": end, "basis": "sheet", "note": "douze mois glissants de la fiche Yahoo (trimestre absent des tableaux)"}


def trailing(company):
    """Flows of the last twelve months, with ``basis``: "quarters", "sheet", "annual" or None.

    The information sheet is used only when it is more recent than the statements."""
    quarters, sheet = last_quarters(company), company.sheet
    recent = epoch_day(sheet.get("mostRecentQuarter"))
    last = quarters[-1]["end"] if quarters else company.annual[-1]["end"] if company.annual else None
    if recent and sheet.get("totalRevenue") and (last is None or days_between(last, recent) > BALANCE_LAG):
        return _from_sheet(sheet, recent)
    if quarters:
        return _from_quarters(quarters)
    if company.annual:
        row = company.annual[-1]
        return {key: row[key] for key in FLOWS if row.get(key) is not None} | {
            "end": row["end"], "basis": "annual", "note": "dernier exercice publié (pas de trimestres chez Yahoo)"}
    return {"end": None, "basis": None, "note": "aucun compte publié"}


def derived_quarter(company):
    """Quarter that the sheet knows and the statements do not: twelve months minus three known quarters, or None."""
    ttm, known_quarters = trailing(company), last_quarters(company, 3)
    if ttm["basis"] != "sheet" or not known_quarters:
        return None
    out = {"end": ttm["end"], "derived": True}
    for key in ("revenue", "gross_profit", "net_income"):
        before = _sum(known_quarters, key)
        if before is not None and ttm.get(key) is not None:
            out[key] = ttm[key] - before
    plausible = out.get("revenue") is not None and 0.5 <= out["revenue"] / known_quarters[-1]["revenue"] <= 2.0
    return out if plausible else None


def balance(company):
    """Latest balance: the last statement, or the cash and debt of the sheet when it is more recent."""
    rows = sorted([row for row in company.annual + company.quarterly if row.get("equity") is not None],
                  key=lambda row: row["end"])
    row = dict(rows[-1]) if rows else {}
    out = {"end": row.get("end"), "basis": "statement", "row": row, "cash": row.get("cash"), "debt": row.get("debt")}
    recent, sheet = epoch_day(company.sheet.get("mostRecentQuarter")), company.sheet
    if recent and sheet.get("totalCash") is not None and sheet.get("totalDebt") is not None and (
            out["end"] is None or days_between(out["end"], recent) > BALANCE_LAG):
        out |= {"end": recent, "basis": "sheet", "cash": sheet["totalCash"], "debt": sheet["totalDebt"]}
    out["net_debt"] = _minus(out["debt"], out["cash"])
    return out


def share_count(company):
    """(shares, origin): the number that gives the market value, per quoted line (an ADR counts as one)."""
    sheet = company.sheet
    for key in ("impliedSharesOutstanding", "sharesOutstanding"):
        if sheet.get(key):
            return float(sheet[key]), "fiche Yahoo"
    rows = [row for row in company.annual + company.quarterly if row.get("shares")]
    return (rows[-1]["shares"], "bilan") if rows else (None, None)


# --- summary ----------------------------------------------------------------------------------------

def history(company):
    """What the annual accounts say: medians, dispersion and growth over the years available."""
    table = ratios(company.annual)
    growths = known([row["revenue_growth"] for row in table])
    first, last = (company.annual[0], company.annual[-1]) if company.annual else ({}, {})
    years = len(company.annual) - 1
    return {"years": len(company.annual), "table": table, "growths": growths,
            "revenue_cagr": cagr(first.get("revenue"), last.get("revenue"), years) if years > 0 else None,
            "income_cagr": cagr(first.get("net_income"), last.get("net_income"), years) if years > 0 else None,
            "operating_margins": known([row["operating_margin"] for row in table]),
            "roic_median": median([row["roic"] for row in table]), "roe_median": median([row["roe"] for row in table]),
            "tax_median": median([row["tax_rate"] for row in table][-3:])}


def operating_margin(company):
    """(operating margin of the last four published quarters, else of the last year; its label)."""
    quarters = last_quarters(company)
    found = ratio(_sum(quarters, "operating_income"), _sum(quarters, "revenue")) if quarters else None
    if found is not None:
        return found, "quatre derniers trimestres publiés, au " + quarters[-1]["end"]
    if company.annual:
        row = company.annual[-1]
        return ratio(row.get("operating_income"), row.get("revenue")), "exercice clos le " + row["end"]
    return None, "aucun compte publié"


def year_before(rows, row):
    """Row of the same quarter or half-year one year earlier, or None."""
    return next((other for other in rows if abs(days_between(other["end"], row["end"]) - 365) <= 20), None)


def profile(company):
    """Everything the later stages read about the accounts of a company."""
    quarters = [row for row in company.quarterly if row.get("revenue") is not None]
    return {"annual": ratios(company.annual), "quarterly": ratios(quarters, per_year=4, lag=4)
            if reporting_months(company) == 3 else [], "history": history(company), "ttm": trailing(company),
            "derived_quarter": derived_quarter(company), "balance": balance(company),
            "operating_margin": operating_margin(company), "shares": share_count(company),
            "fiscal_years": fiscal_years(company), "reporting_months": reporting_months(company)}
