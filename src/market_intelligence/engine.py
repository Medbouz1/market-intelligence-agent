"""Deterministic validation, portfolio exposure and analytics. No network, no files, no orders.

Two reports share the same code: ``data_report`` (stage ⑤ of the pipeline, data blocks only, before
the writing) and ``build_report`` (final report, written blocks included).
"""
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
    try:
        dt.astimezone(PARIS)                    # a time of year 1 or 9999 may have none
    except OverflowError as exc:
        raise ValueError("Horodatage hors limites : " + str(value)) from exc
    return dt


SCHEMA_VERSIONS = ("0.1", "0.2", "0.3", "0.4", "0.5", "0.6")      # each one is a superset of the previous one
VALIDATION_STAGES = ("full", "data")
V02_KEYS = ("diagnostic", "key_event", "watchlist", "morning", "agenda", "cross_signal")
V02_MARKET_KEYS = ("change_value", "change_unit", "change_abs", "change_abs_unit", "status_label")
V03_KEYS = ("markets_ext", "releases", "sectors", "opportunities", "cross_asset", "resolutions", "fx_rates")
V03_DICT_KEYS = ("opportunities", "cross_asset")     # carried as {} when absent; the others as []
ANALYTICS_KEYS = ("alignment", "derived", "regime", "comovements", "coverage", "releases", "scenarios",
                  "sectors", "opportunities", "technicals", "exposures", "scenario_links", "learning")
DATA_ANALYTICS_KEYS = tuple(key for key in ANALYTICS_KEYS
                            if key not in ("scenarios", "sectors", "opportunities", "scenario_links"))
REPORT_KEYS = ("schema_version", "edition", "synthetic", "sources", "summary", "markets", "macro", "risks", "events",
               "portfolio", "quality_warnings", "diagnostic", "key_event", "cross_signal", "morning", "watchlist",
               "agenda", "research_only", "orders_enabled") + V03_KEYS + ("provenance", "analytics")
REQUIRED_KEYS = ("edition", "synthetic", "sources", "summary", "markets",
                 "macro", "risks", "events", "portfolio")


def at_least(version, minimum):
    """True when a known schema version is ``minimum`` or later."""
    return version in SCHEMA_VERSIONS and SCHEMA_VERSIONS.index(version) >= SCHEMA_VERSIONS.index(minimum)


def config_for(version, cfg=None):
    """Configuration of an edition (default ``config.get_config()``): from 0.4 on, the instruments of
    ``[instruments.extended_v4]`` join the extended universe; before, the configuration as it is."""
    from .config import get_config              # imported here: both import this module
    cfg = get_config() if cfg is None else cfg
    if not at_least(version, "0.4"):
        return cfg
    from .normalize_base import edition_config
    return edition_config(cfg)


def _check_v03_blocks(data, version):
    """Before 0.3, no 0.3 block: none of them would be validated."""
    if at_least(version, "0.3"):
        return
    if any(k in data for k in V03_KEYS):
        raise ValueError('Blocs 0.3 présents : schema_version "0.3" obligatoire')
    if any(isinstance(r, dict) and "scenarios" in r for r in data.get("risks") or []):
        raise ValueError('Blocs 0.3 présents (risks[].scenarios) : schema_version "0.3" obligatoire')


def _reduced(data, cfg, stage):
    """(snapshot the 0.1 to 0.3 rules read, blocks it may lack): the written blocks are left out at stage
    « data »; in a 0.4 edition, a block may be absent once ``production.missing`` names it."""
    from . import schema_v4                     # imported here: schema_v4 imports this module
    if at_least(data.get("schema_version"), "0.4") and isinstance(data.get("edition"), dict):
        schema_v4.check_structure(data, cfg, stage)
    if stage == "data":
        return schema_v4.data_only(data), frozenset(schema_v4.WRITTEN_BLOCKS)
    return schema_v4.filled(data), schema_v4.relaxed_blocks(data)


def _check_counts(data, relaxed):
    """Three risks and three events; fewer only when ``production.missing`` names the block (0.4)."""
    for block in ("risks", "events"):
        count = len(data[block])
        if count != 3 and not (block in relaxed and count < 3):
            raise ValueError("Trois risques et trois événements obligatoires")


def validate(data, cfg=None, stage="full"):
    """Check the snapshot; ``cfg`` (0.3 and later) defaults to ``config.get_config()``.

    ``stage="data"`` (0.3 and later) checks the data blocks only and ignores the written ones
    (stage ④ of the pipeline). A failed edition (0.4) is only checked for what its diagnosis prints."""
    version = data.get("schema_version", "0.1")
    if version not in SCHEMA_VERSIONS:
        raise ValueError("schema_version inconnu : " + repr(version))
    if stage not in VALIDATION_STAGES:
        raise ValueError("Étape de validation inconnue : " + repr(stage))
    if stage == "data" and not at_least(version, "0.3"):
        raise ValueError("Validation des données seules : schéma 0.3 minimum")
    _check_v03_blocks(data, version)
    if "schema_version" not in data and (
            any(k in data for k in V02_KEYS)
            or any(k in m for m in data.get("markets", []) for k in V02_MARKET_KEYS)):
        raise ValueError('Blocs 0.2 présents : schema_version "0.2" obligatoire')
    if at_least(version, "0.4") and stage == "full":
        from .schema_v4 import check_failed, is_failed      # imported here: schema_v4 imports this module
        if is_failed(data):
            check_failed(data)
            return []
    whole, cfg = data, config_for(version, cfg) if at_least(version, "0.4") else cfg
    data, relaxed = _reduced(data, cfg, stage)
    for key in REQUIRED_KEYS:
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
        if hours > 72 and not at_least(version, "0.3"):     # 0.3: per-instrument freshness in provenance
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
    _check_counts(data, relaxed)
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
    if at_least(version, "0.2"):
        from .schema_v2 import validate_v2  # imported here: schema_v2 imports this module
        warnings += validate_v2(data, sources, cutoff, relaxed)
    if at_least(version, "0.3"):
        from .schema_v3 import validate_v3  # imported here: schema_v3 imports this module
        citing = data | {"events": whole.get("events")} if stage == "data" else None    # the calendar still cites
        warnings += validate_v3(data, sources, cutoff, cfg, citing)
    if at_least(version, "0.4"):
        from .schema_v4 import validate_v4  # imported here: schema_v4 imports this module
        warnings += validate_v4(data, sources, cutoff, cfg, stage)
        from .schema_v6 import refuse_before_06, validate_v6        # imported here: schema_v6 imports this module
        refuse_before_06(data)
        warnings += validate_v6(data, sources, cutoff, stage) if at_least(version, "0.6") else []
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
    strict = at_least(data["schema_version"], "0.4")     # 0.4: undetermined without an expected instrument
    return {"alignment": time_alignment(list(markets.values())),
            "derived": crossasset.derived(markets, cfg), "regime": crossasset.regime(markets, cfg, strict),
            "comovements": crossasset.comovements(markets, cfg, history=history or None, cutoff=cutoff,
                                                  strict=strict),
            "coverage": crossasset.coverage(data, cfg)}


def _exposures(data, cfg, cutoff):
    """Exposures of a verified statement; None when the portfolio is inaccessible."""
    p = data["portfolio"]
    if p.get("status") != "verified":
        return None
    from .portfolio_intel import exposures      # imported here: it imports this module
    sources = {item["id"]: item for item in data["sources"]}
    return exposures(p, data.get("fx_rates"), cutoff=cutoff, sources=sources, cfg=cfg)


def _data_analytics(data, cfg, history, ledger):
    """Computed blocks that rest on the data alone (stage ⑤), in DATA_ANALYTICS_KEYS order. ``history``:
    {code: rows of history.load}; ``ledger``: the evaluation block computed by the CLI, carried as is."""
    from .crossasset import all_markets         # imported here: they import this module
    from .macro import release_rows
    cutoff, markets = parse_time(data["edition"]["asof"]), all_markets(data)
    blocks = _cross_asset(data, markets, cfg, history, cutoff) | {
        "releases": release_rows(data.get("releases")), "technicals": _technicals(markets, history, cfg, cutoff),
        "exposures": _exposures(data, cfg, cutoff), "learning": ledger}
    return {key: blocks[key] for key in DATA_ANALYTICS_KEYS}


def _written_analytics(data, cfg):
    """Computed blocks of the written ones (stage ⑦): scenarios, sectors, hypotheses, scenario links."""
    from . import scenarios, sectors            # imported here: they import this module
    from .portfolio_intel import scenario_links
    p = data["portfolio"]
    return {"scenarios": [scenarios.scenario_view(risk, data["schema_version"]) for risk in data["risks"]],
            "sectors": sectors.sectors_view(data), "opportunities": sectors.opportunities_view(data, cfg),
            "scenario_links": scenario_links(p, data["risks"]) if p.get("status") == "verified" else None}


def _analytics(data, cfg, history, ledger):
    """Computed blocks of a validated snapshot (0.3 and later), in ANALYTICS_KEYS order."""
    blocks = _data_analytics(data, cfg, history, ledger) | _written_analytics(data, cfg)
    return {key: blocks[key] for key in ANALYTICS_KEYS}


def _data_blocks(data, warnings, cfg):
    """Report keys read from the data blocks, shared by the two reports."""
    p = portfolio_analysis(data["portfolio"])
    current = at_least(data.get("schema_version"), "0.3")
    return {"schema_version": data.get("schema_version", "0.1"), "edition": data["edition"],
            "synthetic": data["synthetic"], "sources": data["sources"], "markets": data["markets"],
            "events": data.get("events") or [], "agenda": data.get("agenda") or [], "portfolio": p,
            "quality_warnings": warnings + p.get("warnings", []),
            "provenance": _provenance(data, cfg) if current else {},
            "research_only": True, "orders_enabled": False}


def _later_blocks(data):
    """The 0.4 (``headlines``: a rumour is never published) and 0.6 (``quant``) blocks. No key before them."""
    version = data.get("schema_version")
    if not at_least(version, "0.4"):
        return {}
    from .schema_v4 import published            # imported here: schema_v4 imports this module
    quant = {"quant": data.get("quant") or {}} if at_least(version, "0.6") else {}
    return {"headlines": published(data.get("headlines"))} | quant


def data_report(snapshot, cfg=None, history=None, ledger=None):
    """Report of the data alone (stage ⑤, 0.3 and later): validated data blocks, provenance and their
    analytics (DATA_ANALYTICS_KEYS); no written block is read nor carried. Pure, like ``build_report``."""
    cfg = config_for(snapshot.get("schema_version"), cfg)
    warnings = validate(snapshot, cfg, stage="data")
    blocks = {key: snapshot.get(key) or [] for key in ("markets_ext", "releases", "fx_rates")}
    return (_data_blocks(snapshot, warnings, cfg) | blocks | _later_blocks(snapshot)
            | {"analytics": _data_analytics(snapshot, cfg, history, ledger)})


def _claims(data, block):
    """Claims of a block; from 0.5 on, without the rumours (kept in the journal, never published)."""
    if not at_least(data.get("schema_version"), "0.5"):
        return data[block]
    from .schema_v4 import published            # imported here: schema_v4 imports this module
    return published(data[block])


def _failure_report(data):
    """Report of a failed edition (0.4): its edition block only, nothing of the rejected data."""
    empty = {key: {} if key in V03_DICT_KEYS else [] for key in REPORT_KEYS + ("headlines",)}
    empty |= {"quant": {}} if at_least(data["schema_version"], "0.6") else {}
    return empty | {"schema_version": data["schema_version"], "edition": data["edition"],
                    "synthetic": data["synthetic"], "portfolio": portfolio_analysis({"status": "inaccessible"}),
                    "diagnostic": None, "key_event": None, "cross_signal": None, "provenance": {},
                    "analytics": None, "research_only": True, "orders_enabled": False}


def build_report(data, cfg=None, history=None, ledger=None):
    """Validated report; 0.3 blocks are carried (empty when absent), provenance and analytics computed
    from 0.3 on (``analytics`` is None before 0.3). A degraded 0.4 edition carries empty written blocks;
    a failed one carries its edition block only. Pure: ``history`` ({code: history rows}) and ``ledger``
    (due, score, hypotheses) are read from the arguments, never from files."""
    from .schema_v4 import is_failed            # imported here: schema_v4 imports this module
    cfg = config_for(data.get("schema_version"), cfg)
    warnings = validate(data, cfg)
    if is_failed(data):
        return _failure_report(data)
    data = data | {block: data.get(block) or [] for block in ("summary", "macro", "risks", "events")}
    v03 = {key: data.get(key) or ({} if key in V03_DICT_KEYS else []) for key in V03_KEYS}
    current = at_least(data.get("schema_version"), "0.3")
    v03["analytics"] = _analytics(data, cfg, history, ledger) if current else None
    blocks = _data_blocks(data, warnings, cfg) | {
        "summary": _claims(data, "summary"), "macro": _claims(data, "macro"), "risks": data["risks"],
        "diagnostic": data.get("diagnostic"), "key_event": data.get("key_event"),
        "cross_signal": data.get("cross_signal"),
        "morning": data.get("morning") or [], "watchlist": data.get("watchlist") or [],
    } | v03
    return {key: blocks[key] for key in REPORT_KEYS} | _later_blocks(data)
