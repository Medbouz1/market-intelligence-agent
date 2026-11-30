"""
quant.py — Statistiques de rendement et de risque.

Taux sans risque : ^IRX (T-bill 13 semaines, % annualisé) converti en taux
journalier ; pour le WACC on utilise ^TNX (Treasury 10 ans).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from data_loader import load_prices

ANN = 252


def rf_daily(index: pd.DatetimeIndex) -> pd.Series:
    irx = load_prices("^IRX")["Close"].reindex(index).ffill().bfill() / 100
    return (1 + irx) ** (1 / ANN) - 1


def rf_10y_last() -> tuple[float, pd.Timestamp]:
    t = load_prices("^TNX")["Close"].dropna()
    return float(t.iloc[-1] / 100), t.index[-1]


def max_drawdown(eq: pd.Series) -> float:
    return float((eq / eq.cummax() - 1).min())


def perf_stats(r: pd.Series, rf: pd.Series | None = None, periods: int = ANN) -> dict:
    """r : rendements simples périodiques."""
    r = r.dropna()
    if len(r) < 2:
        return {}
    rf = (rf.reindex(r.index).fillna(0) if rf is not None else pd.Series(0.0, index=r.index))
    eq = (1 + r).cumprod()
    years = len(r) / periods
    cagr = eq.iloc[-1] ** (1 / years) - 1
    vol = r.std() * np.sqrt(periods)
    ex = r - rf
    sharpe = ex.mean() / r.std() * np.sqrt(periods) if r.std() > 0 else np.nan
    downside = np.sqrt((np.minimum(ex, 0) ** 2).mean()) * np.sqrt(periods)
    sortino = ex.mean() * periods / downside if downside > 0 else np.nan
    mdd = max_drawdown(eq)
    return {"CAGR %": 100 * cagr, "Vol. ann. %": 100 * vol, "Sharpe": sharpe, "Sortino": sortino,
            "Max DD %": 100 * mdd, "Calmar": cagr / abs(mdd) if mdd < 0 else np.nan,
            "Rendement total %": 100 * (eq.iloc[-1] - 1)}


def var_cvar(r: pd.Series, levels=(0.95, 0.99)) -> pd.DataFrame:
    """VaR / CVaR journalières : historique, paramétrique gaussienne, Cornish-Fisher."""
    r = r.dropna()
    mu, sd, s, k = r.mean(), r.std(), stats.skew(r), stats.kurtosis(r)
    rows = []
    for a in levels:
        q = 1 - a
        h = np.quantile(r, q)
        z = stats.norm.ppf(q)
        zcf = z + (z**2 - 1) * s / 6 + (z**3 - 3 * z) * k / 24 - (2 * z**3 - 5 * z) * s**2 / 36
        rows.append({"niveau": f"{int(a*100)} %",
                     "VaR hist. %": -100 * h, "CVaR hist. %": -100 * r[r <= h].mean(),
                     "VaR gauss. %": -100 * (mu + z * sd),
                     "CVaR gauss. %": -100 * (mu - sd * stats.norm.pdf(z) / q),
                     "VaR Cornish-Fisher %": -100 * (mu + zcf * sd)})
    return pd.DataFrame(rows).set_index("niveau")


def distribution(r: pd.Series) -> dict:
    r = r.dropna()
    jb = stats.jarque_bera(r)
    return {"n": len(r), "moyenne %": 100 * r.mean(), "médiane %": 100 * r.median(),
            "écart-type %": 100 * r.std(), "skewness": stats.skew(r), "kurtosis (excès)": stats.kurtosis(r),
            "min %": 100 * r.min(), "max %": 100 * r.max(), "% jours positifs": 100 * (r > 0).mean(),
            "Jarque-Bera p": jb.pvalue}


def beta(asset: pd.Series, bench: pd.Series) -> dict:
    df = pd.concat([asset, bench], axis=1).dropna()
    x, y = df.iloc[:, 1], df.iloc[:, 0]
    sl, ic, rv, p, se = stats.linregress(x, y)
    return {"beta": sl, "alpha_périodique": ic, "R²": rv**2, "erreur_std_beta": se, "n": len(df)}


def rolling_beta(asset: pd.Series, bench: pd.Series, n=126) -> pd.Series:
    cov = asset.rolling(n).cov(bench)
    return cov / bench.rolling(n).var()


def drawdown_episodes(close: pd.Series, min_depth=-0.20) -> pd.DataFrame:
    """Épisodes de baisse ≥ |min_depth| depuis un plus haut historique."""
    dd = close / close.cummax() - 1
    eps, in_dd, start = [], False, None
    peak_val = close.iloc[0]
    for d, v in dd.items():
        if v < 0 and not in_dd:
            in_dd, start = True, d
        elif v == 0 and in_dd:
            seg = dd.loc[start:d]
            eps.append((start, seg.idxmin(), d, seg.min()))
            in_dd = False
    if in_dd:
        seg = dd.loc[start:]
        eps.append((start, seg.idxmin(), None, seg.min()))
    rows = []
    for s, trough, end, depth in eps:
        if depth > min_depth:
            continue
        peak_date = close.loc[:s].index[-2] if len(close.loc[:s]) > 1 else s
        rows.append({"pic": peak_date.date(), "creux": trough.date(),
                     "récupération": end.date() if end is not None else "en cours",
                     "baisse %": round(100 * depth, 1),
                     "jours pic→creux": int(np.busday_count(peak_date.date(), trough.date())),
                     "jours creux→récup.": int(np.busday_count(trough.date(), end.date())) if end is not None else None})
    return pd.DataFrame(rows)


def stress_periods() -> dict:
    """Fenêtres de stress de marché (définies a priori, dates explicites)."""
    return {
        "Krach Covid (19/02–23/03/2020)": ("2020-02-19", "2020-03-23"),
        "Resserrement Fed 2022 (03/01–14/10/2022)": ("2022-01-03", "2022-10-14"),
        "Choc DeepSeek (24–27/01/2025)": ("2025-01-24", "2025-01-27"),
        "Tarifs avril 2025 (02–08/04/2025)": ("2025-04-02", "2025-04-08"),
        "Correction oct.–nov. 2026 (06/10–20/11/2026)": ("2026-10-06", "2026-11-20"),
        "Q4 2018 (03/10–24/12/2018)": ("2018-10-03", "2018-12-24"),
    }


def period_returns(panel: pd.DataFrame, periods: dict) -> pd.DataFrame:
    rows = {}
    for name, (a, b) in periods.items():
        p = panel.loc[a:b]
        if len(p) < 2:
            continue
        rows[name] = 100 * (p.iloc[-1] / p.iloc[0] - 1)
    return pd.DataFrame(rows).T


def high_vol_regime_stats(r: pd.Series, bench_r: pd.Series, n=20, q=0.8) -> pd.DataFrame:
    """Rendements de NVDA selon le régime de volatilité du S&P 500 (vol 20 j
    *passée*, seuil = quantile q calculé en expansion pour éviter le look-ahead)."""
    bv = bench_r.rolling(n).std() * np.sqrt(ANN)
    thr = bv.expanding(252).quantile(q).shift(1)
    reg = np.where(bv.shift(1) > thr, "Vol. élevée", "Vol. normale")
    df = pd.DataFrame({"r": r, "b": bench_r, "rég": reg}).dropna()
    df = df[df.index >= thr.dropna().index.min()]
    out = df.groupby("rég").agg(jours=("r", "size"), moy_NVDA_pct=("r", lambda x: 100 * x.mean()),
                                vol_NVDA_ann_pct=("r", lambda x: 100 * x.std() * np.sqrt(ANN)),
                                moy_SP500_pct=("b", lambda x: 100 * x.mean()))
    out["beta"] = df.groupby("rég").apply(lambda g: np.cov(g.r, g.b)[0, 1] / g.b.var())
    return out
