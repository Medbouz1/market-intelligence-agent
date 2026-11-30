"""build_notebook.py — Génère notebooks/NVDA_analyse.ipynb (exécutable de bout en bout)."""
from pathlib import Path

import nbformat as nbf

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from paths import WORK  # noqa: E402

nb = nbf.v4.new_notebook()
md, code = nbf.v4.new_markdown_cell, nbf.v4.new_code_cell
cells = [
    md("# NVIDIA (NASDAQ : NVDA) — Analyse financière institutionnelle\n\n"
       "Notebook entièrement exécutable : il recharge les CSV collectés via **yfinance** (dossier `data/`), relance toutes les "
       "analyses (`src/`), régénère les graphiques (`figures/`) et le rapport PDF (`report/`).\n\n"
       "> Pour recollecter des données fraîches, exécutez d'abord la cellule *Collecte* (accès réseau à Yahoo Finance requis).\n\n"
       "**Avertissement** : analyse à visée informative, pas un conseil en investissement personnalisé."),
    code("import os, sys, json\nfrom pathlib import Path\nimport pandas as pd, numpy as np\n"
         "# Dossier de travail = parent de notebooks/ ; le code est dans <dépôt>/src\n"
         "WORK = Path.cwd().parent if Path.cwd().name == 'notebooks' else Path.cwd()\n"
         "REPO = next(p for p in [WORK, *WORK.parents] if (p / 'src' / 'paths.py').exists())\n"
         "os.environ['EQR_WORKDIR'] = str(WORK)\nsys.path.insert(0, str(REPO / 'src'))\n"
         "pd.set_option('display.width', 200); pd.set_option('display.max_columns', 30); pd.set_option('display.precision', 2)\n"
         "from IPython.display import Image, display\nprint('Code :', REPO / 'src', '| Données :', WORK / 'data')"),
    md("## 0. Collecte (optionnelle)\nPasser `REFRESH = True` pour retélécharger 10 ans de données via yfinance."),
    code("REFRESH = False\nif REFRESH:\n    import subprocess\n    subprocess.run([sys.executable, str(REPO/'src'/'fetch_data.py'), '--out', str(WORK/'data')], check=True)"),
    md("## 1. Exécution de toutes les analyses"),
    code("import analysis, charts, report\nR = analysis.run()\nprint('Dernière clôture :', R['last_date'].date(), '—', R['last_close'], '$')\n"
         "print('Collecte yfinance (UTC) :', R['meta']['fetched_at_utc'], '| erreurs :', len(R['meta']['errors']))"),
    md("### Qualité des données"),
    code("display(R['quality']); display(R['coverage'])"),
    md("## 2. Analyse fondamentale"),
    code("display(R['ratios_a'].T)"),
    code("display(R['ratios_q'].dropna(how='all').T)\nprint('Ligne dérivée (T3 FY2027) :', R['quarterly'].index[R['quarterly']['dérivé']].tolist())"),
    md("## 3. Valorisation : multiples, P/E historique, DCF"),
    code("display(R['peers']); display(pd.Series(R['nvda_extra'])); display(R['pe_stats'])"),
    code("print(json.dumps({k: round(float(v), 4) for k, v in R['wacc'].items()}, indent=1))\n"
         "for k, v in R['dcf'].items():\n    print(f\"{k:5s} → {v['Valeur/action ($)']:.1f} $/action ({v['Potentiel vs cours %']:+.1f} %), rendement implicite {100*R['dcf_implied'][k]:.1f} %\")\n"
         "print('Pondéré :', round(R['dcf_weighted'], 1))\ndisplay(R['dcf']['Base']['table'])"),
    code("display(R['sens'].round(0)); display(pd.Series(R['fair']).round(2))"),
    md("## 4. Analyse technique"),
    code("display(R['trend']); display(pd.Series(R['tech_snapshot']).round(3)); display(R['sr']); display(R['crosses'].tail(4)); print('Divergences :', R['divergences'])"),
    md("## 5. Analyse quantitative"),
    code("display(R['perf']); display(R['ret_freq']); display(R['var']); display(R['betas']); display(R['corr_w5'])"),
    code("display(R['dd_episodes']); display(R['stress']); display(R['vol_regime'])"),
    md("## 6. Cycles et sentiment\n*Observations statistiques* : tableaux ci-dessous ; les *interprétations* figurent dans le rapport (section 7)."),
    code("display(pd.Series(R['earn_sum'])); display(R['earn'].tail(10)); display(R['rsi_events']); display(R['phase_stats'])\n"
         "display(R['season']); display(R['big_moves']); display(R['dd_cond']); display(pd.Series(R['excess']))"),
    md("## 7. Backtesting (exécution à l'ouverture J+1, frais 10 bps/côté)"),
    code("for k in ['bt_full', 'bt_train', 'bt_test', 'bt_test_opt', 'wf']:\n    print(k); display(R[k])\nprint(R['bt_opt_params']); display(R['wf_params']); display(R['bt_robust'])"),
    md("## 8. Scénarios 6/12 mois et synthèse"),
    code("display(R['fwd']); display(R['scores'])"),
    md("## 9. Graphiques et rapport PDF"),
    code("paths = charts.make_all(R)\nfor p in paths.values():\n    display(Image(filename=str(p), width=900))"),
    code("pdf = report.build(R)\nprint('Rapport :', pdf)"),
]
nb["cells"] = cells
nb["metadata"]["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
out = WORK / "notebooks" / "NVDA_analyse.ipynb"
out.parent.mkdir(exist_ok=True)
nbf.write(nb, out)
print(out)
