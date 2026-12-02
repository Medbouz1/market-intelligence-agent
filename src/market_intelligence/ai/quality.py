"""Measured quality of a (task, version, provider, model): dated JSON results written by ``ai.evaluate``.

The router compares the latest result of the current task version with the route's ``min_quality``; the
confidence a model gives itself is never read.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

LOG = logging.getLogger(__name__)
_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def result_name(result):
    """File name of a result: date, task, provider and model."""
    parts = (result["date"], result["task"], result["provider"], result["model"])
    return "_".join(_SAFE.sub("-", str(part)) for part in parts) + ".json"


def save_result(result, directory):
    """Write a dated result; a second evaluation of the same day replaces the first one."""
    path = Path(directory) / result_name(result)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def _readable(path):
    try:
        result = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        LOG.warning("Résultat d'évaluation illisible, ignoré : %s (%s)", path.name, exc)
        return None
    quality = result.get("quality") if isinstance(result, dict) else None
    valid = isinstance(quality, (int, float)) and not isinstance(quality, bool) and 0 <= quality <= 1
    return result if valid else None


class QualityStore:
    """Results of a directory (absent: nothing has been evaluated)."""

    def __init__(self, directory):
        files = sorted(Path(directory).glob("*.json")) if directory and Path(directory).is_dir() else []
        self._results = [result for result in map(_readable, files) if result is not None]

    def score(self, task, version, provider, model):
        """Latest measured quality for this task version, or None when never evaluated."""
        found = [r for r in self._results if (r.get("task"), r.get("task_version"), r.get("provider"),
                                              r.get("model")) == (task, version, provider, model)]
        return max(found, key=lambda r: str(r.get("date")))["quality"] if found else None
