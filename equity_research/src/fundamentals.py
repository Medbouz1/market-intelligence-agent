"""
fundamentals.py — Tableaux financiers et ratios NVIDIA (exercices clos fin janvier).

Source : états yfinance. Limites gérées explicitement :
  * Yahoo ne fournit que 4 exercices complets (FY2023→FY2026) ; la colonne
    FY2022 est quasi vide → signalée, non utilisée.
  * Le trimestre clos le 25/10/2026 (T3 FY2027) n'est pas encore intégré aux
    états trimestriels yfinance à la date de collecte ; seuls le CA et le
    résultat net en sont *dérivés* (TTM de `info` − 3 trimestres connus).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from data_loader import load_info, load_statement

INCOME_ROWS = ["Total Revenue", "Cost Of Revenue", "Gross Profit", "Research And Development",
               "Selling General And Administration", "Operating Income", "EBIT", "EBITDA",
               "Net Income", "Diluted EPS", "Diluted Average Shares", "Tax Rate For Calcs",
               "Interest Expense", "Reconciled Depreciation"]
BAL_ROWS = ["Total Assets", "Current Assets", "Current Liabilities", "Inventory", "Accounts Receivable",
            "Accounts Payable", "Cash Cash Equivalents And Short Term Investments", "Total Debt",
            "Stockholders Equity", "Invested Capital", "Goodwill", "Ordinary Shares Number"]
CF_ROWS = ["Operating Cash Flow", "Capital Expenditure", "Free Cash Flow", "Stock Based Compensation",
           "Repurchase Of Capital Stock", "Cash Dividends Paid"]


def _pick(df: pd.DataFrame, rows: list[str]) -> pd.DataFrame:
    return df.reindex(columns=[r for r in rows if r in df.columns])


def fiscal_label(d: pd.Timestamp) -> str:
    """NVIDIA : exercice N clos fin janvier N (ex. 2026-01-31 → FY2026)."""
    return f"FY{d.year}"


def annual_table(ticker="NVDA") -> pd.DataFrame:
    inc = _pick(load_statement(ticker, "income_annual"), INCOME_ROWS)
    bal = _pick(load_statement(ticker, "balance_annual"), BAL_ROWS)
    cf = _pick(load_statement(ticker, "cashflow_annual"), CF_ROWS)
    t = inc.join(bal, how="outer").join(cf, how="outer")
    t = t[t["Total Revenue"].notna()]  # retire l'exercice vide (FY2022)
    t.index = [fiscal_label(d) for d in t.index]
    return t


def quarterly_table(ticker="NVDA", add_derived=True) -> pd.DataFrame:
    inc = _pick(load_statement(ticker, "income_quarterly"), INCOME_ROWS)
    bal = _pick(load_statement(ticker, "balance_quarterly"), BAL_ROWS)
    cf = _pick(load_statement(ticker, "cashflow_quarterly"), CF_ROWS)
    t = inc.join(bal, how="outer").join(cf, how="outer").sort_index()
    t["dérivé"] = False
    if add_derived and ticker == "NVDA":
        info = load_info(ticker)
        known = t["Total Revenue"].dropna()
        last3 = known.iloc[-3:]
        missing = [d for d in t.index if d > known.index.max()]
        if missing and info.get("totalRevenue"):
            d = missing[0]
            t.loc[d, "Total Revenue"] = info["totalRevenue"] - last3.sum()
            ni_ttm = info["profitMargins"] * info["totalRevenue"]
            t.loc[d, "Net Income"] = ni_ttm - t.loc[last3.index, "Net Income"].sum()
            t.loc[d, "Gross Profit"] = info["grossMargins"] * info["totalRevenue"] - t.loc[last3.index, "Gross Profit"].sum()
            t.loc[d, "dérivé"] = True
    return t


def ratios(t: pd.DataFrame, periods_per_year: int = 1) -> pd.DataFrame:
    """Marges, rentabilité, qualité des bénéfices, BFR, liquidité."""
    r = pd.DataFrame(index=t.index)
    rev = t["Total Revenue"]
    r["CA (Md$)"] = rev / 1e9
    r["Croissance CA %"] = 100 * rev.pct_change(periods_per_year if periods_per_year > 1 else 1)
    r["Marge brute %"] = 100 * t["Gross Profit"] / rev
    r["Marge opérationnelle %"] = 100 * t["Operating Income"] / rev
    r["Marge EBITDA %"] = 100 * t["EBITDA"] / rev
    r["Marge nette %"] = 100 * t["Net Income"] / rev
    r["R&D / CA %"] = 100 * t["Research And Development"] / rev
    r["BPA dilué ($)"] = t["Diluted EPS"]
    avg = lambda c: (t[c] + t[c].shift()) / 2
    k = periods_per_year
    r["ROE %"] = 100 * k * t["Net Income"] / avg("Stockholders Equity")
    r["ROA %"] = 100 * k * t["Net Income"] / avg("Total Assets")
    tax = t.get("Tax Rate For Calcs", pd.Series(0.15, index=t.index)).fillna(0.15)
    r["ROIC %"] = 100 * k * t["Operating Income"] * (1 - tax) / avg("Invested Capital")
    fcf = t["Operating Cash Flow"] + t["Capital Expenditure"]
    r["FCF (Md$)"] = fcf / 1e9
    r["FCF après SBC (Md$)"] = (fcf - t["Stock Based Compensation"]) / 1e9
    r["Marge FCF %"] = 100 * fcf / rev
    r["FCF / Résultat net"] = fcf / t["Net Income"]
    r["OCF / Résultat net"] = t["Operating Cash Flow"] / t["Net Income"]
    r["Accruals / Actif moyen %"] = 100 * (t["Net Income"] - t["Operating Cash Flow"]) / avg("Total Assets")
    days = 365 / k
    r["DSO (jours)"] = days * t["Accounts Receivable"] / rev
    r["DIO (jours)"] = days * t["Inventory"] / t["Cost Of Revenue"]
    r["DPO (jours)"] = days * t["Accounts Payable"] / t["Cost Of Revenue"]
    r["Ratio courant"] = t["Current Assets"] / t["Current Liabilities"]
    r["Ratio de liquidité réduite"] = (t["Current Assets"] - t["Inventory"]) / t["Current Liabilities"]
    r["Trésorerie nette (Md$)"] = (t["Cash Cash Equivalents And Short Term Investments"] - t["Total Debt"]) / 1e9
    r["Dette / Capitaux propres"] = t["Total Debt"] / t["Stockholders Equity"]
    r["Couverture intérêts (x)"] = t["Operating Income"] / t["Interest Expense"]
    r["Rachats + dividendes / FCF %"] = -100 * (t["Repurchase Of Capital Stock"] + t["Cash Dividends Paid"]) / fcf
    r["SBC / CA %"] = 100 * t["Stock Based Compensation"] / rev
    r["Capex / CA %"] = -100 * t["Capital Expenditure"] / rev
    return r


def ttm_snapshot(ticker="NVDA") -> dict:
    """Agrégats TTM selon `info` (Yahoo), utilisés pour les multiples actuels."""
    i = load_info(ticker)
    return {k: i.get(k) for k in [
        "currentPrice", "marketCap", "enterpriseValue", "sharesOutstanding", "totalRevenue", "ebitda",
        "operatingCashflow", "freeCashflow", "totalCash", "totalDebt", "trailingEps", "forwardEps",
        "trailingPE", "forwardPE", "trailingPegRatio", "priceToSalesTrailing12Months", "enterpriseToEbitda",
        "grossMargins", "operatingMargins", "profitMargins", "returnOnEquity", "returnOnAssets",
        "beta", "dividendRate", "dividendYield", "bookValue", "priceToBook", "currentRatio",
        "quickRatio", "debtToEquity", "targetMeanPrice", "targetMedianPrice", "targetHighPrice",
        "targetLowPrice", "numberOfAnalystOpinions", "recommendationKey", "fiftyTwoWeekHigh",
        "fiftyTwoWeekLow", "revenueGrowth", "earningsGrowth"]}


def quarterly_ttm(q: pd.DataFrame, col: str) -> pd.Series:
    return q[col].rolling(4, min_periods=4).sum()
