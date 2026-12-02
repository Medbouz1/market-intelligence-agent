"""Append-only ledger of the ratings (``equity_ratings.jsonl``), later scored against the market and the sector.

Each line carries the hash of the line before: a rewritten past is detected. A rating is scored only with prices that
come after it, over horizons that are over: no look-ahead. The block of the newsletter is read here.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from . import returns as rt
from .dataset import add_year
from .maths import mean, median

FILE = "equity_ratings.jsonl"
RATED = ("BUY", "HOLD", "SELL")
HORIZONS = {"1m": 21, "3m": 63, "6m": 126, "12m": 252}          # sessions after the rating
_CHAINED = "previous_hash"


def path_of(directory):
    return Path(directory) / FILE


def _hash(entry):
    body = {key: value for key, value in entry.items() if key != "hash"}
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def load(directory):
    """Entries, oldest first; ValueError (French) when a line was changed after it was written."""
    path, out, before = path_of(directory), [], ""
    if not path.is_file():
        return out
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        entry = json.loads(line)
        if entry.get(_CHAINED) != before or entry.get("hash") != _hash(entry):
            raise ValueError("Registre des notes altéré à la ligne " + str(number) + " : rien n'est ajouté")
        before = entry["hash"]
        out.append(entry)
    return out


def _same(a, b):
    keys = ("ticker", "price_date", "rating", "method", "parameters", "price")
    return all(a.get(key) == b.get(key) for key in keys)


def record(directory, entry):
    """Add a rating; (entry stored, True when it is new). The same rating of the same close is not written twice."""
    entries = load(directory)
    for old in reversed(entries):
        if _same(old, entry):
            return old, False
    stored = entry | {"id": entry["ticker"] + "-" + entry["price_date"] + "-" + str(
        1 + sum(1 for e in entries if e["ticker"] == entry["ticker"] and e["price_date"] == entry["price_date"])),
        _CHAINED: entries[-1]["hash"] if entries else ""}
    stored["hash"] = _hash(stored)
    path = path_of(directory)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(stored, ensure_ascii=False, sort_keys=True) + "\n")
    return stored, True


# --- history ---------------------------------------------------------------------------------------------

def history(entries, ticker, day, years=1):
    """Ratings of a company over the year before ``day``, oldest first (the disclosure of the report)."""
    start = add_year(day, -years)
    return [e for e in entries if e["ticker"] == ticker and start <= e["price_date"] <= day]


def latest(entries, day=None):
    """{ticker: last entry} at a date."""
    out = {}
    for entry in entries:
        if day is None or entry["price_date"] <= day:
            out[entry["ticker"]] = entry
    return out


def distribution(entries, day, years=1):
    """Counts of the last rating of each company rated over the year before ``day``."""
    start = add_year(day, -years)
    found = [e for e in latest(entries, day).values() if e["price_date"] >= start and e["rating"] in RATED]
    return {"companies": len(found)} | {rating: sum(1 for e in found if e["rating"] == rating) for rating in RATED}


def coverage(entries, day=None):
    """Rows of the « Equity Research » block of the newsletter: last rating of each company and what changed since the
    one before. Figures come from the ledger only."""
    out = []
    for ticker, entry in sorted(latest(entries, day).items()):
        before = [e for e in entries if e["ticker"] == ticker and e["price_date"] < entry["price_date"]]
        last = before[-1] if before else None
        change = "nouveau" if last is None else "inchangé" if last["rating"] == entry["rating"] else \
            last["rating"] + " → " + entry["rating"]
        out.append({"ticker": ticker, "name": entry["name"], "rating": entry["rating"], "confidence": entry["confidence"],
                    "price": entry["price"], "currency": entry["currency"], "date": entry["price_date"],
                    "fair_low": entry["fair_low"], "fair_high": entry["fair_high"], "change": change,
                    "since": last["price_date"] if last else None,
                    "price_change": entry["price"] / last["price"] - 1 if last and last["price"] else None})
    return out


# --- scoring -----------------------------------------------------------------------------------------------

def _after(points, day, sessions):
    """Return of a series over ``sessions`` sessions after the close of ``day``; None while it is not over."""
    days = [d for d, _ in points]
    if day not in days:
        return None
    i = days.index(day)
    if i + sessions >= len(points):
        return None
    return points[i + sessions][1] / points[i][1] - 1


def outcome(entry, prices, today):
    """Scores of one rating per horizon already over. ``prices(ticker)``: daily rows known at ``today``, or None."""
    series = {}
    for key in ("ticker", "benchmark", "sector_etf"):
        ticker = entry.get(key)
        rows = prices(ticker) if ticker else None
        series[key] = rt.series([r for r in rows if r["date"] <= today]) if rows else None
    out = {}
    for name, sessions in HORIZONS.items():
        own = _after(series["ticker"], entry["price_date"], sessions) if series["ticker"] else None
        if own is None:
            continue
        row = {"return": own}
        for key, label in (("benchmark", "vs_benchmark"), ("sector_etf", "vs_sector")):
            other = _after(series[key], entry["price_date"], sessions) if series[key] else None
            row[label] = None if other is None else own - other
        row["right"] = _right(entry["rating"], row["vs_benchmark"])
        out[name] = row
    return out


def _right(rating, gap):
    """BUY right above the benchmark, SELL right below; HOLD is not judged right or wrong, only measured."""
    if gap is None or rating not in ("BUY", "SELL"):
        return None
    return gap > 0 if rating == "BUY" else gap < 0


def scoreboard(entries, prices, today):
    """Results by rating and horizon: count, mean and median excess over the benchmark and the sector, share right."""
    rows = [(entry, outcome(entry, prices, today)) for entry in entries if entry["rating"] in RATED
            and entry["price_date"] < today]
    table = {}
    for rating in RATED:
        for name in HORIZONS:
            found = [o[name] for e, o in rows if e["rating"] == rating and name in o]
            if not found:
                continue
            gaps = [f["vs_benchmark"] for f in found if f["vs_benchmark"] is not None]
            judged = [f["right"] for f in found if f["right"] is not None]
            table[rating + " " + name] = {
                "count": len(found), "mean_vs_benchmark": mean(gaps), "median_vs_benchmark": median(gaps),
                "mean_vs_sector": mean([f["vs_sector"] for f in found]),
                "right": sum(judged) / len(judged) if judged else None}
    return {"today": today, "table": table,
            "ratings": [{"id": e["id"], "rating": e["rating"], "outcome": o} for e, o in rows]}

