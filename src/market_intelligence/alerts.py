"""What deserves a look: no edition at the due time, a source that no longer moves, a computer on battery before an edition.

The service shows the first and the last on the screen (``watch``) and gives the texts in ``/v1/status``. A computer that is
off says nothing: an outside watchdog, called at the end of each edition (``ping``), notices the silence.
"""
from __future__ import annotations

import ctypes
import http.client
import re
import threading
import urllib.request
from datetime import date, datetime, time, timedelta

from . import control
from .config import instrument_spec
from .engine import config_for
from .fmt import hour_text
from .normalize_base import french_date
from .runstate import read_json

NIGHT = timedelta(hours=11)                          # before the edition: from 20:50 for 7:50
WEEK = timedelta(days=7)                             # below, a holiday is enough to explain it
UNDER_WAY = timedelta(minutes=45)                    # an edition takes ten minutes, half an hour when its research is long
WARNING_ON_TOP = 0x30 | 0x40000


def frozen(report, cfg):
    """« Source figée : Gilt 2 ans, Gilt 10 ans, dernière observation le 17/12/2026. »: a week or more without a new value."""
    by_day, cfg = {}, config_for(report["schema_version"], cfg)
    for entry in (report["edition"].get("collection") or {}).get("log") or ():
        seen = entry["status"] == "stale" and re.search(r"dernière observation le (\d{2}/\d{2}/\d{4})", entry["note"])
        if seen and entry.get("collector"):
            code = entry["note"].partition(" : ")[0]
            by_day.setdefault(seen[1], []).append((instrument_spec(code, cfg) or {"label": code})["label"])
    return ["Source figée : " + ", ".join(names) + ", dernière observation le " + day + "." for day, names in by_day.items()
            if date.fromisoformat(report["edition"]["date"]) - datetime.strptime(day, "%d/%m/%Y").date() >= WEEK]


def _latest(reports):
    path = reports / "newsletter.json"
    return read_json(path)["latest"] if path.is_file() else {"date": ""}


def _under_way(runs, now):
    """An edition of the day began a short time ago and has no outcome yet."""
    states = [read_json(path) for path in runs.glob(now.date().isoformat() + "_*/run-*/state.json")]
    return any(state["outcome"] is None and now - datetime.fromisoformat(state["created_at"]) < UNDER_WAY for state in states)


def _missing(root, folders, conf, now, latest):
    today = now.date()
    if (now.weekday() > 4 or now.time() < time.fromisoformat(conf["newsletter_due"]) or latest["date"] >= today.isoformat()
            or not control.newsletter_on(root, today)[0] or _under_way(folders.runs, now)):
        return []
    return ["Aucune newsletter du " + french_date(today) + " à " + hour_text(now)
            + ". Vérifier que l'application Claude est ouverte."]


def current(root, folders, conf, now):
    """Texts of the moment, for ``/v1/status``."""
    latest = _latest(folders.reports)
    return _missing(root, folders, conf, now, latest) + latest.get("alerts", [])


def _on_battery():
    status = (ctypes.c_ubyte * 12)()                 # SYSTEM_POWER_STATUS; first byte: 0 without mains
    return bool(ctypes.windll.kernel32.GetSystemPowerStatus(status)) and status[0] == 0


def _show(text):
    threading.Thread(target=ctypes.windll.user32.MessageBoxW, args=(None, text, "MIA", WARNING_ON_TOP), daemon=True).start()


def watch(root, folders, conf, now, stop, battery=_on_battery, show=_show):
    """Windows only: look every minute until ``stop`` is set, and show each thing once."""
    told = set()
    while not stop.wait(60):
        moment = now()
        try:
            upcoming = control.next_edition(root, moment, time.fromisoformat(conf["newsletter_time"]))
            found = [(moment.date(), text) for text in _missing(root, folders, conf, moment, _latest(folders.reports))]
        except (OSError, ValueError, KeyError):      # a file being written: the next look reads it again
            continue
        if upcoming and upcoming - moment <= NIGHT and battery():
            found.append((upcoming, "Le PC est sur batterie : le brancher, sinon la newsletter de " + hour_text(upcoming)
                          + " risque de manquer."))
        for key, text in found:
            if key not in told:
                told.add(key)
                show(text)


def ping(url):
    """Tell the outside watchdog that the edition is out; the reason when it could not be told."""
    try:
        with urllib.request.urlopen(url, timeout=10):
            return None
    except (OSError, ValueError, http.client.HTTPException) as exc:
        return "surveillance extérieure non prévenue : " + type(exc).__name__
