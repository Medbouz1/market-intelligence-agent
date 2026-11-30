"""
paths.py — Dossiers de travail.

Le code (src/) est séparé des données et des résultats : chaque analyse vit dans
un « dossier de travail » contenant data/, results/, figures/ et report/.
Choix du dossier : variable d'environnement EQR_WORKDIR (ou option --workdir de
run_all.py). Par défaut : l'exemple de référence examples/NVDA_2026-11.
"""
import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WORK = Path(os.environ.get("EQR_WORKDIR", REPO / "examples" / "NVDA_2026-11")).resolve()
DATA = WORK / "data"
RESULTS = WORK / "results"
FIGURES = WORK / "figures"
REPORT = WORK / "report"
