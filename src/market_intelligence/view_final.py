"""Display model of the final edition (schema 0.6): the computed blocks, and the older ones made short.

``overlay`` completes the model of ``view.build_view``; ``clean`` prepares the report before it is read:
an internal source id in a text becomes the name of its organisation, a quotation the fonts cannot draw
is dropped and the sentence kept. Nothing is lost: the full texts and figures stay in the JSON report.
"""
from __future__ import annotations

import copy
import re
from collections import Counter
from datetime import date

from . import view_quant as vq
from .config import instrument_spec
from .fmt import NB, day_label, hour_text, to_paris
from .fonts import _NON_LATIN
from .provenance import organisation
from .schema_v6 import _NOT_PROSE, _PROSE_BLOCKS, id_pattern, prose_ids

PART_BLOCKS = (
    ("stamp", "degraded", "diagnostic", "regime", "weather", "tile_rows", "morning", "key_event", "watchlist",
     "sectors_watch"),
    ("releases", "headlines", "macro", "upcoming"),
    ("summary", "curves", "derived", "markets_table", "rotation", "styles", "breadth", "movers", "technicals",
     "volatility", "correlations", "comovements", "readings"),
    ("scenarios", "cross_signal", "learning"),
    ("sectors", "opportunities", "portfolio", "exposures", "registers"),
    ("agenda_rows", "earnings", "provenance_families", "sources", "collection", "limits", "production",
     "warning_groups"),
)
MAX_SECTORS, MAX_SECTOR_LINES = 6, 5
SCENARIO_HEADS = ("Hypothèse", "Justification", "Déclencheurs", "Impacts", "Horizon", "Invalidation")
SCENARIO_LIMITS = (190, 150, 120, 130, 70, 130)         # characters
SHORT_UNIT = 4                         # longer units are written once, under the indicator
LEGEND = ("Gris : variation sous le seuil (actions 0,25 %, taux 2 pb, EUR/USD 0,20 %, or et pétrole 0,30 %). Courbe : "
          "60 séances, sans échelle. Pastille : confiance (partie 6). Heures de Paris, observations non simultanées.")
CALCULATED_NOTE = "Surprise = réalisé − consensus ; variation = réalisé − précédent (révisé s'il existe) ; calculées."
SECTOR_HEADS = (("Nature", "nature_rationale"), ("Catalyseurs", "catalysts"), ("Risques", "risks"),
                ("Relatif", "relative_performance"), ("Sociétés", "exposed"))
CLASS_WORDS = {"official": "officielle", "press": "presse", "aggregator": "agrégateur", "calendar": "calendrier",
               "estimate": "estimation"}
CONFIDENCE_ORDER = ("élevée", "moyenne", "faible")
_QUOTES = re.compile(r"«[^«»]*»|“[^“”]*”|\"[^\"]*\"|「[^「」]*」|『[^『』]*』")
_PLACEHOLDER = re.compile(r"\(?\s*citation en langue originale[^()«»]*\)?", re.IGNORECASE)
_PARENTHESIS = re.compile(r"\s*\([^()]*\)")
_PREFIX = re.compile(r"^([^:]{2,60}?) : (.+)$", re.DOTALL)
_ANALYTICS = ("scenarios", "sectors", "opportunities", "releases")
_KEPT = _NOT_PROSE | {"url", "key", "when", "links", "org", "reference_text", "horizon_text"}


# --- texts ---------------------------------------------------------------------------------------

def drop_foreign(text):
    """The text without the quotations (and the runs) no font of the report can draw, tidied."""
    short = _QUOTES.sub(lambda m: "" if _NON_LATIN.search(m.group(0)) else m.group(0), text)
    short = _NON_LATIN.sub("", _PLACEHOLDER.sub("", short))
    if short == text:
        return text
    short = re.sub(r"\(\s*[,;:]*\s*\)|«\s*»", "", short)
    short = re.sub(r"\s*:\s*(?=[;.,)]|$)", "", short)
    short = re.sub(r"\s+([.,)])", r"\1", re.sub(r"[ \t]{2,}", " ", short))
    return re.sub(r"^[\s,;:.]+", "", short).strip()


def _cleaner(sources):
    names = prose_ids(sources)
    pattern = id_pattern(names)

    def clean_text(text):
        return drop_foreign(pattern.sub(lambda m: names[m.group(0)], text) if pattern else text)
    return clean_text


def _map(value, change, kept=frozenset()):
    if isinstance(value, str):
        return change(value)
    if isinstance(value, dict):
        return {k: v if k in kept else _map(v, change, kept) for k, v in value.items()}
    return [_map(v, change, kept) for v in value] if isinstance(value, list) else value


def clean(report):
    """Copy of the report whose written texts carry neither internal source ids nor unreadable quotations;
    a claim left empty is dropped."""
    change, out = _cleaner(report["sources"]), dict(report)
    for block in _PROSE_BLOCKS:
        if block in out:
            out[block] = _map(out[block], change, _NOT_PROSE)
    for block in ("summary", "macro"):
        out[block] = [item for item in out[block] if item["text"].strip()]
    if isinstance(out.get("analytics"), dict):
        out["analytics"] = out["analytics"] | {key: _map(out["analytics"][key], change, _KEPT) for key in _ANALYTICS}
    if isinstance((out.get("quant") or {}).get("movers"), list):
        out["quant"] = out["quant"] | {"movers": _map(copy.deepcopy(out["quant"]["movers"]), drop_foreign,
                                                        {"ticker", "asof", "source_ids"})}
    out["headlines"] = [dict(h, title=drop_foreign(h["title"])) for h in out.get("headlines") or []]
    out["headlines"] = [h for h in out["headlines"] if sum(c.isalpha() for c in h["title"]) > 2]
    return out


def clamp(text, limit):
    """The text cut at a word, with « … », when it is longer than ``limit`` characters."""
    if not text or len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:.")
    return cut + "…"


def _label(code, cfg):
    spec = instrument_spec(code, cfg)
    return spec["label"] if spec else code


# --- part 1 -----------------------------------------------------------------------------------------

def _tiles(view, report):
    """Tiles with their sparkline and contract month; the horizons live in the markets table."""
    sparks = vq.sparklines(report.get("quant"))
    items = {m["instrument"]: m for m in report["markets"]}
    for tile in view["tiles"]:
        contract = vq.contract_text(items.get(tile["code"], {}))
        tile["label"] += " · " + contract if contract else ""
        tile["spark"] = sparks.get(tile["code"]) if tile["value_text"] not in ("Indisponible", "Non collecté") else None
        tile["changes_text"] = None


# --- part 2 -----------------------------------------------------------------------------------------

def _short_gap(text):
    """« +0,1 » with its unit when it is short: « +0,1 indice (50 = seuil) (calculé) » gives « +0,1 »."""
    if not text:
        return text
    value, _, unit = text.replace(" (calculé)", "").partition(NB)
    return value + (NB + unit if unit and len(unit) <= SHORT_UNIT else "")


def _release_notes(row):
    """One short paragraph of a release: attributed reading, what was priced in, reaction."""
    if row["reading"]:
        head = row["reading"]
    else:
        head = None
    parts = [d for d in row["details"] if d.startswith(("Ce que le marché", "Réaction"))]
    if head is None and not parts:
        parts = [d for d in row["details"] if d.startswith("Pourquoi")] if row["importance"] == "high" else []
    text = clamp(" ".join(p.rstrip(" .") + "." for p in parts), 260)
    if not (head or text):
        return None
    return {"label": row["label"], "kind": head["kind"] if head else None,
            "reading": clamp(head["text"], 220) if head else None, "text": text}


def _releases(view):
    for row in view["releases"]:
        row["surprise"], row["delta"] = _short_gap(row["surprise"]), _short_gap(row["delta"])
    notes = [n for n in (_release_notes(row) for row in view["releases"]) if n]
    links, seen = [], set()
    for row in view["releases"]:
        for link in row["links"]:
            if link["id"] not in seen:
                seen.add(link["id"])
                links.append(dict(link, label=link["org"]))
    by_org = {}
    for link in links:
        by_org.setdefault(link["org"], link)
    view["release_notes"], view["release_links"] = notes, list(by_org.values())


def _instant(iso):
    return to_paris(iso).timestamp() if iso else 0


def _upcoming(view, report):
    """Upcoming publications in date order, each with its main source only."""
    when = {r["id"]: r["when"] for r in (report.get("analytics") or {}).get("releases") or []}
    view["upcoming"].sort(key=lambda row: (when.get(row["id"]) is None, _instant(when.get(row["id"]))))
    for row in view["upcoming"]:
        row["links"] = [dict(link, label=link["org"]) for link in row["links"][:1]]
        iso = when.get(row["id"])
        dt = to_paris(iso) if iso else None
        row["short_when"] = day_label(dt) + dt.strftime("/%m") + " · " + hour_text(dt) if dt else "date à vérifier"
        consensus, _, previous = row["consensus_line"].partition(" ; précédent : ")
        row["consensus"] = None if consensus.startswith("consensus non") else consensus.removeprefix("consensus : ")
        row["previous"] = previous or None


# --- part 4 -----------------------------------------------------------------------------------------

def _scenario_fields(s):
    """At most six short fields; a probability is always given with its justification."""
    texts = (s["hypothesis"], s["rationale"] if s["probability_text"] else None, " ; ".join(s["triggers"]), s["impacts"],
             s["horizon_text"], s["invalidation"])
    return [(head, clamp(text, limit)) for head, text, limit in zip(SCENARIO_HEADS, texts, SCENARIO_LIMITS) if text]


def _scenarios(view):
    for risk in view["scenarios"]:
        links = {}
        for s in risk["scenarios"]:
            s["fields"] = _scenario_fields(s)
            links.update({link["id"]: link for link in s["links"]})
        risk["links"] = list(links.values())
        risk["trigger"], risk["invalidation"] = clamp(risk["trigger"], 170), clamp(risk["invalidation"], 170)


# --- part 5 -----------------------------------------------------------------------------------------

def _sector_text(sector, key):
    value = sector[key]
    if isinstance(value, dict):
        return value["text"]
    return (", " if key == "exposed" else " ; ").join(value) if isinstance(value, list) else value


def _sectors(view):
    """At most six sectors of at most five lines; the others are named."""
    for sector in view["sectors"]:
        sector["lines"] = [(head, clamp(text, 170)) for head, text in
                           ((head, _sector_text(sector, key)) for head, key in SECTOR_HEADS) if text][:MAX_SECTOR_LINES]
        links = {x["id"]: x for x in sector["links"]}
        for block in (sector["relative_performance"], sector["flows"]):
            links.update({x["id"]: x for x in (block or {}).get("links", [])})
        sector["links"] = list(links.values())
    view["sectors_more"] = [s["name"] for s in view["sectors"][MAX_SECTORS:]]
    view["sectors"] = view["sectors"][:MAX_SECTORS]


# --- part 6 -----------------------------------------------------------------------------------------

def _agenda(view, report, events, links):
    """Every appointment of the edition in date order, the key one marked."""
    key_index, out = (report.get("key_event") or {}).get("event_index"), []
    for n, (event, shown) in enumerate(zip(report["events"], events)):
        day = event.get("date") or (to_paris(event["asof"]).date().isoformat() if event.get("asof") else "")
        hour = (shown["when"] or "").partition(" ")[0] or None
        out.append({"date": day, "hour": hour, "title": shown["title"], "impact": shown["impact"], "key": n == key_index,
                    "links": shown["links"]})
    for item in report.get("agenda") or []:
        out.append({"date": item["date"], "hour": item["when"] if item.get("time_verified") and item.get("when") else None,
                    "title": item["title"], "impact": "", "key": False, "links": links(item.get("source_ids"))})
    out.sort(key=lambda r: (r["date"], r["hour"] is None, _minutes(r["hour"])))
    for row in out:
        day = date.fromisoformat(row["date"]) if row["date"] else None
        row["day"] = day_label(day) + day.strftime("/%m") if day else "–"
    return out


def _minutes(hour):
    match = re.match(r"(\d{1,2})h(\d{2})", hour or "")
    return int(match.group(1)) * 60 + int(match.group(2)) if match else 0


def _counted(counter, order=None):
    items = sorted(counter.items(), key=lambda kv: (order.index(kv[0]) if order and kv[0] in order else 0, -kv[1]))
    return ", ".join(word + (" (" + str(n) + ")" if len(counter) > 1 or n > 1 else "") for word, n in items)


def _span(moments):
    """« 02/12 21h30 » or « 02/12 17h35 – 03/12 7h55 » (Paris)."""
    if not moments:
        return None
    first, last = min(moments), max(moments)
    text = (lambda dt: dt.strftime("%d/%m") + " " + hour_text(dt))
    return text(first) if text(first) == text(last) else text(first) + " – " + text(last)


def families(report, view, cfg, words):
    """Provenance of the markets, one row per source family (organisation); ``words``: {code: provenance row}."""
    sources = {s["id"]: s for s in report["sources"]}
    out = {}
    for item in report["markets"] + (report.get("markets_ext") or []):
        source = sources.get(item.get("source_id"))
        if item.get("value") is None or source is None:
            continue
        row = out.setdefault(organisation(source), {
            "source": {"label": organisation(source), "url": source["url"]}, "kind": CLASS_WORDS.get(source.get("kind")),
            "instruments": [], "types": Counter(), "moments": [], "verification": Counter(), "confidence": Counter()})
        detail = words[item["instrument"]]
        row["instruments"].append(_label(item["instrument"], cfg))
        row["types"][(detail["type_text"] or "").partition(",")[0]] += 1
        row["verification"][(detail["verification"] or "").partition(" ;")[0].partition(",")[0]] += 1
        row["confidence"][(detail["confidence"] or "").partition(" — ")[0]] += 1
        if item.get("asof"):
            row["moments"].append(to_paris(item["asof"]))
    return [{"source": r["source"], "kind": r["kind"], "instruments": ", ".join(r["instruments"]),
             "types": ", ".join(t for t in r["types"] if t), "observed": _span(r["moments"]),
             "verification": _counted(r["verification"]), "confidence": _counted(r["confidence"], CONFIDENCE_ORDER)}
            for r in out.values()]


def _contradicted(words):
    return [row["label"] + " : " + row["verification"] for row in words.values()
            if (row["verification"] or "").startswith("contradictoire")]


def _short_sources(groups):
    """Sources by class: organisations in order, each with the numbers of its pages."""
    out = []
    for group in groups:
        by_org = {}
        for s in group["items"]:
            by_org.setdefault(s["org"], []).append({"n": s["number"], "url": s["url"]})
        out.append({"group": group["group"], "orgs": [{"org": org, "pages": pages} for org, pages in by_org.items()]})
    return out


def _subject(text, sources, cfg):
    """(kind of warning, subject): the instrument, the publication or the source it is about, in words."""
    head, sep, tail = text.rpartition(" : ")
    if sep and tail in sources:
        return head, organisation(sources[tail])
    match = _PREFIX.match(text)
    if not match:
        return text, None
    subject, rest = match.group(1), match.group(2)
    code = subject.removeprefix("markets_ext ")
    if instrument_spec(code, cfg):
        return rest, _label(code, cfg)
    return (rest, subject) if subject.startswith("Publication ") else (text, None)


def _release_labels(report):
    return {"Publication " + r["id"]: r["indicator"] + " (" + r["zone"] + ")" for r in report.get("releases") or []}


def warning_groups(report, cfg):
    """Warnings by type with their count and what they are about; the details stay in the JSON."""
    sources = {s["id"]: s for s in report["sources"]}
    names, change = _release_labels(report), _cleaner(report["sources"])
    groups = {}
    for text in report.get("quality_warnings") or []:
        kind, subject = _subject(text, sources, cfg)
        plain = _PARENTHESIS.sub("", kind).strip() if subject else kind
        groups.setdefault(plain, []).append((kind, names.get(subject, subject)))
    out = []
    for plain, found in groups.items():
        subjects = list(dict.fromkeys(s for _kind, s in found if s))
        text = change(found[0][0] if len(found) == 1 else plain)
        out.append({"text": text[:1].upper() + text[1:], "count": len(found), "subjects": subjects[:6],
                    "more": max(0, len(subjects) - 6)})
    return sorted(out, key=lambda g: -g["count"])


def _limits(view):
    """Data limits without their cross-references to blocks the final edition does not print."""
    lines = []
    for line in view["limits"]:
        if line.startswith("Observations non simultanées") and view["alignment"]:
            line = view["alignment"]["text"].rstrip(".") + ". " + view["alignment"]["note"]
        lines.append(line)
    coverage = view["coverage"]
    if coverage and coverage["missing"]:
        lines = [line for line in lines if not line.startswith(("Univers étendu :", "Non collectés (univers étendu)"))]
        said = " ".join(lines)
        absent = [name for name in coverage["missing"] if name not in said]
        lines += ["Non collectés (univers étendu) : " + ", ".join(absent) + "."] if absent else []
    return lines


def _calendar_line(view):
    """Moments of the edition; the pages opened are in the collection log."""
    return " · ".join(r["label"] + " : " + (r["value"].partition(" · ")[0] if r["label"] == "Collecte" else r["value"])
                      for r in view["calendar"])


def _collection(view):
    """One line of the log: pages opened and read; the failures are named with their sites."""
    block = view["collection"]
    if block:
        failed = tuple(g["status"] + " :" for g in block["failure_groups"])
        read = [part for part in block["counts_text"].split(" · ") if not part.startswith(failed)] if failed else [block["counts_text"]]
        block["line"] = " · ".join(x for x in [block["pages_text"], *read] if x)


def _plural(text):
    return re.sub(r"\b(\d+) (\w+)\(s\)", lambda m: m.group(1) + " " + m.group(2) + ("s" if int(m.group(1)) > 1 else ""), text)


def _opportunities(view, cfg):
    """Instruments of the market hypotheses by their label, plural forms of the registers."""
    for item in (view["opportunities"] or {}).get("items") or []:
        match = re.fullmatch(r"niveau observé de (.+) dans les tableaux", item["reference"] or "")
        if match:
            item["reference"] = "niveau de " + _label(match.group(1), cfg) + " publié dans ce rapport."
    for register in view["registers"]:
        register["text"] = _plural(register["text"])


# --- assembly ---------------------------------------------------------------------------------------------

def overlay(view, report, ctx, links, words):
    """Complete the display model of a final edition; ``links``: source ids → links, ``words``: provenance rows."""
    cfg, quant = ctx["cfg"], report.get("quant") or {}
    view["numbers"] = {s["id"]: s["number"] for group in view["sources"] for s in group["items"]}
    _tiles(view, report)
    _releases(view)
    _upcoming(view, report)
    _scenarios(view)
    _sectors(view)
    _opportunities(view, cfg)
    _collection(view)
    codes = {m["instrument"] for m in report.get("markets_ext") or [] if m.get("value") is not None}
    curves = vq.curves(quant)
    view |= {"layout": "final", "legend": LEGEND, "curves": curves, "derived": [] if curves else view["derived"],
             "markets_table": vq.markets_table(report, view["tiles"], cfg), "rotation": vq.rotation(quant),
             "styles": vq.styles(quant), "breadth": vq.breadth(quant), "movers": vq.movers(quant, links),
             "volatility": vq.volatility(quant, cfg, "VIX" in codes), "correlations": vq.correlations(quant, cfg),
             "technicals": vq.technicals(report, cfg), "earnings": vq.earnings(quant),
             "agenda_rows": _agenda(view, report, view["events"], links),
             "provenance_families": families(report, view, cfg, words), "contradicted": _contradicted(words),
             "source_groups": _short_sources(view["sources"]), "warning_groups": warning_groups(report, cfg),
             "limits": _limits(view), "calendar_line": _calendar_line(view)}
    return view
