"""Shared fakes of the quant tests: bundle, snapshot, series and injected loaders. Every figure is fictitious."""
import copy
import hashlib
import os
import unittest
from datetime import date, timedelta
from unittest import mock

from market_intelligence import config
from market_intelligence.config import load_config
from market_intelligence.engine import MARKETS
from market_intelligence.quant.inputs import open_inputs

ASOF = "2030-01-10T08:00:00+01:00"          # Thursday, 8:00 in Paris
LAST = "2030-01-09"                         # last completed session in Europe and in the United States
RETRIEVED = "2030-01-10T08:01:00+01:00"
NEW_YORK = {"tz": "America/New_York", "close_time": "16:00"}
PARIS_CLOSE = {"tz": "Europe/Paris", "close_time": "17:30"}
TOKYO = {"tz": "Asia/Tokyo", "close_time": "15:30"}

with mock.patch.dict(os.environ):
    os.environ.pop(config.ENV_VAR, None)
    CFG = load_config()


def weekdays(n, end=LAST):
    """``n`` ISO dates, Monday to Friday, the last one on or before ``end``."""
    out, day = [], date.fromisoformat(end)
    while len(out) < n:
        if day.weekday() < 5:
            out.append(day.isoformat())
        day -= timedelta(days=1)
    return out[::-1]


def bars(closes, end=LAST, dates=None, volume=1000.0, span=0.0):
    """OHLCV rows of these closes on weekdays; high and low at ``span`` around the close."""
    dates = dates or weekdays(len(closes), end)
    return [{"date": d, "open": c, "high": c + span, "low": c - span, "close": c, "volume": volume}
            for d, c in zip(dates, closes)]


def ramp(n, first=100.0, step=1.0):
    return [first + step * i for i in range(n)]


def sha(*parts):
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()


def document(digest, source_id="YF", **fields):
    return {"sha256": digest, "url": "https://example.org/" + digest[:8], "source_id": source_id,
            "title": "Agrégateur fictif - " + digest[:8], "publisher": "Agrégateur fictif",
            "origin": "Agrégateur fictif", "kind": "aggregator", "published_at": None,
            "published_precision": "unknown", "retrieved_at": RETRIEVED, "http_status": 200,
            "content_type": "text/csv", "collector": "yahoo"} | fields


def item(code, value, asof=None, data_type="close", source_id="OFF-1", **extra):
    """A valued market of the snapshot."""
    spec_unit = {"UST": "%", "Bund": "%", "Gilt": "%", "JGB": "%"}.get(code.split(" ")[0], "")
    return {"instrument": code, "value": value, "unit": spec_unit, "data_type": data_type, "contract": None,
            "asof": asof or LAST + "T16:00:00-05:00", "source_id": source_id, "notes": None,
            "verification": {"status": "single_source", "checks": [], "discrepancy": None}} | extra


def rate(code, value, day=LAST, **extra):
    return item(code, value, day + "T15:30:00-05:00", "yield_curve", **extra)


def stored(values, data_type="yield_curve", unit="%", contract=None):
    """History rows (``history.load``) of a {date: close} dict."""
    return [{"date": d, "close": v, "high": None, "low": None, "volume": None, "unit": unit, "data_type": data_type,
             "contract": contract, "break": None} for d, v in sorted(values.items())]


def official(code, value, day, digest, data_type="yield_curve", **extra):
    """A bundle observation of a rate."""
    return {"instrument": code, "value": value, "unit": "%", "data_type": data_type, "contract": None,
            "observed_at": day + "T15:30:00-05:00", "asof_precision": "convention", "vintage": day,
            "published_at": day, "published_precision": "date", "document": digest, "extract": str(value),
            "collector": "ust"} | extra


class World:
    """A fictitious edition: series and their documents, market items, and the loaders that read them."""

    def __init__(self, cfg=CFG, asof=ASOF):
        self.cfg, self.asof = cfg, asof
        self.series, self.documents, self.rows, self.markets = [], [], {}, {}
        self.observations, self.calendar, self.history, self.members = [], [], {}, {}
        self.extra, self.sources, self.until = {}, [], []

    # --- what the edition holds ---------------------------------------------------------

    def ohlcv(self, ticker, rows, *, doc=None, **fields):
        entry = {"instrument": None, "ticker": ticker, "name": ticker + " (fictif)", "role": "market",
                 "kind": "ohlcv", "unit": "", "currency": "USD", "data_type": "close", "contract": None,
                 "sector": None, "index": None, "collector": "yahoo"} | NEW_YORK | fields
        return self._add(entry, rows, doc)

    def panel(self, index, field, data, *, doc=None, **fields):
        entry = {"instrument": None, "ticker": None, "name": index + " (fictif)", "role": "panel", "kind": "panel",
                 "field": field, "unit": "", "currency": "USD", "data_type": "close", "contract": None,
                 "sector": None, "index": index, "collector": "yahoo"} | NEW_YORK | fields
        return self._add(entry, data, doc)

    def _add(self, entry, rows, doc):
        digest = sha(entry["ticker"], entry["kind"], entry.get("field"), entry["index"], len(self.series))
        entry["document"] = digest
        self.series.append(entry)
        self.documents.append(document(digest, **(doc or {})))
        self.rows[digest] = rows
        return entry

    def market(self, *items):
        for found in items:
            self.markets[found["instrument"]] = found
        return self

    # --- the arguments of the engine ----------------------------------------------------

    def bundle(self):
        return {"bundle_version": "1", "bundle_id": "2030-01-10_0800_9f2c1a7b",
                "edition": {"date": self.asof[:10], "asof": self.asof, "timezone": "Europe/Paris"},
                "run": {"started_at": RETRIEVED, "ended_at": RETRIEVED}, "collectors": [],
                "documents": self.documents, "observations": self.observations, "series": self.series,
                "headlines": [], "calendar": self.calendar, "statistics": [], "log": [], "checks": []} | self.extra

    def snapshot(self):
        none = {"value": None, "status": "unavailable", "asof": None, "source_id": None,
                "notes": "non collecté : aucune observation dans la collecte"}
        core = [self.markets.get(code, {"instrument": code} | none) for code in MARKETS]
        extended = [found for code, found in self.markets.items() if code not in MARKETS]
        ids = sorted({found["source_id"] for found in core + extended if found["source_id"]})
        known = [{"id": sid, "kind": "official", "title": "Source fictive - " + sid,
                  "url": "https://example.org/" + sid, "published_at": LAST, "published_precision": "date",
                  "retrieved_at": RETRIEVED, "read_mode": "verbatim"} for sid in ids]
        return {"schema_version": "0.4", "edition": {"date": self.asof[:10], "asof": self.asof,
                                                     "timezone": "Europe/Paris"},
                "synthetic": True, "sources": known + self.sources, "markets": core, "markets_ext": extended}

    def load_ohlcv(self, entry, store, until=None):
        self.until.append(until)
        return self._read(entry)

    def load_panel(self, entry, store, until=None):
        self.until.append(until)
        return self._read(entry)

    def _read(self, entry):
        found = self.rows[entry["document"]]
        if isinstance(found, Exception):
            raise found
        return copy.deepcopy(found)

    def options(self):
        return {"store": object(), "history": self.history, "load_ohlcv": self.load_ohlcv,
                "load_panel": self.load_panel, "members": self.members}

    def inputs(self):
        return open_inputs(self.bundle(), self.snapshot(), self.cfg, **self.options())


class TestFakes(unittest.TestCase):
    def test_weekdays_end_on_the_last_session(self):
        self.assertEqual(weekdays(4), ["2030-01-04", "2030-01-07", "2030-01-08", "2030-01-09"])

    def test_the_bundle_lists_one_document_per_series(self):
        world = World()
        world.ohlcv("^AAA", bars([1.0, 2.0]))
        world.panel("Indice fictif", "close", {})
        self.assertEqual([e["document"] for e in world.series], [d["sha256"] for d in world.documents])


if __name__ == "__main__":
    unittest.main()
