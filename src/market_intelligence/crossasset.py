"""Cross-asset analysis of schema 0.3: extended markets, derived spreads, regime, co-movements, readings.

Pure functions, no I/O. A blocking problem raises ``ValueError`` with a French message; quality
warnings are returned as lists of strings. Signs are read on the displayed changes. The regime is a
descriptive rule, never a forecast, and a co-movement is an observed correlation, never a cause: its
statistics use only the closes known at the cutoff and never cross a series break.
"""
from __future__ import annotations

import math
import re
import unicodedata
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

from .config import get_config, instrument_spec
from .engine import MARKETS, parse_time
from .fmt import MINUS, NB, PARIS, direction, morning_threshold, number, shown
from .provenance import check_observation, time_alignment
from .schema_v2 import find_advice

READING_KINDS = {"correlation", "attributed", "hypothesis"}
UNDETERMINED = "Indéterminé"
REGIME_NOTE = "Règle descriptive appliquée aux variations affichées, non prédictive."
COMOVEMENT_NOTE = "Corrélation observée, pas une causalité."
BLOCK = "markets_ext"
# Stand-ins of instruments that no authorised source gives, read from 0.4 on ([regime.substitutes]).
SUBSTITUTES = {"US HY OAS": {"code": "HYG", "sign": -1, "label": "Crédit HY US (ETF HYG, approximation)"}}
_MOVES = {1: "en hausse", -1: "en baisse", 0: "stable"}
_CONDITION_KEYS = (("all", "toutes : "), ("any", "au moins une : "), ("none", "aucune : "))
_MIN_CORRELATION_POINTS = 3
# Sum of squared deviations at most this share of the sum of squares: the series is constant
# up to floating-point noise (relative spread below about 1e-12).
_RELATIVE_VARIANCE_FLOOR = 1e-24
_ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")

# Wording guards of the readings, applied to lowercase text without accents.
_CAUSAL = re.compile(r"\b(?:" + "|".join((
    r"provoqu\w*", r"entrain\w*", r"expliqu\w*", r"a cause d\w*", r"en raison d\w*",
    r"du(?:e|s|es)? (?:a|au|aux)", r"causee?s? par", r"sous l'effet d\w*", r"grace (?:a|au|aux)",
    r"suite (?:a|au|aux)", r"a la suite d\w*", r"(?:porte|tire|soutenu)e?s? par",
)) + r")\b")
_FUTURE = re.compile(
    r"\b(?:va|vont)\s+(?:se\s+|s'|y\s+|en\s+)?\w+(?:er|ir|re|oir)\b"
    r"|\b(?:sera|seront|aura|auront|fera|feront|ira|iront|pourra|pourront|devra|devront|verra|verront)\b"
    r"|\b\w{2,}(?:era|eront|ira|iront|dra|dront|vra|vront)\b")
_CONDITIONAL = re.compile(r"\b\w+(?:rait|raient)\b")
_CONDITIONAL_WORD = re.compile(r"\w+(?:rait|raient)")
_WORD = re.compile(r"\w+")
_CONDITIONAL_REACH = 3          # words between a conditional verb and the causal wording it governs
_MATURITY = re.compile(r"\b\d+\s*(?:-\s*\d+\s*)?(?:ans?|y)\b|\b\d+s\d+s\b")
_FIGURE = re.compile(r"\d+(?:[.,]\d+)?")


def _text(value):
    return isinstance(value, str) and value.strip() != ""


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _finite(value):
    return _number(value) and math.isfinite(value)


def _plain(text):
    """Lowercase text without accents, typographic apostrophes and spaces made plain."""
    text = unicodedata.normalize("NFKD", text.replace("’", "'"))
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def _sign_value(value):
    return _number(value) and value in (-1, 0, 1)


def _round(value, decimals):
    """Half-up rounding of the decimal value; never -0.0."""
    rounded = Decimal(str(value)).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    return float(rounded) + 0.0


def _label(code, cfg):
    spec = instrument_spec(code, cfg)
    return spec["label"] if spec else code


# --- extended markets ----------------------------------------------------------------

def _ext_code(item, n, seen, cfg):
    """Instrument code of the n-th entry: present, not one of the 12, configured, not repeated."""
    code = item.get("instrument") if isinstance(item, dict) else None
    if not _text(code):
        raise ValueError(BLOCK + ", entrée " + str(n) + " : instrument absent")
    if code in MARKETS:
        raise ValueError(BLOCK + " : " + code + " figure déjà dans le tableau des marchés (markets)")
    if code not in cfg.get("instruments", {}).get("extended", {}):
        raise ValueError(BLOCK + " : instrument inconnu de la configuration : " + code)
    if code in seen:
        raise ValueError(BLOCK + " : instrument en double : " + code)
    return code


def _check_unavailable(item, where):
    """A missing value is marked unavailable and carries no change."""
    if item.get("status") != "unavailable":
        raise ValueError(where + " : valeur absente : statut unavailable obligatoire")
    if item.get("change_value") is not None:
        raise ValueError(where + " : variation sans valeur")


def _check_valued(item, spec, sources, cutoff, where):
    """Numeric value, known source, observation before the cutoff, change in the configured unit."""
    if not _number(item["value"]):
        raise ValueError(where + " : cotation non numérique")
    if item.get("status") == "unavailable":
        raise ValueError(where + " : valeur avec statut unavailable")
    sid = item.get("source_id")
    if not isinstance(sid, str) or sid not in sources:
        raise ValueError(where + " : source inconnue (" + str(sid) + ")")
    if not item.get("asof"):
        raise ValueError(where + " : heure d'observation (asof) absente")
    if parse_time(item["asof"]) > cutoff:
        raise ValueError(where + " : observation après cutoff")
    if item.get("change_value") is not None and item.get("change_unit") != spec["change_unit"]:
        raise ValueError(where + " : unité de variation invalide (" + str(spec["change_unit"]) + " attendu)")


def check_markets_ext(data, sources, cutoff, cfg):
    """Rules of ``markets_ext``: configured extended instruments, unavailable when not valued,
    then the provenance rules of ``markets`` (``provenance.check_observation``)."""
    block = data.get(BLOCK) or []
    if not isinstance(block, list):
        raise ValueError(BLOCK + " : liste attendue")
    warnings, seen = [], set()
    for n, item in enumerate(block, 1):
        code = _ext_code(item, n, seen, cfg)
        seen.add(code)
        where = BLOCK + " " + code
        if item.get("value") is None:
            _check_unavailable(item, where)
            continue
        spec = instrument_spec(code, cfg)
        _check_valued(item, spec, sources, cutoff, where)
        warnings += check_observation(item, spec, sources, cutoff, cfg, where)
    return warnings


def all_markets(report):
    """{code: item} of the table (``markets``) followed by the extended markets (``markets_ext``)."""
    items = list(report.get("markets") or []) + list(report.get(BLOCK) or [])
    return {item["instrument"]: item for item in items}


def coverage(data, cfg):
    """Valued codes of ``markets_ext`` and labels of the configured extended instruments not collected."""
    collected = [item["instrument"] for item in data.get(BLOCK) or [] if item.get("value") is not None]
    extended = cfg.get("instruments", {}).get("extended", {})
    return {"collected": collected,
            "missing": [_label(code, cfg) for code in extended if code not in collected]}


# --- signs and derived spreads ---------------------------------------------------------

def _sign(code, item, cfg):
    spec = instrument_spec(code, cfg)
    change = item.get("change_value") if item.get("value") is not None else None
    if spec is None or not _number(change):
        return None
    unit = spec["change_unit"]
    threshold = spec["threshold"] if spec.get("threshold") is not None else morning_threshold(unit)
    return direction(shown(change, unit), threshold)


def signs(markets_by_code, cfg):
    """{code: 1 up, -1 down, 0 flat, None without change}, on the displayed change and the instrument threshold."""
    return {code: _sign(code, item, cfg) for code, item in markets_by_code.items()}


def _valued(item):
    return item is not None and _number(item.get("value"))


def _input_spec(code, name, cfg):
    spec = instrument_spec(name, cfg)
    if spec is None:
        raise ValueError("Écart calculé " + code + " : instrument inconnu de la configuration : " + name)
    return spec


def _unit_name(unit):
    return unit or "sans unité"


def _difference(code, specs, values):
    """(value, unit) of minuend − subtrahend: basis points between two yields, else the common unit."""
    units = [spec["unit"] for spec in specs]
    diff = Decimal(str(values[0])) - Decimal(str(values[1]))
    if units == ["%", "%"]:
        return _round(diff * 100, 0), "pb"
    if units[0] != units[1]:
        raise ValueError("Écart calculé " + code + " : unités incompatibles (" + _unit_name(units[0]) + " et "
                         + _unit_name(units[1]) + ")")
    decimals = max(spec["decimals"] or 0 for spec in specs)
    return _round(diff, decimals), units[0]


def _gap_hours(a, b):
    seconds = abs((parse_time(a["asof"]) - parse_time(b["asof"])).total_seconds())
    return _round(seconds / 3600, 1)


def _derived_text(specs, gap, aligned):
    text = "calculé : " + specs[0]["label"] + " " + MINUS + " " + specs[1]["label"]
    if not aligned:
        text += " ; observations non simultanées (" + number(gap, 1) + NB + "h d'écart)"
    return text


def _derived_item(entry, markets_by_code, cfg):
    """One configured spread, or None when one of its two values is missing."""
    code, names = entry["code"], [entry["minuend"], entry["subtrahend"]]
    items = [markets_by_code.get(name) for name in names]
    if not all(_valued(item) for item in items):
        return None
    specs = [_input_spec(code, name, cfg) for name in names]
    value, unit = _difference(code, specs, [item["value"] for item in items])
    if entry.get("unit") not in (None, unit):
        raise ValueError("Écart calculé " + code + " : unité configurée " + str(entry["unit"])
                         + " différente de l'unité calculée " + unit)
    gap = _gap_hours(*items)
    aligned = gap <= cfg["time"]["alignment_tolerance_hours"]
    return {"code": code, "label": entry.get("label") or code, "value": value, "unit": unit, "inputs": names,
            "gap_hours": gap, "aligned": aligned, "text": _derived_text(specs, gap, aligned)}


def derived(markets_by_code, cfg):
    """Configured spreads (``[[derived]]``) whose two values exist, in configuration order."""
    out = [_derived_item(entry, markets_by_code, cfg) for entry in cfg.get("derived") or []]
    return [item for item in out if item is not None]


# --- regime ---------------------------------------------------------------------------

def _conditions(rule, key):
    """[(code, sign)] of the ``all``, ``any`` or ``none`` list of a regime rule."""
    out = []
    for cond in rule.get(key) or []:
        if not (isinstance(cond, list) and len(cond) == 2 and _text(cond[0]) and _sign_value(cond[1])):
            raise ValueError("Configuration invalide : condition de régime attendue [instrument, signe] : "
                             + repr(cond))
        out.append((cond[0], int(cond[1])))
    return out


def _matches(rule, sign_of):
    """All ``all`` true, no ``none`` true, one ``any`` true when given. An unknown sign is false for
    all and any, and does not violate none."""
    if not all(sign_of.get(code) == sign for code, sign in _conditions(rule, "all")):
        return False
    if any(sign_of.get(code) == sign for code, sign in _conditions(rule, "none")):
        return False
    alternatives = _conditions(rule, "any")
    return not alternatives or any(sign_of.get(code) == sign for code, sign in alternatives)


def _cited(rules):
    codes = []
    for rule in rules:
        for key, _head in _CONDITION_KEYS:
            codes += [code for code, _sign in _conditions(rule, key) if code not in codes]
    return codes


def _rule_text(rule, cfg):
    parts = []
    for key, head in _CONDITION_KEYS:
        moves = [_label(code, cfg) + " " + _MOVES[sign] for code, sign in _conditions(rule, key)]
        if moves:
            parts.append(head + ", ".join(moves))
    return " ; ".join(parts)


def _substitutes(cfg):
    """{code: {code, sign, label}} of the declared stand-ins (``[regime.substitutes]``, else ``SUBSTITUTES``)."""
    table = cfg["regime"].get("substitutes", SUBSTITUTES)
    for code, entry in table.items():
        if not (isinstance(entry, dict) and _text(entry.get("code")) and entry.get("sign") in (1, -1)
                and not isinstance(entry.get("sign"), bool)):
            raise ValueError("Configuration invalide : substitut de " + str(code) + " : code et sign (1 ou -1) attendus")
    return table


def _signs_read(codes, markets_by_code, cfg):
    """({code: sign}, stand-ins used): an instrument not collected takes the sign of its declared stand-in."""
    sign_of, table = signs(markets_by_code, cfg), _substitutes(cfg)
    out, used = {}, []
    for code in codes:
        sign, entry = sign_of.get(code), table.get(code)
        if sign is None and entry and not _valued(markets_by_code.get(code)):
            other = sign_of.get(entry["code"])
            if other is not None:
                sign = other * int(entry["sign"])
                used.append({"code": code, "by": entry["code"],
                             "label": entry.get("label") or _label(entry["code"], cfg) + " (approximation)"})
        out[code] = sign
    return out, used


def _blind_rule(rules, inputs):
    """First rule that cannot be read (an instrument it names has no sign), or None when an earlier rule
    holds or when every rule can be read: the first rule that holds wins, so a blind one before it decides."""
    for rule in rules:
        if any(inputs.get(code) is None for code in _cited([rule])):
            return rule
        if _matches(rule, inputs):
            return None
    return None


def _blind_text(rules, inputs, markets_by_code, cfg):
    """« instruments non collectés : S&P 500, VIX ; sans variation : Or » for the rules that cannot be read."""
    unread = [code for code in _cited(rules) if inputs.get(code) is None]
    absent = [_label(code, cfg) for code in unread if not _valued(markets_by_code.get(code))]
    still = [_label(code, cfg) for code in unread if _valued(markets_by_code.get(code))]
    head = "instruments non collectés : " if len(absent) > 1 else "instrument non collecté : "
    return " ; ".join(text for text in (head + ", ".join(absent) if absent else "",
                                        "sans variation : " + ", ".join(still) if still else "") if text)


def regime(markets_by_code, cfg, strict=False):
    """Market regime by the first configured rule that holds; « Indéterminé » below min_inputs known signs.

    ``strict`` (0.4 and later): a rule that names an instrument not collected, or without a change,
    cannot be read; unless an earlier rule holds, the regime is « Indéterminé ». A declared stand-in of an
    instrument not collected is read instead, and listed in ``substituted``."""
    conf = cfg["regime"]
    rules = conf.get("rules") or []
    if strict:
        inputs, used = _signs_read(_cited(rules), markets_by_code, cfg)
    else:
        sign_of = signs(markets_by_code, cfg)
        inputs, used = {code: sign_of.get(code) for code in _cited(rules)}, None
    known = sum(1 for sign in inputs.values() if sign is not None)
    if strict and _blind_rule(rules, inputs) is not None:
        label, rule = UNDETERMINED, _blind_text(rules, inputs, markets_by_code, cfg)
    elif known < conf["min_inputs"]:
        label = UNDETERMINED
        rule = "moins de " + str(conf["min_inputs"]) + " entrées disponibles (n = " + str(known) + ")"
    else:
        hit = next((r for r in rules if _matches(r, inputs)), None)
        label = hit["label"] if hit else conf["default_label"]
        rule = _rule_text(hit, cfg) if hit else "aucune règle vérifiée : libellé par défaut"
    out = {"label": label, "rule": rule, "inputs": inputs, "known": known, "note": REGIME_NOTE}
    return out | ({"substituted": used} if strict else {})


# --- correlation and co-movements ---------------------------------------------------------

def _deviations(values):
    """Deviations from the mean of the series scaled to [-1, 1] (no underflow or overflow);
    None when the series is constant, floating-point noise included."""
    scale = max(abs(v) for v in values)
    if scale == 0:
        return None
    scaled = [v / scale for v in values]
    mean = math.fsum(scaled) / len(scaled)
    deviations = [v - mean for v in scaled]
    if math.fsum(d * d for d in deviations) <= _RELATIVE_VARIANCE_FLOOR * math.fsum(v * v for v in scaled):
        return None
    return deviations


def correlation(xs, ys):
    """Pearson coefficient of two series of the same length (at least 3); None when one is constant,
    up to floating-point noise."""
    if len(xs) != len(ys):
        raise ValueError("Corrélation : séries de longueurs différentes")
    if len(xs) < _MIN_CORRELATION_POINTS:
        raise ValueError("Corrélation : au moins 3 points nécessaires")
    if not all(_finite(v) for v in list(xs) + list(ys)):
        raise ValueError("Corrélation : valeur non numérique ou non finie")
    dx, dy = _deviations(xs), _deviations(ys)
    if dx is None or dy is None:
        return None
    norm = math.sqrt(math.fsum(a * a for a in dx)) * math.sqrt(math.fsum(b * b for b in dy))
    return max(-1.0, min(1.0, math.fsum(a * b for a, b in zip(dx, dy)) / norm))


def _step(code, kind, before, close, day):
    """Change between two closes, exact on their decimal values: simple return for a price,
    difference otherwise (rates, credit spreads, volatility)."""
    if not _finite(before) or not _finite(close):
        raise ValueError("Historique " + code + " : clôture non numérique (" + str(day) + ")")
    a, b = Decimal(str(before)), Decimal(str(close))
    if kind != "price":
        change = float(b - a)
    elif a == 0:
        raise ValueError("Historique " + code + " : clôture nulle, rendement impossible (" + str(day) + ")")
    else:
        change = float(b / a - 1)
    if not math.isfinite(change):
        raise ValueError("Historique " + code + " : variation hors limites (" + str(day) + ")")
    return change


def _day(code, value):
    """Date of a history point: a ``date`` or an ISO text AAAA-MM-JJ."""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, str) and _ISO_DAY.fullmatch(value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise ValueError("Historique " + code + " : date invalide (" + str(value) + ")")


def _point(code, point):
    """(date, close, observation time or None, break) of a (date, close) pair or of a history row
    (``history.load``: date, close, break; optional asof, the ISO observation time)."""
    if isinstance(point, dict):
        return _day(code, point.get("date")), point.get("close"), point.get("asof"), point.get("break") in ("1", True)
    if isinstance(point, (tuple, list)) and len(point) == 2:
        return _day(code, point[0]), point[1], None, False
    raise ValueError("Historique " + code + " : point attendu (date, clôture) ou ligne d'historique")


def _known_at(point, cutoff, cutoff_day):
    """A close counts when it was known at the cutoff: observed before it when its time is given,
    else dated before the cutoff day (Paris), since a close of that day is published later."""
    day, _close, observed, _break = point
    if observed is not None:
        return parse_time(observed) <= cutoff
    return day < cutoff_day


def _usable(code, series, cutoff):
    """Points of the series known at the cutoff, by date, from the last break (included) on."""
    points = sorted((_point(code, p) for p in series), key=lambda p: p[0])
    dates = [p[0] for p in points]
    if len(set(dates)) != len(dates):
        raise ValueError("Historique " + code + " : date en double")
    cutoff_day = cutoff.astimezone(PARIS).date()
    known = [p for p in points if _known_at(p, cutoff, cutoff_day)]
    start = max((i for i, p in enumerate(known) if p[3]), default=0)
    return known[start:]


def _daily_changes(code, series, cfg, cutoff):
    """{(previous date, date): change} between consecutive usable closes."""
    spec = instrument_spec(code, cfg)
    kind = spec["kind"] if spec else None
    points = _usable(code, series, cutoff)
    return {(a[0], b[0]): _step(code, kind, a[1], b[1], b[0]) for a, b in zip(points, points[1:])}


def _statistics(codes, history, cfg, cutoff):
    """Correlation of each instrument's daily changes with the first one's, over the intervals both cover."""
    needed = max(cfg["history"]["min_points"]["correlation"], _MIN_CORRELATION_POINTS)
    if not history or len(codes) < 2:
        return {"n": 0, "insufficient": True}
    changes = {code: _daily_changes(code, history.get(code) or [], cfg, cutoff) for code in codes}
    first, pairs = codes[0], {}
    for other in codes[1:]:
        common = sorted(set(changes[first]) & set(changes[other]))
        pairs[first + " / " + other] = ([changes[first][k] for k in common], [changes[other][k] for k in common])
    n = min(len(xs) for xs, _ys in pairs.values())
    if n < needed:
        return {"n": n, "insufficient": True}
    return {"n": n, "correlations": {key: _rounded_r(correlation(xs, ys)) for key, (xs, ys) in pairs.items()}}


def _rounded_r(r):
    return None if r is None else _round(r, 2)


def _concomitance(moved, cfg):
    """Largest gap between the observation times of the instruments that moved."""
    span = time_alignment(moved)
    if span["count"] < 2:
        return {"spread_hours": None, "ok": None}
    return {"spread_hours": span["spread_hours"],
            "ok": span["spread_hours"] <= cfg["time"]["alignment_tolerance_hours"]}


def _match(expected, observed, strict=False):
    known = {code: sign for code, sign in observed.items() if sign is not None}
    if len(known) < 2 or (strict and len(known) < len(expected)):
        return "indéterminé"
    conform = sum(1 for code, sign in known.items() if sign == expected[code])
    if len(known) == len(expected) and conform == len(known):
        return "oui"
    return "non" if conform == 0 else "partiel"


def _expected(entry):
    expected = dict(entry["expected"])
    for code, sign in expected.items():
        if not _sign_value(sign):
            raise ValueError("Configuration invalide : co-mouvement " + str(entry.get("name"))
                             + " : signe attendu -1, 0 ou 1 (" + code + ")")
    return expected


def _comovement(entry, markets_by_code, sign_of, cfg, history, cutoff, strict=False):
    expected = _expected(entry)
    observed, used = (_signs_read(expected, markets_by_code, cfg) if strict
                      else ({code: sign_of.get(code) for code in expected}, []))
    stand_in = {u["code"]: u["by"] for u in used}
    moved = [markets_by_code[stand_in.get(code, code)] for code, sign in observed.items() if sign is not None]
    return ({"substituted": used} if strict else {}) | {"name": entry["name"], "expected": expected, "observed": observed,
            "match": _match(expected, observed, strict), "concomitance": _concomitance(moved, cfg),
            "statistics": _statistics(list(expected), history, cfg, cutoff),
            "alternatives": list(entry.get("alternatives") or []), "note": COMOVEMENT_NOTE}


def _check_cutoff(history, cutoff):
    """A history is only read up to the edition cutoff, a timezone-aware datetime."""
    if not history:
        return
    if cutoff is None:
        raise ValueError("Co-mouvements : historique fourni sans cutoff : clôtures postérieures aux données "
                         "impossibles à écarter")
    if not isinstance(cutoff, datetime) or cutoff.utcoffset() is None:
        raise ValueError("Co-mouvements : cutoff avec fuseau horaire attendu")


def comovements(markets_by_code, cfg, history=None, cutoff=None, strict=False):
    """Each configured co-movement: observed or not, concomitant or not, and its correlation on the
    local history when it has enough points.

    ``history``: {code: points}, a point being a (date, close) pair or a ``history.load`` row (pass
    the rows themselves: the statistics never cross a break). ``cutoff`` (the edition time) is
    required with a history: a close dated on the cutoff day (Paris) or later is ignored, unless the
    row gives its observation time (``asof``) and it precedes the cutoff. ``strict`` (0.4 and later):
    « indéterminé » as soon as one expected instrument was not collected or has no change.
    """
    _check_cutoff(history, cutoff)
    sign_of = signs(markets_by_code, cfg)
    return [_comovement(entry, markets_by_code, sign_of, cfg, history, cutoff, strict)
            for entry in cfg.get("comovements") or []]


# --- readings ----------------------------------------------------------------------------

def _reading_ids(reading, sources, where):
    ids = reading.get("source_ids")
    if ids is None:
        return []
    if not isinstance(ids, list) or not all(isinstance(ref, str) for ref in ids):
        raise ValueError(where + " : source_ids : liste d'identifiants attendue")
    unknown = [ref for ref in ids if ref not in sources]
    if unknown:
        raise ValueError(where + " : source inconnue (" + ", ".join(unknown) + ")")
    return ids


def _written(reading):
    """(field, text) of every text of a reading except its identifiers (kind, source ids, co-movement)."""
    for key, value in reading.items():
        if key in ("kind", "source_ids", "comovement"):
            continue
        if isinstance(value, str):
            yield key, value
        elif isinstance(value, list):
            yield from ((key, text) for text in value if isinstance(text, str))


def _alternatives_given(alternatives):
    return isinstance(alternatives, list) and bool(alternatives) and all(_text(a) for a in alternatives)


def _check_comovement(reading, cfg, where):
    """A computed correlation names the configured co-movement whose statistics the code displays."""
    name = reading.get("comovement")
    if not _text(name):
        raise ValueError(where + " : corrélation calculée sans co-mouvement de la configuration (comovement)")
    if name not in [entry.get("name") for entry in cfg.get("comovements") or []]:
        raise ValueError(where + " : co-mouvement inconnu de la configuration : " + name)


def _names_with_digits(cfg):
    """Plain names of the configured instruments and spreads that contain a digit, longest first."""
    codes = list(MARKETS) + list(cfg.get("instruments", {}).get("extended", {}))
    names = {name for code in codes for name in (code, _label(code, cfg))}
    names |= {entry.get(key) for entry in cfg.get("derived") or [] for key in ("code", "label")}
    plain = {_plain(name) for name in names if isinstance(name, str) and any(c.isdigit() for c in name)}
    return sorted(plain, key=len, reverse=True)


def _figure(text, names):
    """First figure of the text once instrument names and maturities (2 ans, 10Y, 2s10s) are set aside."""
    plain = _plain(text)
    for name in names:
        plain = re.sub(r"\s*".join(re.escape(part) for part in name.split()), " ", plain)
    match = _FIGURE.search(_MATURITY.sub(" ", plain))
    return match.group(0) if match else None


def _check_figures(reading, cfg, where):
    """A computed correlation carries no written figure: the statistic comes from ``comovements``."""
    names = _names_with_digits(cfg)
    for field, text in _written(reading):
        figure = _figure(text, names)
        if figure:
            raise ValueError(where + " : corrélation calculée : chiffre interdit (" + field + ") : " + figure
                             + " ; la statistique vient du code")


def _conditional_cause(plain, match):
    """True when the causal wording is itself in the conditional or follows a conditional verb closely."""
    words = _WORD.findall(plain[:match.start()])[-_CONDITIONAL_REACH:] + _WORD.findall(match.group(0))
    return any(_CONDITIONAL_WORD.fullmatch(word) for word in words)


def _check_cause(kind, field, plain, where):
    """No cause stated in a correlation; in a hypothesis, a cause only in the conditional."""
    for match in _CAUSAL.finditer(plain):
        if kind == "correlation":
            raise ValueError(where + " : causalité affirmée dans une corrélation (" + field + ") : "
                             + match.group(0))
        if not _conditional_cause(plain, match):
            raise ValueError(where + " : causalité affirmée hors conditionnel (" + field + ") : " + match.group(0))


def _check_wording(reading, kind, where):
    """Correlations and hypotheses state no cause and no affirmative future; a hypothesis is written
    in the conditional. An attributed reading reports its source."""
    if kind == "attributed":
        return
    if kind == "hypothesis" and not _CONDITIONAL.search(_plain(reading["text"])):
        raise ValueError(where + " : hypothèse non formulée au conditionnel (text)")
    for field, text in _written(reading):
        plain = _plain(text)
        if not (kind == "hypothesis" and field == "alternatives"):
            _check_cause(kind, field, plain, where)
        future = _FUTURE.search(plain)
        if future:
            raise ValueError(where + " : futur affirmatif (" + field + ") : " + future.group(0))


def _check_reading(reading, sources, cfg, where):
    if not isinstance(reading, dict) or reading.get("kind") not in READING_KINDS:
        raise ValueError(where + " : nature (kind) absente ou inconnue")
    if not _text(reading.get("text")):
        raise ValueError(where + " : texte vide")
    ids, kind = _reading_ids(reading, sources, where), reading["kind"]
    computed = kind == "correlation" and reading.get("computed") is True
    if kind == "attributed" and not ids:
        raise ValueError(where + " : lecture attribuée sans source (source_ids)")
    if kind == "correlation" and not ids and not computed:
        raise ValueError(where + " : corrélation sans source ni calcul (computed)")
    if kind == "hypothesis" and not _alternatives_given(reading.get("alternatives")):
        raise ValueError(where + " : hypothèse sans explications alternatives (alternatives)")
    if computed:
        _check_comovement(reading, cfg, where)
    for field, text in _written(reading):
        word = find_advice(text)
        if word:
            raise ValueError(where + " : recommandation interdite (" + field + ") : " + word)
    if computed:
        _check_figures(reading, cfg, where)
    _check_wording(reading, kind, where)


def check_readings(data, sources, cutoff=None, cfg=None):
    """Cross-asset readings: correlation (sourced, or computed: it names a configured co-movement and
    writes no figure), attributed (sourced) or hypothesis (in the conditional, with alternatives).
    No advice, no cause stated outside a sourced reading, no affirmative future. ``cutoff`` is unused:
    the signature matches ``schema_v3.MODULE_CHECKS``; ``cfg`` defaults to ``get_config()``."""
    block = data.get("cross_asset")
    if block is None:
        return []
    if not isinstance(block, dict):
        raise ValueError("cross_asset : objet attendu")
    readings = block.get("readings")
    if readings is None:
        return []
    if not isinstance(readings, list):
        raise ValueError("cross_asset : lectures (readings) : liste attendue")
    cfg = get_config() if cfg is None else cfg
    for n, reading in enumerate(readings, 1):
        _check_reading(reading, sources, cfg, "Lecture cross-asset " + str(n))
    return []
