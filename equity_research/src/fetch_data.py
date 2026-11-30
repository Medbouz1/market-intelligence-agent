"""
fetch_data.py — Collecte des données Yahoo Finance via yfinance.

Usage :  python src/fetch_data.py [--out data] [--years 10]

Écrit dans le dossier de sortie :
  - prix journaliers / hebdo / mensuels (OHLCV ajustés + non ajustés) pour NVDA,
    pairs (AMD, AVGO, TSM), indices (^GSPC, ^NDX), ETF SOXX, taux ^IRX / ^TNX
  - intraday NVDA (5 min / 60 j, 1 h / 730 j) pour le VWAP
  - dividendes, splits, dates de résultats
  - états financiers annuels + trimestriels (compte de résultat, bilan, flux)
  - info (multiples, capitalisation, etc.) et estimations des analystes
  - _metadata.json : horodatage UTC de la collecte, versions, erreurs rencontrées

Aucune donnée n'est inventée : un appel qui échoue est journalisé dans
_metadata.json["errors"] et le fichier correspondant n'est pas créé.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import yfinance as yf

MAIN = "NVDA"
PEERS = ["AMD", "AVGO", "TSM"]
BENCH = ["^GSPC", "^NDX", "SOXX", "^IRX", "^TNX"]
FX = {"TWD=X": "FX_USDTWD"}  # pour convertir les états TSM (TWD) en USD

ERRORS: list[dict] = []


def safe(label: str, fn, *a, **kw):
    """Exécute fn ; en cas d'erreur, journalise et renvoie None."""
    for attempt in range(3):
        try:
            return fn(*a, **kw)
        except Exception as e:  # noqa: BLE001
            if attempt == 2:
                ERRORS.append({"item": label, "error": f"{type(e).__name__}: {e}"})
                print(f"  [ERREUR] {label}: {e}", file=sys.stderr)
                return None
            time.sleep(2 * (attempt + 1))


def save_df(df, path: Path, label: str):
    if df is None:
        return
    if isinstance(df, pd.Series):
        df = df.to_frame()
    if not isinstance(df, pd.DataFrame) or df.empty:
        ERRORS.append({"item": label, "error": "vide / non disponible"})
        print(f"  [VIDE] {label}", file=sys.stderr)
        return
    df.to_csv(path)
    print(f"  ok  {path.name}  {df.shape}")


def fname(t: str) -> str:
    return t.replace("^", "IDX_")


def fetch_prices(t: str, out: Path, years: int):
    tk = yf.Ticker(t)
    for itv, tag in [("1d", "daily"), ("1wk", "weekly"), ("1mo", "monthly")]:
        df = safe(f"{t} history {itv}", tk.history, period=f"{years}y", interval=itv,
                  auto_adjust=False, actions=True)
        save_df(df, out / f"{fname(t)}_{tag}.csv", f"{t} {tag}")


def fetch_fundamentals(t: str, out: Path, full: bool):
    tk = yf.Ticker(t)
    info = safe(f"{t} info", lambda: tk.info)
    if info:
        (out / f"{fname(t)}_info.json").write_text(json.dumps(info, indent=2, default=str), encoding="utf-8")
        print(f"  ok  {fname(t)}_info.json")
    items = {
        "income_annual": lambda: tk.income_stmt,
        "income_quarterly": lambda: tk.quarterly_income_stmt,
        "balance_annual": lambda: tk.balance_sheet,
        "balance_quarterly": lambda: tk.quarterly_balance_sheet,
        "cashflow_annual": lambda: tk.cashflow,
        "cashflow_quarterly": lambda: tk.quarterly_cashflow,
    }
    if full:
        items.update({
            "dividends": lambda: tk.dividends,
            "splits": lambda: tk.splits,
            "earnings_dates": lambda: tk.get_earnings_dates(limit=40),
            "earnings_estimate": lambda: tk.earnings_estimate,
            "revenue_estimate": lambda: tk.revenue_estimate,
            "eps_trend": lambda: tk.eps_trend,
            "eps_revisions": lambda: tk.eps_revisions,
            "growth_estimates": lambda: tk.growth_estimates,
            "earnings_history": lambda: tk.earnings_history,
            "recommendations_summary": lambda: tk.recommendations_summary,
            "upgrades_downgrades": lambda: tk.upgrades_downgrades,
            "institutional_holders": lambda: tk.institutional_holders,
            "insider_transactions": lambda: tk.insider_transactions,
        })
    for k, f in items.items():
        save_df(safe(f"{t} {k}", f), out / f"{fname(t)}_{k}.csv", f"{t} {k}")
    if full:
        pt = safe(f"{t} analyst_price_targets", lambda: tk.analyst_price_targets)
        if pt:
            (out / f"{fname(t)}_price_targets.json").write_text(json.dumps(pt, indent=2, default=str), encoding="utf-8")
            print(f"  ok  {fname(t)}_price_targets.json")


def fetch_intraday(t: str, out: Path):
    tk = yf.Ticker(t)
    save_df(safe(f"{t} 5m", tk.history, period="60d", interval="5m"), out / f"{t}_intraday_5m.csv", f"{t} 5m")
    save_df(safe(f"{t} 1h", tk.history, period="730d", interval="1h"), out / f"{t}_intraday_1h.csv", f"{t} 1h")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data")
    ap.add_argument("--years", type=int, default=10)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc)

    print(f"== {MAIN}")
    fetch_prices(MAIN, out, a.years)
    fetch_fundamentals(MAIN, out, full=True)
    fetch_intraday(MAIN, out)
    for t in PEERS:
        print(f"== {t}")
        fetch_prices(t, out, a.years)
        fetch_fundamentals(t, out, full=False)
    for t in BENCH:
        print(f"== {t}")
        tk = yf.Ticker(t)
        save_df(safe(f"{t} daily", tk.history, period=f"{a.years}y", interval="1d", auto_adjust=False),
                out / f"{fname(t)}_daily.csv", f"{t} daily")

    for t, name in FX.items():
        print(f"== {t}")
        save_df(safe(f"{t} daily", yf.Ticker(t).history, period=f"{a.years}y", interval="1d"),
                out / f"{name}_daily.csv", f"{t} daily")

    meta = {
        "fetched_at_utc": started.isoformat(),
        "finished_at_utc": datetime.now(timezone.utc).isoformat(),
        "source": "Yahoo Finance via yfinance",
        "yfinance_version": yf.__version__,
        "pandas_version": pd.__version__,
        "python": sys.version,
        "years_requested": a.years,
        "tickers": {"main": MAIN, "peers": PEERS, "benchmarks": BENCH},
        "errors": ERRORS,
    }
    (out / "_metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"\nTerminé. {len(ERRORS)} erreur(s)/vide(s) — voir _metadata.json")


if __name__ == "__main__":
    main()
