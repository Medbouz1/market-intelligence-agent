"""Proof of figures and extracts. Pure functions, deterministic, no model involved.

- Extraction: the extract is found word for word in the archived document, and every figure is in the extract.
- Writing: every figure of a text exists in the dossier, at displayed rounding, with a compatible unit.

Enumerated exceptions, and nothing else: instrument names and maturities of the configuration, years, dates and
hours present in the dossier, and short labels (G7, T3, 3e trimestre, 52 semaines, moyenne à 50 jours…). Numbers are
read in French and English spellings (« $1.8T », « 1 800 milliards »), with the reader of ``provenance``
(``_figures``); figures written in words before a unit are checked too.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from functools import lru_cache

from ..engine import MARKETS, parse_time
from ..fmt import INSTRUMENTS, PARIS
from ..provenance import _figures
from ..schema_v2 import _plain_numbers

MIN_EXTRACT, MAX_EXTRACT = 12, 1_200

_MONTHS = {}
for _names in (("janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout", "septembre", "octobre",
                "novembre", "decembre"),
               ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
                "november", "december"),
               ("januar", "februar", "marz", "april", "mai", "juni", "juli", "august", "september", "oktober",
                "november", "dezember")):
    _MONTHS.update({_name: _n for _n, _name in enumerate(_names, 1)})
_MONTH = "(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + ")"
# Abbreviations, English and French. « mar. » is a Tuesday: never a month. « sept » is a seven: a month with its dot only.
_SHORT_MONTHS = {"jan": 1, "janv": 1, "feb": 2, "fev": 2, "fevr": 2, "apr": 4, "avr": 4, "jun": 6, "jul": 7, "juil": 7,
                 "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12}
_SHORT = ("((?:" + "|".join(sorted(set(_SHORT_MONTHS) - {"sept"}, key=len, reverse=True)) + r")\b\.?|sept\.)")

_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})(?:t\d{2}:\d{2}(?::\d{2})?(?:z|[+-]\d{2}:?\d{2})?)?\b")
_DAY_MONTH = re.compile(r"\b(\d{1,2})(?:er|st|nd|rd|th|\.)?\s+" + _MONTH + r"\b(?:,?\s+(\d{4}))?")
_MONTH_DAY = re.compile(r"\b" + _MONTH + r"\s+(\d{1,2})(?:st|nd|rd|th)?\b(?!\d)(?:,?\s+(\d{4}))?")
_DAY_SHORT = re.compile(r"\b(\d{1,2})(?:er|st|nd|rd|th)?\s+" + _SHORT + r"(?:,?\s+(\d{4})\b)?")
_SHORT_DAY = re.compile(r"\b" + _SHORT + r"\s+(\d{1,2})(?:st|nd|rd|th)?\b(?!\d)(?:,?\s+(\d{4})\b)?")
# « Dec. 8-9 », « 8 et 9 decembre » : two days before or after one month. « mar 30, 2027 » : March, the year says so.
_ANY_MONTH = "(" + _MONTH[1:-1] + "|" + _SHORT[1:-1] + ")"
_TO = r"(?:er|st|nd|rd|th)?\s*(?:-|–|et|au|and|to|through|bis|und)\s*"
_DAYS_MONTH = re.compile(r"(?<![\d,.])(\d{1,2})" + _TO + r"(\d{1,2})\s+" + _ANY_MONTH)
_MONTH_DAYS = re.compile(r"\b" + _ANY_MONTH + r"\s+(\d{1,2})" + _TO + r"(\d{1,2})\b(?![,.]?\d|\s?%)")
_MARCH = re.compile(r"\bmar\.?\s+(\d{1,2}),?\s+(\d{4})\b")
_SHORT_WORD = re.compile(r"\b" + _SHORT)
_MONTH_YEAR = re.compile(r"\b" + _MONTH + r"\s+(\d{4})\b")
_SLASH = re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{4}))?\b")
_HOUR = re.compile(r"\b(\d{1,2})\s?(?:h|heures?)\s?(\d{2})?\b|\b(\d{1,2}):(\d{2})\b")
_YEAR = re.compile(r"(?<![\d,.])((?:19|20)\d{2})(?![\d,.]*\d)(?!\s?(?:%|pb\b|points?\b|\$|€|milli))")
_LABEL = re.compile(r"\b(?:g7|g10|g20|f?[tqsh][1-4]|covid-19|m[123]|52 semaines"
                    r"|[1-4](?:er|e)(?: et [1-4]e)? (?:trimestre|semestre)s?"
                    r"|moyennes? (?:mobiles? )?(?:a |de |sur )?(?:20|50|100|200)(?: jours| seances)?)\b")
_MATURITY = re.compile(r"\b(?:a|taux|treasury|treasuries|bund|bunds|ust|rendements?|echeances?|maturites?|le|du|pente"
                       r"|segment)\s+(\d{1,2})(?:\s*(?:-|et|a)\s*(\d{1,2}))?\s+ans\b")
_FISCAL = re.compile(r"\bfy(\d{2})\b")
_GLUED = re.compile(r"\b(?=\w*\d)(?=\w*[a-z])\w+\b")
_AMOUNT = re.compile(r"(?<=\d)(bn|b|mn|m|trn|tn|t|bps?|pb|mds?)\b")            # « $24B », « 25bps »
_SPELLED = {"b": "billion", "bn": "billion", "m": "million", "mn": "million", "t": "trillion", "tn": "trillion",
            "trn": "trillion"}
_NUMBER = re.compile(r"\d+(?:,\d+)*")
_UNIT = re.compile(r"\s?(%|pour ?cents?|per ?cent|pb\b|points? de base|basis points?|bps?\b|milliards?\b|billions?\b"
                   r"|mds?\b|millions?\b|trillions?\b)")
_UNITS = (("%", ("%", "pour", "per")), ("pb", ("pb", "points", "point", "basis", "bp")),
          ("Md", ("milliard", "billion", "md")), ("M", ("million",)), ("T", ("trillion",)))

_WORDS = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8, "neuf": 9,
          "dix": 10, "onze": 11, "douze": 12, "treize": 13, "quatorze": 14, "quinze": 15, "seize": 16, "vingt": 20,
          "vingts": 20, "trente": 30, "quarante": 40, "cinquante": 50, "soixante": 60, "cent": 100, "cents": 100}
_WORD = "(?:" + "|".join(sorted(_WORDS, key=len, reverse=True)) + ")"
_IN_WORDS = re.compile(r"\b(" + _WORD + r"(?:(?:[- ]et[- ]|[- ])" + _WORD + r")*)\s+(points? de base|pour ?cents?"
                       r"|milliards?|millions?|milliers?)\b")


def plain(text):
    """Lowercase text without accents; typographic spaces, apostrophes and dashes made plain."""
    text = text.replace("’", "'").replace(" ", " ").replace(" ", " ")
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def squash(text):
    """Text with every run of white space reduced to one space: the only freedom given to an extract."""
    return " ".join(text.replace(" ", " ").replace(" ", " ").split())


# --- extracts -----------------------------------------------------------------------------

def extract_error(extract, document_text):
    """French reason why an extract proves nothing, or None."""
    wanted = squash(extract or "")
    if len(wanted) < MIN_EXTRACT:
        return "extrait absent ou trop court"
    if len(wanted) > MAX_EXTRACT:
        return "extrait trop long"
    if wanted not in squash(document_text):
        return "extrait introuvable mot pour mot dans le document archivé"
    return None


# --- what a text may quote -------------------------------------------------------------------

@dataclass
class Grounds:
    """Numbers (with the units they carry), dates, years, hours and alphanumeric words that a text may quote."""
    numbers: dict = field(default_factory=dict)
    days: set = field(default_factory=set)
    years: set = field(default_factory=set)
    hours: set = field(default_factory=set)
    words: set = field(default_factory=set)
    names: object = None                       # compiled names of the configuration that carry digits
    maturities: frozenset = frozenset()

    def add_day(self, day):
        self.days.add((day.month, day.day))
        self.years.add(day.year)


def _configured_names(cfg):
    """Codes and labels of the configured instruments and spreads that contain a digit."""
    extended = cfg.get("instruments", {}).get("extended", {})
    names = list(MARKETS) + [spec.label for spec in INSTRUMENTS.values()]
    names += list(extended) + [table.get("label") for table in extended.values()]
    names += [entry.get(key) for entry in cfg.get("derived") or [] for key in ("code", "label")]
    return tuple(name for name in names if name and any(c.isdigit() for c in name))


@lru_cache(maxsize=16)
def _names_pattern(names):
    """(pattern of the plain names, longest first; their maturities)."""
    ordered = sorted({plain(name) for name in names}, key=len, reverse=True)
    bodies = [r"\s*".join(re.escape(part) for part in name.split()) for name in ordered]
    pattern = re.compile(r"(?<!\w)(?:" + "|".join(bodies) + r")(?!\w)") if bodies else None
    return pattern, frozenset(int(n) for name in ordered for n in re.findall(r"\b(\d{1,2}) ans\b", name))


def new_grounds(cfg):
    """Empty grounds: only the names and maturities of the configuration may carry digits."""
    pattern, maturities = _names_pattern(_configured_names(cfg))
    return Grounds(names=pattern, maturities=maturities)


def add_text(grounds, text):
    """Let a text be quoted: its numbers with their units, its dates, hours, years and labels."""
    masked, dates = _dates(_masked_names(plain(text), grounds))
    for kind, value in dates:
        if kind == "day":
            grounds.days.add(value[:2])
            grounds.years |= {value[2]} if value[2] else set()
        else:
            (grounds.years if kind == "year" else grounds.hours).add(value)
    masked = _spelled(masked)
    grounds.words |= set(_GLUED.findall(masked))
    grounds.years |= {2000 + int(year) for year in _FISCAL.findall(masked)}
    for values, unit, _token in _numbers(masked):
        for value in values:
            grounds.numbers.setdefault(value, set()).add(unit)
            if unit == "T":                                                     # 1.8 trillion : 1 800 milliards
                grounds.numbers.setdefault(value * 1000, set()).add("Md")


def add_value(grounds, value):
    """Let any JSON value be quoted, recursively; ISO dates and times count in Paris time as well."""
    if isinstance(value, dict):
        for item in value.values():
            add_value(grounds, item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            add_value(grounds, item)
    elif isinstance(value, str):
        add_text(grounds, value)
        _add_moment(grounds, value)
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        grounds.numbers.setdefault(abs(Decimal(str(value))), set()).add("")


def _add_moment(grounds, text):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}(T.*)?", text):
        return
    try:
        if len(text) == 10:
            grounds.add_day(date.fromisoformat(text))
            return
        moment = parse_time(text)
    except ValueError:
        return
    for local in (moment, moment.astimezone(PARIS)):
        grounds.add_day(local.date())
        grounds.hours.add((local.hour, local.minute))


# --- reading a text ------------------------------------------------------------------------------

def _masked_names(text, grounds):
    return grounds.names.sub(" ", text) if grounds.names else text


def _short_month(name):
    return _SHORT_MONTHS[name.rstrip(".")]


def _dates(text):
    """(text without its dates, hours and years, [(kind, value)])."""
    found = []

    def day(month, number, year=None):
        found.append(("day", (int(month), int(number), int(year) if year else None)))
        return " "

    text = _MARCH.sub(r"march \1 \2", text)
    text = _MONTH_DAYS.sub(r"\1 \2 \1 \3", _DAYS_MONTH.sub(r"\1 \3 \2 \3", text))
    text = _ISO.sub(lambda m: day(m[2], m[3], m[1]), text)
    text = _DAY_MONTH.sub(lambda m: day(_MONTHS[m[2]], m[1], m[3]), text)
    text = _MONTH_YEAR.sub(lambda m: found.append(("year", int(m[2]))) or " ", text)
    text = _MONTH_DAY.sub(lambda m: day(_MONTHS[m[1]], m[2], m[3]), text)
    text = _DAY_SHORT.sub(lambda m: day(_short_month(m[2]), m[1], m[3]), text)
    text = _SHORT_DAY.sub(lambda m: day(_short_month(m[1]), m[2], m[3]), text)
    text = _SLASH.sub(lambda m: day(m[2], m[1], m[3]), text)
    text = _HOUR.sub(lambda m: found.append(("hour", (int(m[1] or m[3]), int(m[2] or m[4] or 0)))) or " ", text)
    text = _YEAR.sub(lambda m: found.append(("year", int(m[1]))) or " ", text)
    return text, found


def _unit(text, end):
    found = _UNIT.match(text, end)
    if not found:
        return ""
    return next(unit for unit, heads in _UNITS if found[1].startswith(heads))


def _spelled(text):
    """« 24b » → « 24 billion », « 25bps » → « 25 bps »."""
    return _AMOUNT.sub(lambda m: " " + _SPELLED.get(m[1], m[1]), text)


def _numbers(text):
    """(possible values, unit, token) of every number of a plain text; digits glued to letters are words."""
    text = _plain_numbers(_GLUED.sub(" ", text))
    for found in _NUMBER.finditer(text):
        yield _figures(found[0]), _unit(text, found.end()), found[0]


def _word_value(words):
    total = 0
    for word in re.split(r"[- ]+", words):
        if word != "et":
            value = _WORDS[word]
            total = total * value if value in (20, 100) and 0 < total < value and word != "vingt" else total + value
    return 80 + total - 24 if words.startswith("quatre-vingt") and total < 80 else total


# --- checking a text -------------------------------------------------------------------------------

def _date_problems(dates, grounds):
    for kind, value in dates:
        if kind == "day" and (value[:2] not in grounds.days or (value[2] and value[2] not in grounds.years)):
            yield "date absente du dossier (" + str(value[1]) + "/" + str(value[0]) + ")"
        elif kind == "year" and value not in grounds.years:
            yield "année absente du dossier (" + str(value) + ")"
        elif kind == "hour" and value not in grounds.hours:
            yield "heure absente du dossier (" + str(value[0]) + "h" + "{:02d}".format(value[1]) + ")"


def _unit_fits(unit, known):
    """A unit must be one the dossier gives to this number; a bare number takes any unit."""
    if unit == "" or unit in known:
        return True
    return known == {""}


def _number_problems(text, grounds):
    for values, unit, token in _numbers(text):
        known = [grounds.numbers[value] for value in values if value in grounds.numbers]
        if not known:
            yield "chiffre absent du dossier (" + token + (" " + unit if unit else "") + ")"
        elif not any(_unit_fits(unit, units) for units in known):
            yield "unité différente de celle du dossier (" + token + " " + unit + ")"
    for found in _IN_WORDS.finditer(text):
        if Decimal(_word_value(found[1])) not in grounds.numbers:
            yield "chiffre en lettres absent du dossier (" + found[1] + ")"


def _mask_allowed(text, grounds):
    """Text without the enumerated labels, the maturities of the configuration and the dossier's own words."""
    text = _LABEL.sub(" ", text)

    def maturity(found):
        numbers = {int(n) for n in found.groups() if n}
        return " " if numbers <= grounds.maturities else found[0]
    text = _MATURITY.sub(maturity, text)
    for word in sorted(grounds.words, key=len, reverse=True):
        text = re.sub(r"\b" + re.escape(word) + r"\b", " ", text)
    return text


def text_problems(text, grounds):
    """French problems of the figures, dates and hours of a text that the grounds do not hold."""
    masked, dates = _dates(_masked_names(plain(text), grounds))
    problems = list(_date_problems(dates, grounds))
    masked = _spelled(_mask_allowed(masked, grounds))
    problems += ["terme chiffré absent du dossier (" + word + ")" for word in _GLUED.findall(masked)]
    return problems + list(_number_problems(masked, grounds))


def figures_in(text, cfg):
    """Every figure of a text outside names, dates and maturities (used to refuse a figure, whatever it is)."""
    grounds = new_grounds(cfg)
    masked, _found = _dates(_masked_names(plain(text), grounds))
    return [token for _values, _unit_, token in _numbers(_spelled(_mask_allowed(masked, grounds)))]


def quoted(text, cfg):
    """{(value, unit)} of the figures of a text that a reader would recognise elsewhere: with a unit, with
    decimals, or of three digits and more."""
    grounds = new_grounds(cfg)
    masked, _found = _dates(_masked_names(plain(text), grounds))
    out = set()
    for values, unit, token in _numbers(_spelled(_mask_allowed(masked, grounds))):
        value = max(values)
        if unit or "," in token or value >= 100:
            out.add((value, unit))
    return out


# --- dates and signs of an extract -------------------------------------------------------------------

def days_in(text):
    """{(month, day)} written in a text, in any of the read formats."""
    return {value[:2] for kind, value in _dates(plain(text))[1] if kind == "day"}


def hours_in(text):
    """{(hour, minute)} written in a text (« 14h30 », « 14:30 »)."""
    return {value for kind, value in _dates(plain(text))[1] if kind == "hour"}


def mentions_month(text, month):
    """True when the text names the month (French, English or German, abbreviated or not) or writes a date in it."""
    body = plain(text)
    names = [name for name, number in _MONTHS.items() if number == month]
    if any(re.search(r"\b" + name + r"\b", body) for name in names):
        return True
    return month in {_short_month(m[1]) for m in _SHORT_WORD.finditer(body)} | {m for m, _d in days_in(text)}


_DOWN = re.compile(r"\b(?:fell|fall|falls|falling|declin\w*|decreas\w*|drop\w*|contract\w*|shrank|down|lower|negative"
                   r"|minus|baiss\w*|recul\w*|diminu\w*|repli\w*|chut\w*|contraction|negati\w*|moins|gesunken|ruckgang"
                   r"|sank)\b")


def sign_error(value, extract):
    """A negative value needs a minus sign or a wording of decrease in its extract, and conversely."""
    body = _plain_numbers(plain(extract))
    token = str(abs(Decimal(str(value))).normalize()).replace(".", ",")
    minus = re.search(r"(?<![\d,])-\s?" + re.escape(token) + r"(?:0*)(?!\d)", body) is not None
    if value < 0 and not minus and not _DOWN.search(body):
        return "valeur négative sans signe ni baisse dans l'extrait"
    if value > 0 and minus:
        return "signe contraire à celui de l'extrait"
    return None

