"""Command line entry point."""
import argparse
import json
from pathlib import Path

from .engine import build_report
from .markdown import render_markdown
from .pdf import SECTIONS, render_pdf


def main():
    parser = argparse.ArgumentParser(description="Market Intelligence PDF+JSON generator")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--out", type=Path, default=Path("reports"))
    parser.add_argument("--allow-synthetic", action="store_true")
    args = parser.parse_args()
    snapshot = json.loads(args.input.read_text(encoding="utf-8"))
    if snapshot.get("synthetic") and not args.allow_synthetic:
        parser.error("DONNÉES FICTIVES : publication refusée sans --allow-synthetic")
    report = build_report(snapshot)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "market_intelligence.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    text = args.out / "market_intelligence.md"          # written first: kept even if the PDF fails
    text.write_text(render_markdown(report), encoding="utf-8")
    output = args.out / "market_intelligence.pdf"
    layout = render_pdf(report, output)
    print("Rapport généré : " + str(output))
    print("Version texte : " + str(text))
    if layout["sections"].get(SECTIONS[0], 2) > 2:
        print("AVERTISSEMENT : la page 1 déborde sur la page suivante ; raccourcir le diagnostic, "
              "la bande du matin ou les valeurs à suivre")
    if report["quality_warnings"]:
        print("AVERTISSEMENTS : " + "; ".join(report["quality_warnings"]))


if __name__ == "__main__":
    main()
