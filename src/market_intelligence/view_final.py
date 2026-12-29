"""Display model of the final edition (schema 0.6): the computed blocks, and the older ones made short.

``overlay`` completes the model of ``view.build_view``; ``clean`` prepares the report before it is read:
an internal source id in a text becomes the name of its organisation, a quotation the fonts cannot draw
is dropped and the sentence kept. Nothing is lost: the full texts and figures stay in the JSON report.
"""
from __future__ import annotations

import copy
import re
from collections import Counter
from datetime import date, timedelta

from . import view_quant as vq
from .config import instrument_spec
from .fmt import NB, day_label, hour_text, to_paris
from .fonts import _NON_LATIN
from .provenance import organisation
from .schema_v6 import _NOT_PROSE, _PROSE_BLOCKS, id_pattern, prose_ids
from .view_production import category_legend

PART_BLOCKS = (
    ("stamp", "degraded", "diagnostic", "regime", "weather", "tile_rows", "morning", "key_event", "watchlist",
     "sectors_watch"),
    ("releases", "headlines", "macro"),
    ("summary", "curves", "derived", "markets_table", "rotation", "styles", "breadth", "movers", "technicals",
     "volatility", "correlations", "comovements", "readings"),
    ("scenarios", "cross_signal", "learning"),
    ("ideas", "sectors", "opportunities", "portfolio", "exposures", "registers"),
    ("agenda_rows", "earnings", "provenance_families", "sources", "collection", "limits", "production",
     "warning_groups"),
)
MAX_SECTORS, MAX_PAGES, MAX_SITES = 6, 6, 8
LATE_COLLECTION = timedelta(hours=2)                    # after the cutoff
UNKNOWN_PERIODS = ("non précisée", "période non précisée")
_MONTH_WORDS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
                "novembre", "décembre")
SCENARIO_HEADS = ("Hypothèse", "Justification", "Déclencheurs", "Impacts", "Horizon", "Invalidation")
SHORT_UNIT = 4                         # longer units are written once, under the indicator
LEGEND = ("Gris : variation sous le seuil (actions 0,25 %, taux 2 pb, EUR/USD 0,20 %, or et pétrole 0,30 %). Courbe : "
          "60 séances, sans échelle. Pastille : confiance (partie 6). Heures de Paris, observations non simultanées.")
TEXT_LEGEND = ("► : variation sous le seuil (actions 0,25 %, taux 2 pb, EUR/USD 0,20 %, or et pétrole 0,30 %). Heures de Paris, "
               "observations non simultanées.")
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
_SESSION = re.compile(r"(.+?) \(séance du (?:\w+ )?(\d{1,2})(?:er)? (" + "|".join(_MONTH_WORDS) + r")\)")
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
    short = re.sub(r"\s*:\s*(?=;)", " ", short)
    short = re.sub(r"\s*:\s*(?=[.,)]|$)", "", short)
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
    for name in ("movers", "ideas"):
        if isinstance((out.get("quant") or {}).get(name), list):
            out["quant"] = out["quant"] | {name: _map(copy.deepcopy(out["quant"][name]), drop_foreign,
                                                      {"ticker", "asof", "source_ids"})}
    out["headlines"] = [dict(h, title=drop_foreign(h["title"])) for h in out.get("headlines") or []]
    out["headlines"] = [h for h in out["headlines"] if sum(c.isalpha() for c in h["title"]) > 2]
    return out


def hours_words(text):
    """« 10,33 h » gives « 10 h 20 »."""
    def change(match):
        hours, minutes = divmod(round(float(match.group(1).replace(",", ".")) * 60), 60)
        return str(hours) + NB + "h" + (NB + "%02d" % minutes if minutes else "")
    return re.sub(r"(\d+,\d+)\sh\b", change, text)


def _label(code, cfg):
    spec = instrument_spec(code, cfg)
    return spec["label"] if spec else code


# --- part 1 -----------------------------------------------------------------------------------------

def _tiles(view, report, cfg):
    """Tiles with their sparkline, contract month and last session; the horizons live in the markets table."""
    sparks, sessions = vq.sparklines(report.get("quant")), vq.sessions(report.get("quant"), cfg)
    items = {m["instrument"]: m for m in report["markets"]}
    view["tile_note"] = None                                 # it explains the horizons, now in the markets table
    for tile in view["tiles"]:
        contract = vq.contract_text(items.get(tile["code"], {}))
        tile["label"] += " · " + contract if contract else ""
        tile["spark"] = sparks.get(tile["code"]) if tile["value_text"] not in ("Indisponible",
                                                                               "Non collecté") else None
        tile["changes_text"] = sessions.get(tile["code"])


def _one_per_org(links):
    """One link per organisation, named by it."""
    out = {}
    for link in links:
        out.setdefault(link["org"], dict(link, label=link["org"]))
    return list(out.values())


def _short_months(text, year=r"\1\2"):
    """« novembre 2026 » gives « nov. 2026 », or « nov. 26 » when ``year`` keeps the last two figures."""
    for word, short in zip(_MONTH_WORDS, vq.MONTHS):
        text = re.sub(r"\b" + word + r" (20)(\d\d)\b", short + " " + year, text)
    return text


def _short_note(text):
    """« décembre 2026, différé de 10 min » gives « déc. 26, différé 10 min »."""
    return _short_months(text, r"\2").replace("différé de ", "différé ")


def _morning(view):
    view["morning_links"] = _one_per_org(view["morning_links"])
    for chip in view["morning"]:
        chip["detail"] = _short_note(chip["detail"]) if chip["detail"] else chip["detail"]


def _watchlist(view):
    """Variation alone; its session once when every row shares it, else per row."""
    for row in view["watchlist"]:
        match = _SESSION.fullmatch(row["move"])
        row["session"] = None
        if match:
            row["move"] = match.group(1)
            row["session"] = "%02d/%02d" % (int(match.group(2)), _MONTH_WORDS.index(match.group(3)) + 1)
    sessions = {row["session"] for row in view["watchlist"]}
    view["watch_session"] = sessions.pop() if len(sessions) == 1 else None
    if view["watch_session"]:
        for row in view["watchlist"]:
            row["session"] = None


def _reconstituted(report, asof):
    """Line of an edition collected more than two hours after its cutoff, else None."""
    collection = report["edition"].get("collection") or {}
    if not (collection.get("started_at") and collection.get("ended_at")):
        return None
    start, end = to_paris(collection["started_at"]), to_paris(collection["ended_at"])
    if start - asof <= LATE_COLLECTION:
        return None
    day = "" if start.date() == asof.date() else "le " + start.strftime("%d/%m") + " "
    return ("Édition reconstituée : collecte " + day + hour_text(start) + "–" + hour_text(end)
            + ", données publiées après " + hour_text(asof) + " écartées")


def _claims(view, report):
    """Chip of the attributed readings, and of the facts without category that rest on market observations or
    computed measures only."""
    items = report["markets"] + (report.get("markets_ext") or [])
    checks = [c for item in items for c in (item.get("verification") or {}).get("checks") or []]
    computed = vq.computed_from(report.get("quant"))
    data = {x.get("source_id") for x in items + checks} | {
        ref for ref, names in computed.items() if names != [vq.BLOCK_NAMES["earnings"]]}
    for block in view["summary"] + [b for group in view["macro"] for b in group["blocks"]]:
        ids = {link["id"] for link in block["links"]}
        if block["kind"] == "interpretation":
            block["category"] = "reading"
        elif block["kind"] == "fact" and not block["category"] and ids and ids <= data:
            block["category"] = "data"
    view["category_legend"] = category_legend(view)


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
    text = " ".join(p.rstrip(" .") + "." for p in parts)
    if not (head or text):
        return None
    return {"label": row["label"], "kind": head["kind"] if head else None, "reading": head["text"] if head else None,
            "text": text}


def _releases(view):
    for row in view["releases"]:
        row["surprise"], row["delta"] = _short_gap(row["surprise"]), _short_gap(row["delta"])
    for row in view["releases"] + view["upcoming"]:
        period = None if row["period_text"] in UNKNOWN_PERIODS else row["period_text"]
        row["period_text"] = _short_months(period) if period else None
    view["release_notes"] = [n for n in (_release_notes(row) for row in view["releases"]) if n]
    links = [link for row in view["releases"] for link in row["links"]] or view["release_links"]
    view["release_links"] = _one_per_org(links)


# --- part 3 -----------------------------------------------------------------------------------------

def _statistics(view, cfg):
    """« corrélation (n = 260) : Treasury 2 ans / Or −0,15 »: labels, signs always written."""
    def pair(match):
        value = match.group(3)
        sign = "+" if value[0].isdigit() and value.strip("0,") else ""
        return _label(match.group(1), cfg) + " / " + _label(match.group(2), cfg) + " " + sign + value
    for move in view["comovements"]:
        text = re.sub(r"r\((.+?) / (.+?)\) = (\S+)", pair, move["statistics_text"])
        move["statistics_text"] = re.sub(r"^corrélation des variations quotidiennes sur n = (\d+)",
                                         r"corrélation des variations (n = \1)", text)


# --- part 4 -----------------------------------------------------------------------------------------

def _scenario_fields(s, shared):
    """At most six fields, never cut; a probability is always given with its justification."""
    texts = (s["hypothesis"], s["rationale"] if s["probability_text"] else None, " ; ".join(s["triggers"]),
             s["impacts"], None if shared else s["horizon_text"], s["invalidation"])
    return [(head, text) for head, text in zip(SCENARIO_HEADS, texts) if text]


def _scenarios(view):
    for risk in view["scenarios"]:
        horizons, links = {s["horizon_text"] for s in risk["scenarios"]}, {}
        risk["horizon"] = horizons.pop() if len(horizons) == 1 else None        # shared: once, in the head of the card
        for s in risk["scenarios"]:
            s["fields"] = _scenario_fields(s, risk["horizon"])
            links.update({link["id"]: link for link in s["links"]})
        risk["links"] = list(links.values())


# --- part 5 -----------------------------------------------------------------------------------------

def _sector_texts(sector, key):
    """One text per catalyst and per risk, the companies together."""
    value = sector[key]
    value = value["text"] if isinstance(value, dict) else ", ".join(value) if key == "exposed" else value
    return [text for text in (value if isinstance(value, list) else [value]) if text]


def _sectors(view):
    """At most six sectors, in full; the others are named. A nature the sources do not settle is not printed."""
    for sector in view["sectors"] + view["sectors_watch"]:
        sector["nature_label"] = sector["nature_label"] if sector["nature_label"] != "Indéterminé" else None
    for sector in view["sectors"]:
        sector["lines"] = [(head, texts) for head, key in SECTOR_HEADS if (texts := _sector_texts(sector, key))]
        links = {x["id"]: x for x in sector["links"]}
        for block in (sector["relative_performance"], sector["flows"]):
            links.update({x["id"]: x for x in (block or {}).get("links", [])})
        sector["links"] = list(links.values())
    view["sectors_more"] = [s["name"] for s in view["sectors"][MAX_SECTORS:]]
    view["sectors"] = view["sectors"][:MAX_SECTORS]


# --- part 6 -----------------------------------------------------------------------------------------

def _figure(release, title):
    """Consensus and previous value of a publication; of its name, what the title does not say."""
    consensus, _, previous = release["consensus_line"].partition(" ; précédent : ")
    parts = [part.strip() for part in re.split(r"[(),]", release["label"])]
    name = ", ".join(p for p in parts if p and p.casefold() not in title.casefold()) if title else release["label"]
    return {"detail": " · ".join(x for x in (name, release["period_text"], release["unit_text"]) if x),
            "consensus": None if consensus.startswith("consensus non") else consensus.removeprefix("consensus : "),
            "previous": previous or None}


def _figures(view, report, rows):
    """Consensus and previous value of the upcoming publications, on the appointment of their moment and zone that
    names them; a publication no appointment names has its own row."""
    when = {r["id"]: r["when"] for r in (report.get("analytics") or {}).get("releases") or []}
    appointments = list(rows)
    for release in view["upcoming"]:
        dt = to_paris(when[release["id"]]) if when.get(release["id"]) else None
        day, hour = (dt.date().isoformat(), hour_text(dt)) if dt else ("", None)
        name = re.split(r" \(|, ", release["label"].casefold())[0]
        row = next((r for r in appointments if r["date"] == day and r["hour"] in (None, hour)
                    and r["zone"] in (None, release["zone"]) and name in r["title"].casefold()), None)
        if row is None:
            row = {"date": day, "hour": hour, "title": release["zone"] + " : " + release["label"], "impact": "",
                   "key": False, "links": [], "figures": []}
            rows.append(row)
        row["figures"].append(release)
        row["links"] = _one_per_org(row["links"] + release["links"])
    for row in rows:                                         # a single figure is written on the row itself
        row["single"] = len(row["figures"]) == 1
        figures = [_figure(release, row["title"] if row["single"] else None) for release in row["figures"]]
        row |= (figures[0] if row["single"] else {"detail": ""}) | {"figures": [] if row["single"] else figures}


def _agenda(view, report, events, links):
    """Every appointment and upcoming publication in date order, the key one marked."""
    key_index, out = (report.get("key_event") or {}).get("event_index"), []
    for n, (event, shown) in enumerate(zip(report["events"], events)):
        day = event.get("date") or (to_paris(event["asof"]).date().isoformat() if event.get("asof") else "")
        hour = (shown["when"] or "").partition(" ")[0] or None
        out.append({"date": day, "hour": hour, "title": shown["title"], "impact": shown["impact"],
                    "key": n == key_index, "zone": event.get("zone"), "figures": [],
                    "links": shown["links"]})
    for item in report.get("agenda") or []:
        out.append({"date": item["date"], "hour": _hour(item["when"]) if item.get("time_verified")
                    and item.get("when")
                    else None,
                    "title": item["title"], "impact": "", "key": False, "zone": item.get("zone"), "figures": [],
                    "links": links(item.get("source_ids"))})
    _figures(view, report, out)
    out.sort(key=lambda r: (r["date"], r["hour"] is None, _minutes(r["hour"])))
    for row in out:
        day = date.fromisoformat(row["date"]) if row["date"] else None
        row["day"] = day_label(day) + day.strftime("/%m") if day else "–"
    return out


def _hour(text):
    """« 16h00 » of « 16:00 »."""
    return re.sub(r"\b(\d{1,2}):(\d{2})\b", r"\1h\2", text)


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


def _family(source):
    return {"source": {"label": organisation(source), "url": source["url"]},
            "kind": CLASS_WORDS.get(source.get("kind")),
            "instruments": [], "computed": [], "types": Counter(), "moments": [], "verification": Counter(),
            "confidence": Counter()}


def families(report, cfg, words):
    """Provenance of the markets and of the computed blocks, one row per source family (organisation);
    ``words``: {code: provenance row}."""
    sources = {s["id"]: s for s in report["sources"]}
    out = {}
    for item in report["markets"] + (report.get("markets_ext") or []):
        source = sources.get(item.get("source_id"))
        if item.get("value") is None or source is None:
            continue
        row = out.setdefault(organisation(source), _family(source))
        detail = words[item["instrument"]]
        row["instruments"].append(_label(item["instrument"], cfg))
        row["types"][(detail["type_text"] or "").partition(",")[0]] += 1
        row["verification"][(detail["verification"] or "").partition(" ;")[0].partition(",")[0]] += 1
        row["confidence"][(detail["confidence"] or "").partition(" — ")[0]] += 1
        if item.get("asof"):
            row["moments"].append(to_paris(item["asof"]))
    for ref, names in vq.computed_from(report.get("quant")).items():
        if ref in sources:
            row = out.setdefault(organisation(sources[ref]), _family(sources[ref]))
            row["computed"] += [name for name in names if name not in row["computed"]]
    return [{"source": r["source"], "kind": r["kind"], "instruments": ", ".join(r["instruments"]),
             "computed": "Calculs : " + ", ".join(r["computed"]) + "." if r["computed"] else None,
             "types": ", ".join(t for t in r["types"] if t), "observed": _span(r["moments"]),
             "verification": _counted(r["verification"]), "confidence": _counted(r["confidence"], CONFIDENCE_ORDER)}
            for r in out.values()]


def _contradicted(words):
    return [row["label"] + " : " + row["verification"] for row in words.values()
            if (row["verification"] or "").startswith("contradictoire")]


def _short_sources(groups):
    """Sources by class: organisations in order, each with the numbers of its pages (a range when they are many)."""
    out = []
    for group in groups:
        by_org = {}
        for s in group["items"]:
            by_org.setdefault(s["org"], []).append({"n": s["number"], "url": s["url"]})
        orgs = [{"org": org, "pages": pages if len(pages) <= MAX_PAGES else [pages[0], pages[-1]],
                 "count": len(pages) if len(pages) > MAX_PAGES else None} for org, pages in by_org.items()]
        out.append({"group": group["group"], "orgs": orgs})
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


_KIND = re.compile(r"\btype (official|press|aggregator|calendar|estimate)\b")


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
        text = _KIND.sub(lambda m: "type " + CLASS_WORDS.get(m.group(1), m.group(1)),
                         change(found[0][0] if len(found) == 1 else plain))
        out.append({"text": text[:1].upper() + text[1:], "count": len(found), "subjects": subjects[:6],
                    "more": max(0, len(subjects) - 6)})
    return sorted(out, key=lambda g: -g["count"])


_CAUSE = re.compile(r"^non collecté\s*:\s*", re.IGNORECASE)


def _unavailable(report, cfg):
    """« Non collectés : CSI 300 (aucune observation dans la collecte) ; … »: the instruments of each cause."""
    by_cause = {}
    for item in report["markets"] + (report.get("markets_ext") or []):
        if item.get("value") is None:
            cause = vq.sentence(_CAUSE.sub("", (item.get("notes") or "").partition(" ; ")[0])) or ""
            by_cause.setdefault(cause.rstrip("."), []).append(_label(item["instrument"], cfg))
    texts = [", ".join(names) + (" (" + cause[:1].lower() + cause[1:] + ")" if cause else "") for cause,
             names in by_cause.items()]
    return "Non collectés : " + " ; ".join(texts) + "." if texts else None


_IDENTIFIER = re.compile(r"[A-Z0-9]+(?:[-_][A-Z0-9]+)+|[a-z0-9]+(?:_[a-z0-9]+)+")


def _critical_sources(text, sources):
    """« sources critiques (Eurostat et 1 autre) »: names; a source known by its internal id only is counted."""
    def change(match):
        items = match.group(1).split(", ")
        names = [organisation(sources[item]) if item in sources else item for item in items]
        shown = [name for name in names if not _IDENTIFIER.fullmatch(name)]
        rest = len(names) - len(shown)
        if not shown:
            return "sources critiques (" + str(rest) + ")"
        return "sources critiques (" + ", ".join(shown) + (" et " + str(rest) + " autre" + "s" * (rest > 1) if rest
                                                           else "") + ")"
    return re.sub(r"sources critiques \(([^()]*)\)", change, text)


def _limits(view, report, cfg):
    """Data limits without their cross-references to blocks the final edition does not print: the instruments that
    are absent with their cause, then the computed blocks that are absent."""
    quant, absent_line, lines = report.get("quant"), _unavailable(report, cfg), []
    for line in view["limits"]:
        if line.startswith("Observations non simultanées") and view["alignment"]:
            line = hours_words(view["alignment"]["text"].rstrip(".") + ". " + view["alignment"]["note"])
        if line.startswith("Indisponibles : ") and absent_line:
            line = absent_line
        lines.append(_critical_sources(line, {s["id"]: s for s in report["sources"]}))
    coverage = view["coverage"]
    if coverage and coverage["missing"]:
        lines = [line for line in lines if not line.startswith(("Univers étendu :",
                                                                "Non collectés (univers étendu)"))]
        absent = [name for name in coverage["missing"] if name not in " ".join(lines)]
        others = "hors collecte : " + ", ".join(absent) + "."
        if absent and absent_line in lines:
            lines[lines.index(absent_line)] = absent_line.rstrip(".") + " ; " + others
        elif absent:
            lines.append("Non collectés, " + others)
    learning = view["learning"]
    score = ((report.get("analytics") or {}).get("learning") or {}).get("score") or {}
    if learning and not (learning["resolutions"] or learning.get("due") or score.get("n_groups")):
        lines.append(learning["message"] or "Suivi des anticipations : aucune échue, aucune résolue.")
        view["learning"] = None                              # nothing else to show: no heading for it
    computed = vq.absent_line(quant)
    return lines + ([computed] if computed else [])


def _calendar_line(view):
    """Moments of the edition; the pages opened are in the collection log."""
    return " · ".join(r["label"] + " : " + (r["value"].partition(" · ")[0] if r["label"] == "Collecte"
                                            else r["value"])
                      for r in view["calendar"])


def _collection(view, report):
    """One line of the log: one count per status, the sites of the problems only."""
    block, parts = view["collection"], []
    if not block:
        return
    read = sum(e.get("status") == "ok" for e in report["edition"]["collection"].get("log") or [])
    for group in [{"count": read, "status": "consultée", "sites": []}] * bool(read) + block["failure_groups"]:
        word, sites, rest = group["status"], group["sites"][:MAX_SITES], len(group["sites"]) - MAX_SITES
        if group["count"] > 1:
            word = word.replace(" seulement", "s seulement") if word.endswith("seulement") else word + "s"
        if rest > 0:
            sites[-1] += " et " + str(rest) + " autre" + "s" * (rest > 1)
        parts.append(str(group["count"]) + " " + word + (" (" + ", ".join(sites) + ")" if sites else ""))
    block["line"] = "Pages : " + " · ".join(parts) if parts else block["pages_text"] or block["counts_text"]


def _plural(text):
    return re.sub(r"\b(\d+) (\w+)\(s\)", lambda m: m.group(1) + " " + m.group(2)
                  + ("s" if int(m.group(1)) > 1 else ""), text)


def _opportunities(view, cfg):
    """Instruments of the market hypotheses by their label, plural forms of the registers."""
    for item in (view["opportunities"] or {}).get("items") or []:
        match = re.fullmatch(r"niveau observé de (.+) dans les tableaux", item["reference"] or "")
        if match:
            item["reference"] = "niveau de " + _label(match.group(1), cfg) + " publié dans ce rapport."
    for register in view["registers"]:
        register["text"] = _plural(register["text"])


# --- assembly ---------------------------------------------------------------------------------------------

def arrange(view):
    """Registers left alone in part 5 go to part 6; a degraded edition names the parts it does not publish."""
    blocks = {part["number"]: part["blocks"] for part in view["parts"]}
    if "portfolio" in blocks[5] and view["portfolio"]["status"] == "inaccessible":
        blocks[5].remove("portfolio")                        # the register says it
    if blocks[5] == ["registers"]:
        blocks[5].clear()
        blocks[6].insert(blocks[6].index("limits") if "limits" in blocks[6] else 0, "registers")
    empty = [str(number) for number, names in blocks.items() if not names]
    if view["degraded"] and empty:
        one = len(empty) == 1
        view["degraded"]["line"] += (" Partie " + empty[0] + " non publiée." if one else
                                     " Parties " + ", ".join(empty[:-1]) + " et " + empty[-1] + " non publiées.")
    return view


def overlay(view, report, ctx, links, words):
    """Complete the display model of a final edition; ``links``: source ids → links, ``words``: provenance rows."""
    cfg, quant = ctx["cfg"], report.get("quant") or {}
    view["numbers"] = {s["id"]: s["number"] for group in view["sources"] for s in group["items"]}
    _tiles(view, report, cfg)
    _morning(view)
    _watchlist(view)
    _claims(view, report)
    _releases(view)
    _statistics(view, cfg)
    for move in view["comovements"]:
        move["concomitance_text"] = hours_words(move["concomitance_text"])
    _scenarios(view)
    _sectors(view)
    _opportunities(view, cfg)
    _collection(view, report)
    if view["regime"]:
        view["regime"]["rule"] = view["regime"]["rule"].replace("aucune règle vérifiée : libellé par défaut",
                                                                "aucune n'est remplie, le libellé par défaut s'applique")
    codes = {m["instrument"] for m in report.get("markets_ext") or [] if m.get("value") is not None}
    curves, movers = vq.curves(quant), vq.movers(quant, links)
    view |= {"layout": "final", "legend": LEGEND, "curves": curves, "derived": [] if curves else view["derived"],
             "markets_table": vq.markets_table(report, view["tiles"], cfg), "rotation": vq.rotation(quant),
             "styles": vq.styles(quant), "breadth": vq.breadth(quant), "movers": movers,
             "movers_note": vq.movers_note(movers), "ideas": vq.ideas(quant, links),
             "ideas_note": vq.ideas_note(quant), "reconstituted": _reconstituted(report, ctx["asof"]),
             "volatility": vq.volatility(quant, cfg, "VIX" in codes), "correlations": vq.correlations(quant, cfg),
             "technicals": vq.technicals(report, cfg), "earnings": vq.earnings(quant),
             "agenda_rows": _agenda(view, report, view["events"], links),
             "provenance_families": families(report, cfg, words), "contradicted": _contradicted(words),
             "source_groups": _short_sources(view["sources"]), "warning_groups": warning_groups(report, cfg),
             "limits": _limits(view, report, cfg), "calendar_line": _calendar_line(view),
             "block_notes": {name: vq.block_note(quant, name) for name in vq.BLOCK_NAMES}}
    return view
