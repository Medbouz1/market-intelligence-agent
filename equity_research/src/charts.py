"""
charts.py — Graphiques matplotlib du rapport (PNG 200 dpi dans figures/).

Palette catégorielle validée (ordre fixe, jamais recyclé) ; un seul axe Y par
panneau ; légende dès 2 séries ; grilles discrètes.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.patches import Rectangle
from scipy import stats

from paths import FIGURES as FIG  # noqa: E402
C = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
TXT, TXT2, GRID = "#191919", "#666666", "#e6e6e6"
UP, DOWN = "#00b894", "#ec4647"

plt.rcParams.update({
    "figure.dpi": 110, "savefig.dpi": 200, "font.family": "DejaVu Sans", "font.size": 9,
    "axes.edgecolor": "#cccccc", "axes.labelcolor": TXT2, "axes.titlesize": 11, "axes.titleweight": "bold",
    "axes.titlecolor": TXT, "axes.titlelocation": "left", "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
    "axes.spines.top": False, "axes.spines.right": False, "xtick.color": TXT2, "ytick.color": TXT2,
    "legend.frameon": False, "legend.fontsize": 8, "lines.linewidth": 1.6, "axes.prop_cycle": matplotlib.cycler(color=C),
})


def _save(fig, name: str, src: str = "Source : Yahoo Finance via yfinance ; calculs de l'auteur.") -> Path:
    FIG.mkdir(exist_ok=True)
    fig.text(0.01, 0.005, src, fontsize=7, color=TXT2, ha="left", va="bottom")
    p = FIG / f"{name}.png"
    fig.savefig(p, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return p


def _plain_log(ax, fmt="{:,.0f}"):
    """Échelle log avec graduations lisibles (pas de notation 6×10¹)."""
    f = matplotlib.ticker.FuncFormatter(lambda v, _: fmt.format(v) if v >= 1 else f"{v:.1f}")
    ax.yaxis.set_major_formatter(f)
    ax.yaxis.set_minor_formatter(matplotlib.ticker.FuncFormatter(
        lambda v, _: fmt.format(v) if str(int(round(v / 10 ** np.floor(np.log10(v)))))[0] in "25" else ""))


def _label_end(ax, s: pd.Series, txt: str, color: str, dy=0):
    s = s.dropna()
    ax.annotate(txt, (s.index[-1], s.iloc[-1]), xytext=(4, dy), textcoords="offset points", fontsize=7.5, color=TXT, va="center")


# 1 ---------------------------------------------------------------- historique
def price_history(R):
    ind = R["ind"]
    fig, (ax, axv) = plt.subplots(2, 1, figsize=(10, 5.6), sharex=True, gridspec_kw={"height_ratios": [3.2, 1]})
    ax.plot(ind.index, ind["Close"], color=C[0], lw=1.3, label="Clôture (ajustée des splits)")
    ax.plot(ind.index, ind["SMA50"], color=C[1], lw=1.1, label="SMA 50")
    ax.plot(ind.index, ind["SMA200"], color=C[6], lw=1.1, label="SMA 200")
    ax.set_yscale("log")
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f} $" if v >= 1 else f"{v:.1f} $"))
    for d, row in R["crosses"].iterrows():
        ax.axvline(d, color=UP if row["type"] == "Golden Cross" else DOWN, lw=0.7, ls=":", alpha=0.9)
    ax.set_title(f"NVDA — cours journalier sur 10 ans (échelle log), {ind.index[0]:%d/%m/%Y} → {ind.index[-1]:%d/%m/%Y}")
    ax.legend(loc="upper left")
    ax.text(0.99, 0.03, "pointillés verts : golden cross · rouges : death cross (SMA50/200)", transform=ax.transAxes,
            ha="right", fontsize=7, color=TXT2)
    axv.bar(ind.index, ind["Volume"] / 1e6, color=C[0], alpha=0.35, width=1.0)
    axv.plot(ind.index, ind["VolSMA50"] / 1e6, color=C[1], lw=1, label="Volume moy. 50 j")
    axv.set_ylabel("Volume (M titres)")
    axv.legend(loc="upper left")
    return _save(fig, "fig01_cours_historique")


# 2 ---------------------------------------------------------------- chandeliers
def candles(R, n=130):
    d = R["ind"].iloc[-n:]
    fig, (ax, axv) = plt.subplots(2, 1, figsize=(10, 5.8), sharex=True, gridspec_kw={"height_ratios": [3.4, 1]})
    x = np.arange(len(d))
    for i, (_, r) in enumerate(d.iterrows()):
        col = UP if r["Close"] >= r["Open"] else DOWN
        ax.vlines(i, r["Low"], r["High"], color=col, lw=0.8)
        ax.add_patch(Rectangle((i - 0.32, min(r["Open"], r["Close"])), 0.64, max(abs(r["Close"] - r["Open"]), 0.05), color=col))
    ax.plot(x, d["SMA20"], color=C[0], lw=1.1, label="SMA 20")
    ax.plot(x, d["SMA50"], color=C[1], lw=1.1, label="SMA 50")
    ax.plot(x, d["SMA200"], color=C[6], lw=1.1, label="SMA 200")
    ax.fill_between(x, d["BB_lower"], d["BB_upper"], color=C[0], alpha=0.07, label="Bandes de Bollinger (20, 2σ)")
    for _, lv in R["sr"].iterrows():
        if d["Low"].min() * 0.95 < lv["niveau"] < d["High"].max() * 1.05:
            ax.axhline(lv["niveau"], color=TXT2, lw=0.6, ls="--")
            ax.text(len(d) + 0.5, lv["niveau"], f"{lv['nature'][:3]}. {lv['niveau']:.0f}", fontsize=6.5, color=TXT2, va="center")
    ax.set_title(f"\n\nChandeliers journaliers — {d.index[0]:%d/%m/%Y} → {d.index[-1]:%d/%m/%Y} (bougie verte = clôture ≥ ouverture)")
    ax.legend(loc="lower left", ncol=4, bbox_to_anchor=(0, 1.0), borderaxespad=1.6)
    ax.set_ylabel("$")
    axv.bar(x, d["Volume"] / 1e6, color=[UP if c >= o else DOWN for c, o in zip(d["Close"], d["Open"])], alpha=0.6, width=0.7)
    axv.set_ylabel("Volume (M)")
    ticks = x[::15]
    axv.set_xticks(ticks, [d.index[i].strftime("%d/%m/%y") for i in ticks])
    ax.set_xlim(-1, len(d) + 6)
    return _save(fig, "fig02_chandeliers")


# 3 ---------------------------------------------------------------- RSI / MACD / Stoch
def momentum_panels(R, n=260):
    d = R["ind"].iloc[-n:]
    fig, axs = plt.subplots(4, 1, figsize=(10, 7.6), sharex=True, gridspec_kw={"height_ratios": [2.2, 1, 1, 1]})
    axs[0].plot(d.index, d["Close"], color=C[0], label="Clôture")
    axs[0].plot(d.index, d["EMA20"], color=C[1], lw=1, label="EMA 20")
    axs[0].plot(d.index, d["EMA50"], color=C[2], lw=1, label="EMA 50")
    axs[0].plot(d.index, d["EMA200"], color=C[6], lw=1, label="EMA 200")
    axs[0].legend(loc="upper left", ncol=4); axs[0].set_title("Prix, RSI 14, MACD (12, 26, 9) et stochastique (14, 3, 3) — 12 derniers mois")
    axs[1].plot(d.index, d["RSI14"], color=C[6], lw=1.2)
    axs[1].axhspan(70, 100, color=DOWN, alpha=0.06); axs[1].axhspan(0, 30, color=UP, alpha=0.08)
    for y in (30, 50, 70): axs[1].axhline(y, color=TXT2, lw=0.5, ls=":")
    axs[1].set_ylim(10, 90); axs[1].set_ylabel("RSI 14")
    _label_end(axs[1], d["RSI14"], f"{d['RSI14'].iloc[-1]:.0f}", C[6])
    axs[2].bar(d.index, d["hist"], color=[UP if v >= 0 else DOWN for v in d["hist"]], width=1.0, alpha=0.6, label="Histogramme")
    axs[2].plot(d.index, d["macd"], color=C[0], lw=1.1, label="MACD")
    axs[2].plot(d.index, d["signal"], color=C[1], lw=1.1, label="Signal")
    axs[2].legend(loc="upper left", ncol=3); axs[2].set_ylabel("MACD ($)")
    axs[3].plot(d.index, d["%K"], color=C[0], lw=1.1, label="%K"); axs[3].plot(d.index, d["%D"], color=C[1], lw=1.1, label="%D")
    for y in (20, 80): axs[3].axhline(y, color=TXT2, lw=0.5, ls=":")
    axs[3].legend(loc="upper left", ncol=2); axs[3].set_ylabel("Stoch.")
    axs[3].xaxis.set_major_formatter(mdates.DateFormatter("%m/%y"))
    return _save(fig, "fig03_rsi_macd_stoch")


# 4 ---------------------------------------------------------------- ADX / OBV / CMF
def trend_volume_panels(R, n=260):
    d = R["ind"].iloc[-n:]
    fig, axs = plt.subplots(3, 1, figsize=(10, 6.2), sharex=True)
    axs[0].plot(d.index, d["ADX"], color=TXT, lw=1.3, label="ADX")
    axs[0].plot(d.index, d["+DI"], color=UP, lw=1.1, label="+DI")
    axs[0].plot(d.index, d["-DI"], color=DOWN, lw=1.1, label="−DI")
    axs[0].axhline(25, color=TXT2, lw=0.5, ls=":"); axs[0].legend(loc="upper left", ncol=3)
    axs[0].set_title("Force de tendance (ADX/DMI 14), OBV et Chaikin Money Flow (20) — 12 derniers mois")
    axs[1].plot(d.index, d["OBV"] / 1e9, color=C[0]); axs[1].set_ylabel("OBV (Md titres)")
    axs[2].fill_between(d.index, d["CMF20"], 0, where=d["CMF20"] >= 0, color=UP, alpha=0.5, label="CMF > 0 (pression acheteuse)")
    axs[2].fill_between(d.index, d["CMF20"], 0, where=d["CMF20"] < 0, color=DOWN, alpha=0.5, label="CMF < 0 (pression vendeuse)")
    axs[2].legend(loc="upper left", ncol=2); axs[2].set_ylabel("CMF 20")
    axs[2].xaxis.set_major_formatter(mdates.DateFormatter("%m/%y"))
    return _save(fig, "fig04_adx_obv_cmf")


# 5 ---------------------------------------------------------------- volatilité & drawdown
def vol_drawdown(R):
    d = R["ind"]
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(10, 5.6), sharex=True)
    a1.plot(d.index, 100 * d["HV20"], color=C[0], lw=0.9, label="Vol. historique 20 j")
    a1.plot(d.index, 100 * d["HV60"], color=C[1], lw=1.2, label="Vol. historique 60 j")
    a1.set_ylabel("% annualisé"); a1.legend(loc="upper left")
    a1.set_title("Volatilité historique annualisée et drawdown depuis le plus haut historique (10 ans)")
    a2.fill_between(d.index, 100 * d["DD"], 0, color=DOWN, alpha=0.35)
    a2.plot(d.index, 100 * d["DD"], color=DOWN, lw=0.8)
    a2.set_ylabel("Drawdown %")
    for _, e in R["dd_episodes"].iterrows():
        a2.annotate(f"{e['baisse %']:.0f} %", (pd.Timestamp(e["creux"]), e["baisse %"]), xytext=(0, -9),
                    textcoords="offset points", ha="center", fontsize=7, color=TXT)
    a2.set_ylim(-80, 3)
    return _save(fig, "fig05_volatilite_drawdown")


# 6 ---------------------------------------------------------------- croissance financière
def financial_growth(R):
    a, q, rq = R["annual"], R["quarterly"].dropna(subset=["Total Revenue"]), R["ratios_q"]
    fig, axs = plt.subplots(1, 3, figsize=(11, 3.9))
    x = np.arange(len(a))
    axs[0].bar(x - 0.2, a["Total Revenue"] / 1e9, 0.38, color=C[0], label="Chiffre d'affaires")
    axs[0].bar(x + 0.2, a["Net Income"] / 1e9, 0.38, color=C[1], label="Résultat net")
    for i, v in enumerate(a["Total Revenue"] / 1e9): axs[0].text(i - 0.2, v + 3, f"{v:.0f}", ha="center", fontsize=7)
    axs[0].set_xticks(x, a.index); axs[0].set_ylabel("Md$"); axs[0].legend(loc="upper left")
    axs[0].set_title("Annuel (exercices clos fin janv.)")
    xq = np.arange(len(q))
    cols = [C[0] if not dv else "#84b9f3" for dv in q["dérivé"]]
    axs[1].bar(xq, q["Total Revenue"] / 1e9, 0.6, color=cols)
    for i, v in enumerate(q["Total Revenue"] / 1e9): axs[1].text(i, v + 1.5, f"{v:.0f}", ha="center", fontsize=7)
    axs[1].set_xticks(xq, [f"{d:%m/%y}" for d in q.index]); axs[1].set_title("CA trimestriel (Md$)")
    axs[1].text(0.02, 0.92, "barre claire = T3 FY27 dérivé (TTM − 3 trim.)", transform=axs[1].transAxes, fontsize=6.5, color=TXT2)
    ra = R["ratios_a"]
    for k, col in [("Marge brute %", C[0]), ("Marge opérationnelle %", C[1]), ("Marge nette %", C[2])]:
        axs[2].plot(ra.index, ra[k], marker="o", ms=4, color=col, label=k.replace(" %", ""))
        axs[2].annotate(f"{ra[k].iloc[-1]:.0f} %", (len(ra) - 1, ra[k].iloc[-1]), xytext=(5, 0), textcoords="offset points", fontsize=7)
    axs[2].set_ylim(0, 90); axs[2].set_title("Marges annuelles (%)"); axs[2].legend(loc="lower right")
    fig.tight_layout()
    return _save(fig, "fig06_croissance_financiere")


# 7 ---------------------------------------------------------------- qualité des bénéfices
def earnings_quality(R):
    q = R["quarterly"].dropna(subset=["Operating Cash Flow"])
    rq = R["ratios_q"].loc[q.index]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 3.8))
    x = np.arange(len(q)); w = 0.27
    a1.bar(x - w, q["Net Income"] / 1e9, w, color=C[0], label="Résultat net")
    a1.bar(x, q["Operating Cash Flow"] / 1e9, w, color=C[1], label="Flux opérationnel (OCF)")
    a1.bar(x + w, (q["Operating Cash Flow"] + q["Capital Expenditure"]) / 1e9, w, color=C[2], label="FCF")
    a1.set_xticks(x, [f"{d:%m/%y}" for d in q.index]); a1.set_ylabel("Md$"); a1.legend(loc="upper left")
    a1.set_title("Conversion du résultat en trésorerie (trimestriel)")
    for k, col in [("DSO (jours)", C[0]), ("DIO (jours)", C[1]), ("DPO (jours)", C[2])]:
        a2.plot(x, rq[k], marker="o", ms=4, color=col, label=k)
        a2.annotate(f"{rq[k].iloc[-1]:.0f}", (x[-1], rq[k].iloc[-1]), xytext=(5, 0), textcoords="offset points", fontsize=7)
    a2.set_xticks(x, [f"{d:%m/%y}" for d in q.index]); a2.legend(loc="center left"); a2.set_title("Besoin en fonds de roulement (jours)")
    fig.tight_layout()
    return _save(fig, "fig07_qualite_benefices")


# 8 ---------------------------------------------------------------- pairs
def peers(R):
    p = R["panel"][["NVDA", "AMD", "AVGO", "TSM", "SOXX", "^NDX"]]
    p = p[p.index > p.index[-1] - pd.DateOffset(years=5)]
    base = 100 * p / p.iloc[0]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.0), gridspec_kw={"width_ratios": [1.5, 1]})
    names = {"^NDX": "Nasdaq 100"}
    for i, t in enumerate(base.columns):
        a1.plot(base.index, base[t], color=C[i], lw=1.3 if t == "NVDA" else 1.0, label=names.get(t, t))
        a1.annotate(f"{base[t].iloc[-1]:.0f}", (base.index[-1], base[t].iloc[-1]), xytext=(3, 0), textcoords="offset points", fontsize=7)
    a1.set_yscale("log"); _plain_log(a1); a1.set_title(f"Performance base 100 ({base.index[0]:%d/%m/%Y}), dividendes inclus")
    a1.legend(loc="upper left", ncol=2)
    pt = R["peers"]
    mets = ["P/E TTM", "P/E forward", "VE/EBITDA", "P/S TTM"]
    x = np.arange(len(mets)); w = 0.2
    for i, t in enumerate(pt.columns):
        vals = pt.loc[mets, t].astype(float).values
        a2.bar(x + (i - 1.5) * w, vals, w * 0.92, color=C[i], label=t)
        for xx, v in zip(x + (i - 1.5) * w, vals):
            a2.text(xx, v + 1, f"{v:.0f}", ha="center", fontsize=6, color=TXT)
    a2.set_xticks(x, mets); a2.set_title("Multiples actuels (x)")
    a2.legend(loc="upper right", ncol=2)
    fig.tight_layout()
    return _save(fig, "fig08_comparaison_concurrents")


# 9 ---------------------------------------------------------------- P/E historique
def pe_history(R):
    pe = R["pe_hist"]["PE_TTM"]
    st = R["pe_stats"].loc["5 ans"]
    fig, ax = plt.subplots(figsize=(10, 3.8))
    ax.plot(pe.index, pe, color=C[0], lw=1.1, label="P/E TTM (BPA ajusté Yahoo)")
    ax.axhline(st["médiane"], color=C[1], lw=1, ls="--", label=f"Médiane 5 ans ({st['médiane']:.0f}x)")
    ax.axhspan(st["p10"], st["p90"], color=C[1], alpha=0.07, label=f"Décile 10–90 sur 5 ans ({st['p10']:.0f}x–{st['p90']:.0f}x)")
    ax.set_yscale("log"); _plain_log(ax); ax.set_ylabel("x")
    _label_end(ax, pe, f"{pe.iloc[-1]:.1f}x", C[0])
    ax.set_title("P/E TTM historique — BPA ajusté sommé sur 4 trimestres, daté au lendemain de la publication")
    ax.legend(loc="upper right")
    return _save(fig, "fig09_pe_historique")


# 10 --------------------------------------------------------------- DCF
def dcf_chart(R):
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.2), gridspec_kw={"width_ratios": [1, 1.25]})
    names = list(R["dcf"])
    vals = [R["dcf"][k]["Valeur/action ($)"] for k in names]
    cols = [DOWN, C[0], UP]
    a1.bar(names, vals, color=cols, width=0.55)
    for i, v in enumerate(vals):
        a1.text(i, v + 4, f"{v:.0f} $", ha="center", fontsize=8.5, color=TXT)
    a1.axhline(R["last_close"], color=TXT, lw=1, ls="--")
    a1.text(2.35, R["last_close"] + 4, f"Cours {R['last_close']:.2f} $", fontsize=7.5, ha="right")
    a1.axhline(R["dcf_weighted"], color=C[6], lw=1, ls=":")
    a1.text(-0.35, R["dcf_weighted"] + 4, f"Pondéré {R['dcf_weighted']:.0f} $", fontsize=7.5, color=TXT)
    a1.set_title("Valeur intrinsèque par action (DCF)"); a1.set_ylabel("$ / action")
    s = R["sens"].astype(float)
    im = a2.imshow(s.values, cmap="RdBu", aspect="auto", vmin=R["last_close"] * 0.4, vmax=R["last_close"] * 1.6)
    a2.set_xticks(range(s.shape[1]), s.columns); a2.set_yticks(range(s.shape[0]), s.index)
    a2.set_xlabel("Croissance terminale"); a2.set_ylabel("WACC"); a2.grid(False)
    for i in range(s.shape[0]):
        for j in range(s.shape[1]):
            v = s.values[i, j]
            if np.isfinite(v):
                a2.text(j, i, f"{v:.0f}", ha="center", va="center", fontsize=7, color=TXT)
    a2.set_title("Sensibilité — scénario Base ($/action ; bleu = au-dessus du cours)")
    fig.colorbar(im, ax=a2, fraction=0.04)
    fig.tight_layout()
    return _save(fig, "fig10_dcf")


# 11 --------------------------------------------------------------- backtests
def backtests(R):
    fig, axs = plt.subplots(1, 3, figsize=(12, 4.0))
    for ax, sims, ttl in [(axs[0], R["bt_full_sims"], "Période complète (paramètres par défaut)"),
                          (axs[1], R["bt_test_opt_sims"], "Test 2022→2026 (paramètres optimisés 2016–2021)"),
                          (axs[2], R["wf_sims"], "Walk-forward 2020→2026 (3 ans train / 1 an test)")]:
        for i, (k, s) in enumerate(sims.items()):
            eq = (1 + s["ret"]).cumprod()
            ax.plot(eq.index, eq, color=C[i], lw=1.1, label=k)
            ax.annotate(f"{eq.iloc[-1]:.1f}x", (eq.index[-1], eq.iloc[-1]), xytext=(3, 0), textcoords="offset points", fontsize=6.5)
        ax.set_yscale("log"); _plain_log(ax, "{:,.1f}"); ax.set_title(ttl, fontsize=9)
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%y"))
    axs[0].legend(loc="upper left", fontsize=6.8)
    fig.suptitle("Courbes de capital (1 $ investi, frais 10 bps/côté, exécution à l'ouverture J+1)", x=0.01, ha="left",
                 fontsize=11, fontweight="bold", color=TXT)
    fig.tight_layout()
    return _save(fig, "fig11_backtests")


# 12 --------------------------------------------------------------- distribution
def distribution(R):
    r = 100 * R["panel"]["NVDA"].pct_change().dropna()
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 3.8))
    a1.hist(r, bins=120, density=True, color=C[0], alpha=0.75, label="Rendements journaliers")
    xs = np.linspace(r.min(), r.max(), 400)
    a1.plot(xs, stats.norm.pdf(xs, r.mean(), r.std()), color=C[1], lw=1.5, label="Loi normale de même μ, σ")
    v95 = R["var_10y"].loc["95 %", "VaR hist. %"]; v99 = R["var_10y"].loc["99 %", "VaR hist. %"]
    for v, l, yy in [(v95, "VaR 95 %", 0.85), (v99, "VaR 99 %", 0.6)]:
        a1.axvline(-v, color=DOWN, lw=0.9, ls="--")
        a1.text(-v - 0.3, a1.get_ylim()[1] * yy, f"{l}\n−{v:.1f} %", fontsize=7, ha="right")
    a1.set_xlim(-15, 15); a1.legend(loc="upper right"); a1.set_title("Distribution des rendements journaliers (10 ans)")
    (osm, osr), (sl, ic, _) = stats.probplot(r, dist="norm")
    a2.scatter(osm, osr, s=6, color=C[0], alpha=0.6, label="Quantiles observés")
    a2.plot(osm, sl * osm + ic, color=C[1], lw=1.3, label="Référence normale")
    a2.set_xlabel("Quantiles théoriques"); a2.set_ylabel("Quantiles observés (%)"); a2.legend(loc="upper left")
    a2.set_title("QQ-plot : queues épaisses")
    fig.tight_layout()
    return _save(fig, "fig12_distribution_rendements")


# 13 --------------------------------------------------------------- bêta & corrélations
def beta_corr(R):
    rb = R["rolling_beta"].dropna()
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.0), gridspec_kw={"width_ratios": [1.4, 1]})
    a1.plot(rb.index, rb["^GSPC"], color=C[0], lw=1.1, label="vs S&P 500")
    a1.plot(rb.index, rb["^NDX"], color=C[1], lw=1.1, label="vs Nasdaq 100")
    a1.axhline(1, color=TXT2, lw=0.6, ls=":"); a1.legend(loc="upper left")
    a1.set_title("Bêta glissant 126 séances (journalier)")
    c = R["corr_w5"].rename(index={"^GSPC": "S&P 500", "^NDX": "Nasdaq 100"}, columns={"^GSPC": "S&P 500", "^NDX": "Nasdaq 100"})
    im = a2.imshow(c.values, cmap="Blues", vmin=0, vmax=1)
    a2.set_xticks(range(len(c)), c.columns, rotation=45, ha="right"); a2.set_yticks(range(len(c)), c.index); a2.grid(False)
    for i in range(len(c)):
        for j in range(len(c)):
            a2.text(j, i, f"{c.values[i, j]:.2f}", ha="center", va="center", fontsize=7, color="white" if c.values[i, j] > 0.7 else TXT)
    a2.set_title("Corrélations hebdomadaires (5 ans)")
    fig.tight_layout()
    return _save(fig, "fig13_beta_correlations")


# 14 --------------------------------------------------------------- publications
def earnings(R):
    e = R["earn"].iloc[-20:]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 3.8), gridspec_kw={"width_ratios": [1.6, 1]})
    x = np.arange(len(e))
    a1.bar(x - 0.2, e["gap ouverture %"], 0.38, color=C[0], label="Gap d'ouverture J+1")
    a1.bar(x + 0.2, e["réaction J+1 %"], 0.38, color=C[1], label="Réaction clôture J+1")
    a1.axhline(0, color=TXT2, lw=0.6)
    a1.set_xticks(x, [pd.Timestamp(d).strftime("%m/%y") for d in e.index], rotation=60, fontsize=7)
    a1.legend(loc="upper left"); a1.set_ylabel("%"); a1.set_title("Réaction aux 20 dernières publications")
    E = R["earn"]
    a2.scatter(E["surprise %"], E["réaction J+1 %"], s=18, color=C[0], label="Publications 2016–2026")
    a2.axhline(0, color=TXT2, lw=0.5); a2.axvline(0, color=TXT2, lw=0.5)
    a2.set_xlabel("Surprise BPA (%)"); a2.set_ylabel("Réaction J+1 (%)")
    a2.set_title(f"Surprise vs réaction (corr. {R['earn_sum']['corr(surprise, réaction)']:.2f})"); a2.legend(loc="lower right")
    fig.tight_layout()
    return _save(fig, "fig14_publications_resultats")


# 15 --------------------------------------------------------------- scénarios
def scenario_chart(R):
    f = R["fwd"]
    fig, ax = plt.subplots(figsize=(10, 4.0))
    last = R["last_date"]
    d6, d12 = last + pd.DateOffset(months=6), last + pd.DateOffset(months=12)
    hist = R["ind"]["Close"].iloc[-252:]
    ax.plot(hist.index, hist, color=TXT, lw=1.2, label="Historique (12 mois)")
    cols = {"Pessimiste": DOWN, "Central": C[0], "Optimiste": UP}
    for k, row in f.iterrows():
        ax.plot([last, d6, d12], [R["last_close"], row["Prix 6 m ($)"], row["Prix 12 m ($)"]], color=cols[k], lw=1.6,
                marker="o", ms=5, label=f"{k} ({100*row['proba']:.0f} %)")
        ax.annotate(f"{row['Prix 12 m ($)']:.0f} $", (d12, row["Prix 12 m ($)"]), xytext=(6, 0), textcoords="offset points", fontsize=8)
        ax.annotate(f"{row['Prix 6 m ($)']:.0f} $", (d6, row["Prix 6 m ($)"]), xytext=(-6, 8), textcoords="offset points", fontsize=7.5, ha="right")
    ax.axvline(last, color=TXT2, lw=0.6, ls=":")
    ax.text(last, ax.get_ylim()[1] * 0.97, f" {last:%d/%m/%Y}", fontsize=7, color=TXT2, va="top")
    ax.set_ylabel("$"); ax.legend(loc="upper left", ncol=2)
    ax.set_title("Scénarios prospectifs à 6 et 12 mois (estimations — non historiques)")
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m/%y"))
    return _save(fig, "fig15_scenarios")


# 16 --------------------------------------------------------------- saisonnalité & phases
def season_phases(R):
    s = R["season"]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 3.6), gridspec_kw={"width_ratios": [1, 1.4]})
    a1.bar(s.index, s["médiane %"], color=[UP if v >= 0 else DOWN for v in s["médiane %"]], width=0.65)
    a1.set_title("Rendement mensuel médian par mois (2016–2026)"); a1.set_ylabel("%")
    a1.tick_params(axis="x", labelsize=7)
    ph = R["phases"].iloc[-504:]
    pc = {"Hausse confirmée": UP, "Distribution": C[3], "Accumulation": C[0], "Baisse confirmée": DOWN}
    px = R["ind"]["Close"].loc[ph.index]
    a2.plot(px.index, px, color=TXT, lw=1)
    for k, col in pc.items():
        m = ph["phase"] == k
        a2.scatter(px.index[m], px[m], s=5, color=col, label=k)
    a2.legend(loc="upper left", fontsize=7, markerscale=2.5); a2.set_title("Phases accumulation/distribution — 2 ans")
    a2.xaxis.set_major_formatter(mdates.DateFormatter("%m/%y"))
    fig.tight_layout()
    return _save(fig, "fig16_saisonnalite_phases")


# 17 --------------------------------------------------------------- VWAP intraday
def vwap(R, sessions=5):
    i = R["intraday"]
    days = sorted(set(i.index.normalize()))[-sessions:]
    d = i[i.index.normalize().isin(days)]
    fig, ax = plt.subplots(figsize=(10, 3.4))
    x = np.arange(len(d))
    for j, dd in enumerate(days):
        m = d.index.normalize() == dd
        ax.plot(x[m], d["Close"][m], color=C[0], lw=1, label="Cours 5 min" if j == 0 else None)
        ax.plot(x[m], d["VWAP"][m], color=C[1], lw=1.4, label="VWAP de séance" if j == 0 else None)
    br = [np.argmax(d.index.normalize() == dd) for dd in days]
    for b in br[1:]: ax.axvline(b, color=TXT2, lw=0.5, ls=":")
    ax.set_xticks(br, [dd.strftime("%d/%m") for dd in days]); ax.legend(loc="upper right"); ax.set_ylabel("$")
    ax.set_title(f"VWAP intraday (barres 5 min) — {sessions} dernières séances")
    return _save(fig, "fig17_vwap_intraday")


ALL = [price_history, candles, momentum_panels, trend_volume_panels, vol_drawdown, financial_growth, earnings_quality,
       peers, pe_history, dcf_chart, backtests, distribution, beta_corr, earnings, scenario_chart, season_phases, vwap]


def make_all(R) -> dict:
    return {f.__name__: f(R) for f in ALL}
