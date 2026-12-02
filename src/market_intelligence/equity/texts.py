"""French wording and number formats of the report. Rounding happens here, once, when a figure is shown."""
from __future__ import annotations

from datetime import date, datetime

from ..fmt import NB, PARIS, hour_text, number

DASH = "–"
SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥", "CHF": "CHF"}
COUNTRIES = {"United States": "États-Unis", "France": "France", "Germany": "Allemagne", "United Kingdom": "Royaume-Uni",
             "Switzerland": "Suisse", "Netherlands": "Pays-Bas", "Spain": "Espagne", "Italy": "Italie", "Japan": "Japon",
             "Taiwan": "Taïwan", "Belgium": "Belgique", "Ireland": "Irlande", "Denmark": "Danemark", "Sweden": "Suède",
             "Norway": "Norvège", "Finland": "Finlande", "South Korea": "Corée du Sud", "China": "Chine",
             "Canada": "Canada", "Luxembourg": "Luxembourg", "Austria": "Autriche", "Portugal": "Portugal"}
SECTORS = {"Technology": "Technologie", "Communication Services": "Communication", "Healthcare": "Santé",
           "Consumer Cyclical": "Consommation cyclique", "Consumer Defensive": "Consommation de base",
           "Energy": "Énergie", "Financial Services": "Finance", "Industrials": "Industrie",
           "Basic Materials": "Matériaux", "Real Estate": "Immobilier", "Utilities": "Services aux collectivités"}
INDUSTRIES = {
    "Semiconductors": "Semi-conducteurs", "Specialty Industrial Machinery": "Machines industrielles",
    "Banks - Regional": "Banques", "Banks - Diversified": "Banques", "Software - Application": "Logiciels",
    "Software - Infrastructure": "Logiciels d'infrastructure", "Luxury Goods": "Luxe",
    "Consumer Electronics": "Électronique grand public", "Aerospace & Defense": "Aéronautique et défense",
    "Auto Manufacturers": "Automobile", "Oil & Gas Integrated": "Pétrole et gaz",
    "Drug Manufacturers - General": "Pharmacie", "Telecom Services": "Télécommunications",
    "Insurance - Diversified": "Assurance", "Internet Content & Information": "Services internet",
    "Electrical Equipment & Parts": "Équipement électrique",
    "Semiconductor Equipment & Materials": "Équipement pour semi-conducteurs"}


def symbol(currency):
    return SYMBOLS.get(currency, currency or "")


# --- numbers --------------------------------------------------------------------------------------------

def num(x, decimals=1, sign=False):
    return DASH if x is None else number(x, decimals, sign)


def pct(x, decimals=1, sign=False):
    """Fraction shown as a percentage."""
    return DASH if x is None else number(100 * x, decimals, sign) + NB + "%"


def points(x, decimals=1):
    """Difference of two fractions, in signed points."""
    return DASH if x is None else number(100 * x, decimals, True) + NB + "pts"


def times(x, decimals=1):
    return DASH if x is None else number(x, decimals) + NB + "x"


def money(x, currency, decimals=None):
    """Price or value per share: two decimals under 1 000, none above."""
    if x is None:
        return DASH
    places = (2 if abs(x) < 1000 else 0) if decimals is None else decimals
    return number(x, places) + NB + symbol(currency)


def rounded(x, currency):
    """Value per share without false precision: no decimal above 50, one between 10 and 50, two below."""
    if x is None:
        return DASH
    return money(x, currency, 0 if abs(x) >= 50 else 1 if abs(x) >= 10 else 2)


def span(low, high, currency):
    """« 161 à 290 $ »: the two bounds with the same decimals."""
    if low is None or high is None:
        return DASH
    places = 0 if abs(high) >= 50 else 1 if abs(high) >= 10 else 2
    return number(low, places) + " à " + number(high, places) + NB + symbol(currency)


def billions(x, currency=None, decimals=1):
    """Amount in billions (« 215,9 Md$ »), in millions below one billion."""
    if x is None:
        return DASH
    unit, scale = ("Md", 1e9) if abs(x) >= 1e9 else ("M", 1e6)
    text = number(x / scale, decimals if unit == "Md" else 0)
    return text + NB + unit + (symbol(currency) if currency else "")


def unit_of(amounts):
    """(unit, factor) of a chart of amounts: billions, millions or units."""
    top = max((abs(x) for x in amounts if x is not None), default=0.0)
    return ("Md", 1e-9) if top >= 1e9 else ("M", 1e-6) if top >= 1e6 else ("", 1.0)


def shown(value, unit):
    """A criterion in its unit."""
    if value is None:
        return DASH
    if unit in ("%", "%/an"):
        return pct(value, 1) + ("/an" if unit == "%/an" else "")
    if unit == "pts":
        return points(value)
    if unit == "écart":
        return points(value).lstrip("+")
    if unit == "x":
        return times(value, 2)
    return billions(10 ** value) if unit == "log10" else num(value, 2)


# --- dates ------------------------------------------------------------------------------------------------

def day(iso):
    """« 27/11/2026 »."""
    return DASH if not iso else date.fromisoformat(iso[:10]).strftime("%d/%m/%Y")


def moment(iso):
    """« 02/12/2026 à 15h30 » in Paris time."""
    found = datetime.fromisoformat(iso).astimezone(PARIS)
    return found.strftime("%d/%m/%Y") + " à " + hour_text(found)


def period(flow):
    """« trimestre clos le 30/09/2026 »."""
    return ("trimestre" if flow["basis"] == "quarter" else "exercice") + " clos le " + day(flow["end"])


def month(iso):
    """« 01/2026 »."""
    return DASH if not iso else iso[5:7] + "/" + iso[:4]


# --- words --------------------------------------------------------------------------------------------------

def country(name):
    return COUNTRIES.get(name, name or "pays non précisé")


def sector(name):
    return SECTORS.get(name, name or "secteur non précisé")


def industry(name):
    return INDUSTRIES.get(name, name or "")


def plural(count, word, many=None):
    return str(count) + " " + (word if count < 2 else many or word + "s")
