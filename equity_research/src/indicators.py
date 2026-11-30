"""
indicators.py — Indicateurs techniques implémentés en pandas/numpy (pas de
bibliothèque externe : formules standard, vérifiables, sans dépendance fragile).

Conventions : lissage de Wilder (alpha = 1/n) pour RSI, ATR et ADX.
Toutes les fonctions n'utilisent que des données passées (pas de look-ahead).
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def wilder(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    up, dn = d.clip(lower=0), -d.clip(upper=0)
    rs = wilder(up, n) / wilder(dn, n)
    return 100 - 100 / (1 + rs)


def macd(close: pd.Series, fast=12, slow=26, signal=9) -> pd.DataFrame:
    m = ema(close, fast) - ema(close, slow)
    sig = m.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return pd.DataFrame({"macd": m, "signal": sig, "hist": m - sig})


def stochastic(df: pd.DataFrame, k=14, d=3, smooth=3) -> pd.DataFrame:
    ll, hh = df["Low"].rolling(k).min(), df["High"].rolling(k).max()
    fast_k = 100 * (df["Close"] - ll) / (hh - ll)
    slow_k = fast_k.rolling(smooth).mean()
    return pd.DataFrame({"%K": slow_k, "%D": slow_k.rolling(d).mean()})


def roc(close: pd.Series, n=12) -> pd.Series:
    return 100 * close.pct_change(n)


def true_range(df: pd.DataFrame) -> pd.Series:
    pc = df["Close"].shift()
    return pd.concat([df["High"] - df["Low"], (df["High"] - pc).abs(), (df["Low"] - pc).abs()], axis=1).max(axis=1)


def atr(df: pd.DataFrame, n=14) -> pd.Series:
    return wilder(true_range(df), n)


def adx_dmi(df: pd.DataFrame, n=14) -> pd.DataFrame:
    up = df["High"].diff()
    dn = -df["Low"].diff()
    plus_dm = np.where((up > dn) & (up > 0), up, 0.0)
    minus_dm = np.where((dn > up) & (dn > 0), dn, 0.0)
    tr = wilder(true_range(df), n)
    pdi = 100 * wilder(pd.Series(plus_dm, df.index), n) / tr
    mdi = 100 * wilder(pd.Series(minus_dm, df.index), n) / tr
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi)
    return pd.DataFrame({"+DI": pdi, "-DI": mdi, "ADX": wilder(dx, n)})


def bollinger(close: pd.Series, n=20, k=2.0) -> pd.DataFrame:
    m, sd = sma(close, n), close.rolling(n).std(ddof=0)
    up, lo = m + k * sd, m - k * sd
    return pd.DataFrame({"mid": m, "upper": up, "lower": lo,
                         "%B": (close - lo) / (up - lo), "bandwidth": (up - lo) / m})


def hist_vol(close: pd.Series, n=20, ann=252) -> pd.Series:
    return np.log(close).diff().rolling(n).std() * np.sqrt(ann)


def obv(df: pd.DataFrame) -> pd.Series:
    sign = np.sign(df["Close"].diff()).fillna(0)
    return (sign * df["Volume"]).cumsum()


def cmf(df: pd.DataFrame, n=20) -> pd.Series:
    rng = (df["High"] - df["Low"]).replace(0, np.nan)
    mfm = ((df["Close"] - df["Low"]) - (df["High"] - df["Close"])) / rng
    mfv = mfm.fillna(0) * df["Volume"]
    return mfv.rolling(n).sum() / df["Volume"].rolling(n).sum()


def session_vwap(intraday: pd.DataFrame) -> pd.Series:
    """VWAP réinitialisé chaque séance (prix typique × volume)."""
    tp = (intraday["High"] + intraday["Low"] + intraday["Close"]) / 3
    day = intraday.index.normalize()
    pv = (tp * intraday["Volume"]).groupby(day).cumsum()
    vv = intraday["Volume"].groupby(day).cumsum()
    return pv / vv


def anchored_vwap(df: pd.DataFrame, anchor) -> pd.Series:
    d = df.loc[anchor:]
    tp = (d["High"] + d["Low"] + d["Close"]) / 3
    return (tp * d["Volume"]).cumsum() / d["Volume"].cumsum()


def drawdown(close: pd.Series) -> pd.Series:
    return close / close.cummax() - 1


def crosses(fast: pd.Series, slow: pd.Series) -> pd.DataFrame:
    """Golden cross (+1) / death cross (−1), datés au jour du croisement."""
    above = (fast > slow).astype(int)
    ch = above.diff()
    ev = ch[ch != 0].dropna()
    ev = ev[(fast.notna() & slow.notna()).reindex(ev.index)]
    return pd.DataFrame({"type": np.where(ev > 0, "Golden Cross", "Death Cross")}, index=ev.index)


def add_all(df: pd.DataFrame) -> pd.DataFrame:
    """Calcule l'ensemble des indicateurs sur un OHLCV (utilise Close ajusté des splits)."""
    out = df.copy()
    c = out["Close"]
    for n in (20, 50, 100, 200):
        out[f"SMA{n}"] = sma(c, n)
    for n in (20, 50, 200):
        out[f"EMA{n}"] = ema(c, n)
    out["RSI14"] = rsi(c)
    out = out.join(macd(c)).join(stochastic(out)).join(adx_dmi(out))
    out["ROC12"] = roc(c, 12)
    out["ROC63"] = roc(c, 63)
    bb = bollinger(c).add_prefix("BB_")
    out = out.join(bb)
    out["ATR14"] = atr(out)
    out["ATR%"] = out["ATR14"] / c
    out["HV20"] = hist_vol(c, 20)
    out["HV60"] = hist_vol(c, 60)
    out["OBV"] = obv(out)
    out["CMF20"] = cmf(out)
    out["VolSMA20"] = sma(out["Volume"], 20)
    out["VolSMA50"] = sma(out["Volume"], 50)
    out["DD"] = drawdown(c)
    return out


# ---------------------------------------------------------- supports / résistances
def pivots(df: pd.DataFrame, w: int = 10) -> pd.DataFrame:
    """Points pivots : plus haut / plus bas local sur une fenêtre centrée ±w séances.
    (Le pivot n'est « connu » que w séances après — utilisé uniquement pour la
    description, jamais dans les backtests.)"""
    h, l = df["High"], df["Low"]
    ph = h[(h == h.rolling(2 * w + 1, center=True).max())]
    pl = l[(l == l.rolling(2 * w + 1, center=True).min())]
    return pd.concat([pd.DataFrame({"prix": ph, "type": "haut"}),
                      pd.DataFrame({"prix": pl, "type": "bas"})]).sort_index()


def sr_levels(df: pd.DataFrame, lookback: int = 504, w: int = 10, tol: float = 0.025, top: int = 10) -> pd.DataFrame:
    """Regroupe en niveaux (tolérance ±tol) les pivots des `lookback` dernières
    séances (fenêtre ±w) et les pivots récents (120 séances, fenêtre ±3, afin de
    capter les extrêmes des dernières semaines)."""
    p = pd.concat([pivots(df.iloc[-lookback:], w), pivots(df.iloc[-120:], 3)])
    p = p[~p.index.duplicated()]
    levels = []
    for price in sorted(p["prix"]):
        for lv in levels:
            if abs(price / lv["centre"] - 1) <= tol:
                lv["prix"].append(price)
                lv["centre"] = float(np.mean(lv["prix"]))
                break
        else:
            levels.append({"centre": price, "prix": [price]})
    last = df["Close"].iloc[-1]
    rows = [{"niveau": round(lv["centre"], 2), "touches": len(lv["prix"]),
             "nature": "résistance" if lv["centre"] > last else "support",
             "distance_%": round(100 * (lv["centre"] / last - 1), 1)} for lv in levels]
    out = pd.DataFrame(rows).sort_values("touches", ascending=False).head(top)
    return out.sort_values("niveau", ascending=False).reset_index(drop=True)


def volume_profile(df: pd.DataFrame, lookback: int = 252, bins: int = 30) -> pd.DataFrame:
    d = df.iloc[-lookback:]
    tp = (d["High"] + d["Low"] + d["Close"]) / 3
    cats = pd.cut(tp, bins=bins)
    vp = d["Volume"].groupby(cats, observed=False).sum()
    return pd.DataFrame({"prix_milieu": [iv.mid for iv in vp.index], "volume": vp.values})


def divergences(df: pd.DataFrame, osc: str = "RSI14", lookback: int = 120, w: int = 5) -> list[dict]:
    """Divergences sur les deux derniers pivots bas / hauts de la fenêtre."""
    d = df.iloc[-lookback:]
    out = []
    lows = d["Low"][d["Low"] == d["Low"].rolling(2 * w + 1, center=True).min()].dropna()
    highs = d["High"][d["High"] == d["High"].rolling(2 * w + 1, center=True).max()].dropna()
    if len(lows) >= 2:
        a, b = lows.index[-2], lows.index[-1]
        if d.loc[b, "Low"] < d.loc[a, "Low"] and d.loc[b, osc] > d.loc[a, osc]:
            out.append({"type": "haussière (prix ↓, RSI ↑)", "de": a.date(), "à": b.date(),
                        "prix": (round(d.loc[a, "Low"], 2), round(d.loc[b, "Low"], 2)),
                        osc: (round(d.loc[a, osc], 1), round(d.loc[b, osc], 1))})
    if len(highs) >= 2:
        a, b = highs.index[-2], highs.index[-1]
        if d.loc[b, "High"] > d.loc[a, "High"] and d.loc[b, osc] < d.loc[a, osc]:
            out.append({"type": "baissière (prix ↑, RSI ↓)", "de": a.date(), "à": b.date(),
                        "prix": (round(d.loc[a, "High"], 2), round(d.loc[b, "High"], 2)),
                        osc: (round(d.loc[a, osc], 1), round(d.loc[b, osc], 1))})
    return out


def trend_state(df: pd.DataFrame, fast: int, slow: int) -> dict:
    """Diagnostic de tendance pour une unité de temps donnée."""
    c = df["Close"]
    f, s = sma(c, fast), sma(c, slow)
    a = adx_dmi(df)
    last = c.index[-1]
    slope = (s.iloc[-1] / s.iloc[-5] - 1) if s.notna().sum() > 5 else np.nan
    score = int(c.iloc[-1] > f.iloc[-1]) + int(c.iloc[-1] > s.iloc[-1]) + int(f.iloc[-1] > s.iloc[-1]) + int(slope > 0)
    label = {4: "Haussière", 3: "Haussière fragile", 2: "Neutre", 1: "Baissière fragile", 0: "Baissière"}[score]
    return {"date": last.date(), "clôture": round(c.iloc[-1], 2), f"SMA{fast}": round(f.iloc[-1], 2),
            f"SMA{slow}": round(s.iloc[-1], 2), "pente_SMA_lente_%": round(100 * slope, 2),
            "ADX": round(a["ADX"].iloc[-1], 1), "+DI": round(a["+DI"].iloc[-1], 1),
            "-DI": round(a["-DI"].iloc[-1], 1), "RSI14": round(rsi(c).iloc[-1], 1),
            "score_0_4": score, "tendance": label}
