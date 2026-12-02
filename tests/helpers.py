"""Shared test fixtures: the 0.2 demo snapshot, its 0.1 projection and its 0.3 extension."""
import copy
import json
from pathlib import Path

def wide_fonts():
    """Vera Sans, shipped with ReportLab: the Latin widths of DejaVu Sans, the font Linux renders with
    (CI, Docker, Ubuntu server). Layout tests run with it on every machine, so a text that would only
    overflow on Linux fails locally too."""
    import reportlab
    from market_intelligence.fonts import register_fonts
    folder = Path(reportlab.__file__).parent / "fonts"
    return register_fonts([("Vera Sans", {"regular": folder / "Vera.ttf", "bold": folder / "VeraBd.ttf",
                                          "semibold": folder / "VeraBd.ttf", "italic": folder / "VeraIt.ttf"})])


DEMO = json.loads((Path(__file__).parent.parent / "examples/demo_snapshot.json").read_text(encoding="utf-8"))

_V02_TOP = ("schema_version", "diagnostic", "morning", "key_event", "watchlist", "cross_signal", "agenda")
_V02_MARKET = ("change_value", "change_unit", "change_abs", "change_abs_unit", "status_label")


def strip_v02(snapshot):
    """Return a 0.1 copy of a 0.2 snapshot (the shape of editions produced before 0.2)."""
    old = copy.deepcopy(snapshot)
    for key in _V02_TOP:
        old.pop(key, None)
    for item in old["markets"]:
        for key in _V02_MARKET:
            item.pop(key, None)
    for item in old["events"]:
        item.pop("date", None)
    for item in old["risks"]:
        item.pop("trigger", None)
        item.pop("invalidation", None)
    for item in old["sources"]:
        item.pop("kind", None)
    return old


def market(snapshot, code):
    """The market entry of ``code`` (``markets`` first, then ``markets_ext``)."""
    items = snapshot["markets"] + snapshot.get("markets_ext", [])
    return next(m for m in items if m["instrument"] == code)


def source(snapshot, sid):
    """The source entry with id ``sid``."""
    return next(s for s in snapshot["sources"] if s["id"] == sid)


# 0.3 provenance of the demo, all values fictitious. Collection ends before the 8:00 cutoff
# and every source is published before it, so DEMO_V3 validates without any warning.
_V03_COLLECTION = {
    "started_at": "2026-11-16T07:30:00+01:00",
    "ended_at": "2026-11-16T07:58:00+01:00",
    "pages_opened": 12,
    "budget_pages": 60,
    "log": [
        {"url": "https://example.org/quotes", "at": "2026-11-16T07:45:00+01:00", "status": "ok"},
        {"url": "https://example.org/paywalled", "at": "2026-11-16T07:50:00+01:00", "status": "paywall",
         "note": "EXEMPLE FICTIF : article réservé aux abonnés"},
    ],
}
# The demo sources all live on example.org: the three that serve as evidence declare their origin,
# otherwise one shared host would make them a single origin (see provenance.independent_origins).
_V03_SOURCES = {
    "DEMO-OFF": {"origin": "Banque centrale fictive",
                 "published_at": "2026-11-13T23:00:00+01:00", "published_precision": "exact",
                 "retrieved_at": "2026-11-16T07:35:00+01:00", "read_mode": "verbatim"},
    "DEMO-PRESS": {"origin": "Agence fictive",
                   "published_at": "2026-11-16T07:32:00+01:00", "published_precision": "exact",
                   "retrieved_at": "2026-11-16T07:40:00+01:00", "read_mode": "verbatim"},
    "DEMO-AGG": {"origin": "Agrégateur fictif",
                 "published_at": "2026-11-16T07:31:00+01:00", "published_precision": "exact",
                 "retrieved_at": "2026-11-16T07:45:00+01:00", "read_mode": "browser"},
    "DEMO-CAL": {"published_precision": "unknown",
                 "retrieved_at": "2026-11-16T07:50:00+01:00", "read_mode": "verbatim"},
    "DEMO": {"kind": "press", "published_at": "2026-11-13T00:00:00+01:00", "published_precision": "date",
             "retrieved_at": "2026-11-16T07:55:00+01:00", "read_mode": "verbatim"},
}
_SINGLE = {"status": "single_source", "checks": [], "discrepancy": None}
_CONFIRMED = {"status": "confirmed", "checks": [], "discrepancy": None}
_V03_MARKETS = {
    "S&P 500": {"data_type": "close", "asof_precision": "convention", "change_origin": "published",
                "verification": _SINGLE,
                "changes": {"1w": {"value": 1.9, "unit": "%", "origin": "published", "source_id": "DEMO-PRESS"}},
                "extract": "EXEMPLE FICTIF : le S&P 500 termine à 1 000,00 points (+0,65 %)"},
    "Nasdaq 100": {"data_type": "close", "asof_precision": "convention", "change_origin": "published",
                   "verification": _SINGLE, "extract": "EXEMPLE FICTIF : Nasdaq 100 à 1 005,00 points"},
    "CAC 40": {"data_type": "close", "asof_precision": "convention", "change_origin": "published",
               "verification": _SINGLE, "extract": "EXEMPLE FICTIF : CAC 40 clôture 1 010,00"},
    "Euro Stoxx 50": {"data_type": "close", "asof_precision": "convention", "change_origin": "published",
                      "verification": _SINGLE, "extract": "EXEMPLE FICTIF : Euro Stoxx 50 à 1 015,00"},
    "UST 2Y": {"data_type": "yield_curve", "asof_precision": "convention", "change_origin": "published",
               "verification": _CONFIRMED, "extract": "EXEMPLE FICTIF : 2 ans 3,00 %"},
    "UST 10Y": {"data_type": "yield_curve", "asof_precision": "convention", "change_origin": "published",
                "verification": _CONFIRMED, "extract": "EXEMPLE FICTIF : 10 ans 3,20 %"},
    "Bund 2Y": {"data_type": "yield_curve", "asof_precision": "convention", "change_origin": "published",
                "verification": _CONFIRMED, "extract": "EXEMPLE FICTIF : Bund 2 ans 2,00 %"},
    "Bund 10Y": {"data_type": "yield_curve", "asof_precision": "convention", "change_origin": "published",
                 "verification": _CONFIRMED, "extract": "EXEMPLE FICTIF : Bund 10 ans 2,20 %"},
    # Monday-morning spot quote (EUR/USD must be fresh within 30 h), confirmed by a second, independent origin.
    "EUR/USD": {"status": "intraday", "status_label": None, "asof": "2026-11-16T07:30:00+01:00",
                "source_id": "DEMO-AGG", "data_type": "spot", "asof_precision": "exact",
                "change_origin": "published", "extract": "EXEMPLE FICTIF : EUR/USD 1,1000 à 7h30",
                "verification": {"status": "confirmed", "discrepancy": None, "checks": [
                    {"source_id": "DEMO-PRESS", "value": 1.1001, "asof": "2026-11-16T07:30:00+01:00",
                     "agrees": True, "note": "EXEMPLE FICTIF : même heure"}]}},
    "Gold": {"data_type": "spot", "asof_precision": "estimated",
             "extract": "EXEMPLE FICTIF : once d'or à 2 000,00 $",
             "verification": {"status": "single_source", "discrepancy": None, "checks": [
                 {"source_id": "DEMO-PRESS", "value": 2010, "asof": "2026-11-16T07:30:00+01:00",
                  "agrees": False, "note": "EXEMPLE FICTIF : valeur du matin, autre heure"}]}},
    "Brent": {"data_type": "settlement", "contract": {"month": "2027-01", "exchange": "ICE"},
              "asof_precision": "convention", "change_origin": "published", "verification": _SINGLE,
              "extract": "EXAMPLE ONLY: Brent futures settled at $80.00 a barrel"},
}


def to_v03(snapshot):
    """Return a 0.3 copy of the 0.2 demo: edition collection, source and market provenance."""
    new = copy.deepcopy(snapshot)
    new["schema_version"] = "0.3"
    new["edition"]["collection"] = copy.deepcopy(_V03_COLLECTION)
    for item in new["sources"]:
        item.update(copy.deepcopy(_V03_SOURCES.get(item["id"], {})))
    for item in new["markets"]:
        item.update(copy.deepcopy(_V03_MARKETS.get(item["instrument"], {})))
    return new


DEMO_V3 = to_v03(DEMO)

# Complete 0.3 demo: every block of ARCHITECTURE_CIBLE §2, entirely fictitious. Its only validation
# warning is the research ending after the 8:00 cutoff (see tests/test_demo_v3.py).
DEMO_V3_FULL = json.loads((Path(__file__).parent.parent / "examples/demo_snapshot_v3.json").read_text(encoding="utf-8"))

# Fictitious automated editions: 0.4 degraded (no licence, no AI) and 0.5 complete (AI blocks, categories).
DEMO_V4 = json.loads((Path(__file__).parent.parent / "examples/demo_snapshot_v4_degraded.json").read_text(encoding="utf-8"))
DEMO_V5 = json.loads((Path(__file__).parent.parent / "examples/demo_snapshot_v5.json").read_text(encoding="utf-8"))
# Fictitious complete 0.6 edition: AI blocks and the computed ``quant`` block, in the shapes of the engine.
DEMO_V6 = json.loads((Path(__file__).parent.parent / "examples/demo_snapshot_v6.json").read_text(encoding="utf-8"))
AI_BLOCKS = ("summary", "macro", "diagnostic", "key_event", "risks", "cross_asset", "cross_signal", "sectors",
             "opportunities", "watchlist")
AI_RELEASE_FIELDS = ("why_it_matters", "higher_means", "priced_in", "reaction", "interpretation")


def data_only(snapshot=None):
    """The 0.6 demo without any AI text: what a run without a session publishes (degraded, data and calculations)."""
    new = copy.deepcopy(DEMO_V6 if snapshot is None else snapshot)
    for block in AI_BLOCKS:
        new.pop(block, None)
    for item in new["releases"]:
        for field in AI_RELEASE_FIELDS:
            item.pop(field, None)
    for item in new["headlines"]:
        item.pop("category", None)
    block = new["edition"]["production"]
    block.update(mode="degraded", missing=[{"block": name, "reason": "ai_disabled"} for name in AI_BLOCKS])
    block["ai"] = None
    for stage in block["stages"]:
        if stage["name"] in ("extract", "write"):
            stage.update(status="skipped", started_at=None, ended_at=None, note="EXEMPLE FICTIF : IA désactivée.")
    return new


def production(snapshot):
    """The ``edition.production`` block of a 0.4 or 0.5 snapshot."""
    return snapshot["edition"]["production"]


def to_v04(snapshot):
    """Return a 0.4 copy of a 0.3 snapshot, produced by the assistant (no ``production`` block)."""
    new = copy.deepcopy(snapshot)
    new["schema_version"] = "0.4"
    return new


def failed_edition():
    """A fictitious failed edition: the data validation stopped, nothing but the edition is left."""
    edition = copy.deepcopy(DEMO_V4["edition"])
    edition["production"].update(mode="failed", missing=[], stages=[
        {"name": "collect", "status": "ok", "started_at": "2026-12-03T08:00:04+01:00",
         "ended_at": "2026-12-03T08:06:30+01:00", "note": None},
        {"name": "normalize", "status": "ok", "started_at": None, "ended_at": None, "note": None},
        {"name": "validate_data", "status": "failed", "started_at": None, "ended_at": None,
         "note": "EXEMPLE FICTIF : UST 10Y : observation après cutoff"}])
    return {"schema_version": "0.4", "edition": edition, "synthetic": True}
