"""
cycles.py — Cycles, sentiment et comportements récurrents (statistiques descriptives).

Toutes les fenêtres « futures » (rendements à +5/+20/+60 j) servent uniquement
à DÉCRIRE le passé ; elles ne sont jamais utilisées comme signal de trading.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from data_loader import load_csv


def earnings_reactions(px: pd.DataFrame) -> pd.DataFrame:
    """Réaction du titre aux publications (publiées après la clôture de J0)."""
    e = load_csv("NVDA_earnings_dates.csv", index_col=0)
    e.index = pd.to_datetime(e.index, utc=True).tz_convert("America/New_York").tz_localize(None)
    e = e.dropna(subset=["Reported EPS"])
    rows = []
    idx = px.index
    for ts, row in e.iterrows():
        d0 = ts.normalize()
        if ts.hour < 12:          # publication avant ouverture (cas rare) → J0 = veille
            d0 = idx[idx < d0][-1] if (idx < d0).any() else d0
        if d0 not in idx:
            continue
        i0 = idx.get_loc(d0)
        if i0 + 5 >= len(idx) or i0 < 10:
            continue
        c0, o1, c1 = px["Close"].iloc[i0], px["Open"].iloc[i0 + 1], px["Close"].iloc[i0 + 1]
        rows.append({"publication": d0.date(), "BPA estimé": row["EPS Estimate"], "BPA publié": row["Reported EPS"],
                     "surprise %": row["Surprise(%)"],
                     "run-up 10 j %": 100 * (c0 / px["Close"].iloc[i0 - 10] - 1),
                     "gap ouverture %": 100 * (o1 / c0 - 1),
                     "réaction J+1 %": 100 * (c1 / c0 - 1),
                     "dérive J+1→J+5 %": 100 * (px["Close"].iloc[i0 + 5] / c1 - 1)})
    return pd.DataFrame(rows).set_index("publication").sort_index()


def earnings_summary(er: pd.DataFrame) -> dict:
    return {"n": len(er), "gap moyen %": er["gap ouverture %"].mean(),
            "gap absolu moyen %": er["gap ouverture %"].abs().mean(),
            "réaction J+1 moyenne %": er["réaction J+1 %"].mean(),
            "réaction J+1 absolue moyenne %": er["réaction J+1 %"].abs().mean(),
            "% réactions positives": 100 * (er["réaction J+1 %"] > 0).mean(),
            "% gaps > 5 % en valeur absolue": 100 * (er["gap ouverture %"].abs() > 5).mean(),
            "corr(surprise, réaction)": er["surprise %"].corr(er["réaction J+1 %"]),
            "corr(run-up, réaction)": er["run-up 10 j %"].corr(er["réaction J+1 %"]),
            "% beats (surprise > 0)": 100 * (er["surprise %"] > 0).mean(),
            "dérive J+1→J+5 moyenne %": er["dérive J+1→J+5 %"].mean()}


def forward_returns(close: pd.Series, horizons=(5, 20, 60)) -> pd.DataFrame:
    return pd.DataFrame({f"+{h} j %": 100 * (close.shift(-h) / close - 1) for h in horizons})


def rsi_events(ind: pd.DataFrame) -> pd.DataFrame:
    """Statistiques après franchissement des zones RSI 70 (surachat) / 30 (survente)."""
    fr = forward_returns(ind["Close"])
    r = ind["RSI14"]
    events = {"Entrée surachat (RSI ↑70)": (r > 70) & (r.shift() <= 70),
              "Entrée survente (RSI ↓30)": (r < 30) & (r.shift() >= 30),
              "Toutes séances (référence)": pd.Series(True, index=r.index)}
    rows = {}
    for k, m in events.items():
        sub = fr[m].dropna()
        rows[k] = {"n": len(sub), **{f"moy. {c}": sub[c].mean() for c in fr.columns},
                   **{f"% >0 {c}": 100 * (sub[c] > 0).mean() for c in fr.columns}}
    out = pd.DataFrame(rows).T
    out["% du temps en zone"] = [100 * (r > 70).mean(), 100 * (r < 30).mean(), 100.0]
    return out


def acc_dist_phases(ind: pd.DataFrame, n: int = 60) -> pd.DataFrame:
    """Phases (Wyckoff simplifié) : signe du rendement n j × signe du CMF moyen n j."""
    ret = ind["Close"].pct_change(n)
    flow = ind["CMF20"].rolling(n).mean()
    ph = np.select([(ret > 0) & (flow > 0), (ret > 0) & (flow <= 0), (ret <= 0) & (flow > 0), (ret <= 0) & (flow <= 0)],
                   ["Hausse confirmée", "Distribution", "Accumulation", "Baisse confirmée"], default="n/d")
    return pd.DataFrame({"ret_n": ret, "CMF_moy": flow, "phase": ph}, index=ind.index)


def phase_stats(ph: pd.DataFrame, close: pd.Series) -> pd.DataFrame:
    fr = forward_returns(close, (20, 60))
    df = ph.join(fr).dropna()
    g = df.groupby("phase")
    return pd.DataFrame({"% du temps": 100 * g.size() / len(df),
                         "moy. +20 j %": g["+20 j %"].mean(), "moy. +60 j %": g["+60 j %"].mean(),
                         "% >0 à +60 j": g["+60 j %"].apply(lambda x: 100 * (x > 0).mean())})


def seasonality(close: pd.Series) -> pd.DataFrame:
    m = close.resample("ME").last().pct_change().dropna()
    mois = ["jan", "fév", "mar", "avr", "mai", "juin", "juil", "août", "sep", "oct", "nov", "déc"]
    g = m.groupby(m.index.month)
    return pd.DataFrame({"mois": mois, "moyenne %": 100 * g.mean().values, "médiane %": 100 * g.median().values,
                         "% positifs": 100 * g.apply(lambda x: (x > 0).mean()).values, "n": g.size().values}).set_index("mois")


def weekday_effect(r: pd.Series) -> pd.DataFrame:
    j = ["lun", "mar", "mer", "jeu", "ven"]
    g = r.groupby(r.index.dayofweek)
    return pd.DataFrame({"moyenne %": 100 * g.mean().values, "% positifs": 100 * g.apply(lambda x: (x > 0).mean()).values,
                         "n": g.size().values}, index=j[:len(g)])


def after_big_moves(close: pd.Series, thr: float = 0.07) -> pd.DataFrame:
    r = close.pct_change()
    fr = forward_returns(close, (1, 5, 20))
    rows = {}
    for lbl, m in [(f"Baisse > {int(thr*100)} %", r < -thr), (f"Hausse > {int(thr*100)} %", r > thr)]:
        s = fr[m].dropna()
        rows[lbl] = {"n": len(s), **{f"moy. {c}": s[c].mean() for c in s.columns}, **{f"% >0 {c}": 100 * (s[c] > 0).mean() for c in s.columns}}
    return pd.DataFrame(rows).T


def conditional_drawdown_forward(close: pd.Series, dd_thr: float = -0.30) -> pd.DataFrame:
    """Rendements futurs 6/12 mois quand le titre est ≥ 30 % sous son plus haut
    de 52 semaines (situation actuelle). Sert de taux de base empirique."""
    hi = close.rolling(252, min_periods=200).max()
    dd = close / hi - 1
    f6, f12 = close.shift(-126) / close - 1, close.shift(-252) / close - 1
    df = pd.DataFrame({"dd52": dd, "+6 m": f6, "+12 m": f12}).dropna()
    rows = {}
    for lbl, m in [(f"≤ {int(dd_thr*100)} % du plus haut 52 s", df.dd52 <= dd_thr), ("Toutes séances", df.dd52 <= 0)]:
        s = df[m]
        rows[lbl] = {"séances": len(s), "épisodes (mois distincts)": s.index.to_period("M").nunique(),
                     "moy. +6 m %": 100 * s["+6 m"].mean(), "méd. +6 m %": 100 * s["+6 m"].median(),
                     "% >0 +6 m": 100 * (s["+6 m"] > 0).mean(),
                     "moy. +12 m %": 100 * s["+12 m"].mean(), "méd. +12 m %": 100 * s["+12 m"].median(),
                     "% >0 +12 m": 100 * (s["+12 m"] > 0).mean(), "p10 +12 m %": 100 * s["+12 m"].quantile(0.1),
                     "p90 +12 m %": 100 * s["+12 m"].quantile(0.9)}
    return pd.DataFrame(rows).T


def excess_metrics(ind: pd.DataFrame) -> dict:
    dist = ind["Close"] / ind["SMA200"] - 1
    last = dist.dropna().iloc[-1]
    vol_ratio = ind["Volume"] / ind["VolSMA50"]
    return {"écart au SMA200 actuel %": 100 * last,
            "percentile historique de l'écart %": 100 * (dist.dropna() < last).mean(),
            "écart max au SMA200 %": 100 * dist.max(), "date écart max": dist.idxmax().date(),
            "écart min au SMA200 %": 100 * dist.min(), "date écart min": dist.idxmin().date(),
            "volume / moy. 50 j (dernière séance)": vol_ratio.iloc[-1],
            "séances volume > 2× moy. 50 j (20 dernières)": int((vol_ratio.iloc[-20:] > 2).sum()),
            "HV20 actuelle %": 100 * ind["HV20"].iloc[-1],
            "percentile HV20 %": 100 * (ind["HV20"].dropna() < ind["HV20"].iloc[-1]).mean()}
