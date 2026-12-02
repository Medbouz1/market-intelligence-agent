"""``collect_yahoo``: extra collector of the collection (Yahoo Finance through yfinance).

Four isolated stages: instruments and series, panels of index members, calendars, press titles. Every result is
archived as a CSV document; every call is in an archived journal and in the collection log (the members of the
indices as one line). A stage that fails is reported and the others go on; without yfinance the collector fails
with a clear message and the edition continues.
"""
from __future__ import annotations

from collections import Counter

from . import agenda, documents, markets, news, panels, specs
from .client import YahooClient, YahooError
from .documents import Archive, quote_url, stamp

VERSION = "1"
COLLECTOR = "yahoo"
_PAGES = {"history 1d": "history", "info": "", "news": "news"}
_WORDS = {"history 1d": "séances", "history 5m": "barres de 5 minutes", "history 60m": "barres horaires",
          "info": "fiche", "events": "calendrier économique", "earnings": "publications de résultats",
          "news": "titres de presse"}
_URLS = {"events": agenda.ECONOMIC_URL, "earnings": agenda.EARNINGS_URL}
_CALL_COLUMNS = ("heure", "nature", "titre", "statut", "lignes", "secondes", "note")
_SHOWN = 6


def _of(ctx, name):
    """A field of the context, given as a key or as an attribute."""
    return ctx[name] if isinstance(ctx, dict) else getattr(ctx, name)


def _entry(section, status, errors=(), notes=(), **more):
    """Status line of the collector."""
    return {"id": COLLECTOR, "version": VERSION, "status": status, "source_id": section["source_id"], "critical": False,
            "instruments": list(section["instruments"]), "errors": list(errors), "notes": list(notes), **more}


# --- log ------------------------------------------------------------------------------------

def _line(call, stale):
    """Log entry of one call."""
    url = _URLS.get(call.kind) or quote_url(call.ticker, _PAGES.get(call.kind, ""))
    note = _WORDS.get(call.kind, call.kind) + " " + call.ticker + " : " + str(call.rows) + " ligne(s)"
    note += " ; " + call.note if call.note else ""
    status = "stale" if call.status == "ok" and call.kind == "history 1d" and call.ticker in stale else call.status
    return {"url": url, "at": stamp(call.at), "status": status, "collector": COLLECTOR, "note": note}


def _members_line(calls):
    """Log entry of the calls for the members of the indices, together."""
    counts = Counter(call.status for call in calls)
    failed = [call.ticker for call in calls if call.status != "ok"]
    note = "membres des indices : " + str(len(calls)) + " appels, " + str(counts["ok"]) + " lus"
    if failed:
        note += ", en échec : " + ", ".join(failed[:_SHOWN])
        note += " et " + str(len(failed) - _SHOWN) + " autre(s)" if len(failed) > _SHOWN else ""
    return {"url": quote_url("^GSPC", "components"), "at": stamp(calls[-1].at), "status": "ok" if counts["ok"] else "failed",
            "collector": COLLECTOR, "note": note}


def _archive_calls(client, archive, now):
    """Document of every call of the run."""
    rows = [[stamp(c.at), c.kind, c.ticker, c.status, c.rows, c.seconds, c.note or ""] for c in client.calls]
    text, _lines = documents.table("journal des appels", {"bibliotheque": archive.library, "consulte": stamp(now)},
                                   _CALL_COLUMNS, rows)
    archive.put(text, url=documents.SITE + "/", title="journal des appels", retrieved_at=now)


# --- stages ---------------------------------------------------------------------------------

class _Run:
    """The stages of one run and what they gave."""

    def __init__(self, cfg, client, archive, asof, now):
        self.cfg, self.section, self.client, self.archive = cfg, cfg["yahoo"], client, archive
        self.asof, self.now = asof, now
        self.errors, self.notes, self.stale, self.members = [], [], set(), []
        self.out = {"observations": [], "series": [], "calendar": [], "headlines": []}

    def _guarded(self, label, stage, keys):
        """Run one stage; a fault is reported and the others go on."""
        try:
            found = stage()
        except Exception as exc:          # whatever happens in a stage, the others go on
            self.errors.append(label + " : " + type(exc).__name__ + " : " + str(exc))
            return
        self.errors += found.errors
        self.notes += found.notes
        self.stale |= getattr(found, "stale", set())
        for key in keys:
            self.out[key] += getattr(found, key)

    def _markets(self):
        chosen, notes = specs.build(self.cfg)
        self.notes += notes
        return markets.collect(chosen, self.client, self.archive, self.section, self.asof, self.now)

    def _panels(self):
        before = len(self.client.calls)
        try:
            return panels.collect(self.cfg, self.client, self.archive, self.asof, self.now)
        finally:
            self.members = self.client.calls[before:]

    def stages(self):
        self._guarded("instruments et séries", self._markets, ("observations", "series"))
        for name, label, stage, keys in (
                ("calendar", "calendriers", lambda: agenda.collect(self.cfg, self.client, self.archive, self.asof, self.now),
                 ("calendar",)),
                ("news", "titres de presse", lambda: news.collect(self.cfg, self.client, self.archive, self.asof, self.now),
                 ("headlines",)),
                ("panels", "membres des indices", self._panels, ("series",))):
            if self.section[name]["enabled"]:
                self._guarded(label, stage, keys)

    def log(self):
        members = {id(call) for call in self.members}
        lines = [_line(call, self.stale) for call in self.client.calls if id(call) not in members]
        return lines + ([_members_line(self.members)] if self.members else [])

    def bundle(self):
        """The partial bundle."""
        log = self.log()
        _archive_calls(self.client, self.archive, self.now())
        found = any(self.out.values())
        status = "ok" if not self.errors else "partial" if found else "failed"
        entry = _entry(self.section, status, self.errors, self.notes, calls=len(self.client.calls),
                       rate_limited=getattr(self.client, "rate_limited", 0), library=self.archive.library)
        return {"collectors": [entry], "documents": self.archive.documents, **self.out, "log": log}


def collect_yahoo(ctx, client=None):
    """Partial bundle of Yahoo Finance: ``ctx`` is the context of ``collect.run.collect`` (attributes or keys).

    ``client`` replaces the yfinance client (tests). Nothing observed or published after ``ctx.asof`` is kept.
    """
    cfg, section = _of(ctx, "cfg"), _of(ctx, "cfg")["yahoo"]
    if not section.get("enabled"):
        return {"collectors": [_entry(section, "skipped", notes=["collecteur désactivé ([yahoo] enabled)"])]}
    now = _of(ctx, "now")
    try:
        client = client or YahooClient(section, now=now)
    except YahooError as exc:
        return {"collectors": [_entry(section, "failed", errors=[str(exc)])]}
    archive = Archive(_of(ctx, "store"), section["source_id"], COLLECTOR, "yfinance " + client.version)
    run = _Run(cfg, client, archive, _of(ctx, "asof"), now)
    run.stages()
    return run.bundle()
