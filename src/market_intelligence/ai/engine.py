"""AI engine of one edition: providers, router, budget and journal assembled from the configuration.

``build_engine`` returns None when the AI is disabled or when no provider can be used: the edition is then
produced by the code alone, and ``provider_status`` says why in French. No network here, no key kept in memory
beyond the adapters, nothing raised for a provider that is merely unusable.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime
from pathlib import Path

from ..fmt import PARIS
from . import providers as adapters
from .budget import Budget
from .journal import CallJournal, spent
from .quality import QualityStore
from .router import BUDGET, UNAVAILABLE, Router, parse_route
from .taskdefs import TASKS, load_task

LOG = logging.getLogger(__name__)
DEFAULTS = {"timeout_s": 180, "max_retries": 2, "retry_base_s": 2.0, "max_retry_wait_s": 60, "breaker_failures": 3,
            "breaker_minutes": 30, "repair": True, "chars_per_token": 2.5, "cache_dossier": False}


def _clock(now):
    """Clock from ``now``: a callable, an aware datetime, or None (real time, Paris)."""
    if callable(now):
        return now
    if now is not None:
        return lambda: now
    return lambda: datetime.now(PARIS)


def _tables(cfg):
    conf = cfg.get("ai") or {}
    return {name: table for name, table in (conf.get("providers") or {}).items() if isinstance(table, dict)}


def provider_status(cfg, env, *, exchange_dir=None):
    """[{name, adapter, usable, reason}] of every configured provider, reason in French."""
    out = []
    for name, table in _tables(cfg).items():
        reason = adapters.unusable_reason(name, table, env, exchange_dir=exchange_dir)
        out.append({"name": name, "adapter": table.get("adapter"), "usable": reason is None, "reason": reason})
    return out


def _secrets(cfg, env):
    """Values of the configured key variables: scrubbed from the journal."""
    names = {table.get("api_key_env") for table in _tables(cfg).values()} - {None}
    return [value for value in ((env.get(name) or "").strip() for name in names) if len(value) >= 8]


def _create_all(cfg, env, clock, exchange_dir, wait):
    usable, unusable = {}, {}
    for name, table in _tables(cfg).items():
        provider, reason = adapters.create(name, table, env, exchange_dir=exchange_dir, wait=wait, clock=clock)
        if provider is None:
            unusable[name] = reason
        else:
            usable[name] = provider
    return usable, unusable


def _routes(conf):
    routes = {name: parse_route(name, table) for name, table in (conf.get("routes") or {}).items()}
    unknown = sorted(set(routes) - set(TASKS))
    if unknown:
        raise ValueError("Configuration IA : route de tâche inconnue : " + ", ".join(unknown))
    return routes


class AIEngine:
    """What the edition uses: ``run`` a task, ask what is ``available``, describe the calls (``production``)."""

    def __init__(self, cfg, router, journal, budget, clock, exchange_dir=None):
        self.conf = DEFAULTS | (cfg.get("ai") or {})
        self.router, self.journal, self.budget, self.clock = router, journal, budget, clock
        self.exchange_dir = exchange_dir
        self._budget_alerts = []
        self.answered, self.trouble = False, "aucun modèle disponible"      # one task got an answer, good or bad; why the last one got none

    def available(self, name):
        """True when a candidate of the task's route can be tried."""
        return self.router.available(load_task(name).build(()))

    def run(self, task, check=None):
        """``Outcome`` of a task built by its definition."""
        outcome = self.router.run(task, check)
        if outcome.reason not in (UNAVAILABLE, BUDGET):
            self.answered = True
        elif outcome.tried:
            self.trouble = self.journal.scrub(outcome.tried[-1][1])
        if outcome.pending:
            self.journal.event_once("pending", task=task.name, key=outcome.pending)
        self._budget_alerts += self.budget.new_alerts()
        return outcome

    def publish_index(self, pending):
        """Write ``orders/INDEX.md`` for the session; nothing to write without an exchange directory."""
        if self.exchange_dir is None:
            return None
        from .providers.session import write_index
        session = self.conf.get("session") or {}
        return write_index(self.exchange_dir, pending, now=self.clock(),
                           resume_command=session.get("resume_command") or "python -m market_intelligence.run")

    @property
    def alerts(self):
        """French alerts of this run: providers cut, budget."""
        return self.router.alerts + self._budget_alerts

    def production(self):
        """``edition.production.ai`` from the journal of this edition; None when nothing was called."""
        calls = self.journal.edition_calls(self.router.call_ids)
        if not calls:
            return None
        kinds = {self._kind(call["provider"]) for call in calls}
        ids = {call["call_id"] for call in calls}
        cost = spent([record for record in self.journal.records() if record.get("call_id") in ids])      # as the caps count it
        block = {"mode": kinds.pop() if len(kinds) == 1 else "mixed", "calls": len(calls),
                 "cost_usd": round(cost, 4),
                 "models": sorted({call["model"] for call in calls if call.get("status") == "ok"} or
                                  {call["model"] for call in calls})}
        return block if block["mode"] == "session" else block | {"budget_day_usd": self.budget.conf["day_usd"] or None}

    def _kind(self, provider):
        table = ((self.conf.get("providers") or {}).get(provider) or {})
        return "session" if table.get("adapter") == "session" else "api"


def build_engine(cfg, env, *, journal_dir, bundle_id=None, now=None, exchange_dir=None, wait=True, sleep=time.sleep):
    """``AIEngine`` of a run, or None when the AI is disabled or has no usable provider.

    ``journal_dir``: the ``ai_calls`` directory; ``exchange_dir``: the run's ``ai`` directory, needed by the
    session provider; ``wait=False``: a session answer that is not there yet is given up instead of awaited."""
    conf = DEFAULTS | (cfg.get("ai") or {})
    if not conf.get("enabled"):
        return None
    clock = _clock(now)
    usable, unusable = _create_all(cfg, env, clock, exchange_dir, wait)
    for name, reason in unusable.items():
        LOG.info("Fournisseur IA %s inutilisable : %s", name, reason)
    if not usable:
        LOG.warning("IA activée mais sans fournisseur utilisable : %s",
                    " ; ".join(name + " : " + reason for name, reason in unusable.items()))
        return None
    journal = CallJournal(journal_dir, clock=clock, bundle_id=bundle_id, secrets=_secrets(cfg, env))
    budget = Budget(conf.get("budget") or {}, journal, clock=clock)
    router = Router(usable, _routes(conf), conf=conf, budget=budget, journal=journal, clock=clock, sleep=sleep,
                    quality=QualityStore(conf.get("evaluations_dir")), unusable=unusable)
    return AIEngine(cfg, router, journal, budget, clock, Path(exchange_dir) if exchange_dir else None)
