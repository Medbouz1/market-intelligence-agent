"""Risk-free rate of a currency: newsletter history, else official collector, else (dollar) Yahoo.

Each answer says where the figure comes from and of what day it is; nothing older than the configured age.
"""
from __future__ import annotations

from datetime import date

from .. import history_series
from ..collect.fetch import FetchError, fetch
from ..collect.run import collectors
from ..collect.run import USER_AGENT
from ..yahoo.client import YahooError
from .universe import currency_table, settings

YIELD_TYPES = ("yield_curve", "bond_yield", "close", "reference_rate")


class RateMissing(Exception):
    """No usable rate: the message says why, in French."""


def _fresh(day, asof, cfg):
    return 0 <= (asof.date() - date.fromisoformat(day)).days <= settings(cfg)["max_rate_age_days"]


def _result(instrument, percent, day, source, **more):
    return {"instrument": instrument, "value": percent / 100.0, "date": day, "source": source, "document": None,
            "kind": "official", "note": None} | more


def from_history(instrument, asof, cfg, directory):
    """Last value of the newsletter's history known at the cutoff, or None."""
    if directory is None:
        return None
    try:
        rows = [row for row in history_series.load_all(instrument, directory)
                if row.get("data_type") in YIELD_TYPES and row["date"] <= asof.date().isoformat()]
    except (OSError, ValueError):
        return None
    if not rows or not _fresh(rows[-1]["date"], asof, cfg):
        return None
    return _result(instrument, float(rows[-1]["close"]), rows[-1]["date"], "historique de la newsletter")


def _observations(parsed, instrument, asof):
    """[(day, percent)] of the instrument that were public at the cutoff."""
    return [(item.data["observed_at"][:10], item.data["value"]) for item in parsed.items
            if item.kind == "observations" and item.data["instrument"] == instrument
            and (item.known_at is None or item.known_at <= asof)]


def from_official(instrument, collector, asof, cfg, store, fetcher=fetch, now=None):
    """Last value published by an official source; its document is archived. ``RateMissing`` otherwise."""
    found = next(((conf, module) for ident, conf, module in collectors(cfg) if ident == collector), None)
    if found is None:
        raise RateMissing("collecteur officiel désactivé (" + collector + ")")
    conf, module = found
    reasons = []
    for request in module.requests(conf, asof)[:4]:
        if request.key not in (None, instrument):
            continue
        try:
            answer = fetcher(request.url, allowed_hosts=conf["allowed_hosts"], timeout_s=conf["timeout_s"],
                             max_bytes=conf["max_bytes"], user_agent=cfg["collect"]["user_agent"] or USER_AGENT)
            parsed = module.parse(answer.body, conf, request=request, content_type=answer.content_type,
                                  headers=answer.headers, asof=asof, state={})
        except (FetchError, ValueError) as exc:
            reasons.append(str(exc) or type(exc).__name__)
            continue
        values = sorted(_observations(parsed, instrument, asof))
        if values and _fresh(values[-1][0], asof, cfg):
            meta = {"url": request.url, "http_status": answer.status, "content_type": answer.content_type,
                    "headers": {}, "retrieved_at": answer.retrieved_at.isoformat(timespec="seconds"),
                    "collector": collector}
            sha = store.put(answer.body, meta, conf["ext"])
            return _result(instrument, values[-1][1], values[-1][0], conf["publisher"], document=sha,
                           url=request.url, title=conf["title"], retrieved_at=meta["retrieved_at"])
        reasons.append("aucune valeur récente")
    raise RateMissing("source officielle sans réponse (" + " ; ".join(reasons[:2]) + ")")


def from_yahoo(table, instrument, quote_day_value):
    """Rate read on a Yahoo ticker (``^TNX``, in percent): not an official source, said so."""
    day, percent = quote_day_value
    return _result(instrument, percent, day, "Yahoo Finance (" + table["fallback"] + ")", kind="aggregator",
                   note="taux lu chez Yahoo, la source officielle n'ayant pas répondu")


def risk_free(currency, asof, cfg, store, *, history_dir=None, fetcher=fetch, fallback=None):
    """Rate of the currency: ``{instrument, value, date, source, ...}``; ``RateMissing`` when none can be used.

    ``fallback``: function ``ticker -> (ISO day, percent)`` for the Yahoo ticker of the configuration."""
    table, used = currency_table(currency, cfg)
    instrument, reasons = table["rate"], []
    found = from_history(instrument, asof, cfg, history_dir)
    if found is None:
        try:
            found = from_official(instrument, table["collector"], asof, cfg, store, fetcher)
        except RateMissing as exc:
            reasons.append(str(exc))
    if found is None and table.get("fallback") and fallback is not None:
        try:
            found = from_yahoo(table, instrument, fallback(table["fallback"]))
        except (YahooError, ValueError) as exc:
            reasons.append(table["fallback"] + " : " + str(exc))
    if found is None:
        raise RateMissing("taux sans risque " + instrument + " indisponible : " + " ; ".join(reasons))
    if used != currency:
        found["note"] = "taux en " + used + " utilisé pour un titre coté en " + currency
    return found | {"currency": used, "erp": table["erp"], "terminal_growth": table["terminal_growth"]}
