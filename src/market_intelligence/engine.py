"""Deterministic validation, portfolio exposure and 0.3 analytics. No network, no files, no orders."""
from __future__ import annotations
from datetime import datetime, timedelta
from urllib.parse import urlparse

from .fmt import PARIS

MARKETS = (
    "S&P 500", "Nasdaq 100", "CAC 40", "Euro Stoxx 50",
    "UST 2Y", "UST 10Y", "Bund 2Y", "Bund 10Y",
    "EUR/USD", "Gold", "Brent", "WTI",
)
STATES = {"close", "intraday", "fixing", "reference", "delayed", "unavailable"}
KINDS = {"fact", "interpretation", "hypothesis"}


def parse_time(value):
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError) as exc:
        raise ValueError("Horodatage ISO 8601 invalide : " + str(value)) from exc
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("Fuseau horaire absent : " + str(value))
    return dt


SCHEMA_VERSIONS = ("0.1", "0.2", "0.3")
V02_KEYS = ("diagnostic", "key_event", "watchlist", "morning", "agenda", "cross_signal")
V02_MARKET_KEYS = ("change_value", "change_unit", "change_abs", "change_abs_unit", "status_label")
V03_KEYS = ("markets_ext", "releases", "sectors", "opportunities", "cross_asset", "resolutions", "fx_rates")
V03_DICT_KEYS = ("opportunities", "cross_asset")     # carried as {} when absent; the others as []
ANALYTICS_KEYS = ("alignment", "derived", "regime", "comovements", "coverage", "releases", "scenarios",
                  "sectors", "opportunities", "technicals", "exposures", "scenario_links", "learning")


def _check_v03_blocks(data, version):
    """Before 0.3, no 0.3 block: none of them would be validated."""
    if version == "0.3":
        return
    if any(k in data for k in V03_KEYS):
        raise ValueError('Blocs 0.3 présents : schema_version "0.3" obligatoire')
    if any(isinstance(r, dict) and "scenarios" in r for r in data.get("risks") or []):
        raise ValueError('Blocs 0.3 présents (risks[].scenarios) : schema_version "0.3" obligatoire')


def validate(data, cfg=None):
    """Check the snapshot; ``cfg`` (0.3 only) defaults to ``config.get_config()``."""
    version = data.get("schema_version", "0.1")
    if version not in SCHEMA_VERSIONS:
        raise ValueError("schema_version inconnu : " + repr(version))
    _check_v03_blocks(data, version)
    if "schema_version" not in data and (
            any(k in data for k in V02_KEYS)
            or any(k in m for m in data.get("markets", []) for k in V02_MARKET_KEYS)):
        raise ValueError('Blocs 0.2 présents : schema_version "0.2" obligatoire')
    required = ("edition", "synthetic", "sources", "summary", "markets",
                "macro", "risks", "events", "portfolio")
    for key in required:
        if key not in data:
            raise ValueError("Champ manquant : " + key)
    if not isinstance(data["synthetic"], bool):
        raise ValueError("synthetic doit être un booléen")
    edition = data["edition"]
    cutoff = parse_time(edition["asof"])
    if edition.get("timezone") != "Europe/Paris":
        raise ValueError("Fuseau de référence Europe/Paris obligatoire")
    sources = {}
    for item in data["sources"]:
        sid, url = item["id"], item["url"]
        if sid in sources:
            raise ValueError("Source en double : " + sid)
        u = urlparse(url)
        if u.scheme != "https" or not u.netloc:
            raise ValueError("Source HTTPS obligatoire : " + sid)
        sources[sid] = item
    warnings = []
    seen = set()
    for item in data["markets"]:
        symbol = item["instrument"]
        if symbol in seen:
            raise ValueError("Instrument en double : " + symbol)
        seen.add(symbol)
        state = item.get("status")
        if state not in STATES:
            raise ValueError("Statut invalide : " + symbol)
        value = item.get("value")
        if value is None:
            if state != "unavailable" or item.get("change") is not None:
                raise ValueError("Valeur manquante mal marquée : " + symbol)
            continue
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise ValueError("Cotation non numérique : " + symbol)
        if state == "unavailable":
            raise ValueError("Valeur avec statut unavailable : " + symbol)
        if item.get("source_id") not in sources or not item.get("asof"):
            raise ValueError("Source ou heure absente : " + symbol)
        observed = parse_time(item["asof"])
        if observed > cutoff:
            raise ValueError("Observation après cutoff : " + symbol)
        hours = (cutoff - observed).total_seconds() / 3600
        if hours > 72 and version != "0.3":         # 0.3: per-instrument freshness in provenance
            warnings.append(symbol + " : cotation ancienne (" + str(round(hours)) + " h)")
        if state == "delayed" and item.get("delay_minutes") is None:
            warnings.append(symbol + " : délai inconnu")
    if set(MARKETS) - seen:
        raise ValueError("Instruments non renseignés : " + str(sorted(set(MARKETS) - seen)))
    for field in ("summary", "macro"):
        for item in data[field]:
            if item.get("kind") not in KINDS:
                raise ValueError("Nature fact/interpretation/hypothesis invalide")
            ids = item.get("source_ids", [])
            if any(ref not in sources for ref in ids):
                raise ValueError("Affirmation avec source inconnue")
            if item["kind"] != "hypothesis" and not ids:
                raise ValueError("Fait ou interprétation sans source")
            if not item.get("text"):
                raise ValueError("Affirmation vide")
    if len(data["risks"]) != 3 or len(data["events"]) != 3:
        raise ValueError("Trois risques et trois événements obligatoires")
    for item in data["events"]:
        ids = item.get("source_ids", [])
        if any(ref not in sources for ref in ids):
            raise ValueError("Événement avec source inconnue")
        if item.get("verified"):
            if not ids or not item.get("asof"):
                raise ValueError("Événement vérifié sans source/heure")
            parse_time(item["asof"])
    p = data["portfolio"]
    if p["status"] == "inaccessible":
        if p.get("positions") or p.get("nav") is not None:
            raise ValueError("IBKR inaccessible : NAV/positions interdites")
    elif p["status"] == "verified":
        if not p.get("nav") or float(p["nav"]) <= 0 or not p.get("asof"):
            raise ValueError("Portefeuille vérifié : NAV/heure obligatoires")
        if parse_time(p["asof"]) > cutoff:
            raise ValueError("IBKR observé après cutoff")
        for item in p.get("positions", []):
            if any(k not in item for k in ("ticker", "quantity", "market_value", "currency")):
                raise ValueError("Position incomplète")
    else:
        raise ValueError("Statut IBKR inconnu")
    if version in ("0.2", "0.3"):
        from .schema_v2 import validate_v2  # imported here: schema_v2 imports this module
        warnings += validate_v2(data, sources, cutoff)
    if version == "0.3":
        from .schema_v3 import validate_v3  # imported here: schema_v3 imports this module
        warnings += validate_v3(data, sources, cutoff, cfg)
    return warnings


def portfolio_analysis(p):
    if p["status"] == "inaccessible":
        return {"status": "inaccessible",
                "message": "Portefeuille IBKR non accessible pour cette édition"}
    nav = float(p["nav"])
    positions, sectors, currencies = [], {}, {}
    total = 0
    for item in p.get("positions", []):
        mv = float(item["market_value"])
        total += mv
        enriched = dict(item)
        enriched["weight_pct"] = round(100 * mv / nav, 4)
        positions.append(enriched)
        sector = item.get("sector") or "Non ventilé / ETF"
        sectors[sector] = sectors.get(sector, 0) + mv
        currency = item["currency"]
        currencies[currency] = currencies.get(currency, 0) + mv
    cash = float(p.get("cash", 0))
    difference = round(nav - cash - total, 2)
    warnings = []
    if abs(difference) > max(1.0, nav / 1000):
        warnings.append("Ecart NAV / positions + cash : " + str(difference))
    if p.get("realtime") is None:
        warnings.append("IBKR : temps réel ou différé non déterminé")
    return {
        "status": "verified", "nav": nav, "cash": cash, "asof": p["asof"],
        "base_currency": p.get("base_currency", "USD"),
        "realtime": p.get("realtime"), "positions": positions,
        "cash_weight_pct": round(100 * cash / nav, 4),
        "sector_weights_pct": {k: round(v * 100 / nav, 4) for k,v in sectors.items()},
        "currency_weights_pct": {k: round(v * 100 / nav, 4) for k,v in currencies.items()},
        "reconciliation_difference": difference, "warnings": warnings,
    }


def _provenance(data, cfg):
    """{code: confidence, data class, origins} for each valued market of markets and markets_ext."""
    from .config import get_config          # imported here: provenance imports this module
    from .provenance import describe
    cfg = get_config() if cfg is None else cfg
    sources = {item["id"]: item for item in data["sources"]}
    return {item["instrument"]: describe(item, sources, cfg)
            for item in data["markets"] + (data.get("markets_ext") or [])
            if item.get("value") is not None}


def _history_day(item, cutoff):
    """Last history date known at the cutoff for an instrument (point in time, as in the co-movements):
    a close dated on the cutoff day (Paris) is published after it, and the technicals never run past
    the edition's own observation of the instrument."""
    day = cutoff.astimezone(PARIS).date() - timedelta(days=1)
    if item is not None and item.get("value") is not None and item.get("asof"):
        day = min(day, parse_time(item["asof"]).date())        # date in the offset as written (history rows)
    return day.isoformat()


def _technicals(markets, history, cfg, cutoff):
    """{code: technical summary} of each configured instrument with history rows known at the cutoff."""
    from . import history as hist, technicals     # imported here: history imports this module
    from .config import instrument_spec
    out = {}
    for code, rows in (history or {}).items():
        spec = instrument_spec(code, cfg)
        if not rows or spec is None or spec.get("kind") not in technicals.KINDS:
            continue
        day = _history_day(markets.get(code), cutoff)
        known = hist.since_break(hist.until(rows, day))
        if known:
            out[code] = technicals.technical_summary(known, spec["kind"], cfg, until=day)
    return out


def _cross_asset(data, markets, cfg, history, cutoff):
    from . import crossasset                    # imported here: crossasset imports this module
    from .provenance import time_alignment
    return {"alignment": time_alignment(list(markets.values())),
            "derived": crossasset.derived(markets, cfg), "regime": crossasset.regime(markets, cfg),
            "comovements": crossasset.comovements(markets, cfg, history=history or None, cutoff=cutoff),
            "coverage": crossasset.coverage(data, cfg)}


def _written_blocks(data, cfg):
    from . import macro, scenarios, sectors     # imported here: they import this module
    return {"releases": macro.release_rows(data.get("releases")),
            "scenarios": [scenarios.scenario_view(risk, data["schema_version"]) for risk in data["risks"]],
            "sectors": sectors.sectors_view(data), "opportunities": sectors.opportunities_view(data, cfg)}


def _portfolio_blocks(data, cfg, cutoff):
    """Exposures and scenario links of a verified statement; None when the portfolio is inaccessible."""
    p = data["portfolio"]
    if p.get("status") != "verified":
        return {"exposures": None, "scenario_links": None}
    from .portfolio_intel import exposures, scenario_links    # imported here: it imports this module
    sources = {item["id"]: item for item in data["sources"]}
    return {"exposures": exposures(p, data.get("fx_rates"), cutoff=cutoff, sources=sources, cfg=cfg),
            "scenario_links": scenario_links(p, data["risks"])}


def _analytics(data, cfg, history, ledger):
    """Computed blocks of a validated 0.3 snapshot, in ANALYTICS_KEYS order. ``history``: {code: rows of
    history.load}; ``ledger``: the evaluation block computed by the CLI, carried as is."""
    from .config import get_config
    from .crossasset import all_markets
    cfg = get_config() if cfg is None else cfg
    cutoff = parse_time(data["edition"]["asof"])
    markets = all_markets(data)
    return (_cross_asset(data, markets, cfg, history, cutoff) | _written_blocks(data, cfg)
            | {"technicals": _technicals(markets, history, cfg, cutoff)}
            | _portfolio_blocks(data, cfg, cutoff) | {"learning": ledger})


def build_report(data, cfg=None, history=None, ledger=None):
    """Validated report; 0.3 blocks are carried (empty when absent), provenance and analytics computed
    for 0.3 (``analytics`` is None before 0.3). Pure: ``history`` ({code: history rows}) and ``ledger``
    (due, score, hypotheses) are read from the arguments, never from files."""
    warnings = validate(data, cfg)
    p = portfolio_analysis(data["portfolio"])
    v03 = {key: data.get(key) or ({} if key in V03_DICT_KEYS else []) for key in V03_KEYS}
    current = data.get("schema_version") == "0.3"
    v03["provenance"] = _provenance(data, cfg) if current else {}
    v03["analytics"] = _analytics(data, cfg, history, ledger) if current else None
    return {
        "schema_version": data.get("schema_version", "0.1"),
        "edition": data["edition"], "synthetic": data["synthetic"],
        "sources": data["sources"], "summary": data["summary"],
        "markets": data["markets"], "macro": data["macro"],
        "risks": data["risks"], "events": data["events"],
        "portfolio": p, "quality_warnings": warnings + p.get("warnings", []),
        "diagnostic": data.get("diagnostic"), "key_event": data.get("key_event"),
        "cross_signal": data.get("cross_signal"),
        "morning": data.get("morning") or [], "watchlist": data.get("watchlist") or [],
        "agenda": data.get("agenda") or [],
        "research_only": True, "orders_enabled": False,
    } | v03
