"""What the configuration says about a company: region, session, currency, kind, benchmark, sector fund."""
from __future__ import annotations

from datetime import date, datetime, timezone

from ..yahoo.sessions import Session

STANDARD, BANK, INSURER, FINANCIAL, REIT = "standard", "bank", "insurer", "financial", "reit"
BALANCE_SHEET_KINDS = frozenset({BANK, INSURER, FINANCIAL})
KIND_LABELS = {STANDARD: "société industrielle ou de services", BANK: "banque", INSURER: "assureur",
               FINANCIAL: "société financière à bilan", REIT: "foncière cotée"}


def settings(cfg):
    """The ``[equity]`` section."""
    found = cfg.get("equity")
    if not found:
        raise ValueError("Configuration invalide : section [equity] absente")
    return found


def region_of(zone, cfg):
    """Region of a listing from the time zone of its exchange."""
    regions = settings(cfg)["regions"]
    for name, table in regions.items():
        if any(zone and zone.startswith(prefix) for prefix in table["zones"]):
            return name
    return "other"


def region_table(region, cfg):
    return settings(cfg)["regions"][region]


def session_of(zone, cfg):
    """Closing time of an exchange."""
    table = settings(cfg)["sessions"]
    return Session(zone, table.get(zone, table["default"]))


def major(currency, cfg):
    """(currency in major unit, factor) of a quoting currency: pence become pounds."""
    found = settings(cfg)["minor_units"].get(currency)
    return (found[0], found[1]) if found else (currency, 1.0)


def currency_table(currency, cfg):
    """(settings of the currency, currency whose rate is used): the proxy of a currency without official rate."""
    tables = settings(cfg)["currencies"]
    table, used = tables.get(currency), currency
    if table is None:
        table = tables["default"]
    if table.get("proxy"):
        used = table["proxy"]
        table = tables[used] | {key: value for key, value in table.items() if key != "proxy"}
    return table, used


def kind_of(sheet, cfg):
    """Kind of company from the industry key of Yahoo."""
    key, table = sheet.get("industryKey") or "", settings(cfg)["kinds"]
    for kind in (BANK, INSURER, FINANCIAL):
        if key in table[kind]:
            return kind
    return REIT if key.startswith(table["reit_prefix"]) else STANDARD


def sector_etf(sheet, region, cfg):
    """Ticker of the fund of the industry, else of the sector, or None."""
    table = region_table(region, cfg)
    return (table.get("industry_etf", {}).get(sheet.get("industryKey"))
            or table.get("sector_etf", {}).get(sheet.get("sectorKey")))


def epoch_day(value):
    """ISO date (UTC) of a timestamp of Yahoo, or None."""
    if not isinstance(value, (int, float)):
        return None
    return datetime.fromtimestamp(value, timezone.utc).date().isoformat()


def days_between(first, last):
    """Calendar days between two ISO dates."""
    return (date.fromisoformat(last) - date.fromisoformat(first)).days
