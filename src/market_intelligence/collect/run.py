"""Run the configured collectors and write a bundle: ``market-intelligence-collect``.

One failing collector never stops the others; every failure is written in the collection log. The
bundle only holds items whose proof was checked; an item refused by the checks is reported, not kept.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import sys
import time
from datetime import date, datetime, timedelta
from datetime import time as clock
from pathlib import Path
from urllib.parse import urlsplit

from .. import __version__
from ..config import instrument_spec, load_config
from ..engine import parse_time
from ..fmt import PARIS
from ..provenance import check_collection_log, publication_day
from .base import history_start, universe
from .bundle import (
    BUNDLE_VERSION, ITEM_CHECKS, ITEM_LISTS, STATUS_WORDS, Proofs, check_document, identity, save_bundle,
    validate_bundle,
)
from .fetch import USER_AGENT, FetchError, fetch
from .store import RawStore

MODULES = ("ust", "ecb_fx", "bundesbank", "boe", "mof_jgb", "rss", "ical", "eurostat")
PARTIAL_KEYS = ("collectors", "documents", "log") + ITEM_LISTS
_INHERITED = ("timeout_s", "max_bytes", "history_days")
_MAX_ERRORS = 10


def _stamp(moment):
    return moment.astimezone(PARIS).isoformat(timespec="seconds")


def _stamp_after(moment):
    """The next whole second, so that a window closes after everything read in its last second."""
    return _stamp(moment + timedelta(seconds=1) if moment.microsecond else moment)


def _clock(now):
    """A function giving the current time, from None, a fixed time or a function."""
    if now is None:
        return lambda: datetime.now(PARIS)
    return now if callable(now) else lambda: now


def _message(exc):
    """French text of a refusal, or the type and text of an unexpected error; never a local path."""
    if isinstance(exc, ValueError):
        return str(exc)
    return type(exc).__name__ + " : " + ((exc.strerror or "") if isinstance(exc, OSError) else str(exc))


def _late(data, asof):
    """True when an item was observed, published or last revised after the cutoff."""
    times = [data.get(key) for key in ("observed_at", "released_at", "vintage")]
    if data.get("published_precision") == "exact":
        times.append(data.get("published_at"))
    if data.get("published_precision") == "date":
        if publication_day(data["published_at"]) > asof.astimezone(PARIS).date():
            return True
    return any(parse_time(value) > asof for value in times if isinstance(value, str) and "T" in value)


class Context(dict):
    """What an extra collector receives, read as ``ctx.asof`` or ``ctx["asof"]`` (see ``collect``)."""

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name) from None


# --- official collectors ---------------------------------------------------------------

def collectors(cfg):
    """(id, settings, module) of the enabled collectors, in the order of the configuration."""
    section = cfg["collect"]
    for ident, entry in section["collectors"].items():
        if not entry.get("enabled"):
            continue
        if entry.get("module") not in MODULES:
            raise ValueError("Collecteur " + ident + " : module inconnu (" + str(entry.get("module")) + ")")
        settings = {**{key: section[key] for key in _INHERITED}, **entry}
        settings["series"] = {sid: conf for sid, conf in section.get("statistics", {}).items()
                              if conf.get("collector") == ident}
        yield ident, settings, importlib.import_module("." + entry["module"], __package__)


class _Network:
    """The fetcher of a run: one download per URL, a minimum delay between two requests to a host."""

    def __init__(self, fetcher, section):
        self.fetcher, self.section = fetcher, section
        self.seen, self.last = {}, {}

    def _wait(self, host):
        delay = self.section["host_delay_s"].get(host, 0) if self.fetcher is fetch else 0
        if host in self.last and delay:
            time.sleep(max(0.0, self.last[host] + delay - time.monotonic()))
        self.last[host] = time.monotonic()

    def get(self, url, settings):
        if url not in self.seen:
            self._wait(urlsplit(url).hostname)
            try:
                self.seen[url] = self.fetcher(
                    url, allowed_hosts=settings["allowed_hosts"], timeout_s=settings["timeout_s"],
                    max_bytes=settings["max_bytes"], user_agent=self.section["user_agent"] or USER_AGENT)
            except FetchError as exc:
                self.seen[url] = exc
            except Exception as exc:              # whatever it is, it stops the collectors of this page only
                self.seen[url] = FetchError(_message(exc))
        if isinstance(self.seen[url], FetchError):
            raise self.seen[url]
        return self.seen[url]


class _Run:
    """What a run accumulates: documents, items, log and status of the collectors."""

    def __init__(self, cfg, store, asof, network, now):
        self.cfg, self.store, self.asof, self.network, self.now = cfg, store, asof, network, now
        self.started = now()
        self.documents, self.log, self.collectors = {}, [], []
        self.items = {kind: [] for kind in ITEM_LISTS}
        self.seen = set()
        self.latest = [self.started]

    # --- shared by the official and the extra collectors ---

    def _log(self, ident, url, at, status, note=None):
        self.log.append({"url": url, "at": _stamp(at), "status": status, "collector": ident, "note": note})

    def _keep(self, kind, data, proofs, known_at=None):
        """Complete, check and keep one item, once; False when it comes after the cutoff."""
        if kind == "observations" and not data.get("unit"):
            spec = instrument_spec(data.get("instrument"), self.cfg)
            data["unit"] = spec["unit"] if spec else None
        if (known_at is not None and known_at > self.asof) or _late(data, self.asof):
            data["after_cutoff"] = True
        ITEM_CHECKS[kind](data, proofs)
        key = (kind,) + identity(kind, data)
        if key not in self.seen:
            self.seen.add(key)
            self.items[kind].append(data)
        return not data.get("after_cutoff")

    def _close(self, entry):
        """Counts and status of a collector, from what was kept."""
        entry["documents"] = sum(1 for d in self.documents.values() if d["collector"] == entry["id"])
        for kind in ITEM_LISTS:
            entry[kind] = sum(1 for item in self.items[kind] if item["collector"] == entry["id"])
        if entry["errors"] and entry["status"] in ("ok", "partial"):
            kept = any(entry[kind] for kind in ITEM_LISTS)
            entry["status"] = "partial" if kept else "failed"

    # --- one document of an official collector ---

    def _document(self, response, settings, ident):
        meta = {"url": response.url, "http_status": response.status, "content_type": response.content_type,
                "headers": dict(response.headers), "retrieved_at": _stamp(response.retrieved_at), "collector": ident}
        sha = self.store.put(response.body, meta, settings["ext"])
        self.latest.append(response.retrieved_at)
        if sha not in self.documents:
            self.documents[sha] = {
                "sha256": sha, "url": response.url, "source_id": settings["source_id"], "title": settings["title"],
                "publisher": settings["publisher"], "origin": settings["origin"], "kind": settings["kind"],
                "published_at": None, "published_precision": "unknown", "retrieved_at": meta["retrieved_at"],
                "http_status": response.status, "content_type": response.content_type, "collector": ident}
        return sha

    def _wanted(self, item, settings, skipped):
        """False for an instrument the configuration does not know, or an observation older than the history."""
        if item.kind != "observations":
            return True
        if not instrument_spec(item.data["instrument"], self.cfg):
            skipped.add(item.data["instrument"])
            return False
        return datetime.fromisoformat(item.data["observed_at"]).date() >= history_start(settings, self.asof)

    def _date_document(self, sha, dated):
        """A rolling document is dated by the latest of its items that was public at the cutoff."""
        if not dated or self.documents[sha]["published_precision"] != "unknown":
            return
        data = max(dated, key=lambda pair: pair[0])[1]
        if "published_precision" in data:
            at, precision = data["published_at"], data["published_precision"]
        else:
            at, precision = data["vintage"], "exact"
        self.documents[sha].update(published_at=at, published_precision=precision)

    def _parse(self, response, request, settings, module, ident, state):
        """Archive and parse one document: (notes, refusals)."""
        sha = self._document(response, settings, ident)
        parsed = module.parse(response.body, settings, request=request, content_type=response.content_type,
                              headers=response.headers, asof=self.asof, state=state)
        proofs = Proofs([self.documents[sha]], self.store, self.cfg, self.asof)
        skipped, refused, dated = set(), [], []
        for item in parsed.items:
            if not self._wanted(item, settings, skipped):
                continue
            data = dict(item.data, document=sha, collector=ident)
            try:
                if self._keep(item.kind, data, proofs, item.known_at) and item.known_at is not None:
                    dated.append((item.known_at, data))
            except ValueError as exc:
                refused.append(str(exc))
        self._date_document(sha, dated)
        notes = list(dict.fromkeys(parsed.notes))
        if skipped:
            notes.append("instruments absents de la configuration, ignorés : " + ", ".join(sorted(skipped)))
        return notes, refused

    def _read(self, request, settings, module, ident, state):
        """Fetch, archive and parse one document; the errors (none when it was read)."""
        try:
            response = self.network.get(request.url, settings)
        except FetchError as exc:
            self._log(ident, request.url, self.now(), exc.status, str(exc))
            return [(request.key + " : " if request.key else "") + str(exc) + " (" + request.url + ")"]
        try:
            notes, refused = self._parse(response, request, settings, module, ident, state)
        except Exception as exc:      # a broken document must not stop the run: it is logged, its collector fails
            note = (request.key + " : " if request.key else "") + "document illisible : " + _message(exc)
            self._log(ident, request.url, response.retrieved_at, "failed", note)
            return [note]
        note = "; ".join(notes + refused[:_MAX_ERRORS]) or None
        self._log(ident, request.url, response.retrieved_at, "failed" if refused else "ok", note)
        return refused[:_MAX_ERRORS]

    def official(self, ident, settings, module):
        """Run one configured collector and add its status line."""
        wanted = settings.get("instruments", {})
        known = [name for name in wanted if instrument_spec(name, self.cfg)]
        entry = {"id": ident, "version": module.VERSION, "status": "ok", "source_id": settings["source_id"],
                 "critical": settings["source_id"] in self.cfg["collect"]["critical_sources"],
                 "instruments": known, "errors": [], "notes": []}
        self.collectors.append(entry)
        if wanted and not known:
            entry["status"] = "skipped"
            entry["notes"].append("aucun de ses instruments n'est dans la configuration : " + ", ".join(wanted))
            return self._close(entry)
        try:
            requests, state = module.requests(settings, self.asof), {}
        except Exception as exc:      # same rule as a broken document
            requests, state = [], {}
            entry["errors"].append("requêtes impossibles : " + _message(exc))
        for request in requests:
            if request.key in wanted and request.key not in known:
                entry["notes"].append("instrument absent de la configuration, ignoré : " + request.key)
                continue
            entry["errors"] += self._read(request, settings, module, ident, state)
        return self._close(entry)

    # --- extra collectors ---

    def extra(self, call, position, ctx):
        """Run one extra collector and merge what it returns; whatever it does, the others go on."""
        name = getattr(call, "__name__", None) or type(call).__name__
        before = {c["id"] for c in self.collectors}
        try:
            part = call(ctx)
            if not isinstance(part, dict):
                raise ValueError("bundle partiel attendu")
            entries = self._extra_entries(part, before, name)
        except Exception as exc:      # isolated: the failure is reported, the run goes on
            ident = name if name not in before else name + "_" + str(position)
            entries = {ident: {"id": ident, "version": None, "status": "failed", "instruments": [],
                               "errors": [_message(exc)], "notes": []}}
            part = {}
        self.collectors += entries.values()
        self._merge(part, entries)
        for entry in entries.values():
            self._close(entry)

    def _extra_entries(self, part, before, name):
        """Status lines given by an extra collector, completed; {id: entry}."""
        entries = {}
        for given in part.get("collectors") or [{"id": name}]:
            ident = given.get("id")
            if not isinstance(ident, str) or not ident or ident in before or ident in entries:
                raise ValueError("identifiant de collecteur absent ou déjà pris : " + str(ident))
            entry = {"version": None, "status": "ok", "instruments": [], "notes": [], **given}
            entry["errors"] = list(given.get("errors") or [])
            if entry["status"] not in STATUS_WORDS:
                raise ValueError("statut de collecteur inconnu : " + str(entry["status"]))
            entries[ident] = entry
        return entries

    def _merge(self, part, entries):
        """Merge the documents, the items and the log of a partial bundle, each one checked on its own."""
        first = next(iter(entries.values()))
        for key in part:
            if key not in PARTIAL_KEYS:
                first["errors"].append("bloc inconnu, ignoré : " + str(key))

        def merge(key, check):
            for item in part.get(key) or []:
                owner = entries.get(item.get("collector")) if isinstance(item, dict) else None
                try:
                    if owner is None:
                        raise ValueError(key + " : élément sans collecteur de ce bloc")
                    check(dict(item))
                except Exception as exc:      # one refused item does not discard the others
                    errors = (owner or first)["errors"]
                    if len(errors) < _MAX_ERRORS:
                        errors.append(_message(exc))
        merge("documents", self._add_document)
        proofs = Proofs(list(self.documents.values()), self.store, self.cfg, self.asof)
        for kind in ITEM_LISTS:
            merge(kind, lambda data, kind=kind: self._keep(kind, data, proofs))
        merge("log", self._add_log)

    def _add_document(self, doc):
        retrieved = parse_time(doc.get("retrieved_at"))
        check_document(doc, self.store, (parse_time(_stamp(self.started)), max(self.now(), retrieved)))
        self.latest.append(retrieved)
        self.documents.setdefault(doc["sha256"], doc)

    def _add_log(self, entry):
        check_collection_log({"collection": {"log": [entry]}})
        self.log.append(entry)


# --- bundle ------------------------------------------------------------------------------

def _digest(value):
    text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _headline_key(item):
    at = item.get("published_at")
    return (publication_day(at).isoformat(), at) if at else ("", "")


def _sorted(items):
    items["observations"].sort(key=lambda o: (o["instrument"], o["collector"], parse_time(o["observed_at"])))
    items["headlines"].sort(key=_headline_key, reverse=True)
    items["calendar"].sort(key=lambda c: (c.get("date") or c["start"][:10], c["title"]))
    return items


def _edition_day(edition_date, asof):
    if asof.utcoffset() is None:
        raise ValueError("Heure d'arrêt sans fuseau horaire")
    day = date.fromisoformat(edition_date) if isinstance(edition_date, str) else edition_date
    if asof.astimezone(PARIS).date() != day:
        raise ValueError("Heure d'arrêt hors du jour de l'édition (" + day.isoformat() + ")")
    return day


def collect(edition_date, asof, cfg, store, *, now=None, fetcher=fetch, extra_collectors=()):
    """Bundle of the edition: every enabled collector, whatever happens to the others.

    ``now`` is None (the real time), a fixed time or a function. The collection starts at the cutoff
    or after it: an earlier start is refused.

    ``extra_collectors`` are callables ``(ctx) -> partial bundle``, run after the official collectors
    and isolated from one another. ``ctx`` (attributes or keys) gives:

    - ``edition_date``: day of the edition (date); ``asof``: its cutoff (aware datetime);
    - ``cfg``: the configuration, 0.4 instruments included;
    - ``store``: the ``RawStore`` where the extra collector archives its own documents;
    - ``now``: function giving the current time (aware datetime);
    - ``run``: ``{"started_at": aware datetime, "ended_at": None}``. The window closes after the last
      collector, so a ``retrieved_at`` taken with ``ctx.now()`` is always inside it.

    The partial bundle is a dict with any of ``collectors``, ``documents``, ``observations``, ``series``,
    ``headlines``, ``calendar``, ``statistics`` and ``log``, in the formats of the bundle. Every document,
    item and log entry names its ``collector``, one of the ``collectors`` of the same partial bundle
    (by default the name of the callable). Each is checked by the rules of ``validate_bundle``: a refused
    one is reported in ``errors`` and left out; one observed after the cutoff is marked ``after_cutoff``.
    """
    day, now, cfg = _edition_day(edition_date, asof), _clock(now), universe(cfg)
    configured = list(collectors(cfg))
    run = _Run(cfg, store, asof, _Network(fetcher, cfg["collect"]), now)
    if run.started < asof:
        raise ValueError("Collecte refusée avant l'heure d'arrêt (" + _stamp(asof) + ")")
    for ident, settings, module in configured:
        run.official(ident, settings, module)
    ctx = Context(edition_date=day, asof=asof, cfg=cfg, store=store, now=now,
                  run={"started_at": run.started, "ended_at": None})
    for position, call in enumerate(extra_collectors, 1):
        run.extra(call, position, ctx)
    bundle = {
        "bundle_version": BUNDLE_VERSION, "bundle_id": None,
        "edition": {"date": day.isoformat(), "asof": _stamp(asof), "timezone": "Europe/Paris"},
        "run": {"started_at": _stamp(run.started), "ended_at": _stamp_after(max([now()] + run.latest)),
                "code_version": __version__, "config_hash": "sha256:" + _digest(cfg)},
        "collectors": run.collectors, "documents": list(run.documents.values()),
        **_sorted(run.items), "log": run.log, "checks": []}
    bundle["bundle_id"] = "_".join((day.isoformat(), asof.astimezone(PARIS).strftime("%H%M"), _digest(bundle)[:8]))
    return bundle


# --- command line --------------------------------------------------------------------------

_LABELS = (("observations", "observation(s)"), ("series", "série(s)"), ("headlines", "communiqué(s)"),
           ("calendar", "rendez-vous"), ("statistics", "statistique(s)"))


def _line(entry):
    """French line of a collector."""
    counts = ", ".join(str(entry[kind]) + " " + label for kind, label in _LABELS if entry[kind])
    text = entry["id"] + " : " + STATUS_WORDS[entry["status"]]
    if entry["documents"] or counts:
        text += " - " + str(entry["documents"]) + " document(s)" + (", " + counts if counts else "")
    details = [str(d) for d in entry["errors"] + entry["notes"]]
    return text + (" - " + " ; ".join(details) if details else "")


def _parser():
    parser = argparse.ArgumentParser(description="Collecte des documents officiels d'une édition (bundle JSON)")
    parser.add_argument("--date", type=date.fromisoformat, help="jour de l'édition AAAA-MM-JJ (défaut : aujourd'hui)")
    parser.add_argument("--cutoff", type=clock.fromisoformat, default=clock(8, 0),
                        help="heure d'arrêt HH:MM, heure de Paris (défaut : 08:00)")
    parser.add_argument("--config", type=Path, help="configuration fusionnée avec celle par défaut")
    parser.add_argument("--raw-dir", type=Path, help="magasin brut (défaut : [collect] raw_dir)")
    parser.add_argument("--out", type=Path, help="bundle produit (défaut : [collect] out)")
    return parser


def main(argv=None):
    """Exit code 0 when at least one observation was collected, 1 otherwise."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    args = _parser().parse_args(argv)
    try:
        cfg = load_config(args.config)
        day = args.date or datetime.now(PARIS).date()
        store = RawStore(args.raw_dir or cfg["collect"]["raw_dir"])
        bundle = collect(day, datetime.combine(day, args.cutoff, PARIS), cfg, store)
        for entry in bundle["collectors"]:
            print(_line(entry))
        warnings = validate_bundle(bundle, store, cfg)
        path = args.out or Path(cfg["collect"]["out"])
        save_bundle(bundle, path)
    except (ValueError, OSError) as exc:
        print("Collecte refusée : " + str(exc), file=sys.stderr)
        return 1
    for warning in warnings:
        print("Avertissement : " + warning)
    print("Bundle " + bundle["bundle_id"] + " écrit : " + str(path))
    return 0 if bundle["observations"] else 1


if __name__ == "__main__":
    sys.exit(main())
