"""Snapshot 0.6 rules: the computed ``quant`` block, and no internal source id in prose.

Called by ``engine.validate`` after the 0.1 to 0.5 rules. Raises ``ValueError`` on a blocking problem,
returns quality warnings otherwise. The figures of ``quant`` are computed elsewhere from archived series:
here their structure, their types, their sources and their dates are checked (nothing after the cutoff).
A list may be given as such, or wrapped with its sources and its note: {"rows", "source_ids", "note"}; the
engine gives them in ``quant["meta"][<sub-block>]``, also for a sub-block it could not compute.
"""
from __future__ import annotations

import math
import re

from .engine import at_least, parse_time
from .fmt import PARIS
from .provenance import organisation
from .schema_v2 import _iso_date, _text, find_advice

BLOCK = "quant"
UNITS = {"%", "pb", "bp", "pts"}
UNIVERSES = ("US", "EU")
QUADRANTS = ("leader", "improving", "weakening", "lagging")
HORIZON_KEYS = ("1d", "5d", "mtd", "ytd", "1y", "dist_high_52w", "dist_low_52w", "streak")
ROTATION_KEYS = ("1d", "5d", "1m", "3m", "ytd", "rel_1d", "rel_1m", "rel_3m")
STYLE_KEYS = ("rel_1d", "rel_5d", "rel_1m")
COUNT_KEYS = ("members", "covered", "advancers", "decliners", "unchanged", "new_high_52w", "new_low_52w")
SHARE_KEYS = ("above_ma50_pct", "above_ma200_pct")
VOLATILITY_KEYS = ("vix", "vix_prev", "vix3m", "term_ratio", "vix_pctile_1y")
MAX_SPARKLINE = 520
_TENOR = re.compile(r"\d{1,2}[MY]")
_DATED = ("asof", "date", "last_date", "reference_date")
_FINGERPRINT = re.compile(r"-[0-9a-f]{8}$")
_CODE = re.compile(r"[A-Z]{2,}|\d|_")
_PROSE_BLOCKS = ("diagnostic", "key_event", "summary", "macro", "cross_signal", "risks", "events", "agenda", "morning",
                 "watchlist", "releases", "cross_asset", "sectors", "opportunities", "resolutions")
_NOT_PROSE = {"id", "source_id", "source_ids", "extraction", "instrument", "kind", "status", "asof", "date",
              "horizon_end", "released_at", "scheduled_at", "published_at", "category", "nature", "expected_move",
              "unit", "period", "comovement", "forecast_id", "outcome", "vintage", "collector", "importance"}


# --- reading -----------------------------------------------------------------------------------

def rows(quant, name):
    """Rows of a list sub-block, wrapped or not; [] when absent."""
    block = (quant or {}).get(name)
    if isinstance(block, dict):
        block = block.get("rows", block.get("items"))
    return block if isinstance(block, list) else []


def _meta(quant, name):
    meta = (quant or {}).get("meta")
    entry = meta.get(name) if isinstance(meta, dict) else None
    return entry if isinstance(entry, dict) else {}


def note(quant, name):
    """Note of a sub-block (why something is missing): its own, else that of ``meta``; or None."""
    block = (quant or {}).get(name)
    own = block.get("note") if isinstance(block, dict) else None
    return next((text for text in (own, _meta(quant, name).get("note")) if _text(text)), None)


def _cited(value):
    """Source ids cited at any depth, in order."""
    if isinstance(value, list):
        return [ref for inner in value for ref in _cited(inner)]
    if not isinstance(value, dict):
        return []
    inner = [ref for key, item in value.items() if key != "source_ids" for ref in _cited(item)]
    return list(value.get("source_ids") or []) + inner


def source_ids(quant, name):
    """Sources of a sub-block: those of ``meta``, else those it cites itself; each once."""
    ids = _meta(quant, name).get("source_ids") or _cited((quant or {}).get(name))
    return list(dict.fromkeys(ids))


# --- types -------------------------------------------------------------------------------------

def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _numbers(row, keys, where):
    """Each key is absent, null or a finite number."""
    for key in keys:
        if row.get(key) is not None and not _finite(row[key]):
            raise ValueError(where + " : " + key + " non numérique")


def _counts(row, keys, where):
    for key in keys:
        value = row.get(key)
        if value is not None and not (isinstance(value, int) and not isinstance(value, bool) and value >= 0):
            raise ValueError(where + " : " + key + " : entier positif ou nul attendu")


def _texts(row, keys, where):
    for key in keys:
        if not _text(row.get(key)):
            raise ValueError(where + " : " + key + " : texte attendu")


def _objects(value, where):
    """(path, object) of each entry of a list."""
    if not isinstance(value, list):
        raise ValueError(where + " : liste attendue")
    for n, item in enumerate(value, 1):
        if not isinstance(item, dict):
            raise ValueError(where + "[" + str(n) + "] : objet attendu")
        yield where + "[" + str(n) + "]", item


def _entries(block, where):
    """Entries of a list sub-block, wrapped or not."""
    if isinstance(block, dict):
        block = block.get("rows", block.get("items"))
    yield from _objects(block, where)


# --- sub-blocks -----------------------------------------------------------------------------------

def _horizons(block, where):
    for path, row in _entries(block, where):
        _texts(row, ("instrument",), path)
        if row.get("unit") not in UNITS:
            raise ValueError(path + " : unité inconnue (" + str(row.get("unit")) + ")")
        _numbers(row, HORIZON_KEYS, path)
        for key in ("refs", "session"):
            if row.get(key) is not None and not isinstance(row[key], dict):
                raise ValueError(path + " : " + key + " : objet attendu")
        _numbers(row.get("session") or {}, ("close", "change"), path + ".session")


def _sparklines(block, where):
    if not isinstance(block, dict):
        raise ValueError(where + " : objet attendu")
    for code, values in block.items():
        if code in ("source_ids", "note"):
            continue
        if not isinstance(values, list) or len(values) > MAX_SPARKLINE or not all(_finite(v) for v in values):
            raise ValueError(where + " : " + str(code) + " : liste de nombres attendue")


def _curves(block, where):
    if not isinstance(block, dict):
        raise ValueError(where + " : objet attendu")
    for path, row in _objects(block.get("points") or [], where + ".points"):
        _texts(row, ("country", "tenor"), path)
        if not _TENOR.fullmatch(row["tenor"]):
            raise ValueError(path + " : maturité inconnue (" + row["tenor"] + ")")
        if not _finite(row.get("value")):
            raise ValueError(path + " : value non numérique")
        _numbers(row, ("prev_1d", "prev_1m"), path)
    for name in ("slopes", "spreads"):
        for path, row in _objects(block.get(name) or [], where + "." + name):
            _texts(row, ("label",), path)
            _numbers(row, ("value",), path)
            for key, change in (row.get("changes") or {}).items():
                if not isinstance(change, dict):
                    raise ValueError(path + " : changes." + str(key) + " : objet attendu")
                _numbers(change, ("value",), path + ".changes." + str(key))


def _rotation(block, where):
    for path, group in _entries(block, where):
        if group.get("universe") not in UNIVERSES:
            raise ValueError(path + " : univers inconnu (" + str(group.get("universe")) + ")")
        for inner, row in _objects(group.get("rows") or [], path + ".rows"):
            _texts(row, ("code", "label"), inner)
            _numbers(row, ROTATION_KEYS, inner)
            _counts(row, ("rank_1m",), inner)
            if row.get("quadrant") is not None and row["quadrant"] not in QUADRANTS:
                raise ValueError(inner + " : quadrant inconnu (" + str(row["quadrant"]) + ")")


def _styles(block, where):
    for path, row in _entries(block, where):
        _texts(row, ("label",), path)
        codes = row.get("codes")
        if codes is not None and (not isinstance(codes, list) or not all(_text(c) for c in codes)):
            raise ValueError(path + " : codes : liste de textes attendue")
        _numbers(row, STYLE_KEYS, path)


def _breadth(block, where):
    for path, row in _entries(block, where):
        _texts(row, ("index",), path)
        _counts(row, COUNT_KEYS, path)
        _numbers(row, SHARE_KEYS + ("equal_weight_1d", "median_1d"), path)
        if any(row.get(key) is not None and not 0 <= row[key] <= 100 for key in SHARE_KEYS):
            raise ValueError(path + " : part hors de 0 à 100 %")
        members, covered = row.get("members"), row.get("covered")
        if members is not None and covered is not None and covered > members:
            raise ValueError(path + " : plus de valeurs couvertes que de membres")
        counted = sum(row.get(key) or 0 for key in ("advancers", "decliners", "unchanged"))
        if covered is not None and counted > covered:
            raise ValueError(path + " : hausses, baisses et stables dépassent les valeurs couvertes")


def _reason(row, where):
    """The published cause of a move is a text with its source."""
    if row.get("reason") is not None and not isinstance(row["reason"], str):
        raise ValueError(where + " : reason : texte attendu")
    if row.get("reason") and not row.get("source_ids"):
        raise ValueError(where + " : raison sans source (source_ids)")


def _movers(block, where):
    for path, group in _entries(block, where):
        _texts(group, ("universe",), path)
        for side in ("up", "down"):
            for inner, row in _objects(group.get(side) or [], path + "." + side):
                _texts(row, ("ticker",), inner)
                if not _finite(row.get("change_1d")):
                    raise ValueError(inner + " : change_1d non numérique")
                _numbers(row, ("volume_ratio",), inner)
                _reason(row, inner)


def _figures(row, keys, where):
    """Each key is a finite number."""
    if not isinstance(row, dict) or not all(_finite(row.get(key)) for key in keys):
        raise ValueError(where + " : " + ", ".join(keys) + " : nombres attendus")


def _ideas(block, where):
    for path, group in _entries(block, where):
        _texts(group, ("universe", "currency"), path)
        _figures(group, ("crossed",), path)
        _figures(group.get("rule"), ("fall_sessions", "fall_pct", "min_names", "horizon", "invalid_pct", "top"),
                 path + ".rule")
        _figures(group.get("record"), ("since", "until", "cases", "gain", "won_pct", "worst"), path + ".record")
        if group.get("closed") is not None:
            _figures(group["closed"], ("n", "mean", "won_pct", "worst"), path + ".closed")
            _numbers(group["closed"], ("unmeasured",), path + ".closed")
        for inner, row in _objects(group.get("new"), path + ".new"):
            _texts(row, ("ticker",), inner)
            _figures(row, ("change_1d", "fall", "reference", "before", "invalid"), inner)
            _numbers(row, ("volume_ratio",), inner)
            _reason(row, inner)
        for day, item in _objects(group.get("open"), path + ".open"):
            for inner, row in _objects(item.get("rows"), day + ".rows"):
                _texts(row, ("ticker",), inner)
                if row.get("change", 0) is not None:                      # null across a suspicious change
                    _figures(row, ("change", "relative"), inner)


def _volatility(block, where):
    if not isinstance(block, dict):
        raise ValueError(where + " : objet attendu")
    _numbers(block, VOLATILITY_KEYS, where)
    for path, row in _objects(block.get("realised") or [], where + ".realised"):
        _texts(row, ("instrument",), path)
        _numbers(row, ("vol20", "vol60"), path)


def _correlations(block, where):
    if not isinstance(block, dict):
        raise ValueError(where + " : objet attendu")
    window = block.get("window")
    if not isinstance(window, int) or isinstance(window, bool) or window < 2:
        raise ValueError(where + " : window : nombre de séances attendu")
    for path, row in _objects(block.get("pairs") or [], where + ".pairs"):
        _texts(row, ("a", "b"), path)
        _counts(row, ("n",), path)
        for key in ("value", "value_prev"):
            _numbers(row, (key,), path)
            if row.get(key) is not None and not -1 <= row[key] <= 1:
                raise ValueError(path + " : " + key + " hors de -1 à 1")


def _technicals(block, where):
    if isinstance(block, dict) and "rows" not in block and "items" not in block:      # {code: summary}
        block = [dict(v, instrument=k) for k, v in block.items() if isinstance(v, dict)]
    for path, row in _entries(block, where):
        _texts(row, ("instrument",), path)
        _numbers(row, ("rsi14", "hv20", "momentum20", "n"), path)


def _earnings(block, where):
    for path, row in _entries(block, where):
        _texts(row, ("ticker",), path)
        if _iso_date(row.get("date")) is None:
            raise ValueError(path + " : date AAAA-MM-JJ attendue")
        _numbers(row, ("eps_estimate", "marketcap_usd"), path)


def _check_meta(block, where):
    if not isinstance(block, dict):
        raise ValueError(where + " : objet attendu")
    for name, entry in block.items():
        if not isinstance(entry, dict):
            raise ValueError(where + "." + str(name) + " : objet attendu")
        if entry.get("note") is not None and not isinstance(entry["note"], str):
            raise ValueError(where + "." + str(name) + " : note : texte attendu")


CHECKS = {"horizons": _horizons, "sparklines": _sparklines, "curves": _curves, "rotation": _rotation,
          "styles": _styles, "breadth": _breadth, "movers": _movers, "ideas": _ideas, "volatility": _volatility,
          "correlations": _correlations, "technicals": _technicals, "earnings": _earnings, "meta": _check_meta}


# --- sources, dates, texts ----------------------------------------------------------------------------

def _check_sources(value, path, sources):
    """Every ``source_ids`` list of the block, at any depth, names known sources."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if key == "source_ids":
                if inner is None:
                    continue
                if not isinstance(inner, list) or not all(isinstance(ref, str) for ref in inner):
                    raise ValueError(path + " : source_ids : liste d'identifiants attendue")
                unknown = [ref for ref in inner if ref not in sources]
                if unknown:
                    raise ValueError(path + " : source inconnue (" + ", ".join(unknown) + ")")
            else:
                _check_sources(inner, path, sources)
    elif isinstance(value, list):
        for inner in value:
            _check_sources(inner, path, sources)


def _check_moment(value, path, cutoff):
    """A date (not after the cutoff day: a session of that day may be over in Asia) or a time before the cutoff."""
    if value is None:
        return
    day = _iso_date(value)
    if day is not None:
        late = day > cutoff.astimezone(PARIS).date()
    else:
        try:
            late = parse_time(value) > cutoff
        except ValueError:
            raise ValueError(path + " : date invalide (" + str(value) + ")") from None
    if late:
        raise ValueError(path + " : daté après le cutoff (" + str(value) + ")")


def _check_dates(value, path, cutoff):
    if isinstance(value, dict):
        for key, inner in value.items():
            if key in _DATED:
                _check_moment(inner, path + "." + key, cutoff)
            elif key in ("refs", "dates") and isinstance(inner, dict):
                for name, moment in inner.items():
                    _check_moment(moment, path + "." + key + "." + str(name), cutoff)
            else:
                _check_dates(inner, path, cutoff)
    elif isinstance(value, list):
        for inner in value:
            _check_dates(inner, path, cutoff)


def _check_earnings_dates(block, day):
    for path, row in _entries(block, "quant.earnings"):
        if _iso_date(row["date"]) < day:
            raise ValueError(path + " : date antérieure à l'édition (" + row["date"] + ")")


def _free_texts(value, path):
    """(path, text) of the free texts of the block (notes and reasons): names and labels are data."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if key in ("note", "reason") and isinstance(inner, str):
                yield path + "." + key, inner
            else:
                yield from _free_texts(inner, path + "." + str(key))
    elif isinstance(value, list):
        for n, inner in enumerate(value):
            yield from _free_texts(inner, path + "[" + str(n) + "]")


def check_quant(data, sources, cutoff):
    """Structure, types, sources and dates of the optional ``quant`` block."""
    quant = data.get(BLOCK)
    if quant is None:
        return
    if not isinstance(quant, dict):
        raise ValueError("quant : objet attendu")
    for name, check in CHECKS.items():
        block, where = quant.get(name), BLOCK + "." + name
        if block is None:
            continue
        check(block, where)
        _check_sources(block, where, sources)
        if name == "earnings":
            _check_earnings_dates(block, cutoff.astimezone(PARIS).date())
        else:
            _check_dates(block, where, cutoff)
    for path, text in _free_texts(quant, BLOCK):
        word = find_advice(text)
        if word:
            raise ValueError("Recommandation interdite dans " + path + " : " + word)


# --- internal source ids in prose -------------------------------------------------------------------------

def _plain(text):
    return re.sub(r"[^a-z0-9]", "", text.lower())


def prose_ids(sources):
    """{internal id, with or without its document fingerprint: organisation} of the sources whose id is a code,
    not the name of the organisation itself (« CNBC » is both)."""
    out = {}
    for item in sources:
        sid = item.get("id")
        if not isinstance(sid, str):
            continue
        name = organisation(item)
        words = {_plain(word) for word in re.split(r"[\s'’.-]+", name)} | {_plain(name)}
        for token in (sid, _FINGERPRINT.sub("", sid)):
            if len(token) > 1 and _CODE.search(token) and _plain(token) not in words:
                out.setdefault(token, name)
    return out


def id_pattern(ids):
    """Regular expression of the ids as whole words, longest first; None without ids."""
    if not ids:
        return None
    return re.compile(r"(?<![\w-])(?:" + "|".join(re.escape(i) for i in sorted(ids, key=len, reverse=True)) + r")(?![\w-])")


def prose(data):
    """(path, text) of every written text of the snapshot (ids, dates, units and codes left out)."""
    for block in _PROSE_BLOCKS:
        if block in data:
            yield from _prose(data[block], block)
    notes = (data.get("edition") or {}).get("notes")
    if isinstance(notes, str):
        yield "edition.notes", notes


def _prose(value, path):
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, inner in value.items():
            if key not in _NOT_PROSE:
                yield from _prose(inner, path + "." + key)
    elif isinstance(value, list):
        for n, inner in enumerate(value):
            yield from _prose(inner, path + "[" + str(n) + "]")


def _check_prose(data):
    pattern = id_pattern(prose_ids(data["sources"]))
    if pattern is None:
        return []
    warnings = []
    for path, text in prose(data):
        found = list(dict.fromkeys(pattern.findall(text)))
        if found:
            warnings.append(path + " : identifiant interne de source dans le texte (" + ", ".join(found) + ")")
    return warnings


# --- validation --------------------------------------------------------------------------------------------

def refuse_before_06(data):
    """In 0.4 and 0.5, no 0.6 block: it would not be validated."""
    if at_least(data.get("schema_version"), "0.4") and not at_least(data.get("schema_version"), "0.6") and BLOCK in data:
        raise ValueError('Blocs 0.6 présents (quant) : schema_version "0.6" obligatoire')


def validate_v6(data, sources, cutoff, stage="full"):
    """Check the 0.6 additions; ``data`` is the snapshot the older rules read (written blocks left out at
    stage « data »), ``sources`` maps id → source, ``cutoff`` is the edition time."""
    check_quant(data, sources, cutoff)
    return _check_prose(data) if stage == "full" else []

