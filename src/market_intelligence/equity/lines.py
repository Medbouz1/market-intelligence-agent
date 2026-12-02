"""Names of Yahoo mapped to the names of the study: statement lines and fields of the information sheet.

Each of our lines takes the first of its Yahoo lines that has a value for the period. Nothing is added up or
guessed here: an absent line stays absent.
"""
from __future__ import annotations

INCOME = {
    "revenue": ("Total Revenue", "Operating Revenue"),
    "cost_of_revenue": ("Cost Of Revenue", "Reconciled Cost Of Revenue"),
    "gross_profit": ("Gross Profit",),
    "operating_income": ("Operating Income", "Total Operating Income As Reported"),
    "rnd": ("Research And Development",),
    "sga": ("Selling General And Administration",),
    "opex": ("Operating Expense",),
    "total_expenses": ("Total Expenses",),
    "claims": ("Net Policyholder Benefits And Claims",),
    "net_interest_income": ("Net Interest Income",),
    "occupancy": ("Occupancy And Equipment",),
    "professional": ("Professional Expense And Contract Services Expense",),
    "amortisation": ("Depreciation Amortization Depletion Income Statement", "Depreciation And Amortization In Income Statement"),
    "other_noninterest": ("Other Non Interest Expense",),
    "ebitda": ("EBITDA", "Normalized EBITDA"),
    "interest_expense": ("Interest Expense", "Interest Expense Non Operating"),
    "interest_income": ("Interest Income", "Interest Income Non Operating"),
    "pretax": ("Pretax Income",),
    "tax": ("Tax Provision",),
    "tax_rate": ("Tax Rate For Calcs",),
    "net_income": ("Net Income Common Stockholders", "Net Income"),
    "minority_income": ("Minority Interests",),
    "shares_diluted": ("Diluted Average Shares",),
}

BALANCE = {
    "assets": ("Total Assets",),
    "current_assets": ("Current Assets",),
    "current_liabilities": ("Current Liabilities",),
    "inventory": ("Inventory",),
    "receivables": ("Accounts Receivable", "Receivables"),
    "cash": ("Cash Cash Equivalents And Short Term Investments", "Cash And Cash Equivalents"),
    "debt": ("Total Debt",),
    "equity": ("Common Stock Equity", "Stockholders Equity"),
    "minority": ("Minority Interest",),
    "preferred": ("Preferred Stock Equity", "Preferred Stock"),
    "shares": ("Ordinary Shares Number", "Share Issued"),
}

CASHFLOW = {
    "ocf": ("Operating Cash Flow",),
    "capex": ("Capital Expenditure",),
    "fcf": ("Free Cash Flow",),
    "sbc": ("Stock Based Compensation",),
    "buybacks": ("Repurchase Of Capital Stock",),
    "dividends": ("Cash Dividends Paid", "Common Stock Dividend Paid"),
}

FLOWS = frozenset(INCOME) - {"tax_rate", "shares_diluted"} | frozenset(CASHFLOW)

# Fields of the information sheet that the study reads; the others are never archived.
INFO = (
    "symbol", "shortName", "longName", "quoteType", "fullExchangeName", "exchangeTimezoneName", "currency",
    "financialCurrency", "sector", "sectorKey", "industry", "industryKey", "country", "website", "longBusinessSummary",
    "lastFiscalYearEnd", "mostRecentQuarter", "sharesOutstanding", "impliedSharesOutstanding", "marketCap", "totalCash",
    "totalDebt", "totalRevenue", "ebitda", "operatingCashflow", "grossMargins", "operatingMargins", "profitMargins",
    "returnOnEquity", "revenueGrowth", "trailingEps", "trailingPE", "forwardPE", "bookValue", "payoutRatio",
    "currentPrice", "regularMarketPrice", "earningsTimestampStart", "isEarningsDateEstimate", "targetMeanPrice",
    "targetHighPrice", "targetLowPrice",
)

ESTIMATES = {
    "eps_estimate": ("period", "avg", "low", "high", "yearAgoEps", "numberOfAnalysts", "growth", "currency"),
    "revenue_estimate": ("period", "avg", "low", "high", "yearAgoRevenue", "numberOfAnalysts", "growth", "currency"),
    "eps_trend": ("period", "current", "90daysAgo", "currency"),
    "eps_revisions": ("period", "upLast30days", "downLast30days", "currency"),
    "recommendations": ("period", "strongBuy", "buy", "hold", "sell", "strongSell"),
}


def pick(lines, names):
    """{period: value} of the first of ``names`` that has a value, period by period."""
    out = {}
    for name in reversed(names):
        out.update(lines.get(name, {}))
    return out


def periods(lines, mapping):
    """[{"end": ISO date, our line: value, ...}] ascending; a period without any value is left out."""
    columns = {ours: pick(lines, names) for ours, names in mapping.items()}
    days = sorted({day for values in columns.values() for day in values})
    return [{"end": day} | {ours: values[day] for ours, values in columns.items() if day in values} for day in days]


def merge(*tables):
    """Periods of several statements joined on their end date."""
    out = {}
    for rows in tables:
        for row in rows:
            out.setdefault(row["end"], {}).update(row)
    return [out[day] for day in sorted(out)]
