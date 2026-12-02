"""Shared fixtures of the AI tests: clock, configuration, temporary directory, fictitious data. No network."""
import copy
import importlib.util
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

from market_intelligence import schema_v4
from market_intelligence.collect.store import RawStore
from market_intelligence.config import deep_merge, load_config
from market_intelligence.engine import SCHEMA_VERSIONS, build_report

PARIS = ZoneInfo("Europe/Paris")
ROOT = Path(__file__).parent.parent
FIXTURES = Path(__file__).parent / "fixtures" / "ai"
HAS_JSONSCHEMA = importlib.util.find_spec("jsonschema") is not None
HAS_ANTHROPIC = importlib.util.find_spec("anthropic") is not None
HAS_OPENAI = importlib.util.find_spec("openai") is not None
needs_jsonschema = unittest.skipUnless(HAS_JSONSCHEMA, "jsonschema absent")

NOW = datetime(2026, 12, 1, 8, 5, tzinfo=PARIS)


class Clock:
    """A clock that only moves when told to; ``sleep`` moves it and is recorded."""

    def __init__(self, now=NOW):
        self.now, self.slept = now, []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += timedelta(seconds=seconds)

    def advance(self, **kw):
        self.now += timedelta(**kw)


def config(override=None):
    """The packaged configuration, AI enabled, with ``override`` merged in."""
    with mock.patch.dict(os.environ):
        os.environ.pop("MI_CONFIG", None)
        cfg = load_config()
    cfg = deep_merge(cfg, {"ai": {"enabled": True}})
    return deep_merge(cfg, override or {})


class TempCase(unittest.TestCase):
    """A temporary directory, removed after each test."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)


def load(name):
    """A JSON fixture of tests/fixtures/ai."""
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def clone(value):
    return copy.deepcopy(value)


# --- fictitious edition ---------------------------------------------------------------------

DEMO = json.loads((ROOT / "examples" / "demo_snapshot_v5.json").read_text(encoding="utf-8"))
BUNDLE_ID = DEMO["edition"]["production"]["bundle_id"]
STAGES = [s for s in DEMO["edition"]["production"]["stages"] if s["name"] != "final_check"]
IDS = {source["id"].rpartition("-")[0]: source["id"] for source in DEMO["sources"]}
NOT_COLLECTED = ("CAC 40", "Brent", "WTI")


def named(value):
    """Copy of fixture data where the stem of a source id (« OFF-BC ») becomes the id of the demo."""
    if isinstance(value, dict):
        return {key: named(item) for key, item in value.items()}
    if isinstance(value, list):
        return [named(item) for item in value]
    return IDS.get(value, value) if isinstance(value, str) else value


def _without_marks(value):
    """Copy without the marks an AI task leaves (category, extraction)."""
    if isinstance(value, dict):
        return {key: _without_marks(item) for key, item in value.items() if key not in ("category", "extraction")}
    return [_without_marks(item) for item in value] if isinstance(value, list) else value


def demo_snapshot():
    """The 0.5 demo as the normalisation gives it, before any AI: its data and its calendar, three instruments not
    collected, official headlines, a quantitative block."""
    demo = {key: _without_marks(value) for key, value in DEMO.items()
            if key == "events" or key not in schema_v4.WRITTEN_BLOCKS}
    for item in demo["markets"]:
        if item["instrument"] in NOT_COLLECTED:
            item.update({"value": None, "change_value": None, "status": "unavailable", "notes": "non collecté"})
            for key in ("change_abs", "change_abs_unit", "changes", "extract", "verification", "source_id", "asof"):
                item.pop(key, None)
    demo["edition"]["production"] = {"pipeline": "automated", "bundle_id": BUNDLE_ID, "missing": []}
    schema_v4.mark_missing(demo, "markets", "source_unavailable", NOT_COLLECTED)
    demo["schema_version"] = "0.6" if "0.6" in SCHEMA_VERSIONS else "0.4"          # 0.6: the quantitative block
    return demo | named(load("data_blocks.json"))


def finished(result, cfg):
    """(snapshot, report) of the final check, as the run makes it from the result of ``write``."""
    snapshot = clone(result["snapshot"])
    for entry in result["missing"]:
        if not schema_v4.present(snapshot, entry["block"]):
            schema_v4.mark_missing(snapshot, entry["block"], entry["reason"], entry.get("items"))
    snapshot["edition"]["production"]["stages"] = clone(STAGES)
    schema_v4.finalize_mode(snapshot)
    return snapshot, build_report(snapshot, cfg)


def raw_store(case):
    """A raw store in a temporary folder, removed after the test."""
    folder = tempfile.TemporaryDirectory()
    case.addCleanup(folder.cleanup)
    return RawStore(folder.name)
