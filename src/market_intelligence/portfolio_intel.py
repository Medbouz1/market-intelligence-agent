"""Portfolio intelligence (schema 0.3): statement checks, currency conversion, exposures, scenario links.

Pure functions. Only a dated statement supplied by the user is analysed: no IBKR connection,
no order, no advice. Amounts in different currencies are never added without a sourced rate,
and a rate is used only once checked (pair, positive rate, source, observation time, single quote).
A blocking problem raises ``ValueError`` with a French message; quality warnings are returned
as lists of strings.
"""
from __future__ import annotations

import math
import re
import unicodedata
from datetime import timedelta

from .config import get_config
from .engine import parse_time
from .fmt import number

# The four registers of part 5: the last one is a fixed statement, never filled in.
REGISTERS = ("Analyse de marché", "Analyse de portefeuille", "Hypothèse de marché", "Recommandation : aucune")
LINK_FIELDS = ("ticker", "sector", "asset_class", "currency")
UNKNOWN = "Non renseigné"
TOP_LINES = 5

# Asset-class wording, read on the label without case, accents or extra spaces (whole words).
_BOND = re.compile(r"\b(?:oblig\w*|bonds?|treasur\w*|gilts?|fixed income|revenus? fixes?)\b")
_NON_BOND = re.compile(r"\b(?:actions?|equit\w*|stocks?|shares?|liquidites?|cash|monetaires?|money market"
                       r"|matieres? premieres?|commodit\w*|immobili\w*|real estate|reits?|crypto\w*|or|gold"
                       r"|metaux precieux|devises?|forex)\b")
_CURRENCY = re.compile(r"[A-Z]{3}")
_PAIR = re.compile(r"([A-Z]{3})([A-Z]{3})")
_BASE_REQUIRED = "Portefeuille vérifié : devise de base (base_currency) obligatoire, code ISO à trois lettres majuscules"


def _text(value):
    return isinstance(value, str) and value.strip() != ""


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _currency(value):
    return isinstance(value, str) and _CURRENCY.fullmatch(value) is not None


def _key(text):
    """Label compared without case, accents or extra spaces."""
    text = unicodedata.normalize("NFKD", text)
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).casefold().split())


def _ticker(item):
    """Ticker of a checked position (non-empty text)."""
    return item["ticker"].strip()


# --- conversion ----------------------------------------------------------------------

def _duplicate(currencies):
    return ValueError("Taux de change en double : " + "/".join(sorted(currencies))
                      + " (une seule cotation par paire, dans un seul sens)")


def _quote(fx_rates, base, currency):
    """(rate, True if quoted « base+currency ») of the single quote of the pair, or None."""
    pairs = (base + currency, currency + base)
    quotes = [entry for entry in fx_rates or [] if isinstance(entry, dict) and entry.get("pair") in pairs]
    if not quotes:
        return None
    if len(quotes) > 1:
        raise _duplicate((base, currency))
    rate = quotes[0].get("rate")
    if not _number(rate) or rate <= 0:
        raise ValueError("Taux de change " + quotes[0]["pair"] + " : taux (rate) strictement positif obligatoire")
    return rate, quotes[0]["pair"] == pairs[0]


def convert(amount, currency, base, fx_rates):
    """``amount`` in ``currency`` expressed in ``base``, or None without a rate.

    A pair « XXXYYY » quotes units of YYY for one XXX: with base EUR, « EURUSD » 1.10 divides
    a dollar amount, « USDEUR » multiplies it. No cross rate is ever derived. Two quotes of the
    same pair (in either direction) or an invalid rate raise ``ValueError``.
    """
    if currency == base:
        return float(amount)
    quote = _quote(fx_rates, base, currency)
    if quote is None:
        return None
    rate, inverse = quote
    return float(amount / rate) if inverse else float(amount * rate)


def _conversion_warning(item, base):
    currency = item["currency"]
    return ("Portefeuille, position " + _ticker(item) + " (" + currency + ") : conversion impossible : "
            "poids non calculés (aucun taux " + base + currency + " ou " + currency + base + " dans fx_rates)")


# --- statement checks ----------------------------------------------------------------

def _max_age_days(cfg):
    value = (cfg.get("portfolio") or {}).get("max_age_days")
    if not _number(value) or value < 0:
        raise ValueError("Configuration invalide : [portfolio] max_age_days doit être un nombre positif ou nul")
    return value


def _age_excess(observed, cutoff, cfg):
    """« (x jours, maximum y) » when ``observed`` is older than [portfolio] max_age_days, else None."""
    limit = _max_age_days(cfg)
    age = cutoff - observed
    if age <= timedelta(days=limit):
        return None
    return " (" + number(age.total_seconds() / 86400, 1) + " jours, maximum " + "{:g}".format(limit) + ")"


def _check_age(p, cutoff, cfg):
    """The statement is observed before the cutoff and is at most ``max_age_days`` old."""
    _max_age_days(cfg)
    try:
        observed = parse_time(p.get("asof"))
    except ValueError as exc:
        raise ValueError("Portefeuille : heure du relevé (asof) absente ou invalide") from exc
    if observed > cutoff:
        raise ValueError("Portefeuille : relevé observé après le cutoff")
    excess = _age_excess(observed, cutoff, cfg)
    if excess:
        raise ValueError("Portefeuille : relevé de portefeuille trop ancien" + excess)


def _check_rate_time(entry, where, cutoff, cfg):
    """The rate is dated; with a cutoff, observed before it and at most ``max_age_days`` old."""
    try:
        observed = parse_time(entry.get("asof"))
    except ValueError as exc:
        raise ValueError(where + " : heure du taux (asof) absente ou invalide") from exc
    if cutoff is None:
        return
    if observed > cutoff:
        raise ValueError(where + " : taux observé après le cutoff")
    excess = _age_excess(observed, cutoff, cfg)
    if excess:
        raise ValueError(where + " : taux de change trop ancien" + excess)


def _check_rate(entry, n, sources, cutoff, cfg):
    """One fx_rates entry: pair « EURUSD », positive rate, source, time. Returns the pair's currencies.
    The source id is looked up only when ``sources`` is given, the time rules only with ``cutoff``."""
    where = "Taux de change, entrée " + str(n)
    if not isinstance(entry, dict):
        raise ValueError(where + " : objet attendu")
    pair = entry.get("pair")
    match = _PAIR.fullmatch(pair) if isinstance(pair, str) else None
    if match is None or match.group(1) == match.group(2):
        raise ValueError(where + " : paire invalide (six lettres majuscules, par exemple « EURUSD ») : " + repr(pair))
    where += " (" + pair + ")"
    if not _number(entry.get("rate")) or entry["rate"] <= 0:
        raise ValueError(where + " : taux (rate) strictement positif obligatoire")
    sid = entry.get("source_id")
    if not _text(sid) or (sources is not None and sid not in sources):
        raise ValueError(where + " : source absente ou inconnue (source_id)")
    _check_rate_time(entry, where, cutoff, cfg)
    return frozenset(match.groups())


def _check_rates(rates, sources=None, cutoff=None, cfg=None):
    """The checked rates, one quote per pair whatever its direction."""
    if rates is None:
        return []
    if not isinstance(rates, list):
        raise ValueError("Taux de change (fx_rates) : liste attendue")
    seen = set()
    for n, entry in enumerate(rates, 1):
        currencies = _check_rate(entry, n, sources, cutoff, cfg)
        if currencies in seen:
            raise _duplicate(currencies)
        seen.add(currencies)
    return rates


def _check_position(item, n):
    """Text ticker, currency code and numeric value; optional sector, asset_class (text) and duration (≥ 0)."""
    if not isinstance(item, dict):
        raise ValueError("Portefeuille, position " + str(n) + " : objet attendu")
    if not _text(item.get("ticker")):
        raise ValueError("Portefeuille, position " + str(n) + " : ticker obligatoire, texte non vide "
                         "(un code numérique s'écrit entre guillemets, par exemple \"7203\")")
    where = "Portefeuille, position " + _ticker(item)
    if not _currency(item.get("currency")):
        raise ValueError(where + " : devise (currency) en code ISO à trois lettres majuscules obligatoire")
    if not _number(item.get("market_value")):
        raise ValueError(where + " : valeur de marché (market_value) numérique obligatoire")
    for field in ("sector", "asset_class"):
        if item.get(field) is not None and not _text(item[field]):
            raise ValueError(where + " : " + field + " doit être un texte non vide")
    duration = item.get("duration")
    if duration is not None and (not _number(duration) or duration < 0):
        raise ValueError(where + " : duration positive ou nulle attendue")


def _positions(p):
    """The checked positions of a verified statement."""
    positions = p.get("positions") or []
    if not isinstance(positions, list):
        raise ValueError("Portefeuille : liste de positions attendue")
    for n, item in enumerate(positions, 1):
        _check_position(item, n)
    return positions


def _check_statement(p, rates, cutoff=None, sources=None, cfg=None):
    """Blocking rules of a verified statement; returns (checked rates, checked positions).
    Without ``cutoff`` the age and time rules are skipped; source ids are looked up only with ``sources``."""
    if cutoff is not None:
        cfg = get_config() if cfg is None else cfg
        _check_age(p, cutoff, cfg)
    if not _currency(p.get("base_currency")):
        raise ValueError(_BASE_REQUIRED)
    if not _number(p.get("nav")) or p["nav"] <= 0:
        raise ValueError("Portefeuille vérifié : NAV numérique strictement positive obligatoire")
    if p.get("cash") is not None and not _number(p["cash"]):
        raise ValueError("Portefeuille vérifié : liquidités (cash) numériques attendues, en devise de base")
    return _check_rates(rates, sources, cutoff, cfg), _positions(p)


def _check(data, sources, cutoff, cfg):
    p = data["portfolio"]
    if p.get("status") != "verified":
        return []                         # inaccessible: fx_rates are allowed and have no effect
    rates, positions = _check_statement(p, data.get("fx_rates"), cutoff, sources, cfg)
    base = p["base_currency"]
    return [_conversion_warning(item, base) for item in positions
            if convert(1.0, item["currency"], base, rates) is None]


def check_portfolio_v3(data, cutoff, cfg=None):
    """0.3 rules of a verified statement: age, base currency, sourced and recent fx_rates, positions.

    A position in another currency without a rate gives a warning (weights not computed).
    A rate observed after the cutoff or older than ``[portfolio] max_age_days`` is blocking.
    An inaccessible portfolio returns no warning: fx_rates are then allowed and unused.
    ``cutoff`` is the parsed edition time; ``cfg`` defaults to ``config.get_config()``.
    """
    cfg = get_config() if cfg is None else cfg
    sources = {item.get("id"): item for item in data.get("sources", []) if isinstance(item, dict)}
    return _check(data, sources, cutoff, cfg)


def check_portfolio(data, sources, cutoff, cfg):
    """``check_portfolio_v3`` with the ``schema_v3.MODULE_CHECKS`` signature (``sources``: id → source)."""
    return _check(data, sources, cutoff, cfg)


# --- exposures -------------------------------------------------------------------------

def _empty(warning):
    return {"converted": False, "base_currency": None, "nav": None, "by_currency": {}, "by_sector": {},
            "by_asset_class": {}, "top5": [], "hhi": None, "rate_sensitivity": None, "reconciliation": None,
            "unconverted": [], "warnings": [warning]}


def _converted(positions, base, fx_rates):
    """([(position, value in the base currency)] for lines with a rate, [lines without a rate])."""
    converted, unconverted = [], []
    for item in positions:
        value = convert(item["market_value"], item["currency"], base, fx_rates)
        if value is None:
            unconverted.append(item)
        else:
            converted.append((item, value))
    return converted, unconverted


def _totals(weighted, field):
    """{label of ``field``: summed weight}; a missing label counts as « Non renseigné »."""
    totals = {}
    for item, weight in weighted:
        label = item[field] if _text(item.get(field)) else UNKNOWN
        totals[label] = totals.get(label, 0.0) + weight
    return totals


def _lines(weighted):
    """{ticker: summed weight}: lines of the same ticker are one line."""
    totals = {}
    for item, weight in weighted:
        totals[_ticker(item)] = totals.get(_ticker(item), 0.0) + weight
    return totals


def _ranked(totals):
    """{label: % of NAV, 2 decimals}, largest first, then in alphabetical order."""
    shown = {label: round(100 * weight, 2) for label, weight in totals.items()}
    return dict(sorted(shown.items(), key=lambda kv: (-abs(kv[1]), _key(kv[0]))))


def _asset_kind(item):
    """« bond » (duration given or bond wording), « other » (known non-bond wording) or « unknown »."""
    if item.get("duration") is not None:
        return "bond"
    label = _key(item["asset_class"]) if _text(item.get("asset_class")) else ""
    if _BOND.search(label):
        return "bond"
    return "other" if _NON_BOND.search(label) else "unknown"


def _rate_sensitivity(weighted, unconverted):
    """(Σ weight × duration over bond lines, warnings); None unless every bond line is weighted and dated."""
    bonds = [(item, weight) for item, weight in weighted if _asset_kind(item) == "bond"]
    missing = [_ticker(item) for item, _ in bonds if item.get("duration") is None]
    lost = [_ticker(item) for item in unconverted if _asset_kind(item) == "bond"]
    warnings = []
    if missing:
        warnings.append("Sensibilité aux taux non calculée : duration absente (" + ", ".join(missing) + ")")
    if lost:
        warnings.append("Sensibilité aux taux non calculée : position obligataire non convertie ("
                        + ", ".join(lost) + ")")
    if warnings or not bonds:
        return None, warnings
    return round(sum(weight * item["duration"] for item, weight in bonds), 2), []


def _coverage_warnings(positions):
    """Lines whose asset class is neither bond nor known non-bond wording: the sensitivity may miss them."""
    unknown = [_ticker(item) for item in positions if _asset_kind(item) == "unknown"]
    if not unknown:
        return []
    return ["Sensibilité aux taux limitée aux lignes identifiées comme obligataires : "
            "classe d'actifs absente ou non reconnue (" + ", ".join(unknown) + ")"]


def _reconciliation(p, converted, unconverted):
    """(NAV − cash − Σ converted values, warnings), cash read in the base currency; None without every rate.
    Tolerance as in engine.portfolio_analysis: max(1, NAV / 1 000)."""
    if unconverted:
        return None, ["Rapprochement NAV / positions + liquidités non calculé : lignes non converties ("
                      + ", ".join(_ticker(item) for item in unconverted) + ")"]
    nav, base = float(p["nav"]), p["base_currency"]
    gap = round(nav - float(p.get("cash") or 0) - sum(value for _, value in converted), 2) + 0.0
    tolerance = max(1.0, nav / 1000)
    if abs(gap) <= tolerance:
        return gap, []
    return gap, ["Écart NAV / positions converties + liquidités : " + number(gap, 2) + " " + base
                 + " (tolérance " + number(tolerance, 2) + " " + base + ")"]


def exposures(portfolio, fx_rates, *, cutoff=None, sources=None, cfg=None):
    """Exposures of a verified statement, weights in % of NAV (base currency).

    The statement and ``fx_rates`` are checked first (``ValueError``): positions, pair, rate,
    source id, dated quote, one quote per pair. Given the edition's ``cutoff`` (and ``cfg``), the
    statement and the rates must also be observed before it and within ``[portfolio] max_age_days``;
    given ``sources`` (ids of the edition), every source id must be known.
    Lines without a rate are left out of every weight, listed in ``unconverted`` and flagged.
    ``hhi`` is Σ weight² (fractions, per ticker); ``rate_sensitivity`` is Σ weight × duration over
    bond lines (None unless every bond line is weighted and has a duration); ``reconciliation`` is
    NAV − cash − Σ converted values (None unless every line is converted).
    """
    if portfolio.get("status") != "verified":
        return _empty("Portefeuille non accessible : aucune exposition calculée")
    rates, positions = _check_statement(portfolio, fx_rates, cutoff, sources, cfg)
    base, nav = portfolio["base_currency"], float(portfolio["nav"])
    converted, unconverted = _converted(positions, base, rates)
    weighted = [(item, value / nav) for item, value in converted]
    lines = _lines(weighted)
    sensitivity, rate_warnings = _rate_sensitivity(weighted, unconverted)
    reconciliation, gap_warnings = _reconciliation(portfolio, converted, unconverted)
    return {
        "converted": not unconverted, "base_currency": base, "nav": nav,
        "by_currency": _ranked(_totals(weighted, "currency")),
        "by_sector": _ranked(_totals(weighted, "sector")),
        "by_asset_class": _ranked(_totals(weighted, "asset_class")),
        "top5": list(_ranked(lines).items())[:TOP_LINES],
        "hhi": round(sum(weight * weight for weight in lines.values()), 4) if lines else None,
        "rate_sensitivity": sensitivity, "reconciliation": reconciliation,
        "unconverted": [_ticker(item) for item in unconverted],
        "warnings": ([_conversion_warning(item, base) for item in unconverted] + rate_warnings
                     + _coverage_warnings(positions) + gap_warnings),
    }


# --- links with the scenarios ------------------------------------------------------------

def _scenario_assets(risk):
    """(scenario name, asset) for every asset cited by the scenarios of a risk."""
    scenarios = risk.get("scenarios")
    if not isinstance(scenarios, dict):
        return
    for name, scenario in scenarios.items():
        assets = scenario.get("assets") if isinstance(scenario, dict) else None
        for asset in assets if isinstance(assets, list) else []:
            if _text(asset):
                yield name, asset


def _risk_links(item, risk, n):
    """Links of one position with the scenarios of the n-th risk."""
    labels = {_key(item[field]) for field in LINK_FIELDS if _text(item.get(field))}
    title = risk["title"] if _text(risk.get("title")) else "Risque " + str(n)
    return [{"ticker": _ticker(item), "risk": title, "scenario": name, "matched": asset}
            for name, asset in _scenario_assets(risk) if _key(asset) in labels]


def scenario_links(portfolio, risks):
    """Positions whose ticker, sector, asset class or currency equals an asset cited by a scenario.

    Positions are checked as in ``exposures`` (``ValueError``). Comparison ignores case, accents and
    extra spaces; labels must match whole (no partial match). Each link is {ticker, risk, scenario,
    matched}, ``matched`` being the asset as the scenario writes it.
    """
    if portfolio.get("status") != "verified":
        return []
    links = [link for item in _positions(portfolio)
             for n, risk in enumerate(risks or [], 1) if isinstance(risk, dict)
             for link in _risk_links(item, risk, n)]
    return [link for n, link in enumerate(links) if link not in links[:n]]
