"""Shared fakes of the Yahoo tests: raw store, client, bars, context. Every figure is fictitious, no network."""
import copy
import hashlib
import os
import unittest
from datetime import date, datetime, time, timedelta, timezone
from unittest import mock
from zoneinfo import ZoneInfo

from market_intelligence import config
from market_intelligence.config import load_config
from market_intelligence.fmt import PARIS
from market_intelligence.yahoo.client import Bar, Call, Quote, YahooError

ASOF = datetime(2030, 1, 10, 8, 0, tzinfo=PARIS)                # Thursday, 8:00 in Paris (winter time)
NOW = datetime(2030, 1, 10, 8, 5, tzinfo=PARIS)                 # the collection starts after the cutoff
LAST = "2030-01-09"                                             # last session closed in Europe and in New York

with mock.patch.dict(os.environ):
    os.environ.pop(config.ENV_VAR, None)
    CFG = load_config()


def cfg(**yahoo):
    """Fresh copy of the packaged configuration, with keys of ``[yahoo]`` replaced."""
    out = copy.deepcopy(CFG)
    out["yahoo"].update(yahoo)
    return out


class MemoryStore:
    """The interface of ``collect.store.RawStore``, in memory."""

    def __init__(self):
        self.bodies, self.metas = {}, {}

    def put(self, body, meta, ext):
        sha = hashlib.sha256(body).hexdigest()
        self.bodies.setdefault(sha, bytes(body))
        self.metas.setdefault(sha, dict(meta, sha256=sha, size=len(body), ext=ext))
        return sha

    def has(self, sha):
        return sha in self.bodies

    def get(self, sha):
        return self.bodies[sha]

    def meta(self, sha):
        return self.metas[sha]

    def text(self, sha):
        return self.get(sha).decode("utf-8")


class Context(dict):
    """The context the collection gives to an extra collector: attributes or keys."""

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name) from None


def context(configuration=None, asof=ASOF, now=NOW, store=None):
    return Context(edition_date=asof.astimezone(PARIS).date(), asof=asof, cfg=configuration or cfg(),
                   store=store or MemoryStore(), now=lambda: now, run={"started_at": asof, "ended_at": None})


# --- bars ------------------------------------------------------------------------------

def weekdays(n, end=LAST):
    """``n`` dates, Monday to Friday, the last one on or before ``end``."""
    out, day = [], date.fromisoformat(end)
    while len(out) < n:
        if day.weekday() < 5:
            out.append(day)
        day -= timedelta(days=1)
    return out[::-1]


def daily(closes, tz="America/New_York", end=LAST, days=None, volume=1000, span=1.0):
    """Daily bars of these closes on weekdays: they start at midnight of the exchange."""
    zone = ZoneInfo(tz)
    days = days or weekdays(len(closes), end)
    return tuple(Bar(datetime.combine(d, time(), zone), c, c + span, c - span, c, c, volume)
                 for d, c in zip(days, closes))


def ramp(n, first=100.0, step=1.0):
    return [first + step * i for i in range(n)]


def five_minutes(last_start, closes, tz="Europe/Paris", volume=10):
    """5-minute bars of these closes, the last one starting at ``last_start`` (aware)."""
    zone = ZoneInfo(tz)
    return tuple(Bar(last_start.astimezone(zone) - timedelta(minutes=5 * k), c, c, c, c, c, volume)
                 for k, c in zip(range(len(closes) - 1, -1, -1), closes))


def hourly(points, tz="Europe/London"):
    """Hourly bars of (aware start, close) points."""
    zone = ZoneInfo(tz)
    return tuple(Bar(start.astimezone(zone), c, c, c, c, c, 0) for start, c in points)


def quote(ticker, bars, name="Nom fictif", currency="USD", tz="America/New_York", market_time=None, long_name=None,
          exchange="XXX", retrieved=NOW):
    return Quote(ticker, tuple(bars), currency, name, long_name or name, tz, exchange, market_time, retrieved)


# --- client ----------------------------------------------------------------------------

class FakeClient:
    """A client that answers from dictionaries; an absent answer is « not_found »."""

    version = "fictive 0"

    def __init__(self, quotes=None, infos=None, events=None, earnings=None, news=None):
        self.quotes, self.infos = quotes or {}, infos or {}
        self.event_rows, self.earning_rows, self.news_rows = events, earnings, news or {}
        self.calls, self.asked = [], []

    def _answer(self, kind, ticker, answer, size):
        self.asked.append((kind, ticker))
        failed = isinstance(answer, YahooError)
        if answer is None:
            answer, failed = YahooError("aucune donnée fictive", "not_found"), True
        self.calls.append(Call(kind, ticker, answer.status if failed else "ok", 0 if failed else size(answer), 0.1,
                               NOW, str(answer) if failed else None))
        if failed:
            raise answer
        return answer

    def history(self, ticker, *, period="2y", interval="1d", prepost=False):
        return self._answer("history " + interval, ticker, self.quotes.get((ticker, interval)), lambda q: len(q.bars))

    def info(self, ticker):
        return self._answer("info", ticker, self.infos.get(ticker), len)

    def events(self, start, end, regions):
        return self._answer("events", "calendar", self.event_rows, len)

    def earnings(self, start, end, market_cap):
        return self._answer("earnings", "calendar", self.earning_rows, len)

    def news(self, ticker, count):
        return self._answer("news", ticker, self.news_rows.get(ticker), len)

    def map(self, function, items):
        out = []
        for item in items:
            try:
                out.append(function(item))
            except YahooError as exc:
                out.append(exc)
        return out


def utc(*parts):
    return datetime(*parts, tzinfo=timezone.utc)


class TestFakes(unittest.TestCase):
    def test_weekdays_end_on_the_last_session(self):
        days = weekdays(6)
        self.assertEqual((days[-1].isoformat(), len(days)), (LAST, 6))
        self.assertTrue(all(d.weekday() < 5 for d in days))


if __name__ == "__main__":
    unittest.main()
