"""Panels of index members: the last session, and the one-session change of every line that can be vouched for.

Sessions are read from the panel itself, exchange by exchange (suffix of the tickers): a date is a session of an
exchange when most of its lines have a close that day, so one stray or partial day is not one. The change of a
line runs from the previous session of its exchange to the last session of the panel; a line without both closes,
on a closed exchange, or with a jump that looks like an unadjusted split, is not counted and says why.
"""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field

from ..fmt import number
from ..technicals import MAX_GAP_DAYS
from .inputs import Missing, gap_days, listed, session_close
from .jumps import last_jump, suspicious

NO_CLOSE, CLOSED, JUMP = "clôture absente", "place fermée", "saut de cours suspect"


@dataclass
class Line:
    """One member: its closes up to the last session, and its change when it can be vouched for."""
    ticker: str
    dates: list
    closes: list
    sessions: list                   # sessions of its exchange up to the last session of the panel
    change: float | None = None      # % since the previous session of its exchange
    reason: str | None = None        # why it is not counted
    jump: int = 0                    # index of its first close after its last suspicious change


@dataclass
class Board:
    """One index at its last session."""
    index: str
    day: str
    asof: str                        # close of the session: ISO time, or its date when the time is unknown
    members: int
    lines: list
    entries: list                    # panels of closes used
    names: dict = field(default_factory=dict)

    @property
    def counted(self):
        return [line for line in self.lines if line.change is not None]

    def coverage_issue(self, minimum_pct, closed_too=False):
        """Why the coverage is too low to speak for the index, or None; ``closed_too`` counts the closed exchanges in."""
        covered = len(self.counted) + (closed_too and sum(line.reason == CLOSED for line in self.lines))
        if covered and covered * 100 >= minimum_pct * self.members:
            return None
        return "couverture insuffisante (" + count(covered, "titre") + " sur " + str(self.members) + ")"

    def jumps(self):
        """« couverture : XXX (−50,0 %) » of the suspicious changes of the session, or None."""
        found = [line.ticker + " (" + _move(*line.closes[-2:]) + ")" for line in self.lines if line.reason == JUMP]
        return JUMP + ", " + ("titres écartés" if len(found) > 1 else "titre écarté") + " : " + listed(found) \
            if found else None


def _move(before, after):
    return number(100 * (after / before - 1), 1, sign=True) + " %" if before > 0 else "prix nul"


def count(n, noun):
    """« 1 titre », « 5 titres »."""
    return str(n) + " " + noun + ("s" if n > 1 else "")


# --- reading ------------------------------------------------------------------------------

def indices(inputs):
    """Indices that have a panel of closes, in the order of the bundle."""
    return list(dict.fromkeys(e.get("index") for e in inputs.series
                              if e.get("kind") == "panel" and e.get("field") == "close" and e.get("index")))


def panel(inputs, index, name):
    """(entries, {ticker: (dates, values)}) of one field of an index, its documents brought together."""
    entries = [e for e in inputs.series
               if e.get("kind") == "panel" and e.get("field") == name and e.get("index") == index]
    data = {}
    for entry in entries:
        data |= inputs.panel(entry)
    return entries, data


# --- sessions -------------------------------------------------------------------------------

def _exchange(ticker):
    """Suffix of a ticker (« .PA »), '' for a ticker without one (United States)."""
    return ticker.rpartition(".")[2] if "." in ticker else ""


def _counts(lines):
    """{date: number of lines with a value}."""
    out = {}
    for dates, _values in lines:
        for day in dates:
            out[day] = out.get(day, 0) + 1
    return out


def _sessions(lines, share_pct):
    """Dates on which most of the lines that have data have a value."""
    active = sum(1 for dates, _values in lines if dates)
    return sorted(day for day, n in _counts(lines).items() if n * 100 >= share_pct * active)


def _by_exchange(closes, share_pct):
    groups = {}
    for ticker, found in closes.items():
        groups.setdefault(_exchange(ticker), []).append(found)
    return {name: _sessions(lines, share_pct) for name, lines in groups.items()}


# --- lines ------------------------------------------------------------------------------------

def _cut(values, day):
    """(dates, closes) up to ``day``."""
    dates, closes = values
    end = bisect_right(dates, day)
    return dates[:end], closes[:end]


def _reason(line, day, rules):
    """Why a line has no one-session change, or None."""
    if not line.sessions or line.sessions[-1] != day:
        return CLOSED
    if not line.dates or line.dates[-1] != day or len(line.sessions) < 2 or len(line.dates) < 2:
        return NO_CLOSE
    previous = line.sessions[-2]
    if line.dates[-2] != previous or gap_days(previous, day) > MAX_GAP_DAYS:
        return NO_CLOSE
    return JUMP if suspicious(line.closes[-2], line.closes[-1], rules) else None


def _line(ticker, values, sessions, day, rules):
    dates, closes = _cut(values, day)
    line = Line(ticker, dates, closes, sessions)
    line.reason = _reason(line, day, rules)
    if line.reason is None:
        line.change = 100 * (closes[-1] / closes[-2] - 1)
    line.jump = last_jump(closes, rules)
    return line


# --- boards -------------------------------------------------------------------------------------

def _board(inputs, index):
    conf = inputs.settings["panel"]
    entries, closes = panel(inputs, index, "close")
    sessions = _sessions(list(closes.values()), conf["session_share_pct"])
    if not sessions:
        raise Missing("aucune séance dans le panneau")
    day = sessions[-1]
    inputs.check_fresh(day)
    calendars = {name: [d for d in found if d <= day]
                 for name, found in _by_exchange(closes, conf["session_share_pct"]).items()}
    names = inputs.members.get(index) or {}
    lines = [_line(ticker, closes[ticker], calendars[_exchange(ticker)], day, inputs.settings["jumps"])
             for ticker in sorted(closes)]
    moment = session_close(entries[0], day)
    return Board(index, day, moment.isoformat() if moment else day, len(closes.keys() | names.keys()), lines, entries,
                 names)


def board(inputs, index):
    """Board of an index, read once; ``Missing`` with the reason otherwise."""
    if index not in inputs.boards:
        try:
            inputs.boards[index] = _board(inputs, index)
        except Missing as exc:
            inputs.boards[index] = exc
    found = inputs.boards[index]
    if isinstance(found, Missing):
        raise Missing(str(found))
    return found


def each(inputs, build):
    """([build(board) of every index that can be read], {index: reason}); ``Missing`` when there is none."""
    rows, refused = [], {}
    names = indices(inputs)
    if not names:
        raise Missing("aucun panneau de cours dans la collecte")
    for index in names:
        try:
            rows.append(build(board(inputs, index)))
        except Missing as exc:
            refused[index] = str(exc)
    if not rows:
        raise Missing(" ; ".join(name + " : " + reason for name, reason in refused.items()))
    return rows, refused
