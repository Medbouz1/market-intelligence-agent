"""What deserves a look: no edition at the due time, a source that no longer moves, a computer on battery before an edition.

The service shows the first and the last on the screen (``watch``) and gives the texts in ``/v1/status``. When the Claude
session does not write the edition, it has the connected model write it (``ai.connect``). A computer that is off says
nothing: an outside watchdog, called at the end of each edition (``ping``), notices the silence.
"""
from __future__ import annotations

import ctypes
import http.client
import re
import socket
import threading
import urllib.request
from datetime import date, datetime, time, timedelta

from . import control
from .ai import connect
from .config import instrument_spec
from .engine import config_for
from .fmt import hour_text
from .normalize_base import french_date
from .runstate import read_json

NIGHT = timedelta(hours=11)                          # before the edition: from 20:50 for 7:50
WEEK = timedelta(days=7)                             # below, a holiday is enough to explain it
LATE = timedelta(minutes=10)                         # the session begins within 2 minutes of the hour, or of the wake-up of the computer
QUIET = timedelta(minutes=20)                        # its research has 15 minutes (deploy/cloud.toml); 11 at most over 19 editions
ASLEEP = timedelta(minutes=5)                        # between two looks, one minute apart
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


def _last_sign(runs, now):
    """Last moment at which an unfinished edition of the day moved, an answer of the session included, or None."""
    signs = []
    for path in runs.glob(now.date().isoformat() + "_*/run-*/state.json"):
        state = read_json(path)
        if state["outcome"] is None:
            moments = (state["created_at"], *(stage[key] for stage in state["stages"].values() for key in ("started_at", "ended_at")))
            signs += [datetime.fromisoformat(moment) for moment in moments if moment]
            signs += [datetime.fromtimestamp(answer.stat().st_mtime, now.tzinfo) for answer in path.parent.glob("ai/answers/*")]
    return max(signs, default=None)


def _awaited(root, now, latest):
    """The edition of the day is one of those that come out by themselves, and it is not out."""
    return now.weekday() < 5 and latest["date"] < now.date().isoformat() and control.newsletter_on(root, now.date())[0]


def _left(root, folders, conf, now, awake, main):
    """The hour is past and nobody writes the edition: with the computer awake, the session had time to begin, or to go on."""
    due, sign = datetime.combine(now.date(), time.fromisoformat(conf["newsletter_time"]), now.tzinfo), _last_sign(folders.runs, now)
    patience = QUIET if sign else timedelta(minutes=1) if main else LATE      # a main model waits for the network only
    return _awaited(root, now, _latest(folders.reports)) and now - max(due, awake, sign or due) >= patience


def _missing(root, folders, conf, now, latest):
    sign = _last_sign(folders.runs, now)
    if (now.time() < time.fromisoformat(conf["newsletter_due"]) or not _awaited(root, now, latest)
            or sign and now - sign < QUIET):
        return []
    ai = connect.state(root, True)
    model, look = ai["backup"] or ai, "Vérifier que l'application Claude est ouverte."
    if model["provider"] != "session":
        look = ("Vérifier Internet et le journal control/newsletter.log." if model["usable"] else
                (look + " IA de secours" if ai["backup"] else "IA branchée") + " inutilisable : " + model["reason"] + ".")
    return ["Aucune newsletter du " + french_date(now.date()) + " à " + hour_text(now) + ". " + look]


def current(root, folders, conf, now):
    """Texts of the moment, for ``/v1/status``."""
    latest = _latest(folders.reports)
    return _missing(root, folders, conf, now, latest) + latest.get("alerts", [])


def _on_battery():
    status = (ctypes.c_ubyte * 12)()                 # SYSTEM_POWER_STATUS; first byte: 0 without mains
    return bool(ctypes.windll.kernel32.GetSystemPowerStatus(status)) and status[0] == 0


def _online():
    """Without the Internet an edition would come out empty."""
    try:
        socket.create_connection(("query1.finance.yahoo.com", 443), timeout=5).close()
    except OSError:
        return False
    return True


def _show(text):
    threading.Thread(target=ctypes.windll.user32.MessageBoxW, args=(None, text, "MIA", WARNING_ON_TOP), daemon=True).start()


def _relay(root, folders, conf, now, awake, write, online):
    """Have the connected model write the edition that nobody writes: (whether it was asked, what to say of it or None)."""
    ai = connect.state(root, True)
    model, main = ai["backup"] or ai, ai["backup"] is None
    if model["provider"] == "session" or not model["usable"] or not _left(root, folders, conf, now, awake, main) or not online():
        return False, None
    from .run import cause                           # which imports this module
    name = model["provider"] + ":" + model["model"]
    check, log = "la clé, le crédit et le plafond de " + name + ".", " Journal : control/newsletter.log."
    try:
        code, called = write(root, conf, now.date())
    except Exception as exc:                         # whatever stops it is said once, and the other alerts go on
        return True, "La newsletter n'a pas pu être écrite : " + cause(exc) + "." + log
    if code == 3:                                    # another run is writing it after all
        return False, None
    if code == 10:
        return True, ("La newsletter n'est pas sortie : ni la session Claude ni " + name + " n'ont répondu. Vérifier l'application "
                      "Claude, puis " + check + log)
    if code:
        return True, "La newsletter n'a pas pu être écrite : code " + str(code) + "." + log
    if (called or main) and not _latest(folders.reports).get("highlights"):
        return True, "La newsletter est sortie sans tous ses textes : vérifier " + check + log
    return True, "La session Claude n'a pas écrit la newsletter : " + name + " a pris le relais, elle est sortie." if called else None


def watch(root, folders, conf, now, stop, battery=_on_battery, show=_show, write=control.edition, online=_online):
    """Windows only: look every minute until ``stop`` is set, show each thing once, and ask the connected model, once a day,
    for the edition that the Claude session does not write."""
    told, asked, before, awake = set(), set(), None, None
    while not stop.wait(60):
        moment = now()
        awake = moment if before is None or moment - before > ASLEEP else awake
        before = moment
        try:
            if moment.date() not in asked:
                done, text = _relay(root, folders, conf, moment, awake, write, online)
                if done:
                    asked.add(moment.date())
                if text:
                    told.add(moment.date())          # said once, whatever is still missing
                    show(text)
            upcoming = control.next_edition(root, moment, time.fromisoformat(conf["newsletter_time"]))
            found = [(moment.date(), text) for text in _missing(root, folders, conf, moment, _latest(folders.reports))
                     if moment - awake >= LATE]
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
