"""Exact futures contracts: which one an edition shows, and what its symbol says.

By default the contract is the one Yahoo's continuous series follows (``underlyingSymbol``, which rolls with the
open interest). On Monday mornings Yahoo names none (« GC.CMX »): the most traded of the next ones is kept. Where the
press quotes the nearest month until it expires (oil), the configuration gives a ``roll``: the candidates are built
from the month codes and the first one is kept whose expiry, read on Yahoo, is more than ``days`` business days away.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone

from ..fmt import PARIS
from .client import YahooError

MONTH_CODES = "FGHJKMNQUVXZ"
EXCHANGES = {"NYM": "NYMEX", "CMX": "COMEX", "CME": "CME", "CBT": "CBOT", "NYB": "ICE Futures US"}
CANDIDATES = 4                              # delivery months tried, from the month of the edition
ACTIVE = 6                                  # the same for the most traded one: in July, gold already trades December
# A monthly contract further away means a nearer one was not read.
# shortcut: WTI is 38 days away when the 25th is a Monday holiday, then missing one day, revisit before December 2028
WITHIN_DAYS = 36
_CONTRACT = re.compile(r"([A-Z0-9]+)([FGHJKMNQUVXZ])(\d{2})\.([A-Z]{3})")
_FAMILY = re.compile(r"([A-Z0-9]+)(\.(?:" + "|".join(EXCHANGES) + "))")
_MONTH_NAMES = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_NAMED_MONTH = re.compile(r"\b(" + "|".join(_MONTH_NAMES) + r")[ -](?:20)?(\d{2})\b")


def contract_of(symbol):
    """{month, exchange, symbol, name} of an exact contract (« CLF27.NYM »: NYMEX CL, 2027-01), or None."""
    found = _CONTRACT.fullmatch(symbol) if isinstance(symbol, str) else None
    if not found or found.group(4) not in EXCHANGES:
        return None
    exchange, month = EXCHANGES[found.group(4)], MONTH_CODES.index(found.group(2)) + 1
    return {"month": "20" + found.group(3) + "-{:02d}".format(month), "exchange": exchange, "symbol": symbol,
            "name": exchange + " " + found.group(1)}


def month_issue(quote, contract):
    """Why the name of a contract contradicts its month, or None (a truncated name says nothing)."""
    found = _NAMED_MONTH.search(quote.short_name or "")
    if not found:
        return None
    named = "20" + found.group(2) + "-{:02d}".format(_MONTH_NAMES.index(found.group(1)) + 1)
    if named == contract["month"]:
        return None
    return "échéance différente entre le contrat (" + contract["month"] + ") et son nom (" + named + ")"


def expiry_of(info):
    """Expiry date Yahoo gives, or None (an expired contract has none)."""
    try:
        return date.fromisoformat(str(info.get("expireIsoDate"))[:10])
    except ValueError:
        stamp = info.get("expireDate")
        return datetime.fromtimestamp(stamp, timezone.utc).date() if isinstance(stamp, (int, float)) else None


def business_days_before(day, count):
    """The weekday ``count`` weekdays before ``day`` (holidays are not known)."""
    while count > 0:
        day -= timedelta(days=1)
        count -= day.weekday() < 5
    return day


def _listed(root, suffix, client, day, count):
    """(symbol, info, expiry) of the next contracts not expired; a candidate that cannot be read stops everything."""
    for n in range(count):
        month = day.month - 1 + n
        symbol = root + MONTH_CODES[month % 12] + str(day.year + month // 12)[2:] + suffix
        try:
            info = client.info(symbol)
        except YahooError as exc:
            if exc.status == "not_found":
                continue
            raise
        expiry = expiry_of(info)
        if expiry is not None:
            yield symbol, info, expiry


def _nearest(roll, client, day):
    """(contract, info) of the nearest contract not yet rolled."""
    for symbol, info, expiry in _listed(roll.root, roll.suffix, client, day, CANDIDATES):
        if day >= business_days_before(expiry, roll.days):
            continue
        if (expiry - day).days > WITHIN_DAYS:
            raise YahooError("échéance la plus proche illisible (premier contrat trouvé : " + symbol + ")", "not_found")
        return contract_of(symbol), info
    raise YahooError("aucun contrat non échu trouvé (" + roll.root + ")", "not_found")


def _most_traded(root, suffix, client, day):
    """(contract, info) of the contract with the largest volume, then open interest."""
    found = list(_listed(root, suffix, client, day, ACTIVE))
    if not found:
        raise YahooError("aucun contrat non échu trouvé (" + root + ")", "not_found")
    symbol, info, _expiry = max(found, key=lambda one: (one[1].get("volume") or 0, one[1].get("openInterest") or 0))
    return contract_of(symbol), info


def choose(spec, client, asof):
    """(contract, info, French rule) of the contract an edition shows for a future."""
    day = asof.astimezone(PARIS).date()
    if spec.roll is not None:
        return *_nearest(spec.roll, client, day), "échéance la plus proche"
    info = client.info(spec.ticker)
    named = str(info.get("underlyingSymbol"))
    if contract_of(named):
        return contract_of(named), info, "contrat suivi par Yahoo"
    family = _FAMILY.fullmatch(named)
    if family is None:
        raise YahooError("contrat exact inconnu (underlyingSymbol : " + named + ")", "not_found")
    return *_most_traded(*family.groups(), client, day), "contrat le plus échangé"
