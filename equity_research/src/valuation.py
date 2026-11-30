"""
valuation.py — Multiples (actuels, historiques, pairs) et DCF à 3 scénarios.

Toutes les hypothèses DCF sont des HYPOTHÈSES de l'analyste, explicitement
paramétrées dans SCENARIOS ; elles ne proviennent pas de Yahoo Finance sauf
le point de départ (consensus FY2027/FY2028 issu de `revenue_estimate`).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy.optimize import brentq

from data_loader import DATA_DIR, load_csv, load_info, load_prices, load_statement

VAL_DATE = pd.Timestamp("2026-11-27")          # dernière clôture disponible
FY27_END = pd.Timestamp("2027-01-31")


# ------------------------------------------------------------ P/E historique
def ttm_eps_series() -> pd.Series:
    """BPA ajusté (non-GAAP « normalized » Yahoo) TTM, daté au lendemain de la
    publication (publiée après clôture → connue à l'ouverture suivante)."""
    e = load_csv("NVDA_earnings_dates.csv", index_col=0)
    e.index = pd.to_datetime(e.index, utc=True).tz_convert("America/New_York").tz_localize(None).normalize()
    rep = e["Reported EPS"].dropna().sort_index()
    ttm = rep.rolling(4).sum().dropna()
    ttm.index = ttm.index + pd.offsets.BDay(1)
    return ttm


def historical_pe() -> pd.DataFrame:
    px = load_prices("NVDA")["Close"]
    eps = ttm_eps_series().reindex(px.index, method="ffill")
    pe = (px / eps).where(eps > 0)
    return pd.DataFrame({"Close": px, "EPS_TTM_adj": eps, "PE_TTM": pe}).dropna()


def pe_stats(pe: pd.Series) -> pd.DataFrame:
    rows = {}
    last = pe.iloc[-1]
    for lbl, yrs in [("3 ans", 3), ("5 ans", 5), ("Max dispo.", 100)]:
        s = pe[pe.index >= pe.index[-1] - pd.DateOffset(years=yrs)]
        rows[lbl] = {"début": s.index[0].date(), "moyenne": s.mean(), "médiane": s.median(),
                     "p10": s.quantile(0.1), "p90": s.quantile(0.9), "min": s.min(), "max": s.max(),
                     "percentile actuel %": 100 * (s < last).mean()}
    return pd.DataFrame(rows).T


# ------------------------------------------------------------- multiples
def fx_twd() -> float:
    try:
        fx = pd.read_csv(DATA_DIR / "FX_USDTWD_daily.csv", index_col=0)["Close"]
        return float(fx.dropna().iloc[-1])
    except Exception:  # noqa: BLE001
        return np.nan


def current_multiples(ticker: str) -> dict:
    i = load_info(ticker)
    px, sh = i["currentPrice"], i["sharesOutstanding"]
    fx = fx_twd() if i.get("financialCurrency") == "TWD" else 1.0
    mcap = i["marketCap"]
    cash, debt = i.get("totalCash", 0) / fx, i.get("totalDebt", 0) / fx
    ev = mcap - cash + debt
    rev, ebitda = i["totalRevenue"] / fx, i["ebitda"] / fx
    ebit = i["operatingMargins"] * rev
    fcf_lev = (i.get("freeCashflow") or np.nan) / fx
    fwd_g = None
    out = {"Cours ($)": px, "Capitalisation (Md$)": mcap / 1e9, "VE (Md$)": ev / 1e9,
           "P/E TTM": i.get("trailingPE"), "P/E forward": i.get("forwardPE"),
           "PEG (Yahoo, TTM)": i.get("trailingPegRatio"), "P/S TTM": mcap / rev,
           "VE/EBITDA": ev / ebitda, "VE/EBIT": ev / ebit,
           "FCF yield (FCF levered Yahoo) %": 100 * fcf_lev / mcap,
           "Earnings yield TTM %": 100 / i["trailingPE"] if i.get("trailingPE") else np.nan,
           "Earnings yield fwd %": 100 / i["forwardPE"] if i.get("forwardPE") else np.nan,
           "Marge brute %": 100 * i["grossMargins"], "Marge op. %": 100 * i["operatingMargins"],
           "Marge nette %": 100 * i["profitMargins"], "ROE %": 100 * (i.get("returnOnEquity") or np.nan),
           "Croissance CA (dernier trim. a/a) %": 100 * (i.get("revenueGrowth") or np.nan),
           "Beta Yahoo (5 ans mensuel)": i.get("beta"),
           "Devise états financiers": i.get("financialCurrency"), "Taux USD/TWD utilisé": fx if fx != 1 else None}
    return out


def nvda_extra_multiples() -> dict:
    """Compléments NVDA : FCF TTM recalculé (OCF TTM Yahoo − capex des 4 derniers
    trimestres publiés), PEG sur croissance consensus, P/E sur FY2027E."""
    i = load_info("NVDA")
    cf = load_statement("NVDA", "cashflow_quarterly")
    capex4 = -cf["Capital Expenditure"].dropna().iloc[-4:].sum()
    fcf = i["operatingCashflow"] - capex4
    ee = load_csv("NVDA_earnings_estimate.csv", index_col=0)
    eps27, eps28 = ee.loc["0y", "avg"], ee.loc["+1y", "avg"]
    g = eps28 / eps27 - 1
    return {"FCF TTM approx. (Md$)": fcf / 1e9, "FCF yield TTM approx. %": 100 * fcf / i["marketCap"],
            "BPA FY2027E consensus": eps27, "BPA FY2028E consensus": eps28,
            "P/E FY2027E": i["currentPrice"] / eps27, "P/E FY2028E": i["currentPrice"] / eps28,
            "Croissance BPA FY28E/FY27E %": 100 * g,
            "PEG (P/E FY27E / croissance FY28E)": (i["currentPrice"] / eps27) / (100 * g),
            "Capex 4 trim. (Md$)": capex4 / 1e9}


def peer_table() -> pd.DataFrame:
    return pd.DataFrame({t: current_multiples(t) for t in ["NVDA", "AMD", "AVGO", "TSM"]})


# ------------------------------------------------------------------ DCF
@dataclass
class Scenario:
    name: str
    growth: list[float]            # croissance CA FY2028 → FY2036
    fcf_margin_start: float        # marge FCF après SBC FY2028
    fcf_margin_end: float          # marge FCF après SBC FY2036
    wacc: float
    g_term: float
    note: str = ""


@dataclass
class DCFInputs:
    rev_fy27e: float               # consensus CA FY2027 (Yahoo)
    rev_9m_fy27: float             # CA publié T1–T3 FY2027
    net_cash: float
    shares: float
    price: float
    fy28_consensus_growth: float
    years: list[str] = field(default_factory=lambda: [f"FY{y}" for y in range(2028, 2037)])


def dcf_inputs() -> DCFInputs:
    from fundamentals import quarterly_table
    i = load_info("NVDA")
    re = load_csv("NVDA_revenue_estimate.csv", index_col=0)
    q = quarterly_table()
    nine = q.loc[q.index > pd.Timestamp("2026-01-31"), "Total Revenue"].sum()
    return DCFInputs(rev_fy27e=re.loc["0y", "avg"], rev_9m_fy27=nine,
                     net_cash=i["totalCash"] - i["totalDebt"], shares=i["sharesOutstanding"],
                     price=i["currentPrice"], fy28_consensus_growth=re.loc["+1y", "growth"])


def run_dcf(sc: Scenario, inp: DCFInputs, wacc: float | None = None, g: float | None = None,
            price: float | None = None) -> dict:
    wacc = sc.wacc if wacc is None else wacc
    g = sc.g_term if g is None else g
    n = len(sc.growth)
    margins = np.linspace(sc.fcf_margin_start, sc.fcf_margin_end, n)
    rev = [inp.rev_fy27e]
    for gr in sc.growth:
        rev.append(rev[-1] * (1 + gr))
    rev = np.array(rev[1:])
    fcf = rev * margins
    stub_t = (FY27_END - VAL_DATE).days / 365.25
    stub_rev = inp.rev_fy27e - inp.rev_9m_fy27
    stub_fcf = stub_rev * sc.fcf_margin_start
    t = stub_t + np.arange(1, n + 1) - 0.5          # convention mi-exercice
    disc = (1 + wacc) ** -t
    pv = fcf * disc
    tv = fcf[-1] * (1 + g) / (wacc - g)
    pv_tv = tv * (1 + wacc) ** -(stub_t + n)
    pv_stub = stub_fcf * (1 + wacc) ** -stub_t
    ev = pv.sum() + pv_tv + pv_stub
    eq = ev + inp.net_cash
    vps = eq / inp.shares
    return {"scénario": sc.name, "WACC": wacc, "g": g, "VE (Md$)": ev / 1e9,
            "VA flux (Md$)": (pv.sum() + pv_stub) / 1e9, "VA terminale (Md$)": pv_tv / 1e9,
            "% VE terminale": 100 * pv_tv / ev, "Valeur/action ($)": vps,
            "Potentiel vs cours %": 100 * (vps / (price or inp.price) - 1),
            "table": pd.DataFrame({"CA (Md$)": rev / 1e9, "Croissance %": 100 * np.array(sc.growth),
                                   "Marge FCF %": 100 * margins, "FCF (Md$)": fcf / 1e9,
                                   "t (années)": t, "Facteur actu.": disc, "VA FCF (Md$)": pv / 1e9},
                                  index=inp.years),
            "stub": {"CA T4 FY27 (Md$)": stub_rev / 1e9, "FCF (Md$)": stub_fcf / 1e9, "t": stub_t}}


def sensitivity(sc: Scenario, inp: DCFInputs, waccs, gs) -> pd.DataFrame:
    m = pd.DataFrame(index=[f"{100*w:.1f} %" for w in waccs], columns=[f"{100*x:.1f} %" for x in gs], dtype=float)
    for w in waccs:
        for x in gs:
            m.loc[f"{100*w:.1f} %", f"{100*x:.1f} %"] = run_dcf(sc, inp, w, x)["Valeur/action ($)"] if w > x + 0.005 else np.nan
    m.index.name, m.columns.name = "WACC", "g terminal"
    return m


def implied_return(sc: Scenario, inp: DCFInputs) -> float:
    """Taux d'actualisation qui égalise la valeur DCF du scénario au cours actuel
    (« rendement implicite » si le scénario se réalise)."""
    f = lambda w: run_dcf(sc, inp, wacc=w)["Valeur/action ($)"] - inp.price
    try:
        return brentq(f, sc.g_term + 0.006, 0.60)
    except ValueError:
        return np.nan


def wacc_capm(rf: float, beta: float, erp: float, kd_pre=0.045, tax=0.17, w_debt=0.01) -> dict:
    ke = rf + beta * erp
    return {"rf": rf, "beta": beta, "ERP": erp, "Ke": ke, "Kd après IS": kd_pre * (1 - tax),
            "poids dette": w_debt, "WACC": (1 - w_debt) * ke + w_debt * kd_pre * (1 - tax)}
