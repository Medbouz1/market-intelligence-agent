"""Bank of England: estimated nominal spot curve of gilts (current month, workbook inside a ZIP).

Zero-coupon yields, continuously compounded: not the yield of a benchmark bond, and not comparable to
the basis point with the par yields of other countries. Only the date is published (noon is a
placeholder). The file is updated by noon (London) on the next business day: at 8:00 in Paris the last
curve is often two business days old. The last row is dated by the Last-Modified time of the file.
"""
from __future__ import annotations

import html
import io
import re
import zipfile
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .base import Parsed, Request, add_observation, last_modified, next_business_day, number_or_none
from .store import read_member

VERSION = "1"
LONDON = ZoneInfo("Europe/London")
_NOON = time(12, 0)
_EPOCH = date(1899, 12, 30)                     # day 0 of the spreadsheet dates
_ROW = re.compile(r"<row r=\"(\d+)\"[^>]*(?<!/)>(.*?)</row>", re.DOTALL)
_CELL = re.compile(r"<c r=\"([A-Z]+)\d+\"([^>]*)><v>([^<]*)</v></c>")
_SHEET = re.compile(r"<sheet\b[^>]*>")
_LINK = re.compile(r"<Relationship\b[^>]*>")
_STRING = re.compile(r"<si>(.*?)</si>", re.DOTALL)
_TAG = re.compile(r"<[^>]+>")


def requests(settings, asof):
    return [Request(settings["url"])]


# --- workbook -------------------------------------------------------------------------

def _attribute(tag, name):
    found = re.search(r"(?<![\w:])" + name + r"=\"([^\"]*)\"", tag)
    return html.unescape(found.group(1)) if found else None


def _part(book, name):
    return read_member(book, name).decode("utf-8")


def _sheet(book, name):
    """XML of a sheet of the workbook, by its name."""
    sheets = {_attribute(tag, "name"): _attribute(tag, "r:id")
              for tag in _SHEET.findall(_part(book, "xl/workbook.xml"))}
    links = {_attribute(tag, "Id"): _attribute(tag, "Target")
             for tag in _LINK.findall(_part(book, "xl/_rels/workbook.xml.rels"))}
    target = links.get(sheets.get(name))
    if not target:
        raise ValueError("feuille absente du classeur : " + name)
    return _part(book, "xl/" + target.removeprefix("/xl/"))


def _title(book, sheet):
    """Text of the first text cell of the sheet."""
    strings = [html.unescape(_TAG.sub("", s)) for s in _STRING.findall(_part(book, "xl/sharedStrings.xml"))]
    for _, attributes, value in _CELL.findall(sheet):
        if _attribute(attributes, "t") == "s" and int(value) < len(strings):
            return strings[int(value)].strip()
    return ""


# --- curve ------------------------------------------------------------------------------

def _columns(sheet, maturities):
    """({instrument: column letters}, number of the header row): the row of maturities, in years."""
    wanted = {float(years): instrument for instrument, years in maturities.items()}
    for number, cells in _ROW.findall(sheet):
        found = {}
        for column, attributes, value in _CELL.findall(cells):
            if _attribute(attributes, "t") is None and number_or_none(value) in wanted:
                found[wanted[float(value)]] = column
        if len(found) == len(wanted):
            return found, int(number)
    raise ValueError("ligne des maturités introuvable")


def _rows(sheet, after):
    """(date, {column: match of the cell}, match of the date cell, cells) of the dated rows below the header."""
    for number, cells in _ROW.findall(sheet):
        found = list(_CELL.finditer(cells))
        if int(number) <= after or not found or found[0].group(1) != "A" or _attribute(found[0].group(2), "t"):
            continue
        serial = number_or_none(found[0].group(3))
        if serial is None or serial != int(serial):
            continue
        values = {m.group(1): m for m in found if _attribute(m.group(2), "t") is None}
        yield _EPOCH + timedelta(days=int(serial)), values, found[0], cells


def _published(day, last, modified):
    """(moment the curve was public, True when the file gives the time)."""
    if day == last and modified is not None and day < modified.astimezone(LONDON).date() <= day + timedelta(days=7):
        return modified, True
    return datetime.combine(next_business_day(day), _NOON, LONDON), False


def _curve_sheet(body, settings):
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            workbook = read_member(archive, settings["workbook"])
        with zipfile.ZipFile(io.BytesIO(workbook)) as book:
            sheet = _sheet(book, settings["sheet"])
            title = _title(book, sheet)
    except zipfile.BadZipFile as exc:
        raise ValueError("archive ZIP illisible") from exc
    if title != settings["sheet_title"]:
        raise ValueError("feuille inattendue : " + title)
    return sheet


def parse(body, settings, *, request=None, content_type="", headers=None, asof=None, state=None):
    sheet = _curve_sheet(body, settings)
    columns, header = _columns(sheet, settings["instruments"])
    rows = list(_rows(sheet, header))
    last, modified, parsed = max((r[0] for r in rows), default=None), last_modified(headers), Parsed()
    for day, values, first, cells in rows:
        known_at, exact = _published(day, last, modified)
        for instrument, column in columns.items():
            cell = values.get(column)
            if cell is None or number_or_none(cell.group(3)) is None:
                continue
            add_observation(parsed, instrument, cell.group(3), data_type="yield_curve",
                            observed=datetime.combine(day, _NOON, LONDON), precision="date",
                            known_at=known_at, exact=exact, extract=cells[first.start():cell.end()])
    if not parsed.items:
        raise ValueError("aucune courbe lue dans le classeur")
    return parsed
