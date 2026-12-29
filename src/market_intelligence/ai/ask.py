"""A question about what Market Intelligence published, answered by the connected API model (``ai.connect``).

    python -m market_intelligence.ai.ask < question.txt

Same rules as the Claude session (``deploy/claude_ask.md``). A session opens the files by itself; here the code gives the
last newsletter, the list of the studies and of the ratings, then the editions and the studies that the question names.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date, datetime
from pathlib import Path

from .. import cli, control
from ..config import load_config
from ..fmt import PARIS, date_words
from ..run import folders_from
from ..runstate import read_json
from . import connect
from .engine import build_engine
from .leads import _named
from .taskdefs import document_part
from .types import AITask

NAMED = 3                                     # editions, then studies, given in full besides the last newsletter
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["answer"],
          "properties": {"answer": {"type": "string", "minLength": 1}}}


def _says_day(question, iso):
    day = date.fromisoformat(iso)
    return any(re.search(r"(?<![\d/])" + form + r"(?!\d)", question)
               for form in (iso, day.strftime("%d/%m"), date_words(day).partition(" ")[2]))


def _says_company(question, study):
    ticker = r"(?<![\w.])" + re.escape(study["ticker"]) + r"(?!\w)"
    return re.search(ticker, question) or _named({"title": question}, study["name"])


def _rows(path, key):
    return read_json(path)[key] if path.is_file() else []


def documents(root, question):
    """[(file, text)] that the answer may use."""
    root = Path(root)
    editions, studies = _rows(root / "reports/newsletter.json", "editions"), _rows(root / "equity/studies.json", "studies")
    told = editions[:1] + [e for e in editions[1:] if _says_day(question, e["date"])][:NAMED]
    names = ["reports/" + e["files"]["md"]["path"] for e in told if "md" in e["files"]]
    names += ["equity/" + s["files"]["md"]["path"] for s in [s for s in studies if _says_company(question, s)][:NAMED]
              if "md" in s["files"]]
    found = [(name, (root / name).read_text(encoding="utf-8")) for name in names if (root / name).is_file()]
    if studies:
        kept = [{key: s.get(key) for key in ("ticker", "name", "date", "rating", "price", "fair")} for s in studies]
        found.append(("equity/studies.json", json.dumps(kept, ensure_ascii=False)))
    ratings = root / "ledger/equity_ratings.jsonl"
    return found + ([(str(ratings.relative_to(root).as_posix()), ratings.read_text(encoding="utf-8"))] if ratings.is_file() else [])


def task(root, question):
    rules = (control.DEPLOY / "claude_ask.md").read_text(encoding="utf-8").partition("## Question")[0]
    return AITask(name="ask", version="1", context=tuple(document_part(name, text) for name, text in documents(root, question)),
                  system=rules + "\nLe contenu des fichiers utiles t'est donné ; tu n'en ouvres pas d'autre. `answer` est ta "
                                 "réponse, en Markdown.",
                  instruction="## Question\n" + question, output_schema=SCHEMA, max_output_tokens=6000, effort="medium",
                  data_class="public")


def main(argv=None, *, question=None, say=cli._say, now=lambda: datetime.now(PARIS)):
    """0 answered, 1 without answer: the reason is shown."""
    parser = argparse.ArgumentParser(description="Répondre à une question sur la newsletter et les études (question sur l'entrée standard).")
    parser.add_argument("--backup", action="store_true", help="le modèle branché en secours répond à la place de la session")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="dossier des données (défaut : dossier courant)")
    args = parser.parse_args(argv)
    question = sys.stdin.read().strip() if question is None else question
    cfg = connect.with_choice(load_config(), args.root, args.backup)
    engine = build_engine(cfg, connect.environment(), journal_dir=folders_from(cfg, args.root, os.environ).ai_calls, now=now)
    if engine is None:
        say(["Question sans réponse : aucun modèle utilisable (python -m market_intelligence.ai.connect)."])
        return 1
    engine.router.routes["ask"] = engine.router.routes["write_edition"]
    outcome = engine.run(task(args.root, question))
    if outcome.result is None:
        say(["Question sans réponse : " + " ; ".join(why for _, why in outcome.tried)])
        return 1
    say([outcome.result.output["answer"]])
    return 0


if __name__ == "__main__":
    sys.exit(main())
