"""What to collect from Yahoo, read from the ``[yahoo]`` section: instruments, extra titles, sectors, styles.

Nothing is collected that the configuration does not name, and an instrument the universe does not know is
left out with a note: a collector never widens the universe.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..config import instrument_spec
from ..normalize_base import edition_config
from .guards import Identity
from .sessions import Session

DATA_TYPES = {"index": "close", "etf": "close", "spot": "spot", "fx": "spot", "future": "future_last"}


@dataclass(frozen=True)
class Roll:
    """Nearest unexpired contract: symbol parts, and business days before the expiry when it changes."""
    root: str
    suffix: str
    days: int


@dataclass(frozen=True)
class Spec:
    """One ticker to collect. ``code``: instrument of the table, or None (series only)."""
    ticker: str
    label: str
    kind: str                               # index, etf (daily close), spot, fx, future (5-minute bars)
    session: Session
    session_name: str
    currency: str
    name: str
    role: str                               # market, sector_us, sector_eu, style
    code: str | None = None
    unit: str = ""
    limits: tuple | None = None
    max_move: float = 15
    cross: str | None = None
    peer: str | None = None
    optional: bool = False
    sector: str | None = None
    benchmark: str | None = None
    roll: Roll | None = None

    @property
    def data_type(self):
        return DATA_TYPES[self.kind]

    @property
    def identity(self):
        return Identity(self.name, self.currency, self.session.listed_tz)

    @property
    def where(self):
        """How the ticker is named in an error: the instrument first, when there is one."""
        return (self.code + " (" + self.ticker + ")") if self.code else self.ticker


def sessions(section):
    """{name: Session} of the configuration."""
    return {name: Session(conf["tz"], conf["close"], conf.get("delay_minutes", 0), conf.get("exchange_tz"))
            for name, conf in section["sessions"].items()}


def _session(known, name, where):
    if name not in known:
        raise ValueError("Configuration [yahoo] : séance inconnue pour " + where + " (" + str(name) + ")")
    return known[name]


def _quoted(ticker, conf, section, known, **fields):
    """Spec of an entry of ``instruments`` or ``extra``."""
    kind = conf["kind"]
    if kind not in DATA_TYPES:
        raise ValueError("Configuration [yahoo] : nature inconnue pour " + ticker + " (" + str(kind) + ")")
    limits = conf.get("range")
    return Spec(ticker, kind=kind, session=_session(known, conf["session"], ticker), session_name=conf["session"],
                currency=conf["currency"], name=conf["name"], role="market",
                limits=tuple(limits) if limits else None, max_move=conf.get("max_move", section["max_move"][kind]),
                cross=conf.get("cross"), peer=conf.get("peer"), optional=bool(conf.get("optional")),
                roll=Roll(**conf["roll"]) if conf.get("roll") else None, **fields)


def _instruments(cfg, known):
    section, found, notes = cfg["yahoo"], [], []
    for code, conf in section["instruments"].items():
        spec = instrument_spec(code, cfg)
        if spec is None:
            notes.append(code + " : instrument absent de la configuration, ignoré")
            continue
        found.append(_quoted(conf["ticker"], conf, section, known, label=spec["label"], code=code,
                             unit=spec["unit"] or ""))
    return found, notes


def _extra(section, known):
    return [_quoted(ticker, conf, section, known, label=conf["label"]) for ticker, conf in section["extra"].items()]


def _sectors(section, known):
    out = []
    for zone, conf in section["sectors"].items():
        for ticker, label, sector, name in conf["tickers"]:
            out.append(Spec(ticker, label, "etf", _session(known, conf["session"], ticker), conf["session"],
                            conf["currency"], name, "sector_" + zone, max_move=section["max_move"]["etf"],
                            sector=sector, benchmark=conf["benchmark"]))
    return out


def _styles(section, known):
    return [Spec(ticker, label, "etf", _session(known, session, ticker), session, currency, name, "style",
                 max_move=section["max_move"]["etf"])
            for ticker, label, session, currency, name in section["styles"]["tickers"]]


def build(cfg):
    """(specs in the order of the configuration, one per ticker; French notes)."""
    section, known = cfg["yahoo"], sessions(cfg["yahoo"])
    found, notes = _instruments(edition_config(cfg), known)
    kept, seen = [], set()
    for spec in found + _extra(section, known) + _sectors(section, known) + _styles(section, known):
        if spec.ticker in seen:
            notes.append(spec.ticker + " : titre demandé deux fois, une seule série")
            continue
        seen.add(spec.ticker)
        kept.append(spec)
    return kept, notes
