"""
data_loader.py — Chargement des CSV yfinance et contrôles de qualité.

Toutes les séries de prix sont ré-indexées en dates de séance (heure de New York,
sans fuseau). Les états financiers sont renvoyés « date en index, poste en colonne ».
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from paths import DATA as DATA_DIR  # noqa: E402


def _fname(t: str) -> str:
    return t.replace("^", "IDX_")


def load_prices(ticker: str, freq: str = "daily", data_dir: Path = DATA_DIR) -> pd.DataFrame:
    df = pd.read_csv(data_dir / f"{_fname(ticker)}_{freq}.csv", index_col=0)
    idx = pd.to_datetime(df.index, utc=True).tz_convert("America/New_York").tz_localize(None)
    df.index = idx.normalize() if freq != "intraday" else idx
    df.index.name = "Date"
    return df.sort_index()


def load_intraday(ticker: str = "NVDA", itv: str = "5m", data_dir: Path = DATA_DIR) -> pd.DataFrame:
    df = pd.read_csv(data_dir / f"{ticker}_intraday_{itv}.csv", index_col=0)
    df.index = pd.to_datetime(df.index, utc=True).tz_convert("America/New_York").tz_localize(None)
    return df.sort_index()


def load_statement(ticker: str, kind: str, data_dir: Path = DATA_DIR) -> pd.DataFrame:
    """kind ∈ income_annual, income_quarterly, balance_*, cashflow_* → index=date, colonnes=postes."""
    df = pd.read_csv(data_dir / f"{_fname(ticker)}_{kind}.csv", index_col=0)
    df = df.T
    df.index = pd.to_datetime(df.index)
    df = df.sort_index().apply(pd.to_numeric, errors="coerce")
    return df


def load_info(ticker: str, data_dir: Path = DATA_DIR) -> dict:
    return json.loads((data_dir / f"{_fname(ticker)}_info.json").read_text(encoding="utf-8"))


def load_csv(name: str, data_dir: Path = DATA_DIR, **kw) -> pd.DataFrame:
    return pd.read_csv(data_dir / name, **kw)


def load_metadata(data_dir: Path = DATA_DIR) -> dict:
    return json.loads((data_dir / "_metadata.json").read_text(encoding="utf-8"))


def close_panel(tickers: list[str], col: str = "Adj Close") -> pd.DataFrame:
    return pd.concat({t: load_prices(t)[col] for t in tickers}, axis=1).sort_index()


# ---------------------------------------------------------------- qualité
def quality_report(tickers: list[str]) -> pd.DataFrame:
    """Contrôles : couverture, doublons, NaN, volume nul, prix incohérents,
    rendements extrêmes (|r| > 20 %) et leur confirmation par le marché."""
    ndx = load_prices("^NDX")["Close"].pct_change()
    rows = []
    for t in tickers:
        d = load_prices(t)
        r = d["Close"].pct_change()
        bad_ohlc = ((d["High"] < d[["Open", "Close"]].max(axis=1) - 1e-9) |
                    (d["Low"] > d[["Open", "Close"]].min(axis=1) + 1e-9)).sum()
        ext = r[r.abs() > 0.20]
        rows.append({
            "ticker": t, "début": d.index.min().date(), "fin": d.index.max().date(),
            "séances": len(d), "doublons": int(d.index.duplicated().sum()),
            "NaN": int(d[["Open", "High", "Low", "Close", "Volume"]].isna().sum().sum()),
            "volume_nul": int((d["Volume"] == 0).sum()) if not t.startswith("^") else np.nan,
            "OHLC_incohérents": int(bad_ohlc),
            "rendements_|r|>20%": len(ext),
            "dont_confirmés_NDX(|r|>3%)": int((ndx.reindex(ext.index).abs() > 0.03).sum()),
        })
    return pd.DataFrame(rows).set_index("ticker")


def statement_coverage(ticker: str = "NVDA") -> pd.DataFrame:
    out = []
    for k in ["income_annual", "income_quarterly", "balance_annual", "balance_quarterly",
              "cashflow_annual", "cashflow_quarterly"]:
        s = load_statement(ticker, k)
        key = {"income": "Total Revenue", "balance": "Total Assets", "cashflow": "Operating Cash Flow"}[k.split("_")[0]]
        filled = s[key].dropna() if key in s else pd.Series(dtype=float)
        out.append({"état": k, "périodes_colonnes": len(s),
                    "périodes_renseignées": len(filled),
                    "première": filled.index.min().date() if len(filled) else None,
                    "dernière": filled.index.max().date() if len(filled) else None,
                    "colonnes_vides": ", ".join(str(x.date()) for x in s.index if x not in filled.index)})
    return pd.DataFrame(out).set_index("état")
