"""
run_all.py — Point d'entrée : (collecte) → analyses → figures → rapport PDF.

    python src/run_all.py                                   # exemple de référence (examples/NVDA_2026-11)
    python src/run_all.py --workdir analyses/NVDA_2027-02 --fetch   # nouvelle analyse avec collecte yfinance
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", help="dossier de travail contenant data/ (résultats écrits à côté)")
    ap.add_argument("--fetch", action="store_true", help="recollecter les données via yfinance")
    a = ap.parse_args()
    if a.workdir:
        os.environ["EQR_WORKDIR"] = str(Path(a.workdir).resolve())
    sys.path.insert(0, str(SRC))
    from paths import DATA, WORK
    print(f"Dossier de travail : {WORK}")
    if a.fetch:
        subprocess.run([sys.executable, str(SRC / "fetch_data.py"), "--out", str(DATA)], check=True)
    import analysis
    import charts
    import report

    print("1/3 Analyses…")
    R = analysis.run()
    print("2/3 Graphiques…")
    charts.make_all(R)
    print("3/3 Rapport PDF…")
    p = report.build(R)
    print(f"OK → {p}")
    print(R["scores"]["note /10"].to_string())


if __name__ == "__main__":
    main()
