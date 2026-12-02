"""Daily and monthly caps of the paid calls, checked before every call (docs/COST_CONTROL.md §4).

The caps are never silently exceeded: an estimate above what remains blocks the call, and so does an
unknown price. A share of the daily cap is kept for critical tasks. Days and months are those of Paris.
"""
from __future__ import annotations

import math

from ..fmt import PARIS, number
from .journal import spent

_RATIOS = ("critical_reserve", "month_alert")
_AMOUNTS = ("day_usd", "month_usd", "expected_edition_usd", "edition_alert_ratio")
_MARGIN = 1e-9                 # float sums: a cap reached exactly still allows the last cent


def _usd(value):
    return number(value, 2) + " $"


def _checked(conf):
    for key in _AMOUNTS + _RATIOS:
        value = conf.get(key)
        valid = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0
        if not valid or (key in _RATIOS and value > 1):
            raise ValueError("Configuration IA : budget invalide (" + key + " : " + repr(value) + ")")
    return conf


class Budget:
    """``conf``: the ``[ai.budget]`` table. Spending is read from the journal, the only source of truth."""

    def __init__(self, conf, journal, *, clock):
        self.conf, self.journal, self.clock = _checked(conf), journal, clock

    def _month(self):
        return self.journal.records(self.clock())

    def _day(self, records):
        day = self.clock().astimezone(PARIS).date().isoformat()
        return [record for record in records if record["at"][:10] == day]

    def spent_day(self):
        return spent(self._day(self._month()))

    def spent_month(self):
        return spent(self._month())

    def refusal(self, estimate, *, critical):
        """None when a call of this estimated cost is allowed, else the French reason."""
        if estimate is None:
            return "prix inconnu : budget impossible à garantir"
        if estimate == 0:
            return None
        records = self._month()
        day, month = spent(self._day(records)), spent(records)
        if month + estimate > self.conf["month_usd"] + _MARGIN:
            return "plafond mensuel (" + _usd(self.conf["month_usd"]) + ", dépensé " + _usd(month) + ")"
        if day + estimate > self.conf["day_usd"] + _MARGIN:
            return "plafond journalier (" + _usd(self.conf["day_usd"]) + ", dépensé " + _usd(day) + ")"
        open_share = self.conf["day_usd"] * (1 - self.conf["critical_reserve"])
        if not critical and day + estimate > open_share + _MARGIN:
            return "réserve des tâches critiques (" + _usd(open_share) + " ouverts, dépensé " + _usd(day) + ")"
        return None

    # --- alerts --------------------------------------------------------------------------

    def _current_alerts(self, records):
        """{kind: message} of the alerts that hold now."""
        month, out = spent(records), {}
        editions = len({record["bundle_id"] for record in records if record.get("bundle_id")})
        forecast = editions * self.conf["expected_edition_usd"] * self.conf["edition_alert_ratio"]
        if editions and month > forecast + _MARGIN:
            out["forecast"] = ("dépense du mois " + _usd(month) + ", au-dessus de la prévision au prorata de "
                               + str(editions) + " édition(s) (" + _usd(forecast) + ")")
        if month >= self.conf["month_alert"] * self.conf["month_usd"] - _MARGIN and month > 0:
            out["month"] = ("dépense du mois " + _usd(month) + ", au moins "
                            + number(100 * self.conf["month_alert"], 0) + " % du plafond ("
                            + _usd(self.conf["month_usd"]) + ")")
        return out

    def new_alerts(self):
        """Alerts not yet given this month, recorded in the journal as they are given."""
        records = self._month()
        given = {record.get("alert") for record in records if record["type"] == "alert"}
        alerts = {kind: text for kind, text in self._current_alerts(records).items() if kind not in given}
        for kind, text in alerts.items():
            self.journal.event("alert", alert=kind, detail=text)
        return ["Budget IA : " + text for text in alerts.values()]
