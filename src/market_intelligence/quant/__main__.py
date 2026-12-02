"""``python -m market_intelligence.quant``: print the quant block of an archived edition, for inspection.

Reads the bundle, the snapshot and the raw store; writes nothing, opens no connection.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .. import history
from ..config import load_config
from .block import SUB_BLOCKS, compute


def _parser():
    parser = argparse.ArgumentParser(prog="python -m market_intelligence.quant",
                                     description="Bloc quantitatif d'une édition archivée (JSON, lecture seule)")
    parser.add_argument("--bundle", required=True, type=Path, help="bundle de collecte")
    parser.add_argument("--snapshot", required=True, type=Path, help="snapshot normalisé de la même édition")
    parser.add_argument("--raw", required=True, type=Path, help="magasin brut des documents archivés")
    parser.add_argument("--history-dir", type=Path, help="historique local (défaut : aucun)")
    parser.add_argument("--config", type=Path, help="configuration fusionnée avec celle par défaut")
    parser.add_argument("--only", choices=SUB_BLOCKS, help="n'imprimer qu'un sous-bloc")
    return parser


def _read(path, label):
    if not path.is_file():
        raise ValueError(label + " introuvable : " + str(path))
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError(label + " illisible : " + str(exc)) from exc


def _store(root):
    try:
        from ..collect.store import RawStore
    except ImportError as exc:
        raise ValueError("magasin brut indisponible : module collect.store absent") from exc
    return RawStore(root)


def _history(snapshot, folder):
    """{code: rows} of the local history of the instruments of the snapshot; {} without a folder."""
    if folder is None:
        return {}
    items = (snapshot.get("markets") or []) + (snapshot.get("markets_ext") or [])
    rows = {item["instrument"]: history.load(item["instrument"], folder) for item in items}
    return {code: found for code, found in rows.items() if found}


def printable(block, encoding):
    """JSON text of the block; escaped when the console cannot write its characters."""
    text = json.dumps(block, ensure_ascii=False, indent=1)
    try:
        text.encode(encoding or "utf-8")
    except UnicodeEncodeError:
        return json.dumps(block, indent=1)
    return text


def main(argv=None):
    """Exit code 0 when the block is printed, 1 on an error (French message)."""
    args = _parser().parse_args(argv)
    try:
        bundle, snapshot = _read(args.bundle, "Bundle"), _read(args.snapshot, "Snapshot")
        block, _sources = compute(bundle, snapshot, load_config(args.config), store=_store(args.raw),
                                  history=_history(snapshot, args.history_dir))
    except (ValueError, KeyError, OSError) as exc:
        print("Erreur : " + str(exc), file=sys.stderr)
        return 1
    if args.only:
        block = {key: block[key] for key in (args.only, "meta") if key in block}
    print(printable(block, getattr(sys.stdout, "encoding", None)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
