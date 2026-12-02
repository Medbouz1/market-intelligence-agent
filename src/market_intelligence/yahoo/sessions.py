"""Trading sessions: when a daily bar is a close, and which ones were known at the cutoff.

Times come from the zone of the exchange (zoneinfo), never from a fixed offset. A half day counts from the
usual close: later than its real close, never earlier. No holiday is assumed: the dates are those of the data.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from functools import cached_property
from zoneinfo import ZoneInfo

_SETTLING = timedelta(hours=2)              # after it, the last trade Yahoo shows no longer says anything
_ROUNDING = timedelta(minutes=1)


@dataclass(frozen=True)
class Session:
    """Closing time of an exchange and delay (minutes) of Yahoo's data for it."""
    tz: str
    close: str
    delay_minutes: int = 0
    exchange_tz: str | None = None          # zone Yahoo gives to the ticker, when it differs

    @cached_property
    def zone(self):
        return ZoneInfo(self.tz)

    @property
    def listed_tz(self):
        return self.exchange_tz or self.tz

    @property
    def delay(self):
        return timedelta(minutes=self.delay_minutes)

    def closed_at(self, day):
        """Aware time of the close of the session ``day`` (date or ISO date)."""
        day = date.fromisoformat(day) if isinstance(day, str) else day
        return datetime.combine(day, time.fromisoformat(self.close), self.zone)

    def known_at(self, day):
        """Moment when Yahoo gives that close."""
        return self.closed_at(day) + self.delay


def _final(day, session, retrieved_at, market_time):
    """False when the last trade Yahoo shows for the day comes before the close just passed."""
    if market_time is None or market_time.astimezone(session.zone).date().isoformat() != day:
        return True
    closed = session.closed_at(day)
    return retrieved_at >= closed + _SETTLING or market_time >= closed - _ROUNDING


def completed(rows, session, asof, retrieved_at, market_time=None):
    """(rows of the sessions closed and known at the cutoff, French note on the others or None)."""
    limit = min(asof, retrieved_at)
    kept = [row for row in rows if session.known_at(row["date"]) <= limit]
    if kept and not _final(kept[-1]["date"], session, retrieved_at, market_time):
        kept = kept[:-1]
    left = len(rows) - len(kept)
    return kept, str(left) + " séance(s) non terminée(s) à l'arrêt" if left else None


def business_age(day, today):
    """Weekdays after the ISO date ``day`` up to ``today`` included."""
    span = (today - date.fromisoformat(day)).days
    return sum(1 for n in range(span) if (today - timedelta(days=n)).weekday() < 5)
