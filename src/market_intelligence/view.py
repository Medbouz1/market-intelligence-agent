"""Presentation model shared by the PDF and the text edition.

Turns a validated report into display-ready blocks. Every text is plain
(unescaped) and has French typography applied. Nothing here computes a market
change from two values: the weather mean is the only aggregate.
"""
from __future__ import annotations

from datetime import date, timedelta

from .engine import MARKETS
from .fmt import (
    INSTRUMENTS, WEATHER_GROUPS, abs_text, change_text, date_long, date_words,
    day_label, direction, edition_day, hour_text, month_abbr, morning_threshold,
    number, shown, status_text, to_paris, typo,
)

DIRECTION_WORD = {1: "Hausse", -1: "Baisse", 0: "Stable", None: "Indisponible"}
SOURCE_GROUPS = (
    ("official", "Sources officielles"),
    ("press", "Presse et agences"),
    ("aggregator", "Agrégateurs, pour recoupement"),
    ("calendar", "Calendriers"),
    (None, "Autres sources"),
)
KNOWN_KINDS = {kind for kind, _ in SOURCE_GROUPS if kind}
TIMELINE_DAYS = 9
SAFETY = "Recherche web publique · aucune connexion IBKR · aucun ordre"
VIGILANCE = "Points de vigilance, pas des recommandations."
LEGEND = ("Les observations ne sont pas simultanées : chaque statut indique la nature et la date de la donnée. "
          "Gris : variation inférieure au seuil (actions 0,25 %, taux 2 pb, EUR/USD 0,20 %, "
          "or et pétrole 0,30 %).")
OTHER_FACTS = "Autres faits"


def _t(text):
    return typo(text) if text else text


def _org(source):
    return source.get("title", "").partition(" - ")[0].strip() or source["id"]


def _links(ids, sources):
    out, seen = [], set()
    for ref in ids or []:
        src = sources.get(ref)
        if src is None:
            continue
        org = _org(src)
        if org not in seen:
            seen.add(org)
            out.append({"org": org, "url": src["url"]})
    return out


def _join(*parts):
    return " · ".join(p for p in parts if p)


def _tile(item, sources):
    code = item["instrument"]
    spec = INSTRUMENTS[code]
    src = sources.get(item.get("source_id"))
    tile = {"code": code, "label": spec.label, "unit": spec.unit,
            "source": {"org": _org(src), "url": src["url"]} if src else None,
            "notes": _t(item.get("notes")) or None}
    if item.get("value") is None:
        tile.update(value_text="Indisponible", unit="", direction=None, change_text="", abs_text="",
                    status_text="Non vérifié")
        return tile
    change = item.get("change_value")
    if change is None:
        tile.update(direction=None, change_text=_t(item.get("change") or ""))
    else:
        tile.update(direction=direction(shown(change, item["change_unit"]), spec.threshold),
                    change_text=change_text(change, item["change_unit"]))
    tile["value_text"] = number(item["value"], spec.decimals)
    tile["abs_text"] = (abs_text(item["change_abs"], item.get("change_abs_unit", ""), spec.abs_decimals)
                        if item.get("change_abs") is not None else "")
    tile["status_text"] = _t(item.get("status_label")) or status_text(item["status"], item.get("asof"))
    return tile


def _weather(markets):
    by_group = {}
    for item in markets:
        spec = INSTRUMENTS.get(item["instrument"])
        if spec and item.get("value") is not None and item.get("change_value") is not None:
            by_group.setdefault(spec.group, []).append((item["change_value"], item["change_unit"], spec))
    if not by_group:
        return []
    chips = []
    for group in WEATHER_GROUPS:
        values = by_group.get(group, [])
        if values:
            mean = sum(shown(v, unit) for v, unit, _ in values) / len(values)
            d = direction(mean, values[0][2].threshold)
            detail = " · ".join(change_text(v, unit) for v, unit, _ in values)
        else:
            d, detail = None, ""
        chips.append({"name": group, "direction": d, "main": DIRECTION_WORD[d], "detail": detail})
    return chips


def _morning(items):
    out = []
    for item in items:
        value_text, note = _t(item.get("value_text") or ""), _t(item.get("note") or "")
        change = item.get("change_value")
        if change is None:
            out.append({"name": _t(item["label"]), "direction": None, "main": value_text, "detail": note})
        else:
            unit = item["change_unit"]
            out.append({"name": _t(item["label"]), "direction": direction(shown(change, unit), morning_threshold(unit)),
                         "main": change_text(change, unit), "detail": _join(value_text, note)})
    return out


def _event_date(event):
    """`date` (0.2), else the Paris date of `asof`; None when neither is readable (some 0.1 editions)."""
    try:
        if event.get("date"):
            return date.fromisoformat(event["date"])
        if event.get("asof"):
            return to_paris(event["asof"]).date()
    except ValueError:
        pass
    return None


def _event_hour(event):
    if event.get("verified") and event.get("asof"):
        try:
            return hour_text(to_paris(event["asof"]))
        except ValueError:
            return None
    return None


def _key_event(report, day, sources):
    ke = report.get("key_event")
    if not ke:
        return None
    event = report["events"][ke["event_index"]]
    when_day = _event_date(event)
    if when_day == day:
        heading, words = "Le rendez-vous clé du jour", "aujourd'hui"
    else:
        heading = "Le prochain rendez-vous clé"
        words = "demain" if when_day == day + timedelta(days=1) else date_words(when_day)
    hour = _event_hour(event)
    when = words + " · " + (hour + " (heure de Paris)" if hour else "heure à vérifier")
    return {"heading": heading, "title": _t(event["title"]), "when": when,
            "why": _t(ke["why"]), "watch": _t(ke["watch"]),
            "links": _links(event.get("source_ids"), sources)}


def _blocks(items, sources):
    blocks = []
    for item in items:
        kind, theme = item["kind"], item.get("theme") or None
        last = blocks[-1] if blocks else None
        if kind == "fact" and theme and last and last["kind"] == "fact" and last["theme"] == theme:
            last["text"] += " " + _t(item["text"])
            known = {x["org"] for x in last["links"]}
            last["links"] += [x for x in _links(item.get("source_ids"), sources) if x["org"] not in known]
            continue
        blocks.append({"kind": kind, "theme": theme if kind == "fact" else None,
                       "text": _t(item["text"]), "links": _links(item.get("source_ids"), sources)})
    return blocks


def _macro(items, sources):
    if not any(item.get("section") for item in items):
        return [{"title": None, "blocks": _blocks(items, sources)}] if items else []
    order, groups = [], {}
    for item in items:
        title = item.get("section") or OTHER_FACTS
        if title not in groups:
            groups[title] = []
            order.append(title)
        groups[title].append(item)
    if OTHER_FACTS in order:
        order.remove(OTHER_FACTS)
        order.append(OTHER_FACTS)
    return [{"title": _t(title), "blocks": _blocks(groups[title], sources)} for title in order]


def _bars(markets):
    pct, pb = [], []
    for code in MARKETS:
        item = next((m for m in markets if m["instrument"] == code), None)
        if not item or item.get("value") is None or item.get("change_value") is None:
            continue
        spec = INSTRUMENTS[code]
        value = item["change_value"]
        bar = (spec.label, value, direction(shown(value, spec.change_unit), spec.threshold))
        (pb if spec.change_unit == "pb" else pct).append(bar)
    pct.sort(key=lambda bar: bar[1], reverse=True)
    return pct, pb


def _timeline(report, day):
    entries = []
    key_index = (report.get("key_event") or {}).get("event_index")
    for n, event in enumerate(report["events"]):
        when = _event_date(event)
        if when is not None:
            entries.append((when, event["title"], _event_hour(event) or "heure à vérifier", n == key_index))
    for item in report.get("agenda") or []:
        verified = item.get("time_verified") and item.get("when")
        entries.append((date.fromisoformat(item["date"]), item["title"],
                        item["when"] if verified else "heure à vérifier", False))
    if not entries:
        return None
    days = []
    for i in range(TIMELINE_DAYS):
        d = day + timedelta(days=i)
        days.append({"date": d.isoformat(), "label": day_label(d), "weekend": d.weekday() >= 5, "today": i == 0})
    items, outside = [], []
    for when, title, sub, key in entries:
        offset = (when - day).days
        if 0 <= offset < TIMELINE_DAYS:
            items.append({"day": offset, "title": _t(title), "sub": _t(sub), "key": key})
        else:
            outside.append(_t(title) + " (" + when.strftime("%d/%m") + ")")
    return {"days": days, "items": items, "outside": outside}


def _events(report, sources):
    out = []
    for event in report["events"]:
        when_day = _event_date(event)
        hour = _event_hour(event)
        out.append({"day": str(when_day.day) if when_day else "",
                    "month": month_abbr(when_day) if when_day else "",
                    "title": _t(event["title"]), "when": hour + " (heure de Paris)" if hour else None,
                    "impact": _t(event.get("impact") or ""), "verified": bool(event.get("verified")),
                    "links": _links(event.get("source_ids"), sources)})
    return out


def _sources(items):
    groups = []
    for kind, name in SOURCE_GROUPS:
        members = [s for s in items if (s.get("kind") if s.get("kind") in KNOWN_KINDS else None) == kind]
        if members:
            groups.append({"group": name, "items": [
                {"org": _t(_org(s)), "title": _t(s.get("title", "").partition(" - ")[2].strip()), "url": s["url"]}
                for s in members]})
    return groups


def build_view(report):
    edition = report["edition"]
    asof = to_paris(edition["asof"])
    day = edition_day(edition["asof"])
    sources = {s["id"]: s for s in report["sources"]}
    markets = report["markets"]
    by_code = {m["instrument"]: m for m in markets}
    period = edition.get("period_start")
    produced = edition.get("produced_at")
    diag = report.get("diagnostic")
    cross = report.get("cross_signal")
    if isinstance(cross, dict):
        cross = cross.get("text")
    bars_pct, bars_pb = _bars(markets)
    watch = report.get("watchlist") or []
    morning = report.get("morning") or []
    return {
        "version": report.get("schema_version", "0.1"),
        "synthetic": report["synthetic"],
        "date_iso": day.isoformat(),
        "time_hm": asof.strftime("%H:%M"),
        "title_date": date_long(day),
        "edition_hour": hour_text(asof),
        "period_text": ("Période couverte : depuis l'édition du " + date_words(to_paris(period).date())
                        + " (" + hour_text(to_paris(period)) + ")") if period else None,
        "produced_text": "Recherche terminée à " + hour_text(to_paris(produced)) if produced else None,
        "diagnostic": {"text": _t(diag["text"]), "links": _links(diag.get("source_ids"), sources)} if diag else None,
        "weather": _weather(markets),
        "tiles": [_tile(by_code[code], sources) for code in MARKETS if code in by_code],
        "morning": _morning(morning),
        "morning_links": _links([ref for m in morning for ref in m.get("source_ids", [])], sources),
        "key_event": _key_event(report, day, sources),
        "watchlist": [{"name": _t(w["name"]), "direction": w["direction"], "move": _t(w["move_text"]),
                       "reason": _t(w["reason"])} for w in watch],
        "watch_links": _links([ref for w in watch for ref in w.get("source_ids", [])], sources),
        "summary": _blocks(report["summary"], sources),
        "macro": _macro(report["macro"], sources),
        "bars_pct": bars_pct,
        "bars_pb": bars_pb,
        "notes": [(INSTRUMENTS[code].label, _t(by_code[code]["notes"])) for code in MARKETS
                  if by_code.get(code, {}).get("notes")],
        "risks": [{"title": _t(r["title"]), "trigger": _t(r.get("trigger")) or None,
                   "downside": _t(r.get("downside")), "upside": _t(r.get("upside")),
                   "invalidation": _t(r.get("invalidation")) or None} for r in report["risks"]],
        "cross_signal": _t(cross) or None,
        "timeline": _timeline(report, day),
        "events": _events(report, sources),
        "sources": _sources(report["sources"]),
        "portfolio": report["portfolio"],
        "warnings": report.get("quality_warnings", []),
    }
