"""What another application may read of the studies: one small file, ``equity/studies.json``, rewritten after each study.

Figures and texts are those of the reports. Nothing in it is a position, an account or an instruction, and a reader never has
to know the schema of a report (docs/ALPHA_LAB_INTEGRATION.md, contract of the fields).
"""
from __future__ import annotations

import hashlib
import re

from ..runstate import read_json, strict, write_json

VERSION = "mi-equity-1"
FILE = "studies.json"
KEPT = 60                                   # studies listed, newest first


def _file(path, root):
    return {"path": path.relative_to(root).as_posix(), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def _study(path, root):
    r = read_json(path)
    decision, fair, folder = r["rating"], r["valuation"]["fair"] or {}, path.parent
    return {"ticker": r["ticker"], "name": r["name"], "date": folder.name, "produced_at": r["produced_at"], "mode": r["mode"],
            "rating": decision["rating"], "confidence": decision["confidence"]["level"],
            "price": {k: r["price"][k] for k in ("value", "currency", "date", "time")},
            "fair": {k: fair.get(k) for k in ("low", "central", "high")},
            "expected_return": decision.get("expected_return"), "required_return": decision.get("required_return"),
            "levels": {k: (decision["levels"] or {}).get(k) for k in ("buy_below", "sell_above")},
            "summary": [{"kind": item["kind"], "text": item["text"],
                         "sources": [{"label": s["label"], "url": s["url"]} for s in item["sources"] if s.get("url")]}
                        for item in r["prose"]["blocks"].get("thesis") or ()],
            "files": {p.suffix[1:]: _file(p, root) for p in (folder / (path.stem + s) for s in (".pdf", ".md", ".json"))
                      if p.is_file()}}


def publish(root, now):
    """Write the list again from the reports on disk: ``<root>/<TICKER>/<date>/<TICKER>.json``."""
    paths = [day / (ticker.name + ".json") for ticker in root.iterdir() if ticker.is_dir()
             for day in ticker.iterdir() if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day.name) and (day / (ticker.name + ".json")).is_file()]
    studies = sorted((_study(p, root) for p in paths), key=lambda s: (s["date"], s["produced_at"]), reverse=True)
    write_json(root / FILE, strict({"interface": VERSION, "written_at": now.isoformat(timespec="seconds"),
                                    "research_only": True, "studies": studies[:KEPT]}))
