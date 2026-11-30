"""
backtest.py — Moteur de backtest long/cash sans look-ahead.

Exécution : le signal calculé à la clôture J est exécuté à l'OUVERTURE de J+1.
Le rendement de chaque séance est décomposé en nuit (clôture→ouverture, porté
avec la position de la veille) et séance (ouverture→clôture, porté avec la
nouvelle position). Prix ajustés des dividendes (facteur Adj Close / Close).
Frais : `cost_bps` par côté appliqués au turnover |Δposition|.
Cash rémunéré au T-bill 13 semaines (^IRX).
"""
from __future__ import annotations

from itertools import product

import numpy as np
import pandas as pd

import indicators as ti
from quant import ANN, perf_stats, rf_daily

COST_BPS = 10.0   # commission + spread + slippage, par côté


def prepare(px: pd.DataFrame) -> pd.DataFrame:
    f = px["Adj Close"] / px["Close"]
    d = pd.DataFrame({"Open": px["Open"] * f, "High": px["High"] * f, "Low": px["Low"] * f,
                      "Close": px["Adj Close"], "Volume": px["Volume"]}, index=px.index)
    d["r_night"] = d["Open"] / d["Close"].shift() - 1
    d["r_day"] = d["Close"] / d["Open"] - 1
    d["rf"] = rf_daily(d.index)
    return d


def simulate(d: pd.DataFrame, signal: pd.Series, cost_bps: float = COST_BPS) -> pd.DataFrame:
    s = signal.reindex(d.index).fillna(0).clip(0, 1)
    pos = s.shift(1).fillna(0)                   # position pendant la séance J (décidée à J-1)
    prev = pos.shift(1).fillna(0)                # position détenue pendant la nuit J-1 → J
    gross = (1 + prev * d["r_night"].fillna(0)) * (1 + pos * d["r_day"].fillna(0)) - 1
    cash = (1 - pos) * d["rf"]
    turnover = (pos - prev).abs()
    net = gross + cash - turnover * cost_bps / 1e4
    return pd.DataFrame({"ret": net, "pos": pos, "turnover": turnover})


def trades(sim: pd.DataFrame) -> pd.DataFrame:
    p = sim["pos"]
    entries = p.index[(p > 0) & (p.shift(1).fillna(0) == 0)]
    exits = p.index[(p == 0) & (p.shift(1).fillna(0) > 0)]
    rows = []
    for e in entries:
        x = exits[exits > e]
        end = x[0] if len(x) else p.index[-1]
        seg = sim.loc[e:end, "ret"]
        rows.append({"entrée": e, "sortie": end, "rendement %": 100 * ((1 + seg).prod() - 1), "séances": len(seg)})
    return pd.DataFrame(rows)


def summarize(sim: pd.DataFrame, rf: pd.Series) -> dict:
    st = perf_stats(sim["ret"], rf)
    tr = trades(sim)
    st.update({"Trades": len(tr), "Taux de réussite %": 100 * (tr["rendement %"] > 0).mean() if len(tr) else np.nan,
               "Gain moyen/trade %": tr["rendement %"].mean() if len(tr) else np.nan,
               "Exposition %": 100 * sim["pos"].mean(), "Coûts totaux (bps)": sim["turnover"].sum() * COST_BPS})
    return st


# ----------------------------------------------------------------- signaux
def sig_buy_hold(d: pd.DataFrame, **_) -> pd.Series:
    return pd.Series(1.0, index=d.index)


def sig_sma_cross(d: pd.DataFrame, fast=50, slow=200) -> pd.Series:
    f, s = ti.sma(d["Close"], fast), ti.sma(d["Close"], slow)
    return (f > s).astype(float).where(s.notna(), 0.0)


def sig_rsi(d: pd.DataFrame, low=30, high=70) -> pd.Series:
    """Achat quand le RSI passe sous `low`, sortie quand il dépasse `high` (état mémorisé)."""
    r = ti.rsi(d["Close"]).values
    out = np.zeros(len(r))
    state = 0.0
    for i, v in enumerate(r):
        if np.isnan(v):
            out[i] = 0
            continue
        if state == 0 and v < low:
            state = 1.0
        elif state == 1 and v > high:
            state = 0.0
        out[i] = state
    return pd.Series(out, index=d.index)


def sig_combo(d: pd.DataFrame, trend=200, vol_q=0.8, mom=50) -> pd.Series:
    """Tendance (clôture > SMA `trend`) ET momentum (RSI14 > `mom` OU histogramme
    MACD > 0) → exposition 100 % ; ramenée à 50 % si la volatilité 20 j dépasse son
    quantile `vol_q` calculé sur les 252 séances PASSÉES (pas de look-ahead)."""
    c = d["Close"]
    t_ok = c > ti.sma(c, trend)
    m_ok = (ti.rsi(c) > mom) | (ti.macd(c)["hist"] > 0)
    hv = ti.hist_vol(c, 20)
    if vol_q >= 1:                       # filtre de volatilité désactivé
        w = np.ones(len(c))
    else:
        thr = hv.rolling(252, min_periods=126).quantile(vol_q)
        w = np.where(hv > thr, 0.5, 1.0)
    return pd.Series(np.where(t_ok & m_ok, w, 0.0), index=d.index).where(ti.sma(c, trend).notna(), 0.0)


STRATS = {
    "Buy & Hold": (sig_buy_hold, {}),
    "SMA 50/200": (sig_sma_cross, {"fast": 50, "slow": 200}),
    "RSI 30/70": (sig_rsi, {"low": 30, "high": 70}),
    "Combinée tendance+momentum+vol": (sig_combo, {"trend": 200, "vol_q": 0.8, "mom": 50}),
}

GRIDS = {
    "SMA 50/200": {"fast": [20, 50, 100], "slow": [100, 150, 200]},
    "RSI 30/70": {"low": [25, 30, 35, 40], "high": [65, 70, 75, 80]},
    "Combinée tendance+momentum+vol": {"trend": [100, 150, 200], "vol_q": [0.7, 0.8, 0.9, 1.0], "mom": [45, 50, 55]},
}


def _grid(g: dict):
    keys = list(g)
    for vals in product(*[g[k] for k in keys]):
        p = dict(zip(keys, vals))
        if "fast" in p and p["fast"] >= p["slow"]:
            continue
        yield p


def run_all(d: pd.DataFrame, start=None, end=None, params: dict | None = None) -> tuple[pd.DataFrame, dict]:
    """Les signaux sont calculés sur tout l'historique disponible jusqu'à J
    (indicateurs causaux) puis la performance est mesurée sur [start, end]."""
    res, sims = {}, {}
    for name, (fn, default) in STRATS.items():
        p = (params or {}).get(name, default)
        sim = simulate(d, fn(d, **p)).loc[start:end]
        if name == "Buy & Hold":      # coût d'entrée unique en début de fenêtre
            sim = sim.copy(); sim.iloc[0, sim.columns.get_loc("ret")] -= COST_BPS / 1e4
            sim.iloc[0, sim.columns.get_loc("turnover")] = 1.0
        sims[name] = sim
        res[name] = {**summarize(sim, d["rf"]), "paramètres": str(p) if p else "—"}
    return pd.DataFrame(res).T, sims


def optimize(d: pd.DataFrame, name: str, start, end, metric="Sharpe") -> tuple[dict, float]:
    fn = STRATS[name][0]
    best, best_v = None, -np.inf
    for p in _grid(GRIDS[name]):
        sim = simulate(d, fn(d, **p)).loc[start:end]
        v = perf_stats(sim["ret"], d["rf"]).get(metric, -np.inf)
        if v > best_v:
            best, best_v = p, v
    return best, best_v


def walk_forward(d: pd.DataFrame, train_years=3, first_test=2020, last_test=2026) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Fenêtre glissante : optimisation sur `train_years` ans, test sur l'année suivante."""
    oos = {n: [] for n in STRATS}
    chosen = []
    for y in range(first_test, last_test + 1):
        tr_s, tr_e = f"{y - train_years}-01-01", f"{y - 1}-12-31"
        te_s, te_e = f"{y}-01-01", f"{y}-12-31"
        for name, (fn, default) in STRATS.items():
            if name in GRIDS:
                p, v = optimize(d, name, tr_s, tr_e)
                chosen.append({"année test": y, "stratégie": name, "paramètres": str(p), "Sharpe train": round(v, 2)})
            else:
                p = default
            oos[name].append(simulate(d, fn(d, **p)).loc[te_s:te_e])
    sims = {n: pd.concat(v) for n, v in oos.items()}
    summary = pd.DataFrame({n: summarize(s, d["rf"]) for n, s in sims.items()}).T
    return summary, pd.DataFrame(chosen), sims


def robustness(tickers_px: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Mêmes règles (paramètres par défaut) appliquées aux pairs : contrôle du
    biais de sélection (NVDA est un gagnant ex post)."""
    rows = {}
    for t, px in tickers_px.items():
        d = prepare(px)
        tab, _ = run_all(d)
        for s in tab.index:
            rows[(t, s)] = {"CAGR %": tab.loc[s, "CAGR %"], "Sharpe": tab.loc[s, "Sharpe"], "Max DD %": tab.loc[s, "Max DD %"]}
    return pd.DataFrame(rows).T
