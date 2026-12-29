"""Display model of the computed ``quant`` block (schema 0.6): markets table, curves, rotation, breadth, movers…

Pure functions, French texts, unescaped. Figures are rounded once, here; signs are always written, and a
colour never stands alone (word, sign or arrow). A level of the 12 markets is printed in the tiles only:
the markets table shows their horizons. Every block is empty or None when its data are absent.
"""
from __future__ import annotations

import re
from datetime import date
from statistics import mean

from .config import instrument_spec
from .engine import MARKETS
from .fmt import NB, _round, change_text, date_words, day_label, direction, number, shown, to_paris, typo
from .schema_v6 import note, rows, source_ids
from .view_production import table_markets

ARROWS = {1: "▲", -1: "▼", 0: "="}
DECIMALS = {"%": 2, "pb": 0, "pts": 2}
COLUMNS = (("1d", "1 j"), ("5d", "5 j"), ("mtd", "Mois"), ("ytd", "Année"), ("dist_high_52w", "Haut 52 s."))
# Steps of the heat colouring: light, medium, strong (on the displayed value, by unit and horizon).
HEAT = {
    "%": {"1d": (0.25, 1, 2.5), "5d": (0.5, 2, 5), "1m": (0.75, 3, 7), "mtd": (0.75, 3, 7), "3m": (1.5, 6, 15),
          "ytd": (2, 8, 20), "dist_high_52w": (3, 10, 20), "rel": (0.25, 1, 3)},
    "pb": {"1d": (2, 5, 10), "5d": (4, 10, 20), "1m": (5, 15, 30), "mtd": (5, 15, 30), "3m": (8, 25, 50),
           "ytd": (10, 40, 80), "dist_high_52w": (10, 40, 80), "rel": (2, 5, 10)},
    "pts": {"1d": (0.5, 1.5, 3), "5d": (1, 2.5, 5), "1m": (1, 3, 6), "mtd": (1, 3, 6), "3m": (1.5, 4, 8),
            "ytd": (2, 5, 10), "dist_high_52w": (2, 6, 12), "rel": (0.5, 1.5, 3)}}
QUADRANTS = {"leader": ("En tête", "up"), "improving": ("S'améliore", "good"), "weakening": ("Faiblit", "warn"),
             "lagging": ("En retard", "down")}
QUADRANT_NOTE = ("Rel. : performance relative à l'indice, sur 1 mois et sur 3 mois. Quadrant : en tête, positive sur les deux ; "
                 "s'améliore, sur 1 mois seulement ; faiblit, sur 3 mois seulement ; en retard, sur aucun.")
MARKETS_NOTE = ("12 marchés suivis : niveau et variation du jour dans les tuiles de la partie 1 (ici ▲ hausse, ▼ baisse, "
                "= sous le seuil). Mois et année : depuis la dernière clôture de la période précédente ; haut 52 s. : écart au "
                "plus haut de 52 semaines. Taux : points de base. Teinte : ampleur ; le signe donne le sens.")
VOLUME_NOTE = "Volume : rapport à la moyenne de 20 séances."
REASON_NOTE = " Raison citée seulement quand une source la donne."
TECHNICAL_NOTE = ("▲ cours au-dessus de la moyenne mobile (ou MACD au-dessus de son signal), ▼ au-dessous, = au niveau. "
                  "Bas – haut : vingt séances avant la dernière. Indicateurs descriptifs, sans valeur prédictive.")
COUNTRIES = {"US": "États-Unis", "DE": "Allemagne", "UK": "Royaume-Uni", "JP": "Japon", "FR": "France",
             "IT": "Italie"}
CHART_COUNTRIES = ("US", "DE")
GROUP_TITLES = {"actions": "Actions", "taux": "Taux", "devises": "Devises",
                "matieres_premieres": "Matières premières",
                "volatilite": "Volatilité", "credit": "Crédit", "cryptoactifs": "Cryptoactifs"}
MAX_MOVERS = 5
MAX_IDEA_DAYS = 3                        # days of open ideas named one by one, the last first
MAX_EARNINGS_DAY = 6
ENOUGH_SMA = "50"                        # an instrument without its 50-day average has not enough history
MONTHS = ("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")
_TENOR = re.compile(r"(\d+)([MY])")


# --- small helpers -----------------------------------------------------------------------------

def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _unit(unit):
    return "pb" if unit == "bp" else unit


def _t(text):
    return typo(text) if isinstance(text, str) and text.strip() else None


def signed(value, unit="%", decimals=None, with_unit=True):
    """« +0,62 % », « −3 pb »; None without value."""
    if not _finite(value):
        return None
    unit = _unit(unit)
    text = number(value, DECIMALS[unit] if decimals is None else decimals, sign=True)
    return text + (NB + unit if with_unit else "")


def _shown(value, unit, decimals=None):
    """The value as displayed (for signs and heat)."""
    return _round(value, DECIMALS[_unit(unit)] if decimals is None else decimals)


def heat(value, unit, horizon):
    """Signed step of the heat colouring, from -3 to 3; 0 below the first threshold or without value."""
    if not _finite(value):
        return 0
    size = abs(value)
    level = sum(size >= step for step in HEAT[_unit(unit)][horizon])
    return level if value > 0 else -level


def cell(value, unit, horizon, decimals=None):
    """{"text", "heat"} of one figure; the text is None without value."""
    text = signed(value, unit, decimals)
    return {"text": text, "heat": heat(_shown(value, unit, decimals), unit, horizon) if text else 0}


def day_text(value):
    """« 02/12 » of an ISO date or time (Paris); None when absent or unreadable."""
    if not isinstance(value, str) or not value:
        return None
    try:
        day = date.fromisoformat(value) if len(value) == 10 else to_paris(value).date()
    except ValueError:
        return None
    return day.strftime("%d/%m")


def contract_text(item):
    """« févr. 27 » for a future, None otherwise."""
    contract = item.get("contract") if isinstance(item.get("contract"), dict) else {}
    match = re.fullmatch(r"(\d{4})-(\d{2})", contract.get("month") or "")
    return MONTHS[int(match.group(2)) - 1] + " " + match.group(1)[2:] if match else None


def _label(code, cfg, given=None):
    """Label of the configuration, else the one the block gives."""
    spec = instrument_spec(code, cfg)
    return spec["label"] if spec else _t(given) or code


BLOCK_NAMES = {"horizons": "horizons", "sparklines": "courbes de 60 séances", "curves": "courbes de taux",
               "rotation": "rotation",
               "styles": "styles", "breadth": "largeur", "movers": "plus fortes variations",
               "ideas": "trading ideas",
               "volatility": "volatilité",
               "correlations": "corrélations", "technicals": "indicateurs techniques",
               "earnings": "résultats attendus"}


def sentence(text):
    """A note as a sentence: capital letter, full stop; None without text."""
    text = _t(text)
    return text[:1].upper() + text[1:].rstrip(" .") + "." if text else None


def block_note(quant, name):
    """Note of a computed block, as a sentence."""
    return sentence(note(quant, name))


def absent_line(quant):
    """« Calculs absents : largeur (raison) ; … » of the sub-blocks the engine could not compute; None without any."""
    missing = [(name, note(quant, name)) for name in BLOCK_NAMES if not (quant or {}).get(name)]
    texts = [BLOCK_NAMES[name] + " (" + _t(why).rstrip(" .") + ")" for name, why in missing if why]
    return "Calculs absents : " + " ; ".join(texts) + "." if texts else None


def computed_from(quant):
    """{source id: [names of the computed blocks it feeds]} (the sparklines go with the horizons)."""
    out = {}
    for name in BLOCK_NAMES:
        if name == "sparklines" or not (quant or {}).get(name):
            continue
        for ref in source_ids(quant, name):
            out.setdefault(ref, []).append(BLOCK_NAMES[name])
    return out


# --- tiles ---------------------------------------------------------------------------------------

def sparklines(quant):
    """{code: closes} of the series long enough to draw (two points)."""
    block = (quant or {}).get("sparklines")
    block = block if isinstance(block, dict) else {}
    return {code: list(v) for code, v in block.items() if isinstance(v, list) and len(v) >= 2}


# --- markets table -------------------------------------------------------------------------------

def _group(row, code, cfg):
    spec = instrument_spec(code, cfg)
    key = (spec or {}).get("asset_class") or row.get("group")
    return GROUP_TITLES.get(key, _t(key) if isinstance(key, str) else None) or "Autres"


def _horizon_cells(row, unit):
    """Cells of the horizons: two decimals for a day, one beyond (basis points stay whole)."""
    out = {}
    for key, _head in COLUMNS:
        decimals = None if key == "1d" or _unit(unit) == "pb" else 1
        out[key] = cell(row.get(key), unit, key, decimals)
    return out


def _session(horizon, spec):
    """(« Séance du 01/12 : ▲ +4,81 % », direction) of the last session of a price of the morning; (None, None)
    without it."""
    session = horizon.get("session")
    if not session or not _finite(session.get("change")) or not day_text(session.get("date")):
        return None, None
    unit = _unit(horizon["unit"])
    way = direction(shown(session["change"], unit), spec["threshold"])
    return ("Séance du " + day_text(session["date"]) + " : " + {1: "▲", -1: "▼", 0: "►"}[way] + " "
            + change_text(session["change"], unit), way)


def sessions(quant, cfg):
    """{code: line of the last session} of the markets shown at their price of the morning."""
    lines = {r["instrument"]: _session(r, instrument_spec(r["instrument"], cfg))[0]
             for r in rows(quant, "horizons") if r["instrument"] in MARKETS}
    return {code: line for code, line in lines.items() if line}


def _market_row(code, item, horizon, tile, cfg):
    spec = instrument_spec(code, cfg) or {}
    unit = _unit((horizon or {}).get("unit") or spec.get("change_unit") or "%")
    core, valued = code in MARKETS, item is not None and item.get("value") is not None
    out = {"code": code, "label": spec.get("label") or (horizon or {}).get("label") or code, "core": core,
           "cells": _horizon_cells(horizon or {}, unit), "contract": contract_text(item or {}),
           "reason": _t((horizon or {}).get("reason")), "level": None, "observed": None}
    if core:
        way = (tile or {}).get("direction")
        if way is None and horizon:
            way = _session(horizon, spec)[1]
        out["cells"]["1d"] = {"text": ARROWS.get(way), "heat": way or 0}
    elif valued:
        decimals = spec["decimals"] if isinstance(spec.get("decimals"), int) else 2
        out["level"] = number(item["value"], decimals) + (NB + spec["unit"] if spec.get("unit") else "")
        out["observed"] = day_text(item.get("asof"))
        if _finite(item.get("change_value")):
            out["cells"]["1d"] = cell(item["change_value"], item.get("change_unit") or unit, "1d")
    return out


def markets_table(report, tiles, cfg):
    """Every collected market by asset class: level (extended markets only), then the horizons."""
    table = table_markets(report)
    band = {m["instrument"] for m in report.get("markets_ext") or []} - {m["instrument"] for m in table}
    horizons = {row["instrument"]: row for row in rows(report.get("quant"), "horizons")
                if row["instrument"] not in band}
    items = {m["instrument"]: m for m in report["markets"] + table}
    by_tile = {t["code"]: t for t in tiles}
    codes = [c for c, m in items.items() if m.get("value") is not None] + [c for c in horizons if c not in items]
    if not any(c in horizons or c not in MARKETS for c in codes):
        return None
    groups = {}
    for code in codes:
        row = _market_row(code, items.get(code), horizons.get(code), by_tile.get(code), cfg)
        groups.setdefault(_group(horizons.get(code) or {}, code, cfg), []).append(row)
    order = list(GROUP_TITLES.values())
    titles = sorted(groups, key=lambda t: order.index(t) if t in order else len(order))
    reasons = list(dict.fromkeys(r["label"] + " : " + r["reason"] for t in titles for r in groups[t] if r["reason"]))
    return {"groups": [{"title": t, "rows": groups[t]} for t in titles], "note": MARKETS_NOTE,
            "reasons": reasons, "block_note": block_note(report.get("quant"), "horizons")}


# --- curves ---------------------------------------------------------------------------------------

def _tenor(text):
    """(years, « 2 ans ») of a tenor code."""
    match = _TENOR.fullmatch(text or "")
    n, unit = int(match.group(1)), match.group(2)
    return (n, str(n) + NB + ("an" if n == 1 else "ans")) if unit == "Y" else (n / 12, str(n) + NB + "mois")


def _panel(country, points):
    points = sorted(points, key=lambda p: _tenor(p["tenor"])[0])
    latest = [(*_tenor(p["tenor"]), p["value"]) for p in points]
    before = [(*_tenor(p["tenor"]), p["prev_1m"]) for p in points if _finite(p.get("prev_1m"))]
    days = [d for d in (day_text(p.get("asof")) for p in points) if d]
    changes = [(_tenor(p["tenor"])[1], signed((p["value"] - p["prev_1m"]) * 100, "pb")) for p in points
               if _finite(p.get("prev_1m"))]
    return {"title": COUNTRIES.get(country, country), "latest": latest, "before": before if len(before) > 1 else [],
            "changes": changes,
            "latest_label": days[-1] if days else "dernier", "before_label": "un mois plus tôt"}


def _curve_row(row):
    changes = row.get("changes") or {}
    value = (lambda key: (changes.get(key) or {}).get("value"))
    return {"label": _t(row["label"]), "value": number(row["value"], 0) + NB + "pb",
            "cells": [cell(value("1d"), "pb", "1d"), cell(value("1w"), "pb", "5d"), cell(value("1m"), "pb", "1m")]}


def curves(quant):
    """Yield curves (US and Germany: latest and one month before), slopes and spreads; None without data."""
    block = (quant or {}).get("curves")
    if not isinstance(block, dict):
        return None
    by_country = {}
    for point in block.get("points") or []:
        by_country.setdefault(point["country"], []).append(point)
    panels = [_panel(c, by_country[c]) for c in CHART_COUNTRIES if len(by_country.get(c, [])) > 1]
    entries = (block.get("slopes") or []) + (block.get("spreads") or [])
    table = [_curve_row(r) for r in entries if _finite(r.get("value"))]
    absent = [_t(r["label"]) + (" (" + _t(r["reason"]) + ")" if _t(r.get("reason")) else "")
              for r in entries if not _finite(r.get("value"))]
    if not (panels or table):
        return None
    missing = ["Non calculés : " + " ; ".join(absent) + "." if absent else None, block_note(quant, "curves")]
    return {"panels": panels, "rows": table, "missing": " ".join(x for x in missing if x) or None}


# --- rotation, styles, breadth ---------------------------------------------------------------------

ROTATION_COLUMNS = (("1d", "1 j", "1d", 2), ("5d", "5 j", "5d", 1), ("1m", "1 mois", "1m", 1),
                    ("3m", "3 mois", "3m", 1),
                    ("ytd", "Année", "ytd", 1), ("rel_1m", "Rel. 1 m.", "rel", 1), ("rel_3m", "Rel. 3 m.", "rel", 1))


def _rotation_row(row, sparks):
    word, tone = QUADRANTS.get(row.get("quadrant"), (None, None))
    return {"label": _t(row["label"]), "code": row["code"], "quadrant": word, "tone": tone,
            "spark": sparks.get(row["code"]),
            "cells": [cell(row.get(key), "%", horizon, decimals) for key, _h, horizon, decimals in ROTATION_COLUMNS]}


def _benchmark(group, sparks):
    """(name of the reference index, its row or None)."""
    row = group.get("benchmark_row")
    if not isinstance(row, dict):
        return group.get("benchmark"), None
    shown = _rotation_row(dict(row, label=_t(row.get("label")) or group.get("benchmark"), code=row.get("code")),
                          sparks)
    return shown["label"], shown


def rotation(quant):
    """One table per universe, ordered by the rank over one month."""
    sparks, out = sparklines(quant), []
    for group in rows(quant, "rotation"):
        found = sorted(group.get("rows") or [], key=lambda r: (r.get("rank_1m") is None, r.get("rank_1m") or 0))
        if found:
            name, index = _benchmark(group, sparks)
            out.append({"title": _t(group.get("label")) or group["universe"], "benchmark": name, "index": index,
                        "asof": day_text(group.get("asof")), "rows": [_rotation_row(r, sparks) for r in found],
                        "note": sentence(group.get("note"))})
    return out


def styles(quant):
    return [{"label": _t(r["label"]), "codes": " / ".join(r.get("codes") or []),
             "cells": [cell(r.get("rel_1d"), "%", "1d", 2), cell(r.get("rel_5d"), "%", "5d", 1),
                       cell(r.get("rel_1m"), "%", "1m", 1)]} for r in rows(quant, "styles")]


def _share(value):
    return number(value, 0) + NB + "%" if _finite(value) else None


def _pair(a, b):
    return None if a is None and b is None else (str(a) if a is not None else "–") + " / " + (str(b) if b is not None
                                                                                              else "–")


def breadth(quant):
    """Rising and falling members, share above the averages, new extremes, equal-weight and median change."""
    out = []
    for r in rows(quant, "breadth"):
        up, down, flat = (r.get(k) or 0 for k in ("advancers", "decliners", "unchanged"))
        total = up + down + flat
        out.append({"index": _t(r["index"]), "asof": day_text(r.get("asof")),
                    "counts": _pair(r.get("advancers"), r.get("decliners")),
                    "shares": (up / total, flat / total, down / total) if total else None,
                    "ma50": _share(r.get("above_ma50_pct")), "ma200": _share(r.get("above_ma200_pct")),
                    "extremes": _pair(r.get("new_high_52w"), r.get("new_low_52w")),
                    "equal": cell(r.get("equal_weight_1d"), "%", "1d"), "median": cell(r.get("median_1d"), "%", "1d"),
                    "coverage": (str(r["covered"]) + " / " + str(r["members"])
                                 if r.get("covered") is not None and r.get("members") is not None else None)})
    return out


# --- movers -----------------------------------------------------------------------------------------

def _mover(row, links):
    ratio = row.get("volume_ratio")
    return {"name": row.get("name") or row["ticker"], "ticker": row["ticker"], "sector": _t(row.get("sector")),
            "change": cell(row["change_1d"], "%", "1d"),
            "volume": "×" + NB + number(ratio, 1) if _finite(ratio) else None,
            "reason": _t(row.get("reason")), "links": links(row.get("source_ids"))}


def movers_note(groups):
    told = any(row["reason"] for group in groups for row in group["up"] + group["down"])
    return VOLUME_NOTE + (REASON_NOTE if told else "")


def movers(quant, links):
    """Largest moves of each universe, at most MAX_MOVERS each way, each company with the sector of its first index;
    ``links``: source ids → links."""
    out, sectors = [], {}
    for group in rows(quant, "movers"):
        sides = {side: [_mover(r, links) for r in (group.get(side) or [])[:MAX_MOVERS]] for side in ("up", "down")}
        for row in sides["up"] + sides["down"]:
            row["sector"] = sectors.setdefault(row["name"], row["sector"])
        if sides["up"] or sides["down"]:
            out.append({"universe": _t(group["universe"]), "asof": day_text(group.get("asof"))} | sides)
    return out


# --- trading ideas ------------------------------------------------------------------------------------

def _many(count, noun):
    """« 1 séance », « 3 351 cas »."""
    return number(count, 0) + " " + noun + ("s" if count > 1 and not noun.endswith("s") else "")


def _gap(value, decimals=1, sign=True):
    """« +1,1 point », « 17 points »: a difference of performances."""
    return number(value, decimals, sign=sign) + " point" + ("s" if abs(_round(value, decimals)) >= 2 else "")


def _idea_title(group):
    count, status = group["crossed"], "aucune nouvelle idée"
    crossed = _many(count, "valeur") + (" franchissent" if count > 1 else " franchit") + " le seuil"
    if group["new"]:
        status = crossed
    elif count:
        status += " (" + crossed + ", il en faut " + str(group["rule"]["min_names"]) + ")"
    return " · ".join((_t(group["universe"]), "séance du " + day_text(group["date"]), status))


def _open_ideas(days):
    """The last days one by one with the change of each stock, the older ones by their mean."""
    parts, words = [], [" (écart moyen avec les autres valeurs : "]           # in full once

    def average(chosen):
        gaps = [row["relative"] for day in chosen for row in day["rows"] if row["relative"] is not None]
        return (words.pop() if words else " (écart : ") + _gap(mean(gaps)) + ")" if gaps else ""

    def since_then(row):
        return " " + signed(row["change"], decimals=1) if row["change"] is not None else " (non mesurée, cours suspect)"
    for day in days[:MAX_IDEA_DAYS]:
        names = [(row.get("name") or row["ticker"]) + (since_then(row) if day["sessions"] else "")
                 + (" (invalidée)" if row.get("invalidated") else "") for row in day["rows"]]
        since = "depuis " + _many(day["sessions"], "séance") if day["sessions"] else "suivi à partir de la dernière clôture"
        parts.append(day_text(day["date"]) + ", " + since + " : " + ", ".join(names)
                     + (average([day]) if day["sessions"] else ""))
    older = days[MAX_IDEA_DAYS:]
    if older:
        gone = sum(bool(row.get("invalidated")) for day in older for row in day["rows"])
        parts.append("et " + _many(len(older), "jour") + " plus ancien" + "s" * (len(older) > 1) + average(older)
                     + (", " + _many(gone, "idée") + " invalidée" + "s" * (gone > 1) if gone else ""))
    return ["**En cours.** " + " ; ".join(parts) + "."] if parts else []


def _record_of_ideas(group):
    closed, record, text = group["closed"], group["record"], "**Bilan, en écart avec la moyenne des valeurs.** "
    if closed:
        lost = closed.get("unmeasured")
        text += ("Depuis le " + date.fromisoformat(closed["since"]).strftime("%d/%m/%Y") + ", sur les membres actuels, "
                 + _many(closed["n"], "idée") + " à terme : " + _gap(closed["mean"]) + " en moyenne, " + number(closed["won_pct"], 0)
                 + NB + "% au-dessus, la pire à " + _gap(closed["worst"], 0)
                 + (", " + str(lost) + " non mesurée" + "s" * (lost > 1) + " (cours suspect)" if lost else "") + ". ")
    return [text + "Sur dix ans (" + str(record["since"]) + "-" + str(record["until"]) + ", " + _many(record["cases"], "cas") + ") : "
            + _gap(record["gain"]) + ", " + number(record["won_pct"], 0) + NB + "% au-dessus, un cas sur vingt à "
            + _gap(record["worst"], 0) + " ou moins."]


def ideas(quant, links):
    """Trading ideas of each universe: the new ones with their levels, the follow-up of the open ones, the record of the rule."""
    due, out = {row["ticker"]: day_text(row["date"]) for row in rows(quant, "earnings")}, []
    for group in rows(quant, "ideas"):
        new = [{"name": row.get("name") or row["ticker"], "ticker": row["ticker"], "sector": _t(row.get("sector")),
                "fall": cell(row["fall"], "%", "5d", 1), "results": due.get(row["ticker"]),
                "volume": "×" + NB + number(row["volume_ratio"], 1) if _finite(row.get("volume_ratio")) else None,
                "reason": _t(row.get("reason")), "links": links(row.get("source_ids"))}
               | {key: number(row[key], 2) + NB + group["currency"] for key in ("reference", "before", "invalid")}
               for row in group["new"]]
        out.append({"universe": _t(group["universe"]), "title": _idea_title(group), "new": new,
                    "lines": _open_ideas(group["open"]) + _record_of_ideas(group)})
    return out


def ideas_note(quant):
    """The rule of the ideas with its settings; None without the block."""
    group = next(iter(rows(quant, "ideas")), None)
    if group is None:
        return None
    rule = group["rule"]
    return ("Règle fixe : une valeur a perdu " + number(rule["fall_pct"], 0) + NB + "% ou plus en " + str(rule["fall_sessions"])
            + " séances, pour la première fois et le même jour que d'autres (" + str(rule["min_names"]) + " valeurs au moins) ; les "
            + str(rule["top"]) + " au volume relatif le plus faible sont montrées. Hypothèse : un rebond contre la moyenne des valeurs, "
            "mesuré sur " + str(rule["horizon"]) + " séances à partir de la clôture qui suit l'édition ; elle est invalidée "
            + number(rule["invalid_pct"], 0) + NB + "% sous le dernier cours. Avantage mince, mesuré sans frais ni dividendes. "
            "Cause citée seulement quand une source la donne. Ce ne sont ni conseil ni ordre.")


# --- volatility and correlations -----------------------------------------------------------------------

def _term_text(ratio):
    if not _finite(ratio):
        return None
    words = ("structure normale (échéances courtes moins chères)" if ratio < 1
             else "structure inversée (échéances courtes plus chères)" if ratio > 1 else "structure plate")
    return "VIX / VIX 3 mois : " + number(ratio, 2) + ", " + words + "."


def volatility(quant, cfg, vix_in_table):
    """Term structure, percentile and realised volatilities; the VIX level stays in the markets table."""
    block = (quant or {}).get("volatility")
    if not isinstance(block, dict):
        return None
    lines = []
    if _finite(block.get("vix")) and not vix_in_table:
        previous = " (veille : " + number(block["vix_prev"], 2) + ")" if _finite(block.get("vix_prev")) else ""
        lines.append("VIX : " + number(block["vix"], 2) + previous + ".")
    lines.append(_term_text(block.get("term_ratio")))
    if _finite(block.get("vix_pctile_1y")):
        lines.append("VIX : " + number(block["vix_pctile_1y"], 0)
                     + "e centile sur un an (0 : plus bas, 100 : plus haut).")
    realised = [{"label": _label(r["instrument"], cfg, r.get("label")),
                 "vol20": _share1(r.get("vol20"), r.get("unit")),
                 "vol60": _share1(r.get("vol60"), r.get("unit"))}
                for r in block.get("realised") or [] if _finite(r.get("vol20")) or _finite(r.get("vol60"))]
    lines = [line for line in lines if line]
    return {"lines": lines, "realised": realised,
            "note": block_note(quant, "volatility")} if lines or realised else None


def _share1(value, unit):
    return number(value, 1) + NB + _unit(unit or "%") if _finite(value) else None


def _moved(pair):
    if not (_finite(pair.get("value")) and _finite(pair.get("value_prev"))):
        return 0
    return abs(pair["value"] - pair["value_prev"])


def correlations(quant, cfg):
    """Lower-triangle matrix of the correlations, and the pairs that changed most since the previous window."""
    block = (quant or {}).get("correlations")
    pairs = [p for p in (block or {}).get("pairs") or []
             if _finite(p.get("value"))] if isinstance(block, dict) else []
    if not pairs:
        return None
    names = list(dict.fromkeys(code for p in pairs for code in (p["a"], p["b"])))
    given = {p[side]: p.get("label_" + side) for p in pairs for side in ("a", "b")}
    values = {frozenset((p["a"], p["b"])): p["value"] for p in pairs}
    matrix = [[None if j >= i else values.get(frozenset((a, b))) for j, b in enumerate(names)] for i,
              a in enumerate(names)]
    changed = sorted((p for p in pairs if _moved(p) >= 0.2), key=_moved, reverse=True)[:3]
    texts = [_label(p["a"], cfg, p.get("label_a")) + " / " + _label(p["b"], cfg, p.get("label_b")) + " : "
             + number(p["value_prev"], 2, sign=True) + " → " + number(p["value"], 2, sign=True) for p in changed]
    counts = [p["n"] for p in pairs if isinstance(p.get("n"), int)]
    return {"labels": [_label(code, cfg, given[code]) for code in names], "matrix": matrix, "window": block["window"],
            "n": min(counts) if counts else None,
            "changes": "Plus forts changements depuis la fenêtre précédente : " + " ; ".join(texts) + "." if texts
            else None,
            "note": block_note(quant, "correlations")}


def correlation_text(value):
    """« +0,62 », « −0,21 » (two decimals, U+2212)."""
    return number(value, 2, sign=True) if _finite(value) else ""


# --- technicals ------------------------------------------------------------------------------------------

def _summaries(report):
    """(code, summary) of the technical summaries: ``quant.technicals``, else those of the engine."""
    block = (report.get("quant") or {}).get("technicals")
    if isinstance(block, dict) and "rows" not in block and "items" not in block:
        return [(code, s) for code, s in block.items() if isinstance(s, dict)]
    found = [(r["instrument"], r) for r in rows(report.get("quant"), "technicals")]
    return found or list(((report.get("analytics") or {}).get("technicals") or {}).items())


def _sma(summary, n):
    table = summary.get("price_vs_sma") or {}
    word = table.get(str(n), table.get(n))
    return {"au-dessus": 1, "au niveau": 0, "au-dessous": -1}.get(word)


def _technical_row(code, s, cfg):
    spec, unit = instrument_spec(code, cfg) or {}, _unit(s.get("change_unit") or "%")
    decimals = spec["decimals"] if isinstance(spec.get("decimals"), int) else 2
    level = (lambda x: number(x, decimals) if _finite(x) else None)
    macd = (s.get("macd") or {}).get("hist") if isinstance(s.get("macd"), dict) else None
    band = " – ".join(x for x in (level(s.get("support")), level(s.get("resistance"))) if x)
    return {"code": code, "label": spec.get("label") or _t(s.get("label")) or code,
            "trend": [_sma(s, n) for n in (20, 50, 200)],
            "rsi": number(s["rsi14"], 0) if _finite(s.get("rsi14")) else None,
            "macd": None if not _finite(macd) else 1 if macd > 0 else -1 if macd < 0 else 0,
            "hv20": number(s["hv20"], 1) + NB + unit if _finite(s.get("hv20")) else None,
            "momentum": cell(s.get("momentum20"), unit, "1m", None if unit == "pb" else 1), "band": band or None}


def technicals(report, cfg):
    """Rows of the instruments with enough history; the others named on one line."""
    if report.get("analytics") is None:
        return None
    full, short = [], []
    for code, s in _summaries(report):
        enough = _finite(s.get("rsi14")) and _sma(s, ENOUGH_SMA) is not None
        (full if enough else short).append((code, s))
    if not (full or short):
        return None
    names = [_label(code, cfg, s.get("label")) + (" (" + str(s["n"]) + ")" if isinstance(s.get("n"), int) else "")
             for code, s in short]
    return {"rows": [_technical_row(code, s, cfg) for code, s in full],
            "note": block_note(report.get("quant"), "technicals"),
            "short": "Historique insuffisant (nombre de séances) : " + ", ".join(names) + "." if names else None}


# --- earnings ------------------------------------------------------------------------------------------------

def earnings(quant):
    """Company results by day, largest market capitalisations first, at most MAX_EARNINGS_DAY a day."""
    by_day = {}
    for r in rows(quant, "earnings"):
        by_day.setdefault(r["date"], []).append(r)
    out = []
    for iso in sorted(by_day):
        found = sorted(by_day[iso], key=lambda r: -(r.get("marketcap_usd") or 0))
        texts = [(r.get("name") or r["ticker"]) + (" (" + r["timing"] + ")" if _t(r.get("timing")) else "")
                 for r in found]
        day = date.fromisoformat(iso)
        rest = len(texts) - MAX_EARNINGS_DAY
        out.append({"day": day_label(day), "day_words": date_words(day), "names": texts[:MAX_EARNINGS_DAY],
                    "more": rest if rest > 0 else 0})
    return out

