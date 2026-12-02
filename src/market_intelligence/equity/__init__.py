"""Equity research: one listed company, its data, its valuation and a rating given by a written rule.

``market-intelligence-equity --ticker NVDA`` collects what yfinance and the official rate sources publish,
archives every document, computes fundamentals, scenarios, scores and the rating (BUY / HOLD / SELL), and
renders a report. The rating is the output of a reproducible method: no advice to anyone, no order.

Every computation is a pure function over plain rows (standard library only); yfinance is imported on the
first call to Yahoo and nowhere else.
"""
METHOD_VERSION = "1.0"
