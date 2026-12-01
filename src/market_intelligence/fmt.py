"""French number, date and status formatting; instrument table and colour thresholds.

Pure functions, no I/O. Values are formatted, never computed: a market change is
only ever displayed from the snapshot's ``change_value``.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple
from zoneinfo import ZoneInfo

NB = " "      # espace insécable (jamais U+202F, que reportlab coupe)
MINUS = "−"   # signe moins typographique
PARIS = ZoneInfo("Europe/Paris")


class Instrument(NamedTuple):
    label: str
    decimals: int
    unit: str
    change_unit: str
    threshold: float
    abs_decimals: int
    group: str


INSTRUMENTS = {
    "S&P 500": Instrument("S&P 500", 2, "", "%", 0.25, 2, "Actions US"),
    "Nasdaq 100": Instrument("Nasdaq 100", 2, "", "%", 0.25, 2, "Actions US"),
    "CAC 40": Instrument("CAC 40", 2, "", "%", 0.25, 2, "Actions Europe"),
    "Euro Stoxx 50": Instrument("Euro Stoxx 50", 2, "", "%", 0.25, 2, "Actions Europe"),
    "UST 2Y": Instrument("Treasury 2 ans", 2, "%", "pb", 2, 0, "Taux US"),
    "UST 10Y": Instrument("Treasury 10 ans", 2, "%", "pb", 2, 0, "Taux US"),
    "Bund 2Y": Instrument("Bund 2 ans", 2, "%", "pb", 2, 0, "Taux allemands"),
    "Bund 10Y": Instrument("Bund 10 ans", 2, "%", "pb", 2, 0, "Taux allemands"),
    "EUR/USD": Instrument("EUR/USD", 4, "", "%", 0.20, 4, "Euro/dollar"),
    "Gold": Instrument("Or", 2, "$/oz", "%", 0.30, 2, "Or"),
    "Brent": Instrument("Brent", 2, "$/b", "%", 0.30, 2, "Pétrole"),
    "WTI": Instrument("WTI", 2, "$/b", "%", 0.30, 2, "Pétrole"),
}

WEATHER_GROUPS = ("Actions US", "Actions Europe", "Taux US", "Taux allemands",
                  "Euro/dollar", "Or", "Pétrole")

_MORNING_THRESHOLDS = {"%": 0.25, "pb": 2, "pts": 0.50}
_ABS_SUFFIX = {"pts": "pts", "USD": "$", "": ""}
_CHANGE_DECIMALS = {"%": 2, "pb": 0, "pts": 2}     # pts: volatility index changes (VIX)

_DAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
_DAYS_ABBR = ("lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim.")
_MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet",
           "août", "septembre", "octobre", "novembre", "décembre")
_MONTHS_ABBR = ("JANV.", "FÉVR.", "MARS", "AVR.", "MAI", "JUIN", "JUIL.",
                "AOÛT", "SEPT.", "OCT.", "NOV.", "DÉC.")
_STATUS_PREFIX = {
    "close": "Clôture", "fixing": "Fixing", "reference": "Référence",
    "intraday": "Séance", "delayed": "Différé", "unavailable": "Non vérifié",
}


def _round(x, decimals):
    """Half-up rounding on the decimal value (what a reader expects), not on the binary float."""
    return float(Decimal(str(x)).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP))


def shown(value, unit):
    """The change as displayed (2 decimals for % and pts, 0 for pb): colours are decided on this value."""
    return _round(value, _CHANGE_DECIMALS[unit])


def number(x, decimals, sign=False):
    """French number: non-breaking thousands, decimal comma, U+2212 minus."""
    r = _round(x, decimals)
    body = "{:,.{d}f}".format(abs(r), d=decimals)
    body = body.replace(",", "\x00").replace(".", ",").replace("\x00", NB)
    if r == 0:
        return body
    if r < 0:
        return MINUS + body
    return ("+" if sign else "") + body


def change_text(value, unit):
    return number(value, _CHANGE_DECIMALS[unit], sign=True) + NB + unit


def abs_text(value, unit, decimals):
    suffix = _ABS_SUFFIX.get(unit, unit)
    text = number(value, decimals, sign=True)
    return text + NB + suffix if suffix else text


def direction(value, threshold):
    """1 up, -1 down, 0 flat (a move counts once it reaches the threshold)."""
    if value is None:
        return None
    v = round(float(value), 6)
    if v >= threshold:
        return 1
    if v <= -threshold:
        return -1
    return 0


def morning_threshold(unit):
    try:
        return _MORNING_THRESHOLDS[unit]
    except KeyError:
        raise ValueError("Unité de variation inconnue : " + str(unit)) from None


def typo(text):
    """Minus sign, non-breaking spaces in thousands and before units (plain text, unescaped)."""
    t = text.replace("\u202f", NB)
    t = re.sub(r"(?<![\w\-\u2212])-(?=\d)", MINUS, t)
    t = re.sub(r"(?<=\d) (?=\d{3}\b)", NB, t)
    return re.sub(r" (?=(%|pb|\$|pts)(\W|$))", NB, t)


def to_paris(iso):
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except (ValueError, AttributeError) as exc:
        raise ValueError("Horodatage ISO 8601 invalide : " + str(iso)) from exc
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("Fuseau horaire absent : " + str(iso))
    return dt.astimezone(PARIS)


def edition_day(asof):
    return to_paris(asof).date()


def _day_number(d):
    return "1er" if d.day == 1 else str(d.day)


def date_words(d):
    return _DAYS[d.weekday()] + " " + _day_number(d) + " " + _MONTHS[d.month - 1]


def date_long(d):
    words = date_words(d)
    return words[0].upper() + words[1:] + " " + str(d.year)


def day_label(d):
    return _DAYS_ABBR[d.weekday()] + " " + str(d.day)


def month_abbr(d):
    return _MONTHS_ABBR[d.month - 1]


def hour_text(dt):
    return str(dt.hour) + "h" + "{:02d}".format(dt.minute)


def status_text(status, asof):
    prefix = _STATUS_PREFIX.get(status, "Non vérifié")
    if status == "unavailable" or not asof:
        return prefix
    dt = to_paris(asof)
    text = prefix + " " + dt.strftime("%d/%m")
    if status in ("intraday", "delayed"):
        text += " " + dt.strftime("%H:%M")
    return text
