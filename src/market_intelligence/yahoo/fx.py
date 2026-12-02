"""Currency days rebuilt from hourly bars.

The daily bars Yahoo gives for a currency pair carry, as « close », the price of the beginning of the day
(found on 2 December 2026: it may even lie outside the low-high range). The day is therefore rebuilt here with
the market convention: it ends at 17:00 in New York, Sunday evening belongs to Monday.
"""
from __future__ import annotations

from datetime import time, timedelta
from zoneinfo import ZoneInfo

from .documents import archived

NEW_YORK = ZoneInfo("America/New_York")
CLOSE = time(17, 0)
_LAST_START = 12                            # a day whose last bar starts before noon has no close


def _day(start):
    """Local start in New York and currency day of a bar."""
    local = start.astimezone(NEW_YORK)
    day = local.date()
    return local, day + timedelta(days=1) if local.time() >= CLOSE else day


def _merged(day, bars):
    highs = [b.high if b.high is not None else b.close for b in bars]
    lows = [b.low if b.low is not None else b.close for b in bars]
    close = archived(bars[-1].close)
    first = bars[0].open if bars[0].open is not None else bars[0].close
    return {"date": day.isoformat(), "open": archived(first), "high": archived(max(highs)),
            "low": archived(min(lows)), "close": close, "adj_close": close, "volume": None}


def days(bars):
    """Daily rows (Monday to Friday) of hourly bars; a day that stops before noon in New York is left out."""
    by_day = {}
    for bar in sorted(bars, key=lambda b: b.start):
        if bar.close is None or bar.close <= 0:
            continue
        local, day = _day(bar.start)
        by_day.setdefault(day, []).append((local, bar))
    out = []
    for day in sorted(by_day):
        found = by_day[day]
        last = found[-1][0]
        if day.weekday() < 5 and last.date() == day and last.hour >= _LAST_START:
            out.append(_merged(day, [bar for _local, bar in found]))
    return out
