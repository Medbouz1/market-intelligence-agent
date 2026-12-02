"""Announcements of results: past reactions of the share, next date, and the surprises of the consensus."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from .maths import mean
from .universe import epoch_day

MORNING = 12                               # before noon (local time of the exchange): known before that session


def _sessions(ds):
    rows = ds.company.prices
    return rows, {row["date"]: i for i, row in enumerate(rows)}


def base_session(at, rows, places, zone):
    """Index of the last session before the announcement was known, or None."""
    moment = datetime.fromisoformat(at).astimezone(ZoneInfo(zone))
    day = moment.date().isoformat()
    if moment.hour >= MORNING:
        return places.get(day)
    earlier = [i for i, row in enumerate(rows) if row["date"] < day]
    return earlier[-1] if earlier and day in places else None


def reactions(ds):
    """One row per published announcement: run-up over ten sessions, opening gap, next-day return, drift to day five."""
    rows, places = _sessions(ds)
    zone, out = ds.company.prices_entry["tz"], []
    for event in ds.earnings:
        if event.get("reported") is None:
            continue
        i = base_session(event["at"], rows, places, zone)
        if i is None or i < 10 or i + 5 >= len(rows):
            continue
        close, after = rows[i]["close"], rows[i + 1]["close"]
        out.append({"date": rows[i]["date"], "estimate": event.get("estimate"), "reported": event["reported"],
                    "surprise": None if event.get("surprise_pct") is None else event["surprise_pct"] / 100,
                    "run_up": close / rows[i - 10]["close"] - 1,
                    "gap": rows[i + 1]["open"] / close - 1 if rows[i + 1]["open"] else None,
                    "reaction": after / close - 1, "drift": rows[i + 5]["close"] / after - 1})
    return out


def summary(found):
    """Averages of the reactions; None without any."""
    if not found:
        return None
    surprises = [r["surprise"] for r in found if r["surprise"] is not None]
    return {"count": len(found), "mean": mean([r["reaction"] for r in found]),
            "absolute": mean([abs(r["reaction"]) for r in found]),
            "positive": sum(1 for r in found if r["reaction"] > 0) / len(found),
            "beats": sum(1 for s in surprises if s > 0) / len(surprises) if surprises else None,
            "drift": mean([r["drift"] for r in found])}


def next_announcement(ds):
    """{"date", "confirmed"} of the next results, from the dates of results, else from the sheet; None when unknown."""
    zone, today = ZoneInfo(ds.company.prices_entry["tz"]), ds.asof
    later = [row for row in ds.earnings if datetime.fromisoformat(row["at"]) > today]
    declared = ds.company.sheet.get("isEarningsDateEstimate")
    sheet_day = epoch_day(ds.company.sheet.get("earningsTimestampStart"))
    if later:
        day = datetime.fromisoformat(min(row["at"] for row in later)).astimezone(zone).date().isoformat()
    elif sheet_day and sheet_day > today.date().isoformat():
        day = sheet_day
    else:
        return None
    confirmed = declared == 0 and sheet_day == day
    return {"date": day, "confirmed": confirmed}


def revisions(ds):
    """Change of the consensus of the next year over 90 days, and the balance of the revisions of 30 days."""
    trend = ds.estimates.get("eps_trend", {})
    counts = ds.estimates.get("eps_revisions", {})
    out = {}
    for period in ("0y", "+1y"):
        row = trend.get(period) or {}
        if row.get("current") and row.get("90daysAgo") and row["90daysAgo"] > 0:
            out[period] = row["current"] / row["90daysAgo"] - 1
    up = sum((counts.get(p) or {}).get("upLast30days") or 0 for p in ("0y", "+1y"))
    down = sum((counts.get(p) or {}).get("downLast30days") or 0 for p in ("0y", "+1y"))
    out["up"], out["down"] = up, down
    out["balance"] = (up - down) / (up + down) if up + down else None
    return out


def recommendations(ds):
    """Counts of the analysts' opinions this month and three months ago (information only, never in the rating)."""
    rows = ds.estimates.get("recommendations", {})
    return {period: {key: rows[period].get(key) for key in ("strongBuy", "buy", "hold", "sell", "strongSell")}
            for period in ("0m", "-3m") if period in rows}
