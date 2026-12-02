"""Archived documents of an equity study: CSV texts of the raw store, written and read here.

Same form as the documents of the newsletter's Yahoo collector (« ; » separators, decimal points, comment
lines « # key;value », one header line), in full precision. Prices use ``yahoo.documents.ohlcv``.
"""
from __future__ import annotations

import math

from ..yahoo.documents import table

SEPARATOR = ";"


def figure(value):
    """Text of a number in full precision, empty when absent or not finite."""
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return ""
        return str(int(value)) if value.is_integer() and abs(value) < 1e15 else repr(value)
    return str(value)


def number(text):
    """Finite float of a cell, None when it is empty or not a number."""
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


# --- writing ----------------------------------------------------------------------------

def statement_text(lines, header):
    """Document of a financial statement ``{line: {ISO period end: value}}``, oldest period first."""
    periods = sorted({day for values in lines.values() for day in values})
    rows = [[name] + [figure(values.get(day)) for day in periods] for name, values in lines.items()]
    return table("statement", header, ["line"] + periods, rows)[0]


def fields_text(fields, header):
    """Document of the fields of an information sheet ``{key: number or text}``."""
    rows = [[key, figure(value)] for key, value in sorted(fields.items()) if figure(value) != ""]
    return table("fields", header, ["key", "value"], rows)[0]


def rows_text(kind, columns, rows, header):
    """Document of a list of dicts, one line each."""
    cells = [[figure(row.get(name)) for name in columns] for row in rows]
    return table(kind, header, list(columns), cells)[0]


# --- reading ----------------------------------------------------------------------------

def read_table(text):
    """(header, columns, rows of cells) of an archived document."""
    header, lines = {}, []
    for line in text.splitlines():
        if line.startswith("# "):
            key, _, value = line[2:].partition(SEPARATOR)
            header[key] = value
        elif line:
            lines.append(line.split(SEPARATOR))
    if not lines:
        raise ValueError("document sans ligne d'en-tête")
    columns = lines[0]
    for cells in lines[1:]:
        if len(cells) != len(columns):
            raise ValueError("document irrégulier : " + str(len(cells)) + " champs pour " + str(len(columns)))
    return header, columns, lines[1:]


def read_statement(text):
    """(header, {line: {ISO period end: value}}) of a financial statement."""
    header, columns, rows = read_table(text)
    periods = columns[1:]
    lines = {}
    for cells in rows:
        values = {day: number(cell) for day, cell in zip(periods, cells[1:])}
        lines[cells[0]] = {day: value for day, value in values.items() if value is not None}
    return header, lines


def read_fields(text):
    """(header, {key: float or text}) of an information sheet."""
    header, _columns, rows = read_table(text)
    out = {}
    for key, cell in rows:
        value = number(cell)
        out[key] = cell if value is None else value
    return header, out


def read_rows(text):
    """(header, [{column: float, text or None}]) of a list of dicts."""
    header, columns, rows = read_table(text)
    out = []
    for cells in rows:
        row = {}
        for name, cell in zip(columns, cells):
            value = number(cell)
            row[name] = None if cell == "" else cell if value is None else value
        out.append(row)
    return header, out
