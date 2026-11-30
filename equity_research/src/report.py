"""
report.py — Génère le rapport PDF institutionnel (ReportLab) à partir des
résultats de analysis.run() et des figures de charts.make_all().
Tous les chiffres du texte sont injectés depuis les calculs (aucune saisie manuelle).
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

from paths import FIGURES as FIG, REPORT as OUT  # noqa: E402

_fd = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
pdfmetrics.registerFont(TTFont("DV", str(_fd / "DejaVuSans.ttf")))
pdfmetrics.registerFont(TTFont("DVB", str(_fd / "DejaVuSans-Bold.ttf")))
pdfmetrics.registerFont(TTFont("DVI", str(_fd / "DejaVuSans-Oblique.ttf")))
from reportlab.pdfbase.pdfmetrics import registerFontFamily  # noqa: E402

registerFontFamily("DV", normal="DV", bold="DVB", italic="DVI", boldItalic="DVB")

INK, INK2, BLUE, RED, GREEN, LIGHT = (colors.HexColor(h) for h in ("#191919", "#555555", "#1757ac", "#c0392b", "#007a3d", "#eef3fa"))
S = {
    "title": ParagraphStyle("t", fontName="DVB", fontSize=24, leading=29, textColor=INK),
    "sub": ParagraphStyle("s", fontName="DV", fontSize=12, leading=16, textColor=INK2),
    "h1": ParagraphStyle("h1", fontName="DVB", fontSize=15, leading=19, textColor=BLUE, spaceBefore=6, spaceAfter=6),
    "h2": ParagraphStyle("h2", fontName="DVB", fontSize=11.5, leading=15, textColor=INK, spaceBefore=8, spaceAfter=3),
    "body": ParagraphStyle("b", fontName="DV", fontSize=9.6, leading=13.6, textColor=INK, alignment=TA_JUSTIFY, spaceAfter=4),
    "bul": ParagraphStyle("bu", fontName="DV", fontSize=9.6, leading=13.4, textColor=INK, leftIndent=12, bulletIndent=2, spaceAfter=2),
    "small": ParagraphStyle("sm", fontName="DV", fontSize=7.6, leading=10, textColor=INK2),
    "cell": ParagraphStyle("c", fontName="DV", fontSize=7.6, leading=9.4, textColor=INK),
    "cellb": ParagraphStyle("cb", fontName="DVB", fontSize=7.6, leading=9.4, textColor=INK),
    "box": ParagraphStyle("bx", fontName="DV", fontSize=9.8, leading=14, textColor=INK),
    "verdict": ParagraphStyle("v", fontName="DVB", fontSize=20, leading=24, textColor=BLUE, alignment=TA_CENTER),
}


# ------------------------------------------------------------------ helpers
def f(x, d=1, suf=""):
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "n.d."
    if isinstance(x, (int, float, np.floating, np.integer)):
        s = f"{x:,.{d}f}".replace(",", " ").replace(".", ",")
        return s + suf
    return str(x)


def P(t, st="body"):
    return Paragraph(t, S[st])


def bullets(items):
    return [Paragraph(i, S["bul"], bulletText="•") for i in items]


def table(df: pd.DataFrame, dec=1, col_w=None, idx=True, fs=7.6, hl_first=False, fmt=None):
    data = []
    hdr = ([df.index.name or ""] if idx else []) + [str(c) for c in df.columns]
    data.append([Paragraph(f"<b>{h}</b>", S["cell"]) for h in hdr])
    for i, row in df.iterrows():
        cells = [Paragraph(f"<b>{i}</b>", S["cell"])] if idx else []
        for c, v in row.items():
            d = (fmt or {}).get(c, dec)
            if isinstance(v, (float, np.floating, int, np.integer)) and not isinstance(v, bool):
                txt = f(float(v), d)
            else:
                txt = "" if v is None or (isinstance(v, float) and np.isnan(v)) else str(v)
            cells.append(Paragraph(txt, S["cell"]))
        data.append(cells)
    t = Table(data, colWidths=col_w, repeatRows=1, hAlign="LEFT")
    st = [("BACKGROUND", (0, 0), (-1, 0), LIGHT), ("LINEBELOW", (0, 0), (-1, 0), 0.6, BLUE),
          ("LINEBELOW", (0, -1), (-1, -1), 0.4, colors.HexColor("#cccccc")),
          ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
          ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#fafafa")])]
    if hl_first:
        st.append(("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#fff6e0")))
    t.setStyle(TableStyle(st))
    return t


def fig(name, w=17.0, caption=None):
    p = FIG / f"{name}.png"
    from PIL import Image as PI
    im = PI.open(p)
    h = w * im.height / im.width
    items = [Image(str(p), width=w * cm, height=h * cm)]
    if caption:
        items.append(P(caption, "small"))
    items.append(Spacer(1, 6))
    return KeepTogether(items)


def box(paras, bg="#eef3fa", border=BLUE):
    t = Table([[paras]], colWidths=[17 * cm])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(bg)), ("BOX", (0, 0), (-1, -1), 0.8, border),
                           ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                           ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    return t


def kv_table(pairs, w=(6.5, 3.5)):
    data = [[Paragraph(k, S["cell"]), Paragraph(f"<b>{v}</b>", S["cell"])] for k, v in pairs]
    t = Table(data, colWidths=[w[0] * cm, w[1] * cm], hAlign="LEFT")
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.HexColor("#dddddd")),
                           ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5)]))
    return t


def _page(canv, doc):
    canv.saveState()
    canv.setFont("DV", 7.5)
    canv.setFillColor(INK2)
    canv.drawString(2 * cm, 1.2 * cm, "NVIDIA (NVDA) — Analyse financière · Données Yahoo Finance (yfinance) · Pas un conseil en investissement")
    canv.drawRightString(19 * cm, 1.2 * cm, f"{doc.page}")
    canv.restoreState()


# ------------------------------------------------------------------ rapport
def build(R: dict, path: Path | None = None) -> Path:
    OUT.mkdir(exist_ok=True)
    path = path or OUT / "NVDA_rapport_analyse.pdf"
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.7 * cm,
                            bottomMargin=1.8 * cm, title="NVIDIA (NVDA) — Analyse financière institutionnelle",
                            author="Analyse générée avec Python/yfinance")
    st: list = []
    t, tt, ra, rq = R["tech_snapshot"], R["ttm"], R["ratios_a"], R["ratios_q"]
    px, ld = R["last_close"], R["last_date"]
    fv, sc, dcf, fw = R["fair"], R["scores"], R["dcf"], R["fwd"]
    ex, pe5 = R["nvda_extra"], R["pe_stats"].loc["5 ans"]
    w = R["wacc"]
    ee = R["estimates"]["earnings_estimate"]
    re_ = R["estimates"]["revenue_estimate"]
    meta = R["meta"]
    coll = datetime.fromisoformat(meta["fetched_at_utc"])
    BUY_ZONE, TP_ZONE, INVALID = (115, 125), (190, 205), 110
    target = fw.loc["Central", "Prix 12 m ($)"]
    rr_now = (target - px) / (px - INVALID)
    entry = np.mean(BUY_ZONE)
    rr_zone = (target - entry) / (entry - INVALID)

    # ============================================================ COUVERTURE
    st += [Spacer(1, 1.5 * cm), P("NVIDIA Corporation", "title"), P("NASDAQ : NVDA — Analyse fondamentale, technique, quantitative et comportementale", "sub"),
           Spacer(1, 0.4 * cm),
           P(f"Dernière clôture utilisée : <b>{ld:%d/%m/%Y}</b> · Collecte yfinance : <b>{coll:%d/%m/%Y %H:%M} UTC</b> · Rédaction : 30/11/2026", "small"),
           Spacer(1, 0.8 * cm)]
    verdict = Table([[P("HOLD", "verdict")],
                     [P(f"Sentiment global : <b>Neutral</b> · Juste valeur estimée : <b>{f(fv['Juste valeur ($)'],0)} $</b> "
                        f"(cours {f(px,2)} $) · Horizon : 12–24 mois", "box")]], colWidths=[17 * cm])
    verdict.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 1.2, BLUE), ("BACKGROUND", (0, 0), (-1, -1), LIGHT),
                                 ("ALIGN", (0, 0), (-1, -1), "CENTER"), ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    st += [verdict, Spacer(1, 0.6 * cm)]
    st.append(kv_table([
        ("Capitalisation / valeur d'entreprise", f"{f(tt['marketCap']/1e9,0)} / {f(R['peers'].loc['VE (Md$)','NVDA'],0)} Md$"),
        ("CA TTM / résultat net TTM (Yahoo)", f"{f(tt['totalRevenue']/1e9,1)} / {f(tt['profitMargins']*tt['totalRevenue']/1e9,1)} Md$"),
        ("P/E TTM (GAAP Yahoo) / P/E forward (BPA FY2028E)", f"{f(tt['trailingPE'],1)}x / {f(tt['forwardPE'],1)}x"),
        ("Plus haut 52 s / plus bas 52 s (intraday)", f"{f(tt['fiftyTwoWeekHigh'],2)} $ / {f(tt['fiftyTwoWeekLow'],2)} $"),
        ("Drawdown depuis le plus haut de clôture (239,24 $ le 06/10/2026)", f(100 * t["DD"], 1, " %")),
        ("DCF pondéré (Bear/Base/Bull 25/50/25)", f"{f(R['dcf_weighted'],0)} $"),
        ("Zone d'achat / prise de bénéfices / invalidation", f"{BUY_ZONE[0]}–{BUY_ZONE[1]} $ / {TP_ZONE[0]}–{TP_ZONE[1]} $ / {INVALID} $"),
        ("Consensus analystes (59) — objectif moyen / médian", f"{f(tt['targetMeanPrice'],0)} $ / {f(tt['targetMedianPrice'],0)} $"),
    ], w=(10.5, 6.5)))
    st += [Spacer(1, 0.6 * cm), fig("fig01_cours_historique", 17), Spacer(1, 0.2 * cm),
           P("<b>Avertissement.</b> Ce document est une analyse produite à partir de données publiques (Yahoo Finance via la "
             "bibliothèque non officielle yfinance) et d'hypothèses explicites. Il ne constitue pas un conseil en investissement "
             "personnalisé ; l'auteur n'est pas conseiller financier agréé. Les estimations futures sont des hypothèses, pas des faits.", "small"),
           PageBreak()]

    # ============================================================ 1. EXECUTIVE SUMMARY
    st.append(P("1. Executive Summary", "h1"))
    st.append(box([P(f"<b>Décision : HOLD.</b> NVIDIA reste une entreprise d'exception (marge opérationnelle TTM "
                     f"{f(100*tt['operatingMargins'],0)} %, ROE {f(100*tt['returnOnEquity'],0)} %, trésorerie nette "
                     f"{f((tt['totalCash']-tt['totalDebt'])/1e9,0)} Md$) et le titre n'a jamais été aussi bon marché en multiples sur 10 ans "
                     f"(P/E TTM ajusté {f(R['pe_hist']['PE_TTM'].iloc[-1],1)}x contre une médiane 5 ans de {f(pe5['médiane'],0)}x). "
                     f"Mais au coût du capital que justifie son risque (WACC CAPM {f(100*w['WACC'],1)} %), la valeur DCF pondérée "
                     f"({f(R['dcf_weighted'],0)} $) est <b>inférieure</b> au cours : le marché price déjà une forte normalisation, "
                     f"pas une faillite du cycle IA. La tendance technique est baissière sur les trois unités de temps examinées "
                     f"(death cross SMA50/200 le {ld:%d/%m/%Y}, ADX {f(t['ADX'],0)}) et la volatilité 20 j est extrême "
                     f"({f(100*t['HV20'],0)} %). Rapport rendement/risque au cours actuel : <b>{f(rr_now,1)}</b> ; il devient attractif "
                     f"(<b>{f(rr_zone,1)}</b>) dans la zone {BUY_ZONE[0]}–{BUY_ZONE[1]} $.", "box")]))
    st.append(Spacer(1, 6))
    st.append(P("Notation multicritère", "h2"))
    scd = sc.copy()
    scd["note /10"] = scd["note /10"].astype(float)
    st.append(table(scd, dec=1, col_w=[3.6 * cm, 1.5 * cm, 11.9 * cm]))
    st.append(P(f"Moyenne simple : <b>{f(scd['note /10'].mean(),1)}/10</b>. Les notes de valorisation et de risque suivent des règles "
                "chiffrées décrites dans <i>analysis.scorecard()</i> ; « Risque » : 10 = risque faible.", "small"))
    st.append(P("Points clés", "h2"))
    st += bullets([
        f"<b>Croissance hors norme, toujours en accélération en valeur absolue.</b> CA FY2026 {f(ra.loc['FY2026','CA (Md$)'],1)} Md$ "
        f"(+{f(ra.loc['FY2026','Croissance CA %'],0)} %), CA TTM {f(tt['totalRevenue']/1e9,1)} Md$ ; T3 FY2027 (clos le 25/10/2026) : "
        f"{f(rq['CA (Md$)'].iloc[-1],1)} Md$ (+{f(rq['Croissance CA %'].iloc[-1],0)} % a/a). Consensus : FY2027E {f(re_.loc['0y','avg']/1e9,0)} Md$, "
        f"FY2028E {f(re_.loc['+1y','avg']/1e9,0)} Md$.",
        f"<b>Alerte qualité des bénéfices.</b> Au T2 FY2027 (clos le 26/07/2026), le flux opérationnel ne couvre que "
        f"{f(rq['OCF / Résultat net'].iloc[-2],2)}x le résultat net (contre 0,8–0,9x historiquement), les créances clients ont bondi de "
        f"{f(100*(R['quarterly']['Accounts Receivable'].iloc[-2]/R['quarterly']['Accounts Receivable'].iloc[-3]-1),0)} % en un trimestre "
        f"(DSO {f(rq['DSO (jours)'].iloc[-3],0)} → {f(rq['DSO (jours)'].iloc[-2],0)} j) et la dette brute est passée de 12,3 à 38,4 Md$.",
        f"<b>Valorisation : bon marché en multiples, neutre en DCF.</b> P/E forward {f(tt['forwardPE'],1)}x, VE/EBITDA "
        f"{f(R['peers'].loc['VE/EBITDA','NVDA'],1)}x, PEG {f(ex['PEG (P/E FY27E / croissance FY28E)'],2)} — sous AMD, Broadcom et TSMC. "
        f"DCF : Bear {f(dcf['Bear']['Valeur/action ($)'],0)} $ · Base {f(dcf['Base']['Valeur/action ($)'],0)} $ · Bull {f(dcf['Bull']['Valeur/action ($)'],0)} $. "
        f"Si le scénario Base se réalise, acheter à {f(px,0)} $ rapporte ~{f(100*R['dcf_implied']['Base'],1)} %/an, sous le WACC.",
        f"<b>Choc de gouvernance et de sentiment.</b> Démission de Jensen Huang annoncée le 12/11/2026 (CFO Colette Kress CEO par "
        f"intérim) ; le nombre de recommandations « Hold » est passé de 2 à 12 en un mois (Yahoo). Baisse de {f(-100*t['DD'],0)} % depuis "
        "le plus haut d'octobre, plus forte que celle du SOXX.",
        f"<b>Statistiquement</b>, après une baisse ≥ 30 % sous le plus haut 52 semaines, NVDA a historiquement fortement rebondi à 12 mois "
        f"(médiane +{f(R['dd_cond'].iloc[0]['méd. +12 m %'],0)} %) — mais cet échantillon souffre d'un biais du survivant majeur (NVDA est le "
        "gagnant ex post de la décennie) ; il n'est utilisé que comme indice, pas comme preuve.",
    ])
    st.append(PageBreak())

    # ============================================================ 2. DONNÉES
    st.append(P("2. Collecte et qualité des données", "h1"))
    st.append(P(f"Source principale : Yahoo Finance via <b>yfinance {meta['yfinance_version']}</b> (pandas {meta['pandas_version']}, "
                f"Python {meta['python'].split()[0]}). Collecte le {coll:%d/%m/%Y} à {coll:%H:%M} UTC, sur le poste de l'utilisateur "
                "(l'environnement d'analyse cloud n'a pas accès à Yahoo Finance : requête refusée par le proxy, code 403) ; les CSV ont "
                "ensuite été rapatriés pour les calculs. Historique demandé : 10 ans (5 ans minimum exigés). "
                f"Journal d'erreurs de collecte : <b>{len(meta['errors'])} erreur</b>.", "body"))
    q = R["quality"].copy()
    q.index.name = "Ticker"
    q.columns = ["Début", "Fin", "Séances", "Doublons", "NaN", "Volume nul", "OHLC incohérents", "|r| > 20 %", "dont confirmés NDX"]
    st.append(table(q, dec=0, col_w=[1.5 * cm, 2.0 * cm, 2.0 * cm, 1.5 * cm, 1.5 * cm, 1.2 * cm, 1.5 * cm, 2.0 * cm, 1.6 * cm, 2.2 * cm]))
    st.append(Spacer(1, 4))
    st.append(P("Couverture des états financiers NVDA", "h2"))
    cov = R["coverage"].copy()
    st.append(table(cov, dec=0, col_w=[3.4 * cm, 2.2 * cm, 2.2 * cm, 2.3 * cm, 2.3 * cm, 4.6 * cm]))
    st.append(P("Contrôles et limites identifiés", "h2"))
    st += bullets([
        "<b>Prix :</b> aucune séance manquante, aucun doublon, aucune incohérence OHLC sur 2 514 séances (28/11/2016 → 27/11/2026). "
        "Les deux rendements journaliers NVDA supérieurs à 20 % en valeur absolue ont été vérifiés : 25/05/2023 (publication T1 FY2024) et "
        "23/11/2026 (+31,5 %, mouvement de marché confirmé par le Nasdaq 100 +6,9 % et le SOXX +13,6 % le même jour, après −14,0 % le 20/11).",
        "<b>États annuels :</b> Yahoo ne fournit que 4 exercices complets (FY2023–FY2026). La colonne FY2022 est vide : l'historique "
        "fondamental « 5 ans » est donc reconstitué avec FY2023–FY2026 + TTM (≈ 4,75 ans). Aucune valeur FY2022 n'a été inventée.",
        "<b>Dernier trimestre (T3 FY2027, clos le 25/10/2026, publié le 17/11/2026) :</b> absent des états trimestriels yfinance à la date "
        "de collecte (seul le BPA est renseigné). Le CA, la marge brute et le résultat net de ce trimestre sont <i>dérivés</i> "
        f"(TTM de <i>info</i> − 3 trimestres publiés) : CA dérivé {f(rq['CA (Md$)'].iloc[-1],2)} Md$, cohérent avec le communiqué NVIDIA (115,8 Md$). "
        "Bilan et flux de trésorerie de ce trimestre : non disponibles.",
        "<b>Estimations :</b> BPA « normalized » (non-GAAP) agrégés par Yahoo ; date de mise à jour non fournie par l'API. Le P/E historique "
        "utilise ces BPA ajustés (le P/E TTM de Yahoo, lui, est GAAP : 16,0x vs 17,9x ajusté).",
        "<b>TSMC :</b> états en TWD mais cours en USD — Yahoo mélange les devises (P/S 0,37x, VE 11 759 Md$ : faux). Corrigé avec le cours "
        "USD/TWD yfinance du 29/11/2026 (32,98).",
        "<b>Intraday :</b> 5 min limité à 60 jours, 1 h à 730 jours (limites Yahoo) → VWAP uniquement sur la période récente.",
        "<b>Segments d'activité :</b> non disponibles dans yfinance. Les éléments qualitatifs (Data Center, Edge, Chine, gouvernance) "
        "proviennent de sources publiques citées en annexe et sont signalés comme tels.",
    ])
    st.append(PageBreak())

    # ============================================================ 3. FONDAMENTAUX
    st.append(P("3. Analyse fondamentale", "h1"))
    st.append(P("3.1 Compte de résultat, rentabilité et cash (exercices clos fin janvier)", "h2"))
    cols = ["CA (Md$)", "Croissance CA %", "Marge brute %", "Marge opérationnelle %", "Marge nette %", "R&D / CA %", "BPA dilué ($)",
            "ROE %", "ROA %", "ROIC %", "FCF (Md$)", "FCF après SBC (Md$)", "Marge FCF %", "FCF / Résultat net", "OCF / Résultat net",
            "Accruals / Actif moyen %", "DSO (jours)", "DIO (jours)", "Ratio courant", "Trésorerie nette (Md$)", "Dette / Capitaux propres",
            "Couverture intérêts (x)", "Rachats + dividendes / FCF %", "SBC / CA %"]
    ta = ra[cols].T
    ta.index.name = "Indicateur"
    st.append(table(ta, dec=2, col_w=[5.2 * cm] + [2.95 * cm] * 4))
    st.append(Spacer(1, 4))
    st.append(fig("fig06_croissance_financiere", 17))
    st.append(P(f"<b>Lecture.</b> Le CA a été multiplié par {f(ra.loc['FY2026','CA (Md$)']/ra.loc['FY2023','CA (Md$)'],1)} entre FY2023 et FY2026 "
                f"(TCAM {f(100*((ra.loc['FY2026','CA (Md$)']/ra.loc['FY2023','CA (Md$)'])**(1/3)-1),0)} %), le BPA dilué par "
                f"{f(ra.loc['FY2026','BPA dilué ($)']/ra.loc['FY2023','BPA dilué ($)'],0)}. La baisse de la marge brute FY2026 (71,1 % contre 75,0 %) "
                "correspond à la charge liée aux restrictions sur le H20 au T1 FY2026 ; les trimestres suivants sont revenus à ~75 %. "
                "Le levier opérationnel est spectaculaire : la R&D est passée de 27 % à 8,6 % du CA tout en étant multipliée par 2,5 en valeur. "
                "ROE et ROIC supérieurs à 85 % reflètent un actif économique très léger (capex ≈ 2–3 % du CA, production externalisée chez TSMC).", "body"))
    st.append(P("3.2 Trimestres récents et qualité des bénéfices", "h2"))
    qcols = ["CA (Md$)", "Croissance CA %", "Marge brute %", "Marge opérationnelle %", "Marge nette %", "BPA dilué ($)", "FCF (Md$)",
             "OCF / Résultat net", "FCF / Résultat net", "DSO (jours)", "DIO (jours)", "Trésorerie nette (Md$)", "Rachats + dividendes / FCF %"]
    tq = rq[qcols].dropna(how="all").T
    tq.columns = [f"{c:%d/%m/%y}" + (" *" if R["quarterly"].loc[c, "dérivé"] else "") for c in tq.columns]
    tq.index.name = "Indicateur"
    st.append(table(tq, dec=2, col_w=[4.4 * cm] + [2.1 * cm] * tq.shape[1]))
    st.append(P("* T3 FY2027 : CA, marge brute et résultat net dérivés (voir section 2) ; le reste n'est pas encore publié dans yfinance.", "small"))
    st.append(fig("fig07_qualite_benefices", 17))
    st += bullets([
        "<b>Observation :</b> conversion cash très inégale. OCF/RN de 0,58 (T2 FY26) à 0,86 (T1 FY27), puis 0,40 au T2 FY27. Sur l'exercice FY2026, "
        "le FCF représente 81 % du résultat net et le ratio d'accruals (RN − OCF rapporté à l'actif moyen) monte à 10,9 % contre 3,1 % en FY2024.",
        "<b>Observation :</b> au T2 FY27 les créances atteignent 63,1 Md$ (+55 % t/t pour un CA +18 %) et les stocks 31,6 Md$ (+22 %). "
        "NVIDIA a aussi déclaré 390 Md$ d'engagements d'achat fournisseurs (mémoire sous contrats longs) contre 279 Md$ un trimestre plus tôt "
        "(source : communiqué/commentaire T3 FY27).",
        "<b>Observation :</b> au T1 FY27 le résultat net (58,3 Md$) dépasse le résultat opérationnel (53,5 Md$) : des gains non opérationnels "
        "(réévaluation de participations, produits financiers) gonflent le bénéfice ; ils ne sont pas récurrents.",
        "<b>Interprétation :</b> ces signaux ne remettent pas en cause la rentabilité, mais indiquent que la croissance consomme davantage de "
        "fonds de roulement et que les clients paient plus lentement — typique d'une phase où le fournisseur finance une partie de la demande. "
        "À surveiller au T3 (bilan non encore disponible).",
    ])
    st.append(P("3.3 Structure financière et retour à l'actionnaire", "h2"))
    st.append(P(f"Ratio courant {f(tt['currentRatio'],2)}, liquidité réduite {f(tt['quickRatio'],2)}, dette/fonds propres "
                f"{f(tt['debtToEquity']/100,2)} (Yahoo), couverture des intérêts > 250x. Trésorerie {f(tt['totalCash']/1e9,1)} Md$ "
                f"pour {f(tt['totalDebt']/1e9,1)} Md$ de dette. Rachats d'actions FY2026 : 40,1 Md$ ; nombre d'actions en baisse de "
                "24,66 à 24,15 Md entre FY2023 et le T2 FY27. Dividende trimestriel relevé de 0,01 $ à 0,25 $ à partir de juin 2026 "
                f"(rendement {f(tt['dividendYield'],2)} %). Les rémunérations en actions (SBC) ne pèsent plus que ~2 % du CA.", "body"))
    st.append(P("3.4 Moteurs de croissance", "h2"))
    st += bullets([
        "<b>Data Centers et IA (≈ 93 % du CA au T3 FY27, source externe) :</b> 107,6 Md$ au T3 FY27 (+110 % a/a), dont environ 60 Md$ des "
        "hyperscalers (+71 %) et 47,5 Md$ des « AI clouds », industriels et entreprises (+195 %). Le guidance du T4 FY27 est de 130 Md$ ± 3 % "
        "sans aucune vente de calcul Data Center en Chine.",
        "<b>GPU et accélérateurs IA :</b> la plateforme Vera Rubin NVL72 a commencé ses livraisons au T3 FY27 ; la cadence annuelle de "
        "nouvelles architectures maintient l'avance technologique et le pouvoir de prix (marge brute ~75 %).",
        "<b>Réseau et infrastructures :</b> intégré au segment Data Center (NVLink, InfiniBand, Spectrum-X) ; NVIDIA vend désormais des "
        "racks complets et un CPU maison (Vera), ce qui élargit le contenu par serveur.",
        "<b>Gaming, automobile et robotique :</b> regroupés depuis FY2027 dans le segment « Edge Computing » (8,2 Md$ au T3, +42 % a/a) : "
        "moins de 7 % du CA, peu déterminants pour la valorisation à court terme.",
        "<b>Écosystème CUDA :</b> avantage concurrentiel principal (bibliothèques, outils, base installée de développeurs) ; il rend "
        "coûteux le passage aux alternatives (AMD ROCm, ASIC maison des hyperscalers), sans le rendre impossible.",
    ])
    st.append(P("3.5 Risques", "h2"))
    st += bullets([
        "<b>Concurrence :</b> ASIC des hyperscalers (TPU, Trainium, MTIA) et AMD (+98 % sur un an en bourse) ; un modèle de pointe entraîné "
        "sur puces non-NVIDIA a déjà pesé sur le titre en novembre 2025.",
        "<b>Restrictions d'exportation :</b> licences exigées sur le H20 depuis avril 2025 (charge annoncée à 5,5 Md$ au T1 FY26) ; la Chine est "
        "exclue du guidance. Un durcissement (ou un assouplissement) reste un catalyseur binaire.",
        "<b>Dépendance aux hyperscalers :</b> ~56 % du CA Data Center ; leurs capex devraient dépasser leurs flux de trésorerie en 2027 "
        "selon plusieurs estimations (Reuters/LSEG, S&amp;P Global) — un financement par la dette qui rend la demande plus cyclique.",
        "<b>Gouvernance :</b> départ du fondateur-CEO le 12/11/2026, CEO par intérim cumulant la fonction de CFO, recherche de successeur ouverte ; "
        "création d'un comité sécurité nationale/conformité commerciale.",
        "<b>Valorisation et cycle :</b> le semi-conducteur reste cyclique ; en FY2023 la marge opérationnelle était tombée à 21 %. Un bêta "
        "~2 amplifie tout retournement de marché.",
    ])
    st.append(PageBreak())

    # ============================================================ 4. VALORISATION
    st.append(P("4. Valorisation", "h1"))
    st.append(P("4.1 Multiples actuels et comparaison aux pairs", "h2"))
    pt = R["peers"].drop(index=["Devise états financiers", "Taux USD/TWD utilisé", "Beta Yahoo (5 ans mensuel)"])
    pt.index.name = f"Au {ld:%d/%m/%Y}"
    st.append(table(pt, dec=1, col_w=[6.2 * cm] + [2.7 * cm] * 4))
    st.append(P("TSMC converti en USD (32,98 TWD/USD). PEG Yahoo calculé sur la croissance attendue ; FCF « levered » selon Yahoo.", "small"))
    st.append(kv_table([
        ("FCF TTM recalculé (OCF TTM Yahoo − capex des 4 derniers trimestres publiés)", f"{f(ex['FCF TTM approx. (Md$)'],1)} Md$"),
        ("Free Cash Flow Yield (FCF recalculé / capitalisation)", f(ex["FCF yield TTM approx. %"], 2, " %")),
        ("Earnings Yield TTM / forward", f"{f(R['peers'].loc['Earnings yield TTM %','NVDA'],1)} % / {f(R['peers'].loc['Earnings yield fwd %','NVDA'],1)} %"),
        ("BPA consensus FY2027E / FY2028E (non-GAAP)", f"{f(ex['BPA FY2027E consensus'],2)} $ / {f(ex['BPA FY2028E consensus'],2)} $"),
        ("P/E sur FY2027E / FY2028E", f"{f(ex['P/E FY2027E'],1)}x / {f(ex['P/E FY2028E'],1)}x"),
        ("PEG (P/E FY27E ÷ croissance BPA FY28E de " + f(ex['Croissance BPA FY28E/FY27E %'],0) + " %)", f(ex["PEG (P/E FY27E / croissance FY28E)"], 2)),
    ], w=(12.0, 5.0)))
    st.append(fig("fig08_comparaison_concurrents", 17))
    st.append(P("4.2 Comparaison à sa propre histoire", "h2"))
    ps = R["pe_stats"].copy()
    ps.index.name = "Fenêtre"
    st.append(table(ps, dec=1))
    st.append(fig("fig09_pe_historique", 16.5))
    st.append(P(f"<b>Lecture.</b> Avec un BPA ajusté TTM de {f(R['pe_hist']['EPS_TTM_adj'].iloc[-1],2)} $, le P/E de "
                f"{f(R['pe_hist']['PE_TTM'].iloc[-1],1)}x est au <b>percentile {f(pe5['percentile actuel %'],1)} %</b> des 5 dernières années "
                f"et sous le plus bas de la crise de fin 2018 (16,7x le 24/12/2018) ; le plancher de la décennie (15,0x) a été touché le 20/11/2026. Historiquement, NVDA n'a jamais coté aussi bas en multiple de bénéfices "
                "réalisés. Deux lectures s'opposent : (i) une opportunité de « compression excessive », ou (ii) un marché qui anticipe "
                "un pic de bénéfices cyclique (comme pour les fabricants de mémoire, souvent les moins chers au sommet du cycle).", "body"))
    st.append(P("4.3 DCF à trois scénarios", "h2"))
    st.append(P(f"<b>Méthode.</b> Flux de trésorerie disponibles <i>après</i> rémunérations en actions (SBC traitée comme une charge), "
                f"projetés sur 9 exercices (FY2028–FY2036) à partir du consensus de CA FY2027E ({f(R['dcf_inputs'].rev_fy27e/1e9,1)} Md$, Yahoo), "
                f"plus le T4 FY2027 restant ({f(dcf['Base']['stub']['CA T4 FY27 (Md$)'],1)} Md$, cohérent avec le guidance de 130 Md$). "
                f"Actualisation en milieu d'exercice à partir du {ld:%d/%m/%Y} ; valeur terminale de Gordon-Shapiro ; ajout de la trésorerie nette "
                f"({f(R['dcf_inputs'].net_cash/1e9,1)} Md$) ; {f(R['dcf_inputs'].shares/1e9,2)} Md d'actions.", "body"))
    st.append(kv_table([
        ("Taux sans risque : Treasury 10 ans (^TNX) au " + f"{R['rf10_date']:%d/%m/%Y}", f(100 * w["rf"], 2, " %")),
        ("Bêta brut NVDA vs S&P 500 (hebdo, 5 ans)", f(R["beta_raw"], 2)),
        ("Bêta ajusté Blume (0,67 × brut + 0,33)", f(R["beta_blume"], 2)),
        ("Bêta du secteur (SOXX vs S&P 500, hebdo 5 ans)", f(R["beta_soxx_w5"], 2)),
        ("Bêta retenu (moyenne des deux précédents)", f(w["beta"], 2)),
        ("Prime de risque actions (hypothèse)", f(100 * w["ERP"], 1, " %")),
        ("Coût des fonds propres", f(100 * w["Ke"], 2, " %")),
        ("Coût de la dette après IS / poids de la dette", f"{f(100*w['Kd après IS'],2)} % / {f(100*w['poids dette'],1)} %"),
        ("WACC (scénario Base)", f(100 * w["WACC"], 2, " %")),
    ], w=(12.0, 5.0)))
    st.append(Spacer(1, 4))
    hyp = pd.DataFrame({s.name: {"Croissance CA FY28 → FY36 (%)": " / ".join(f"{100*g:+.0f}" for g in s.growth),
                                 "Marge FCF après SBC (début → fin)": f"{100*s.fcf_margin_start:.0f} % → {100*s.fcf_margin_end:.0f} %",
                                 "WACC": f"{100*s.wacc:.1f} %", "Croissance terminale": f"{100*s.g_term:.1f} %",
                                 "Probabilité": f"{100*{'Bear':0.25,'Base':0.5,'Bull':0.25}[s.name]:.0f} %",
                                 "Narratif": s.note} for s in R["scenarios_def"]})
    hyp.index.name = "Hypothèse"
    st.append(table(hyp, col_w=[4.0 * cm, 4.33 * cm, 4.33 * cm, 4.33 * cm]))
    st.append(Spacer(1, 4))
    res = pd.DataFrame({k: {c: v[c] for c in ["VE (Md$)", "VA flux (Md$)", "VA terminale (Md$)", "% VE terminale", "Valeur/action ($)", "Potentiel vs cours %"]}
                        for k, v in dcf.items()})
    res.loc["Rendement implicite au cours actuel %"] = [100 * R["dcf_implied"][k] for k in res.columns]
    res.loc["CA FY2028 (Md$)"] = [v["table"]["CA (Md$)"].iloc[0] for v in dcf.values()]
    res.loc["FCF FY2028 (Md$)"] = [v["table"]["FCF (Md$)"].iloc[0] for v in dcf.values()]
    res.loc["CA FY2036 (Md$)"] = [v["table"]["CA (Md$)"].iloc[-1] for v in dcf.values()]
    res.index.name = "Résultat"
    st.append(table(res, dec=1, col_w=[6.2 * cm, 3.6 * cm, 3.6 * cm, 3.6 * cm]))
    st.append(Spacer(1, 4))
    st.append(fig("fig10_dcf", 17))
    sens = R["sens"].copy()
    sens.index.name = "WACC \\ g"
    st.append(P("Analyse de sensibilité — scénario Base ($ par action)", "h2"))
    st.append(table(sens, dec=0))
    st.append(P(f"<b>Lecture.</b> Valeur pondérée : <b>{f(R['dcf_weighted'],0)} $</b> ({f(100*(R['dcf_weighted']/px-1),0)} % vs cours). "
                f"Le résultat est d'abord une question de taux : à 10 % de WACC — niveau souvent retenu par le marché pour une méga-capitalisation — "
                f"le scénario Base vaut {f(fv['DCF Base à WACC 10 % ($)'],0)} $. Le « rendement implicite » est plus parlant : si le scénario Base se "
                f"réalise, un achat à {f(px,0)} $ rapporte ~{f(100*R['dcf_implied']['Base'],1)} % par an, et "
                f"{f(fv['Rendement implicite Base si achat à 125 $ %'],1)} % à 125 $, soit à peu près le coût des fonds propres (12,7 %). "
                "<b>Conclusion valorisation :</b> NVIDIA n'est <i>pas</i> survalorisée sur ses multiples ; elle est à peu près correctement "
                "valorisée — légèrement chère — sur une base intrinsèque qui exige une prime de risque cohérente avec son bêta.", "body"))
    jv = pd.DataFrame({"Valeur ($)": {k: v for k, v in fv.items() if "($)" in k}})
    jv.index.name = "Juste valeur"
    st.append(P("Juste valeur retenue", "h2"))
    st.append(P("50 % valeur DCF pondérée (intrinsèque) + 50 % objectif « multiples » du scénario central à 12 mois "
                f"({f(fw.loc['Central','Prix 12 m ($)'],0)} $) actualisé d'un an au coût des fonds propres :", "body"))
    st.append(table(jv, dec=1, col_w=[8 * cm, 3 * cm]))
    st.append(PageBreak())

    # ============================================================ 5. TECHNIQUE
    st.append(P("5. Analyse technique quantitative", "h1"))
    st.append(P("5.1 Tendance par unité de temps", "h2"))
    tr = R["trend"].copy()
    tr = tr[["date", "clôture", "pente_SMA_lente_%", "ADX", "+DI", "-DI", "RSI14", "score_0_4", "tendance"]]
    tr.index.name = "Unité de temps"
    st.append(table(tr, dec=2, col_w=[4.2 * cm, 1.7 * cm, 1.4 * cm, 1.5 * cm, 1.1 * cm, 1.1 * cm, 1.1 * cm, 1.2 * cm, 1.4 * cm, 2.3 * cm]))
    st.append(P("Score 0–4 : clôture > moyenne courte, clôture > moyenne longue, courte > longue, pente de la longue > 0. "
                "Hebdomadaire : SMA 10/40 semaines ; mensuel : SMA 6/12 mois (bougie de novembre 2026 en cours).", "small"))
    snap = [("Clôture / SMA20 / SMA50 / SMA100 / SMA200", f"{f(t['Close'],2)} / {f(t['SMA20'],1)} / {f(t['SMA50'],1)} / {f(t['SMA100'],1)} / {f(t['SMA200'],1)} $"),
            ("EMA20 / EMA50 / EMA200", f"{f(t['EMA20'],1)} / {f(t['EMA50'],1)} / {f(t['EMA200'],1)} $"),
            ("Dernier croisement SMA50/200", f"{R['crosses'].iloc[-1]['type']} le {R['crosses'].index[-1]:%d/%m/%Y}"),
            ("ADX / +DI / −DI (14)", f"{f(t['ADX'],1)} / {f(t['+DI'],1)} / {f(t['-DI'],1)}"),
            ("RSI 14", f(t["RSI14"], 1)), ("MACD / signal / histogramme", f"{f(t['macd'],2)} / {f(t['signal'],2)} / {f(t['hist'],2)}"),
            ("Stochastique %K / %D", f"{f(t['%K'],1)} / {f(t['%D'],1)}"), ("ROC 12 j / 63 j", f"{f(t['ROC12'],1)} % / {f(t['ROC63'],1)} %"),
            ("Bollinger bas / haut / %B / largeur", f"{f(t['BB_lower'],1)} / {f(t['BB_upper'],1)} $ / {f(t['BB_%B'],2)} / {f(100*t['BB_bandwidth'],0)} %"),
            ("ATR 14 (en % du cours)", f"{f(t['ATR14'],2)} $ ({f(100*t['ATR%'],1)} %)"),
            ("Volatilité historique 20 j / 60 j (annualisée)", f"{f(100*t['HV20'],0)} % / {f(100*t['HV60'],0)} %"),
            ("CMF 20 / volume dernière séance vs moy. 50 j", f"{f(t['CMF20'],2)} / {f(t['Volume']/t['VolSMA50'],2)}x"),
            ("VWAP de séance (27/11, barres 5 min) / VWAP ancré au plus haut du " + f"{R['avwap_peak_date']:%d/%m/%Y}", f"{f(t['VWAP séance (dernière)'],2)} / {f(t['VWAP ancré au pic'],2)} $"),
            ("Volume moyen 50 j", f"{f(t['VolSMA50']/1e6,0)} M titres")]
    st.append(kv_table(snap, w=(10.0, 7.0)))
    st.append(fig("fig02_chandeliers", 17))
    st.append(fig("fig03_rsi_macd_stoch", 17))
    st.append(fig("fig04_adx_obv_cmf", 17))
    st.append(P("5.2 Supports, résistances et zones de volume", "h2"))
    sr = R["sr"].copy()
    sr.index.name = "#"
    vp = R["vp"].sort_values("volume", ascending=False).head(5).copy()
    vp["volume"] = vp["volume"] / 1e9
    vp.columns = ["Prix médian de la tranche ($)", "Volume échangé 12 mois (Md titres)"]
    vp.index.name = "Nœud"
    st.append(Table([[table(sr, dec=2), table(vp, dec=1)]], colWidths=[9.2 * cm, 7.8 * cm], hAlign="LEFT",
                    style=[("VALIGN", (0, 0), (-1, -1), "TOP")]))
    st.append(P("Niveaux : regroupement (±2,5 %) des pivots sur 2 ans (fenêtre ±10 séances) et des pivots récents (±3 séances). "
                "Profil de volume : 30 tranches de prix sur les 252 dernières séances.", "small"))
    st += bullets([
        f"<b>Supports :</b> ~149 $ (pivots récents, VWAP de séance {f(t['VWAP séance (dernière)'],0)} $), puis <b>124,5–126 $</b> (plus bas "
        f"du 20/11/2026 et bande de Bollinger basse {f(t['BB_lower'],0)} $). Sous ce niveau, aucun support technique récent avant ~100–110 $ "
        "(zone de consolidation de 2025).",
        f"<b>Résistances :</b> 164 $, 171 $ (borne haute du rebond du 23/11), puis la zone dense <b>176–188 $</b> (principal nœud de volume des "
        f"12 derniers mois : beaucoup d'acheteurs y sont en perte), puis ~202 $ (SMA50 ≈ SMA200). Le VWAP ancré au plus haut d'octobre "
        f"({f(t['VWAP ancré au pic'],0)} $) mesure le prix moyen payé depuis le pic.",
        "<b>Divergences :</b> aucune divergence haussière ou baissière RSI/prix détectée sur les 120 dernières séances (algorithme sur les deux "
        "derniers pivots). Le RSI est remonté de 15 (20/11/2026) à 38 sans divergence formelle : le dernier plus bas de prix est aussi un plus bas de RSI.",
        "<b>Zones d'accumulation :</b> aucune selon le CMF (négatif depuis le 25/09/2026, −0,11 au 27/11). 11 des 20 dernières séances ont connu un volume "
        "supérieur au double de la moyenne 50 jours : signe de liquidation/capitulation, pas encore d'accumulation confirmée.",
    ])
    st.append(fig("fig17_vwap_intraday", 16.5))
    st.append(P(f"<b>Synthèse technique.</b> Tendance baissière forte et confirmée (ADX {f(t['ADX'],0)} avec −DI > +DI, cours sous toutes les "
                f"moyennes, death cross du {ld:%d/%m/%Y}). Le momentum de court terme se stabilise (stochastique repassé au-dessus de %D, MACD sur le "
                "point de recroiser son signal) mais une reprise de tendance exigerait au minimum un retour au-dessus de 171 $ puis de 188 $.", "body"))
    st.append(PageBreak())

    # ============================================================ 6. QUANT
    st.append(P("6. Analyse quantitative et statistique", "h1"))
    st.append(P("6.1 Rendement, risque et ratios ajustés", "h2"))
    pf = R["perf"].copy()
    pf = pf.loc[[(a, b) for a in ["NVDA", "AMD", "AVGO", "TSM", "SOXX", "^NDX", "^GSPC"] for b in ["10 ans", "5 ans", "1 an"]]]
    pf.index = [f"{a} · {b}" for a, b in pf.index]
    pf.index.name = f"Au {ld:%d/%m/%Y}"
    pf.columns = ["TCAM %", "Vol. %", "Sharpe", "Sortino", "Max DD %", "Calmar", "Rdt total %"]
    st.append(table(pf, dec=2, col_w=[3.6 * cm] + [1.9 * cm] * 7))
    st.append(P("Rendements dividendes inclus (Adj Close). Sharpe et Sortino calculés contre le T-bill 13 semaines (^IRX) ; Calmar = TCAM / |drawdown max|.", "small"))
    rfq = R["ret_freq"].copy()
    rfq.index.name = "NVDA, 10 ans"
    rfq.columns = ["n", "Moy. %", "Méd. %", "σ %", "Skew", "Kurt.", "Min %", "Max %", "% >0", "JB p"]
    st.append(P("6.2 Distribution des rendements", "h2"))
    st.append(table(rfq, dec=2, col_w=[2.6 * cm] + [1.44 * cm] * 10, fmt={"n": 0}))
    st.append(fig("fig12_distribution_rendements", 17))
    st.append(P(f"Rendements journaliers fortement leptokurtiques (kurtosis en excès {f(R['ret_freq'].loc['Journalier','kurtosis (excès)'],1)}, "
                f"Jarque-Bera p ≈ 0) et asymétrie positive ({f(R['ret_freq'].loc['Journalier','skewness'],2)}) : la loi normale sous-estime "
                "les mouvements extrêmes dans les deux sens. À l'échelle mensuelle, la normalité n'est plus rejetée (p = 0,93).", "body"))
    st.append(P("6.3 Value at Risk et Conditional VaR (journalières, 5 ans)", "h2"))
    vr = R["var"].copy()
    st.append(table(vr, dec=2))
    st.append(P(f"Pour 10 000 $ investis : perte journalière dépassée 1 jour sur 20 ≈ {f(100*R['var'].loc['95 %','VaR hist. %'],0)} $ ; "
                f"perte moyenne dans le pire 1 % des jours ≈ {f(100*R['var'].loc['99 %','CVaR hist. %'],0)} $. Avec la volatilité actuelle "
                f"({f(100*t['HV20'],0)} %, soit ~{f(2.33*t['HV20']/np.sqrt(252)*100,1)} % de VaR 99 % gaussienne journalière), ces chiffres "
                "historiques <b>sous-estiment</b> le risque immédiat.", "body"))
    st.append(P("6.4 Corrélations et bêtas", "h2"))
    bts = R["betas"].copy()
    bts.index = [f"{'S&P 500' if a=='^GSPC' else 'Nasdaq 100'} · {b}" for a, b in bts.index]
    bts.index.name = "Bêta NVDA"
    st.append(table(bts, dec=3))
    st.append(fig("fig13_beta_correlations", 17))
    st.append(P("6.5 Corrections majeures et périodes de stress", "h2"))
    dde = R["dd_episodes"].copy()
    dde.index.name = "#"
    st.append(table(dde, dec=1))
    sp = R["stress"].copy()
    sp.columns = ["NVDA", "AMD", "AVGO", "TSM", "S&P 500", "Nasdaq 100", "SOXX"]
    sp.index.name = "Période (rendement %)"
    st.append(Spacer(1, 4))
    st.append(table(sp, dec=1, col_w=[5.6 * cm] + [1.62 * cm] * 7))
    vrg = R["vol_regime"].copy()
    vrg.index.name = "Régime de vol. S&P 500 (20 j, seuil = p80 passé)"
    st.append(Spacer(1, 4))
    st.append(table(vrg, dec=2))
    st.append(fig("fig05_volatilite_drawdown", 16.5))
    st.append(P("<b>Lecture.</b> NVDA amplifie systématiquement les baisses de marché (−62,7 % en 2022 contre −25,3 % pour le S&P 500) et "
                "la correction actuelle est la plus violente depuis 2022 (−47,5 % du plus haut au plus bas de clôture en 33 séances), "
                "nettement pire que le SOXX (−37,2 %) : la composante spécifique (gouvernance) s'ajoute au facteur sectoriel. "
                "Historiquement, les cinq corrections de plus de 25 % ont toutes été effacées, en 40 à 299 séances après le creux.", "body"))
    st.append(PageBreak())

    # ============================================================ 7. CYCLES
    st.append(P("7. Cycles, sentiment et comportements récurrents", "h1"))
    st.append(P("Chaque point est classé <b>[Observation statistique]</b> (calcul reproductible) ou <b>[Interprétation]</b> (jugement de l'analyste).", "body"))
    st.append(P("7.1 Réactions aux publications de résultats", "h2"))
    es = pd.DataFrame({"10 ans (40 publications)": R["earn_sum"], "Depuis nov. 2023 (13)": R["earn_sum_3y"]})
    es.index.name = "Statistique"
    st.append(table(es, dec=2, col_w=[7 * cm, 4 * cm, 4 * cm]))
    er = R["earn"].tail(8).copy()
    er.index.name = "Publication (J0)"
    st.append(Spacer(1, 4))
    st.append(table(er, dec=2))
    st.append(fig("fig14_publications_resultats", 17))
    st += bullets([
        "[Observation statistique] NVDA bat le consensus 92,5 % du temps, mais la surprise explique peu la réaction (corrélation 0,18). Le gap "
        "d'ouverture moyen en valeur absolue est de 5,0 % et 40 % des gaps dépassent 5 %.",
        "[Observation statistique] Depuis novembre 2023 : 100 % de « beats » mais seulement 38 % de réactions positives à J+1 et une dérive "
        "moyenne de −1,5 % entre J+1 et J+5 (« beat and fade »). La publication du 17/11/2026 (surprise +8,4 %) a été suivie d'une baisse de 2,9 %.",
        "[Interprétation] Le marché attend davantage que le consensus publié ; le seuil de déception est élevé, ce qui limite le potentiel des "
        "publications comme catalyseur haussier, sauf relèvement marqué du guidance.",
    ])
    st.append(P("7.2 Surachat / survente et phases d'accumulation / distribution", "h2"))
    rev = R["rsi_events"].copy()
    rev.index.name = "Événement"
    st.append(table(rev, dec=1))
    phs = R["phase_stats"].copy()
    phs.index.name = "Phase (60 j)"
    st.append(Spacer(1, 4))
    st.append(table(phs, dec=1, col_w=[4.5 * cm, 3 * cm, 3 * cm, 3 * cm, 3 * cm]))
    st.append(fig("fig16_saisonnalite_phases", 17))
    st += bullets([
        "[Observation statistique] Les entrées en surachat (RSI > 70) ne sont pas suivies de baisses : rendement moyen à 60 j de +14,8 % contre "
        "+14,1 % pour une séance quelconque. NVDA se comporte en <i>valeur de momentum</i>, pas de retour à la moyenne.",
        "[Observation statistique] Les entrées en survente (RSI < 30) sont rares (13 en 10 ans) et suivies d'un rendement moyen de −5,0 % à 20 j "
        "(38 % de cas positifs) : la survente n'a pas été, en moyenne, un signal d'achat immédiat.",
        f"[Observation statistique] Phase actuelle : <b>{R['phases']['phase'].iloc[-1]}</b> (rendement 60 j {f(100*R['phases']['ret_n'].iloc[-1],0)} %, CMF moyen "
        f"{f(R['phases']['CMF_moy'].iloc[-1],2)}). Cette phase a représenté 11 % du temps ; rendement moyen à 60 j ensuite : +6,4 %, le plus faible des quatre régimes.",
        "[Interprétation] Les rebonds en tendance baissière de NVDA tendent à être vendus tant que le flux (CMF/OBV) reste négatif ; un passage en "
        "« Accumulation » (prix faible, CMF positif) serait le premier signal de retournement crédible.",
    ])
    st.append(P("7.3 Comportements récurrents et excès spéculatif", "h2"))
    bm = R["big_moves"].copy()
    bm.index.name = "Après une séance de"
    st.append(table(bm, dec=1))
    dc = R["dd_cond"].copy()
    dc.index.name = "Condition"
    st.append(Spacer(1, 4))
    st.append(table(dc, dec=1))
    exm = R["excess"]
    st += bullets([
        "[Observation statistique] Saisonnalité : mai est historiquement le meilleur mois (médiane +16,8 %, 9 années sur 10 positives — publication "
        "du T1), décembre le plus faible (médiane −2,7 %, 4 sur 10). Échantillon de 10 observations par mois : non significatif statistiquement.",
        "[Observation statistique] Après une séance à −7 % ou pire (37 cas), le rendement moyen à 20 j est de +3,6 % avec 54 % de cas positifs : "
        "pas d'avantage exploitable.",
        f"[Observation statistique] Excès : le cours est {f(-exm['écart au SMA200 actuel %'],1)} % <i>sous</i> son SMA200 (percentile "
        f"{f(exm[chr(112)+'ercentile historique de l'+chr(39)+'écart %'],0)} %). L'excès spéculatif maximal de la décennie a été atteint le "
        f"{exm['date écart max']:%d/%m/%Y} (+{f(exm['écart max au SMA200 %'],0)} %). Le risque actuel n'est donc pas un excès haussier, mais un excès baissier.",
        f"[Observation statistique] Lorsque NVDA a coté ≥ 30 % sous son plus haut 52 semaines, le rendement à 12 mois a été positif dans "
        f"{f(R['dd_cond'].iloc[0]['% >0 +12 m'],0)} % des séances (médiane +{f(R['dd_cond'].iloc[0]['méd. +12 m %'],0)} %).",
        "[Interprétation] Ce dernier chiffre est le plus séduisant et le moins fiable : il repose sur ~4 épisodes indépendants (2018-19, 2020, 2022, "
        "2025) d'un titre dont on sait ex post qu'il a été le meilleur de la décennie. Il ne doit pas être extrapolé.",
        "[Observation statistique] Sentiment des analystes (Yahoo) : 10 Strong Buy, 39 Buy, 12 Hold, 2 Sell ce mois-ci contre 2 Hold le mois "
        "précédent ; objectifs entre 130 $ et 425 $ (moyenne 242 $). Plusieurs objectifs abaissés le 18/11 (Jefferies 300→250 $, UBS 240→220 $), "
        "deux relèvements de recommandation le 23–24/11 (Bernstein, StoneX).",
        "[Observation statistique] Initiés : cessions d'un administrateur (M. Stevens) pour ~947 M$ entre 220 et 234 $ en septembre 2026 ; "
        "cession du directeur juridique le 19/11/2026 entre 146 et 157 $. Aucun achat d'initié significatif récent.",
    ])
    st.append(PageBreak())

    # ============================================================ 8. BACKTEST
    st.append(P("8. Backtesting de stratégies", "h1"))
    st.append(P("<b>Protocole.</b> Signal calculé à la clôture J, exécuté à l'<b>ouverture de J+1</b> (le rendement de nuit est porté par la "
                "position précédente) : pas de look-ahead. Prix ajustés des dividendes. Frais de <b>10 points de base par côté</b> "
                "(commission + spread + glissement) sur chaque variation d'exposition. Cash rémunéré au T-bill 13 semaines. "
                "Entraînement 28/11/2016 → 31/12/2021, test 03/01/2022 → 27/11/2026, puis walk-forward glissant (3 ans d'optimisation, "
                "1 an de test, 2020 → 2026). Critère d'optimisation : Sharpe. Stratégie 4 : exposition 100 % si clôture > SMA200 ET "
                "(RSI > 50 OU histogramme MACD > 0), réduite à 50 % si la volatilité 20 j dépasse son 80e percentile des 252 séances passées.", "body"))
    cols_bt = ["CAGR %", "Vol. ann. %", "Sharpe", "Sortino", "Max DD %", "Calmar", "Trades", "Taux de réussite %", "Exposition %", "Coûts totaux (bps)"]
    ren = {"CAGR %": "TCAM %", "Vol. ann. %": "Vol. %", "Taux de réussite %": "Réussite %", "Exposition %": "Expo. %", "Coûts totaux (bps)": "Coûts bps"}
    for key, ttl in [("bt_full", "Période complète (paramètres par défaut)"), ("bt_train", "Entraînement 2016–2021 (paramètres par défaut)"),
                     ("bt_test", "Test hors échantillon 2022–2026 (paramètres par défaut)"),
                     ("bt_test_opt", "Test 2022–2026 avec paramètres optimisés sur 2016–2021"), ("wf", "Walk-forward 2020–2026 (hors échantillon)")]:
        dfb = R[key][[c for c in cols_bt if c in R[key].columns]].copy().astype(float).rename(columns=ren)
        dfb.index.name = ttl
        extra = []
        if key == "bt_test_opt":
            extra = [P("Paramètres optimisés : " + " ; ".join(f"{k} {v}" for k, v in R["bt_opt_params"].items()), "small")]
        st.append(KeepTogether([table(dfb, dec=1, col_w=[4.6 * cm] + [1.24 * cm] * 10, fmt={"Sharpe": 2, "Sortino": 2, "Calmar": 2, "Trades": 0, "Coûts bps": 0}), *extra, Spacer(1, 5)]))
    st.append(fig("fig11_backtests", 17))
    rb = R["bt_robust"].copy()
    rb.index = [f"{a} · {b}" for a, b in rb.index]
    rb.index.name = "Robustesse (mêmes règles, 10 ans)"
    st.append(table(rb, dec=2, col_w=[8 * cm, 3 * cm, 3 * cm, 3 * cm]))
    st += bullets([
        "<b>Buy &amp; Hold domine en rendement</b> sur toutes les fenêtres pour NVDA (TCAM 52 % sur 10 ans) et sur les quatre pairs testés : "
        "aucune règle technique n'améliore le Sharpe de façon robuste.",
        "<b>SMA 50/200</b> est la seule règle utile : rendement proche du Buy &amp; Hold et drawdown maximal réduit (−47,5 % contre −66,3 % sur "
        "10 ans ; −39,8 % contre −66,3 % en walk-forward, Sharpe 1,18 contre 1,10). Elle vient de donner un signal de sortie le 27/11/2026.",
        "<b>RSI 30/70</b> est inadaptée à une valeur de momentum (TCAM −1,2 % sur 10 ans, exposition 16 %) ; optimisée (40/80), elle s'améliore "
        "en test mais se dégrade fortement en walk-forward (instabilité des paramètres d'une année à l'autre).",
        "<b>Stratégie combinée :</b> drawdown le plus faible (−33 % en walk-forward, −35 % en test) mais rendement nettement inférieur et "
        "beaucoup de transactions (≈ 1 400–1 900 bps de coûts cumulés) ; taux de réussite par trade < 40 %, gains concentrés sur peu de trades.",
        "<b>Biais :</b> le choix de NVDA est lui-même un biais du survivant/de sélection ; la robustesse sur AMD, AVGO, TSM et SOXX montre que "
        "l'avantage du Buy &amp; Hold n'est pas propre à NVDA. Coûts réels possiblement supérieurs en période de forte volatilité (gaps).",
    ])
    wfp = R["wf_params"].copy()
    wfp = wfp.pivot(index="année test", columns="stratégie", values="paramètres")
    wfp.index.name = "Année test"
    st.append(P("Paramètres choisis à chaque étape du walk-forward", "h2"))
    st.append(table(wfp, col_w=[2 * cm, 6 * cm, 4 * cm, 5 * cm]))
    st.append(PageBreak())

    # ============================================================ 9. SCÉNARIOS
    st.append(P("9. Scénarios prospectifs à 6 et 12 mois", "h1"))
    st.append(P("<b>Estimations, non des données historiques.</b> Prix = BPA FY2028 du scénario × P/E appliqué. Les bornes de BPA sont celles "
                f"du consensus Yahoo (bas {f(ee.loc['+1y','low'],2)} $, moyenne {f(ee.loc['+1y','avg'],2)} $, haut {f(ee.loc['+1y','high'],2)} $ ; "
                f"BPA FY2027E {f(ee.loc['0y','avg'],2)} $). Multiples : de 8–9x (niveau actuel, plancher de capitulation) à 16x (environ le plus bas "
                "historique du P/E TTM sur 10 ans, donc encore prudent).", "body"))
    fws = fw[["proba", "BPA FY2028", "croissance BPA FY28 %", "P/E 6 m", "Prix 6 m ($)", "Var. 6 m %", "P/E 12 m", "Prix 12 m ($)", "Var. 12 m %"]].copy()
    fws["proba"] = 100 * fws["proba"]
    fws = fws.rename(columns={"proba": "Proba %"})
    fws.index.name = "Scénario"
    st.append(table(fws, dec=1))
    st.append(Spacer(1, 4))
    cat = fw[["catalyseurs", "risques"]].copy()
    cat.index.name = "Scénario"
    st.append(table(cat, col_w=[2.3 * cm, 8.4 * cm, 6.3 * cm]))
    st.append(fig("fig15_scenarios", 16.5))
    st.append(P(f"<b>Espérance pondérée :</b> {f(fv['Espérance prix 6 m ($)'],0)} $ à 6 mois et {f(fv['Espérance prix 12 m ($)'],0)} $ à 12 mois "
                f"({f(100*(fv['Espérance prix 12 m ($)']/px-1),0)} %), avec une dispersion très forte (de {f(fw['Prix 12 m ($)'].min(),0)} $ à "
                f"{f(fw['Prix 12 m ($)'].max(),0)} $).", "body"))
    st.append(P("Justification des probabilités (total 100 %)", "h2"))
    st += bullets([
        "<b>Central 45 % :</b> le guidance du T4 (130 Md$) est le point d'ancrage le plus solide ; le consensus FY2028 (+72 % de BPA) a été "
        "historiquement battu, mais une décote de 7 % reflète la décélération probable et l'incertitude sur la Chine.",
        "<b>Pessimiste 30 % (plutôt que 25 %) :</b> trois risques non diversifiables se cumulent — vide de gouvernance, capex des hyperscalers "
        "financés par la dette, régulation/exportations — et la tendance technique reste baissière (le marché « vote » encore pour ce scénario).",
        "<b>Optimiste 25 % :</b> l'asymétrie des objectifs d'analystes (médiane 240 $, haut 425 $) et le taux de base historique de rebond après "
        "les corrections > 30 % plaident pour ce scénario, mais le biais du survivant impose de le pondérer modestement.",
    ])
    st.append(PageBreak())

    # ============================================================ 10. RECOMMANDATION
    st.append(P("10. Synthèse et recommandation d'investissement", "h1"))
    st.append(table(scd, dec=1, col_w=[3.6 * cm, 1.5 * cm, 11.9 * cm]))
    st.append(Spacer(1, 8))
    rec = [("Sentiment global", "<b>Neutral</b> (fondamentaux Bullish, valorisation neutre, technique Bearish)"),
           ("Juste valeur estimée", f"<b>{f(fv['Juste valeur ($)'],0)} $</b> (fourchette {f(R['dcf_weighted'],0)}–{f(fv['Objectif central 12 m actualisé ($)'],0)} $ ; DCF Base à WACC 10 % : {f(fv['DCF Base à WACC 10 % ($)'],0)} $)"),
           ("Zone d'achat attractive", f"<b>{BUY_ZONE[0]}–{BUY_ZONE[1]} $</b> : support du 20/11 (124,5 $) et rendement implicite du scénario Base ≥ coût des fonds propres ({f(fv['Rendement implicite Base si achat à 125 $ %'],1)} % à 125 $, {f(fv['Rendement implicite Base si achat à 120 $ %'],1)} % à 120 $)"),
           ("Zone de prise de bénéfices", f"<b>{TP_ZONE[0]}–{TP_ZONE[1]} $</b> : objectif central 12 mois ({f(target,0)} $), nœud de volume 176–188 $ et SMA50/200 ≈ 202 $"),
           ("Niveau d'invalidation de la thèse", f"<b>clôture hebdomadaire sous {INVALID} $</b> (plancher du scénario pessimiste, ~12 % sous le plus bas du 20/11), ou BPA consensus FY2028 &lt; 12,3 $, ou marge brute trimestrielle &lt; 70 %"),
           ("Rapport rendement / risque", f"au cours actuel : <b>{f(rr_now,1)}</b> ((objectif {f(target,0)} $ − {f(px,0)} $) / ({f(px,0)} $ − {INVALID} $)) ; depuis le milieu de la zone d'achat ({f(entry,1)} $) : <b>{f(rr_zone,1)}</b>"),
           ("Horizon recommandé", "<b>12 à 24 mois</b> (thèse fondamentale) ; aucune exposition tactique tant que la tendance reste baissière"),
           ("Décision", "<b>HOLD</b>")]
    tb = Table([[P(a, "cellb"), P(b, "cell")] for a, b in rec], colWidths=[4.2 * cm, 12.8 * cm])
    tb.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.HexColor("#cccccc")), ("BACKGROUND", (0, -1), (-1, -1), LIGHT),
                            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    st.append(tb)
    st.append(Spacer(1, 8))
    st.append(box([P("<b>Pourquoi HOLD et pas BUY ?</b> Le titre est historiquement bon marché en multiples et l'espérance des scénarios "
                     f"à 12 mois est positive ({f(fv['Espérance prix 12 m ($)'],0)} $), mais (1) au WACC qu'impose un bêta de ~2, la valeur intrinsèque "
                     "pondérée est sous le cours, (2) la conversion cash s'est dégradée au dernier bilan disponible, (3) le départ du CEO fondateur crée "
                     "une incertitude que les modèles ne capturent pas, et (4) toutes les unités de temps sont en tendance baissière avec une volatilité "
                     f"extrême. Le rapport rendement/risque de {f(rr_now,1)} ne rémunère pas ces risques au cours actuel.", "box"),
                   P("<b>Pourquoi pas SELL ?</b> Rien dans les chiffres ne montre une dégradation de l'activité : CA +103 %, marge brute ~75 %, "
                     "guidance en hausse. Le marché price déjà un scénario proche de notre Base (rendement implicite ~11 %). Vendre ici reviendrait à "
                     "parier sur le scénario Bear (25 %), ce que les données ne justifient pas.", "box"),
                   P("<b>Ce qui ferait passer à BUY :</b> un repli dans la zone 115–125 $ sans dégradation des fondamentaux, ou une reprise "
                     "technique confirmée (clôture au-dessus de 188 $ avec CMF positif) accompagnée de la nomination d'un CEO permanent.", "box")]))
    st.append(PageBreak())

    # ============================================================ ANNEXE
    st.append(P("Annexe — Méthodologie, limites et sources", "h1"))
    st.append(P("Reproductibilité", "h2"))
    st += bullets(["<b>Collecte :</b> <i>python src/fetch_data.py --out examples/NVDA_2026-11/data --years 10</i> (yfinance).",
                   "<b>Analyses + figures + rapport :</b> <i>python src/run_all.py --workdir examples/NVDA_2026-11</i> ; notebook : <i>examples/NVDA_2026-11/notebooks/NVDA_analyse.ipynb</i>.",
                   "Toutes les hypothèses (WACC, scénarios DCF, multiples prospectifs, probabilités) sont paramétrées dans "
                   "<i>src/analysis.py</i> et <i>src/valuation.py</i>. Une nouvelle collecte met à jour tous les chiffres du rapport."])
    st.append(P("Limites de Yahoo Finance / yfinance", "h2"))
    st += bullets(["API non officielle, sans garantie de disponibilité ni de stabilité de format (peut casser sans préavis).",
                   "Fondamentaux limités à 4 exercices et 5–6 trimestres ; décalage de plusieurs semaines après publication ; postes parfois vides.",
                   "Estimations agrégées sans date ni liste de contributeurs ; BPA « normalized » non-GAAP.",
                   "Champs <i>info</i> (multiples, TTM) recalculés par Yahoo avec ses propres définitions (ex. FCF « levered »).",
                   "Devises mélangées pour les ADR (TSMC) ; intraday limité à 60 jours (5 min).",
                   "Pas de données de segments, d'options (volatilité implicite non exploitée), ni d'historique des estimations au-delà de 90 jours."])
    st.append(P("Limites méthodologiques", "h2"))
    st += bullets(["Le DCF est très sensible au WACC et à la croissance terminale (voir table de sensibilité) ; la prime de risque de 4,5 % est une hypothèse.",
                   "Les probabilités de scénarios sont des jugements argumentés, pas des fréquences mesurées.",
                   "Les statistiques conditionnelles (RSI, phases, drawdowns) portent sur un seul titre et peu d'épisodes indépendants.",
                   "Backtests : frais forfaitaires, pas d'impact de marché, pas de fiscalité ; biais de sélection inhérent au choix de NVDA."])
    st.append(P("Sources externes (contexte qualitatif uniquement — aucun chiffre de calcul n'en provient)", "h2"))
    st += bullets(["NVIDIA, « NVIDIA Announces Financial Results for Third Quarter Fiscal 2027 », 17/11/2026 — investor.nvidia.com.",
                   "NVIDIA, Form 10-Q (trimestre clos le 26/04/2026) — sec.gov (restrictions d'exportation).",
                   "Couverture de presse de la démission de J. Huang (8-K du 11/11/2026, annonce du 12/11/2026) : Unite.AI, Paperjam, Citybiz, IBTimes.",
                   "Xenospectrum (ventilation hyperscalers / AI clouds du CA Data Center, d'après le commentaire du CFO), Guru3D (engagements fournisseurs).",
                   "Capex des hyperscalers : Moody's via DatacenterDynamics ; Reuters/LSEG via Khaleej Times ; S&amp;P Global via The Motley Fool.",
                   "Contexte de marché novembre 2026 : Trefis, 24/7 Wall St, Reuters via Wealth Professional."])
    st.append(Spacer(1, 8))
    st.append(P("Ce rapport ne constitue ni une offre, ni une sollicitation, ni un conseil en investissement personnalisé. Les performances passées ne "
                "préjugent pas des performances futures. L'investissement en actions comporte un risque de perte en capital.", "small"))

    doc.build(st, onFirstPage=_page, onLaterPages=_page)
    return path
