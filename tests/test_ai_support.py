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

from market_intelligence.config import deep_merge, load_config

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

WRITTEN_BLOCKS = ("summary", "macro", "diagnostic", "key_event", "risks", "cross_asset", "cross_signal", "sectors",
                  "opportunities", "watchlist", "morning", "resolutions")
BUNDLE_ID = "2026-12-01_0800_9f2c1a7b"


def demo_snapshot():
    """The data blocks of the 0.3 demo, degraded (three instruments not collected), with headlines and quant."""
    demo = json.loads((ROOT / "examples" / "demo_snapshot_v3.json").read_text(encoding="utf-8"))
    for block in WRITTEN_BLOCKS:
        demo.pop(block, None)
    for item in demo["markets"]:
        if item["instrument"] in ("CAC 40", "Brent", "WTI"):
            item.update({"value": None, "change_value": None, "status": "unavailable", "notes": "non collecté"})
            for key in ("change_abs", "change_abs_unit", "changes", "extract", "verification", "source_id", "asof"):
                item.pop(key, None)
    demo["edition"].pop("produced_at")
    demo["edition"]["production"] = {"pipeline": "automated", "bundle_id": BUNDLE_ID, "stages": [], "missing": []}
    demo["schema_version"] = "0.4"
    return demo | clone(load("data_blocks.json"))


def fake_report(snapshot, cfg):
    """A report of the shape of ``engine.data_report``, computed by the existing modules."""
    from market_intelligence import crossasset
    from market_intelligence.engine import _provenance
    from market_intelligence.macro import release_rows
    markets = crossasset.all_markets(snapshot)
    analytics = {"derived": crossasset.derived(markets, cfg), "regime": crossasset.regime(markets, cfg),
                 "comovements": crossasset.comovements(markets, cfg), "coverage": crossasset.coverage(snapshot, cfg),
                 "releases": release_rows(snapshot.get("releases")), "technicals": {}}
    report = {key: clone(snapshot.get(key) or []) for key in ("markets", "markets_ext", "releases", "sources")}
    return report | {"edition": snapshot["edition"], "provenance": _provenance(snapshot, cfg), "analytics": analytics}


class MemoryStore:
    """Raw store of the tests: same interface as ``collect.store.RawStore``, in memory."""

    def __init__(self):
        self.bodies, self.metas = {}, {}

    def put(self, body, meta, ext):
        import hashlib
        sha = hashlib.sha256(body).hexdigest()
        self.bodies.setdefault(sha, body)
        self.metas.setdefault(sha, dict(meta, ext=ext))
        return sha

    def get(self, sha):
        return self.bodies[sha]

    def text(self, sha):
        return self.bodies[sha].decode("utf-8")

    def meta(self, sha):
        return self.metas[sha]

    def has(self, sha):
        return sha in self.bodies
