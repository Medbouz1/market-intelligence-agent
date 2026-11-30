"""
analysis.py — Orchestration : exécute toutes les analyses et renvoie un dict
de résultats (DataFrames / scalaires) réutilisé par les graphiques, le rapport
PDF et le notebook. Les tableaux sont aussi exportés en CSV dans results/.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

import backtest as bt
import cycles as cy
import indicators as ti
import quant as qt
import valuation as va
from data_loader import (close_panel, load_csv, load_info, load_intraday, load_metadata, load_prices,
                         quality_report, statement_coverage)
from fundamentals import annual_table, quarterly_table, ratios, ttm_snapshot

from paths import DATA, RESULTS as RES  # noqa: E402

PEERS = ["AMD", "AVGO", "TSM"]
BENCH = ["^GSPC", "^NDX", "SOXX"]
ERP = 0.045                       # prime de risque actions (hypothèse)
SCEN_PROBA = {"Bear": 0.25, "Base": 0.50, "Bull": 0.25}


def scenarios(W: float, fy28_g: float) -> list[va.Scenario]:
    return [
        va.Scenario("Bear", [0.20, -0.25, -0.05, 0.05, 0.05, 0.04, 0.04, 0.03, 0.03], 0.36, 0.25, W + 0.01, 0.020,
                    "Digestion des capex IA en FY2029 (−25 %), perte de parts face aux ASIC, compression des marges (cycle type FY2023)."),
        va.Scenario("Base", [0.55, 0.15, 0.06, 0.04, 0.05, 0.05, 0.04, 0.04, 0.03], 0.42, 0.32, W, 0.030,
                    "FY2028 ≈ 15 % sous le consensus, décélération rapide ensuite, normalisation progressive des marges."),
        va.Scenario("Bull", [fy28_g, 0.25, 0.15, 0.10, 0.08, 0.07, 0.06, 0.05, 0.04], 0.46, 0.38, W - 0.01, 0.035,
                    "Consensus FY2028 atteint (+71 %), cycle Vera Rubin prolongé, marges proches des niveaux actuels."),
    ]


def run(save: bool = True) -> dict:
    R: dict = {}
    R["meta"] = load_metadata()
    R["quality"] = quality_report(["NVDA", *PEERS, *BENCH])
    R["coverage"] = statement_coverage()

    # ------------------------------------------------ prix & indicateurs
    px = load_prices("NVDA")
    ind = ti.add_all(px)
    R["px"], R["ind"] = px, ind
    R["last_date"] = px.index[-1]
    R["last_close"] = float(px["Close"].iloc[-1])
    R["weekly"], R["monthly"] = load_prices("NVDA", "weekly"), load_prices("NVDA", "monthly")
    R["crosses"] = ti.crosses(ind["SMA50"], ind["SMA200"])
    R["trend"] = pd.DataFrame({
        "Journalier (SMA50/200)": ti.trend_state(px, 50, 200),
        "Hebdomadaire (SMA10/40 ≈ 50/200 j)": ti.trend_state(R["weekly"].dropna(subset=["Close"]), 10, 40),
        "Mensuel (SMA6/12)": ti.trend_state(R["monthly"].dropna(subset=["Close"]), 6, 12)}).T
    R["sr"] = ti.sr_levels(px)
    R["vp"] = ti.volume_profile(px)
    R["divergences"] = ti.divergences(ind)
    intr = load_intraday("NVDA", "5m")
    R["intraday"] = intr.assign(VWAP=ti.session_vwap(intr))
    peak = ind["Close"].loc["2026-01-01":].idxmax()
    R["avwap_peak"] = ti.anchored_vwap(px, peak)
    R["avwap_peak_date"] = peak
    snap = ind.iloc[-1]
    R["tech_snapshot"] = {k: float(snap[k]) for k in ["Close", "SMA20", "SMA50", "SMA100", "SMA200", "EMA20", "EMA50",
                                                       "EMA200", "RSI14", "macd", "signal", "hist", "%K", "%D", "ROC12",
                                                       "ROC63", "ADX", "+DI", "-DI", "BB_upper", "BB_lower", "BB_%B",
                                                       "BB_bandwidth", "ATR14", "ATR%", "HV20", "HV60", "CMF20", "DD",
                                                       "Volume", "VolSMA50"]}
    R["tech_snapshot"]["VWAP séance (dernière)"] = float(R["intraday"]["VWAP"].iloc[-1])
    R["tech_snapshot"]["VWAP ancré au pic"] = float(R["avwap_peak"].iloc[-1])

    # ------------------------------------------------ fondamentaux
    a, q = annual_table(), quarterly_table()
    R["annual"], R["quarterly"] = a, q
    R["ratios_a"], R["ratios_q"] = ratios(a), ratios(q, 4)
    R["ttm"] = ttm_snapshot()
    R["estimates"] = {k: load_csv(f"NVDA_{k}.csv", index_col=0) for k in
                      ["earnings_estimate", "revenue_estimate", "eps_trend", "eps_revisions", "growth_estimates",
                       "recommendations_summary", "earnings_history"]}
    R["price_targets"] = json.loads((DATA / "NVDA_price_targets.json").read_text())
    R["dividends"] = load_csv("NVDA_dividends.csv", index_col=0)
    R["splits"] = load_csv("NVDA_splits.csv", index_col=0)

    # ------------------------------------------------ valorisation
    R["peers"] = va.peer_table()
    R["nvda_extra"] = va.nvda_extra_multiples()
    pe = va.historical_pe()
    R["pe_hist"], R["pe_stats"] = pe, va.pe_stats(pe["PE_TTM"])

    # ------------------------------------------------ quant
    panel = close_panel(["NVDA", *PEERS, *BENCH])
    R["panel"] = panel
    rets = panel.pct_change()
    r = rets["NVDA"].dropna()
    rf = qt.rf_daily(r.index)
    R["rf10"], R["rf10_date"] = qt.rf_10y_last()
    R["ret_freq"] = pd.DataFrame({
        "Journalier": qt.distribution(r),
        "Hebdomadaire": qt.distribution(panel["NVDA"].resample("W-FRI").last().pct_change()),
        "Mensuel": qt.distribution(panel["NVDA"].resample("ME").last().pct_change())}).T
    perf = {}
    for t in panel.columns:
        rt = rets[t].dropna()
        for lbl, yrs in [("10 ans", 10), ("5 ans", 5), ("3 ans", 3), ("1 an", 1)]:
            s = rt[rt.index > rt.index[-1] - pd.DateOffset(years=yrs)]
            perf[(t, lbl)] = qt.perf_stats(s, qt.rf_daily(s.index))
    R["perf"] = pd.DataFrame(perf).T
    R["var"] = qt.var_cvar(r[r.index > r.index[-1] - pd.DateOffset(years=5)])
    R["var_10y"] = qt.var_cvar(r)
    w5 = panel.resample("W-FRI").last().pct_change()
    w5 = w5[w5.index > w5.index[-1] - pd.DateOffset(years=5)]
    R["corr_w5"] = w5.corr()
    R["corr_d1"] = rets[rets.index > rets.index[-1] - pd.DateOffset(years=1)].corr()
    betas = {}
    for b in ["^GSPC", "^NDX"]:
        for lbl, data in [("Hebdo 5 ans", w5), ("Journalier 1 an", rets[rets.index > rets.index[-1] - pd.DateOffset(years=1)]),
                          ("Journalier 5 ans", rets[rets.index > rets.index[-1] - pd.DateOffset(years=5)])]:
            betas[(b, lbl)] = qt.beta(data["NVDA"], data[b])
    R["betas"] = pd.DataFrame(betas).T
    R["beta_soxx_w5"] = qt.beta(w5["SOXX"], w5["^GSPC"])["beta"]
    R["rolling_beta"] = pd.DataFrame({b: qt.rolling_beta(rets["NVDA"], rets[b]) for b in ["^GSPC", "^NDX"]})
    R["dd_episodes"] = qt.drawdown_episodes(panel["NVDA"], -0.25)
    R["stress"] = qt.period_returns(panel, qt.stress_periods())
    R["vol_regime"] = qt.high_vol_regime_stats(rets["NVDA"], rets["^GSPC"])

    # ------------------------------------------------ WACC & DCF
    braw = R["betas"].loc[("^GSPC", "Hebdo 5 ans"), "beta"]
    bblume = 0.67 * braw + 0.33
    b_used = (bblume + R["beta_soxx_w5"]) / 2
    R["beta_raw"], R["beta_blume"], R["beta_used"] = braw, bblume, b_used
    w = va.wacc_capm(R["rf10"], b_used, ERP, w_debt=load_info("NVDA")["totalDebt"] / load_info("NVDA")["marketCap"])
    R["wacc"] = w
    W = round(w["WACC"], 4)
    inp = va.dcf_inputs()
    R["dcf_inputs"] = inp
    scs = scenarios(W, inp.fy28_consensus_growth)
    R["scenarios_def"] = scs
    R["dcf"] = {s.name: va.run_dcf(s, inp) for s in scs}
    R["dcf_implied"] = {s.name: va.implied_return(s, inp) for s in scs}
    R["dcf_weighted"] = sum(SCEN_PROBA[k] * v["Valeur/action ($)"] for k, v in R["dcf"].items())
    R["sens"] = va.sensitivity(scs[1], inp, np.round(np.arange(0.09, 0.1551, 0.01), 3), np.round(np.arange(0.015, 0.0451, 0.005), 3))
    R["sens_bear"] = va.sensitivity(scs[0], inp, np.round(np.arange(0.10, 0.1651, 0.01), 3), np.round(np.arange(0.010, 0.0351, 0.005), 3))
    R["sens_bull"] = va.sensitivity(scs[2], inp, np.round(np.arange(0.08, 0.1451, 0.01), 3), np.round(np.arange(0.020, 0.0501, 0.005), 3))

    # ------------------------------------------------ cycles & sentiment
    R["earn"] = cy.earnings_reactions(px)
    R["earn_sum"] = cy.earnings_summary(R["earn"])
    R["earn_sum_3y"] = cy.earnings_summary(R["earn"][R["earn"].index >= pd.Timestamp("2023-11-01").date()])
    R["rsi_events"] = cy.rsi_events(ind)
    R["phases"] = cy.acc_dist_phases(ind)
    R["phase_stats"] = cy.phase_stats(R["phases"], ind["Close"])
    R["season"] = cy.seasonality(panel["NVDA"])
    R["weekday"] = cy.weekday_effect(r)
    R["big_moves"] = cy.after_big_moves(panel["NVDA"])
    R["dd_cond"] = cy.conditional_drawdown_forward(panel["NVDA"])
    R["excess"] = cy.excess_metrics(ind)
    R["upgrades"] = load_csv("NVDA_upgrades_downgrades.csv", index_col=0)
    R["insiders"] = load_csv("NVDA_insider_transactions.csv", index_col=0)

    # ------------------------------------------------ backtests
    d = bt.prepare(px)
    R["bt_full"], R["bt_full_sims"] = bt.run_all(d)
    R["bt_train"], _ = bt.run_all(d, None, "2021-12-31")
    R["bt_test"], R["bt_test_sims"] = bt.run_all(d, "2022-01-01", None)
    opt = {n: bt.optimize(d, n, None, "2021-12-31")[0] for n in bt.GRIDS}
    R["bt_opt_params"] = opt
    R["bt_test_opt"], R["bt_test_opt_sims"] = bt.run_all(d, "2022-01-01", None, opt)
    R["wf"], R["wf_params"], R["wf_sims"] = bt.walk_forward(d)
    R["bt_robust"] = bt.robustness({t: load_prices(t) for t in [*PEERS, "SOXX"]})

    # ------------------------------------------------ scénarios 6/12 mois
    R["fwd"] = forward_scenarios(R)

    # ------------------------------------------------ synthèse
    R["scores"] = scorecard(R)
    R["fair"] = fair_value(R)
    if save:
        export(R)
    return R


def forward_scenarios(R: dict) -> pd.DataFrame:
    """Prix = BPA FY2028 du scénario × P/E appliqué. Les BPA bornes (bas/haut)
    sont ceux du consensus Yahoo ; les multiples s'appuient sur l'historique."""
    ee = R["estimates"]["earnings_estimate"]
    lo, avg, hi = ee.loc["+1y", "low"], ee.loc["+1y", "avg"], ee.loc["+1y", "high"]
    rows = [
        {"scénario": "Pessimiste", "proba": 0.30, "BPA FY2028": lo, "P/E 6 m": 8.0, "P/E 12 m": 9.0,
         "croissance BPA FY28 %": 100 * (lo / ee.loc["0y", "avg"] - 1),
         "catalyseurs": "Révisions en baisse du consensus FY2028 ; pause des commandes hyperscalers ; vide de gouvernance prolongé (recherche de CEO) ; nouvelles restrictions export ; régulation IA post-midterms.",
         "risques": "Capitulation sous 124,5 $ (plus bas du 20/11/2026) ; multiple comprimé façon cycle 2022."},
        {"scénario": "Central", "proba": 0.45, "BPA FY2028": 0.93 * avg, "P/E 6 m": 10.5, "P/E 12 m": 12.5,
         "croissance BPA FY28 %": 100 * (0.93 * avg / ee.loc["0y", "avg"] - 1),
         "catalyseurs": "T4 FY2027 conforme au guidance (130 Md$ ± 3 %, publication prévue le 24/02/2027) ; montée en cadence Vera Rubin ; nomination d'un CEO permanent.",
         "risques": "Consensus FY2028 légèrement trop optimiste (−7 %) ; volatilité macro (taux, élections)."},
        {"scénario": "Optimiste", "proba": 0.25, "BPA FY2028": hi, "P/E 6 m": 13.0, "P/E 12 m": 16.0,
         "croissance BPA FY28 %": 100 * (hi / ee.loc["0y", "avg"] - 1),
         "catalyseurs": "Relèvement du consensus (engagements fournisseurs 390 Md$) ; réouverture partielle de la Chine ; CEO crédible nommé rapidement ; re-rating vers le bas de la fourchette historique de P/E.",
         "risques": "Excès spéculatif rapide (titre > 40 % au-dessus du SMA200) puis rechute."},
    ]
    df = pd.DataFrame(rows).set_index("scénario")
    df["Prix 6 m ($)"] = df["BPA FY2028"] * df["P/E 6 m"]
    df["Prix 12 m ($)"] = df["BPA FY2028"] * df["P/E 12 m"]
    df["Var. 6 m %"] = 100 * (df["Prix 6 m ($)"] / R["last_close"] - 1)
    df["Var. 12 m %"] = 100 * (df["Prix 12 m ($)"] / R["last_close"] - 1)
    return df


def scorecard(R: dict) -> pd.DataFrame:
    """Notes /10 : règles explicites (voir colonne 'justification')."""
    t, rq = R["tech_snapshot"], R["ratios_q"]
    pe_pct = R["pe_stats"].loc["5 ans", "percentile actuel %"]
    dcf_gap = 100 * (R["dcf_weighted"] / R["last_close"] - 1)
    trend_score = R["trend"]["score_0_4"].astype(int)
    tech = round(10 * trend_score.mean() / 4, 1)
    crit = {"RSI14 > 50": t["RSI14"] > 50, "MACD hist. > 0": t["hist"] > 0, "ROC 63 j > 0": t["ROC63"] > 0,
            "Clôture > SMA50": t["Close"] > t["SMA50"], "Stoch. %K > %D": t["%K"] > t["%D"]}
    mom = 2.0 * sum(bool(v) for v in crit.values())
    hv = R["excess"]["percentile HV20 %"]
    risk_parts = {"volatilité (inverse du percentile HV20)": (100 - hv) / 10,
                  "bêta vs S&P 500": float(np.clip(10 - 3.5 * R["beta_raw"], 0, 10)),
                  "bilan (trésorerie nette, couverture intérêts)": 9.0,
                  "gouvernance & concentration clients": 3.0}
    risk = round(float(np.mean(list(risk_parts.values()))), 1)
    R["risk_parts"], R["mom_crit"] = risk_parts, crit
    rows = {
        "Qualité fondamentale": (9.0, "Marge brute ~75 %, marge op. ~66 %, ROIC > 85 %, trésorerie nette ~60 Md$ ; −1 pour la "
                                 "dégradation de la conversion cash au T2 FY27 (OCF/RN 0,40, DSO 46→60 j)."),
        "Valorisation": (round(np.clip(5 + (50 - pe_pct) / 20 + dcf_gap / 10, 1, 10), 1),
                         f"P/E TTM au percentile {pe_pct:.0f} % sur 5 ans (bon marché) mais valeur DCF pondérée {R['dcf_weighted']:.0f} $ "
                         f"({dcf_gap:+.0f} % vs cours) au WACC CAPM de {100*R['wacc']['WACC']:.1f} %."),
        "Analyse technique": (tech, f"Score de tendance moyen {trend_score.mean():.1f}/4 sur J/H/M ; cours sous SMA50/SMA200 journalières."),
        "Momentum": (float(mom), f"{sum(bool(v) for v in crit.values())}/5 critères haussiers (seul %K > %D) : RSI {t['RSI14']:.0f}, "
                     f"hist. MACD {t['hist']:+.2f}, ROC 63 j {t['ROC63']:+.0f} %."),
        "Risque (10 = faible)": (risk, f"Moyenne de 4 composantes : vol. 20 j {t['HV20']*100:.0f} % (percentile {hv:.0f} %), bêta {R['beta_raw']:.1f}, "
                                 "bilan très solide (9/10), gouvernance/concentration (3/10 : CEO intérimaire, hyperscalers ≈ 56 % du CA Data Center)."),
        "Potentiel de croissance": (8.0, "Consensus CA FY2027E +96 %, FY2028E +71 % ; ralentissement inévitable mais "
                                    "plateforme CUDA/Rubin dominante."),
    }
    return pd.DataFrame(rows, index=["note /10", "justification"]).T


def fair_value(R: dict) -> dict:
    """Juste valeur = 50 % DCF pondéré (intrinsèque) + 50 % objectif « multiples »
    du scénario central à 12 mois actualisé d'un an au coût des fonds propres."""
    ke = R["wacc"]["Ke"]
    rel = R["fwd"].loc["Central", "Prix 12 m ($)"] / (1 + ke)
    fv = 0.5 * R["dcf_weighted"] + 0.5 * rel
    inp, base = R["dcf_inputs"], R["scenarios_def"][1]
    ev12 = float((R["fwd"]["proba"] * R["fwd"]["Prix 12 m ($)"]).sum())
    ev6 = float((R["fwd"]["proba"] * R["fwd"]["Prix 6 m ($)"]).sum())
    out = {"DCF pondéré ($)": R["dcf_weighted"], "Objectif central 12 m actualisé ($)": rel, "Juste valeur ($)": fv,
           "Écart cours / juste valeur %": 100 * (R["last_close"] / fv - 1),
           "Espérance prix 6 m ($)": ev6, "Espérance prix 12 m ($)": ev12,
           "DCF Base à WACC 10 % ($)": va.run_dcf(base, inp, wacc=0.10)["Valeur/action ($)"]}
    for p in (120, 125, 150, 200):
        out[f"Rendement implicite Base si achat à {p} $ %"] = 100 * va.implied_return(base, va.DCFInputs(**{**inp.__dict__, "price": p}))
    return out


def export(R: dict) -> None:
    RES.mkdir(exist_ok=True)
    tabs = {k: v for k, v in R.items() if isinstance(v, pd.DataFrame) and k not in ("px", "ind", "panel", "intraday", "phases", "pe_hist", "rolling_beta", "weekly", "monthly", "upgrades", "insiders")}
    for k, v in tabs.items():
        v.to_csv(RES / f"{k}.csv")
    R["ind"].to_csv(RES / "nvda_indicateurs_journaliers.csv")
    R["pe_hist"].to_csv(RES / "nvda_pe_historique.csv")
    for k, v in R["dcf"].items():
        v["table"].to_csv(RES / f"dcf_{k.lower()}.csv")
    summary = {
        "date_derniere_cloture": str(R["last_date"].date()), "cours": R["last_close"],
        "collecte_utc": R["meta"]["fetched_at_utc"], "wacc": R["wacc"],
        "dcf": {k: {kk: (float(vv) if isinstance(vv, (int, float, np.floating)) else vv) for kk, vv in v.items() if kk not in ("table", "stub")} for k, v in R["dcf"].items()},
        "dcf_pondere": R["dcf_weighted"], "rendement_implicite": R["dcf_implied"],
        "tech_snapshot": R["tech_snapshot"], "juste_valeur": R["fair"], "scores": R["scores"]["note /10"].to_dict(),
    }
    (RES / "summary.json").write_text(json.dumps(summary, indent=2, default=str, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    R = run()
    print(R["scores"])
