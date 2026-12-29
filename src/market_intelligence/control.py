"""What Alpha Lab, or any local application, may command of Market Intelligence: its settings and a queue of jobs.

Market Intelligence runs without it. The switch of the automatic newsletter is read by the scheduled run only
(``--auto``). A study or a question is a job that a Claude Code session carries out: one at a time, never in the window
of the newsletter, within a daily cap, each confirmed by the person (docs/ALPHA_LAB_INTEGRATION.md, ``mi-control-1``).
"""
from __future__ import annotations

import os
import re
import secrets
import shutil
import subprocess
import sys
from datetime import date, time, timedelta
from pathlib import Path

from .runstate import read_json, write_json

VERSION = "mi-control-1"
FOLDER = "control"
SETTINGS = {"newsletter": {"enabled": True, "resume_on": None}, "era_per_day": 3, "ask_per_day": 20}
CAPS = {"era_per_day": 10, "ask_per_day": 50}                 # the most a setting may say
EDITION_TIMEOUT = 3600                                        # seconds; the slowest model tried took 13 minutes
WINDOW = (time(7, 30), time(8, 45))                            # weekdays: the newsletter is being written
TICKER = re.compile(r"[A-Z0-9][A-Z0-9.\-=^]{0,14}")
OPEN = ("requested", "running")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DEPLOY = Path(__file__).resolve().parents[2] / "deploy"
TOOLS = {"era": ("Bash,Read,Write,Edit,Glob,Grep,WebSearch,WebFetch",
                 ["Read", "Glob", "Grep", "WebSearch", "WebFetch", "Edit(equity/**)"]),  # Edit covers every file tool
         "ask": ("Read,Glob,Grep", ["Read", "Glob", "Grep"])}     # tools of the session, then those allowed


class Capped(ValueError):
    """The daily cap of a kind of job is reached."""


def folder(root):
    path = Path(root) / FOLDER
    if not (path / ".gitignore").is_file():
        path.mkdir(parents=True, exist_ok=True)
        (path / ".gitignore").write_text("*\n", encoding="utf-8")
    return path


def token(root):
    """Secret that each request carries; written once, local, never in git."""
    path = folder(root) / "token"
    if not path.is_file():
        path.write_text(secrets.token_urlsafe(32), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


# --- settings ------------------------------------------------------------------------------------------------

def settings(root):
    path = folder(root) / "settings.json"
    saved = read_json(path) if path.is_file() else {}
    return {key: value | saved.get(key, {}) if isinstance(value, dict) else saved.get(key, value)
            for key, value in SETTINGS.items()}


def update(root, change, now):
    """Settings after a change; ValueError (French), and nothing written, unless every value is valid."""
    new = settings(root)
    if not isinstance(change, dict):
        raise ValueError("objet JSON attendu")
    for key, value in change.items():
        if key == "newsletter":
            if not isinstance(value, dict) or set(value) - {"enabled", "resume_on"}:
                raise ValueError("newsletter : enabled et resume_on seulement")
            if not isinstance(value.get("enabled", True), bool):
                raise ValueError("newsletter.enabled : true ou false")
            if value.get("resume_on") is not None:
                try:
                    if date.fromisoformat(value["resume_on"]).isoformat() != value["resume_on"]:
                        raise ValueError                   # one form only: newsletter_on compares the text
                except (TypeError, ValueError):
                    raise ValueError("newsletter.resume_on : date AAAA-MM-JJ ou null") from None
            new["newsletter"] = new["newsletter"] | value
        elif key in CAPS:
            if type(value) is not int or not 0 <= value <= CAPS[key]:
                raise ValueError(key + " : entier de 0 à " + str(CAPS[key]))
            new[key] = value
        else:
            raise ValueError("réglage inconnu : " + str(key))
    write_json(folder(root) / "settings.json", new | {"updated_at": now.isoformat(timespec="seconds")})
    return new


def newsletter_on(root, day):
    """(True, None) when the automatic edition of ``day`` runs, else (False, the reason in French)."""
    switch = settings(root)["newsletter"]
    resume = switch["resume_on"]
    if switch["enabled"] or (resume and day.isoformat() >= resume):
        return True, None
    return False, "newsletter automatique désactivée" + (", reprise le " + resume if resume else "")


def in_window(moment):
    return moment.weekday() < 5 and WINDOW[0] <= moment.time() < WINDOW[1]


def next_edition(root, now, at):
    """Moment of the next automatic edition (weekdays at ``at``), or None in the next 60 days."""
    for days in range(61):
        day = now.date() + timedelta(days=days)
        moment = now.replace(year=day.year, month=day.month, day=day.day, hour=at.hour, minute=at.minute, second=0,
                             microsecond=0)
        if day.weekday() < 5 and moment > now and newsletter_on(root, day)[0]:
            return moment
    return None


# --- jobs --------------------------------------------------------------------------------------------------------

def jobs(root):
    """All jobs, oldest first."""
    return sorted((read_json(p) for p in (folder(root) / "jobs").glob("*.json")), key=lambda j: j["requested_at"])


def save(root, job):
    write_json(folder(root) / "jobs" / (job["id"] + ".json"), job)
    return job


def job(root, ident):
    path = folder(root) / "jobs" / (ident + ".json")
    if not re.fullmatch(r"[0-9a-z\-]{1,40}", ident) or not path.is_file():
        raise LookupError(ident)
    return read_json(path)


def request(root, kind, body, now):
    """A new job; ValueError (French) when refused, Capped when the cap of the day is reached."""
    if not isinstance(body, dict) or body.get("confirmed") is not True:
        raise ValueError("confirmation attendue (confirmed: true) : une tâche consomme le forfait Claude")
    found = jobs(root)
    if kind == "era":
        ticker = str(body.get("ticker", "")).strip().upper()
        peers = [str(p).strip().upper() for p in body.get("peers") or []]
        if not TICKER.fullmatch(ticker) or len(peers) > 5 or not all(TICKER.fullmatch(p) for p in peers):
            raise ValueError("ticker ou pairs invalides (symboles Yahoo, 5 pairs au plus)")
        if any(j["kind"] == "era" and j["ticker"] == ticker and j["state"] in OPEN for j in found):
            raise ValueError("étude de " + ticker + " déjà demandée")
        what = {"ticker": ticker, "peers": peers, "force": body.get("force") is True}
    else:
        question = str(body.get("question", "")).strip()
        if not 3 <= len(question) <= 1000:
            raise ValueError("question de 3 à 1000 caractères attendue")
        what = {"question": question}
    cap = settings(root)[kind + "_per_day"]
    if used(found, kind, now.date()) >= cap:
        raise Capped("plafond du jour atteint : " + str(cap) + (" étude(s)" if kind == "era" else " question(s)"))
    return save(root, {"id": now.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3), "kind": kind} | what
                | {"state": "requested", "requested_at": now.isoformat(timespec="seconds"), "started_at": None,
                   "finished_at": None, "exit_code": None, "note": None})


def used(found, kind, day):
    """Jobs of ``kind`` that count against the cap of ``day``: a cancelled job used nothing."""
    return sum(1 for j in found if j["kind"] == kind and j["requested_at"][:10] == day.isoformat()
               and j["state"] != "cancelled")


def cancel(root, ident, now):
    found = job(root, ident)
    if found["state"] != "requested":
        raise ValueError("seule une tâche pas encore commencée s'annule")
    return save(root, found | {"state": "cancelled", "finished_at": now.isoformat(timespec="seconds")})


def next_job(root, now):
    """The oldest job to start now, or None: one at a time, never in the window of the newsletter."""
    found = jobs(root)
    if in_window(now) or any(j["state"] == "running" for j in found):
        return None
    return next((j for j in found if j["state"] == "requested"), None)


def waits(root, now):
    """Why a requested job does not start now, in French, or None."""
    if in_window(now):
        return "fenêtre de la newsletter (7h30-8h45 en semaine)"
    return "une autre tâche est en cours" if any(j["state"] == "running" for j in jobs(root)) else None


# --- carrying a job out ------------------------------------------------------------------------------------------

def _python():
    exe = Path(sys.executable)
    return exe.with_name("python.exe") if exe.name.lower() == "pythonw.exe" else exe


def step(command, root, out, stdin=None, timeout=None):
    """Exit code of a command run in ``root``, its output appended to ``out``; TimeoutError kills the whole tree."""
    local = folder(root) / "local.json"                   # this computer only: {"env": {"MI_EQUITY_DELIVER_DIR": ...}}
    try:
        extra = {k: str(v) for k, v in (read_json(local) if local.is_file() else {}).get("env", {}).items()
                 if k.startswith("MI_")}
    except (ValueError, AttributeError) as exc:           # typed by hand: a Windows path with single backslashes
        raise ValueError("control/local.json illisible (" + str(exc) + ")") from None
    env = os.environ | extra | {"PYTHONUTF8": "1", "PYTHONPATH": "src", "ENABLE_CLAUDEAI_MCP_SERVERS": "false"}
    if "-p" in command:                                   # claude -p spends a key that it finds rather than the subscription
        env = {k: v for k, v in env.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    with open(out, "a", encoding="utf-8") as handle:
        child = subprocess.Popen([str(c) for c in command], cwd=root, env=env, stdout=handle, stderr=subprocess.STDOUT,
                                 stdin=subprocess.DEVNULL if stdin is None else subprocess.PIPE, text=True,
                                 encoding="utf-8", creationflags=NO_WINDOW)
        try:
            child.communicate(stdin, timeout=timeout)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(child.pid)], capture_output=True,
                               creationflags=NO_WINDOW)
            child.kill()
            child.wait()
            raise TimeoutError("délai dépassé (" + str(timeout // 60) + " min)") from None
    return child.returncode


def _claude(conf, kind, which, extra=()):
    found = which(conf["claude"])
    if not found:
        raise RuntimeError("Claude Code introuvable : installer la ligne de commande et s'y connecter")
    tools, allowed = TOOLS[kind]
    return [found, "-p", "--output-format", "text", "--restricted", "--strict-mcp-config", "--permission-mode",
            "dontAsk", "--tools", tools, "--allowedTools", *allowed, *extra]


def _backup(root):
    """(the connected model that takes over from the session, or None; why it cannot, in French, or None)."""
    from .ai.connect import state
    model = state(root, True)["backup"]                # a main model never lets a run wait for the session
    if model and not model["usable"]:
        return None, "IA de secours inutilisable : " + model["reason"]
    return model, None


def _era(root, task, conf, run, which, log):
    python = _python()
    args = ["-B", "-m", "market_intelligence.equity.run", "--ticker", task["ticker"], "--config", "deploy/cloud.toml"]
    args += ["--peers", ",".join(task["peers"])] if task["peers"] else []
    code, notes = run([python, *args, *(["--force"] if task.get("force") else [])], root, log), []
    if code == 10:                                     # the study waits for its research and its texts
        try:
            shown = os.path.relpath(python, root).replace("\\", "/")
        except ValueError:                             # another drive
            shown = str(python)
        prompt = (DEPLOY / "claude_era.md").read_text(encoding="utf-8").replace("{ticker}", task["ticker"]) \
            .replace("{command}", " ".join([shown, *args])).replace("{python}", shown)
        rules = ["Bash(" + shown + " -B -m market_intelligence." + module + " *)"
                 for module in ("equity.run", "read", "ai.check_answer")] + ["Bash(date *)"]
        backup, problem = _backup(root)
        try:
            session = run(_claude(conf, "era", which, rules), root, log, prompt, conf["era_timeout_minutes"] * 60)
            if session:
                notes.append("la session Claude a échoué (code " + str(session) + ")")
        except (RuntimeError, OSError) as exc:         # no Claude here, or too long
            if not backup:
                raise
            notes.append(str(exc))
        code = run([python, *args], root, log)
        if code == 10 and backup:
            notes.append("textes demandés à l'IA de secours")
            code = run([python, *args, "--backup"], root, log)
        if code == 10:
            notes += [problem] if problem else []
            notes.append("textes manquants")
            code = run([python, *args, "--no-wait"], root, log)
    done = {0: "étude terminée", 1: "échec de l'étude", 2: "arguments refusés", 3: "une autre étude est en cours"}
    return code, "; ".join([done.get(code, "code " + str(code))] + notes), {}


def edition(root, conf, day, run=step):
    """(exit code of the edition of ``day`` without a session, whether the backup was called): it first goes on with what a
    session already answered, and a main model writes it all at once."""
    command = [_python(), "-B", "-m", "market_intelligence.run", "--config", "deploy/cloud.toml", "--date", day.isoformat(),
               "--cutoff", conf["newsletter_time"], "--auto"]
    log = folder(root) / "newsletter.log"
    code = run(command, root, log, timeout=EDITION_TIMEOUT)
    return (run([*command, "--backup"], root, log, timeout=EDITION_TIMEOUT), True) if code == 10 else (code, False)


def _ask(root, task, conf, run, which, log):
    from .ai.connect import chosen
    answer, choice, (backup, problem) = log.with_suffix(".answer.md"), chosen(root), _backup(root)
    model, notes, code = [_python(), "-B", "-m", "market_intelligence.ai.ask"], [], None
    turns = [("le modèle branché", model)] if choice and choice["main"] else [("la session Claude", None)]
    turns += [("l'IA de secours", [*model, "--backup"])] if backup else []
    for who, command in turns:
        answer.unlink(missing_ok=True)
        order = task["question"] if command else (DEPLOY / "claude_ask.md").read_text(encoding="utf-8").replace("{question}", task["question"])
        try:
            code = run(command or _claude(conf, "ask", which), root, answer, order, conf["ask_timeout_minutes"] * 60)
        except (RuntimeError, OSError) as exc:         # no Claude here, or too long
            code = None
            notes.append("échec : " + str(exc))
            continue
        text = answer.read_text(encoding="utf-8").strip()[:20000] if answer.is_file() else ""
        if code == 0:
            return 0, "réponse écrite" + (" par l'IA de secours" if "--backup" in (command or ()) else ""), {"answer": text}
        notes.append(who + " a échoué (code " + str(code) + ")" + (" : " + text[-300:] if text else ""))
    return code, "; ".join(notes + ([problem] if problem else [])), {"answer": None}


def carry_out(root, task, conf, now, run=step, which=shutil.which):
    """Run a job to its end, saving each state; the finished job."""
    from .run import cause
    task = save(root, task | {"state": "running", "started_at": now().isoformat(timespec="seconds")})
    log = folder(root) / "jobs" / (task["id"] + ".log")
    try:
        code, note, extra = (_era if task["kind"] == "era" else _ask)(Path(root), task, conf, run, which, log)
    except Exception as exc:
        code, note, extra = None, "échec : " + cause(exc), {}
    return save(root, task | extra | {"state": "done" if code == 0 else "failed", "exit_code": code, "note": note,
                                      "finished_at": now().isoformat(timespec="seconds")})


def work(root, conf, now, stop, run=step, which=shutil.which, pause=20):
    """Carry the jobs out, one at a time, until ``stop`` is set."""
    for task in jobs(root):
        if task["state"] == "running":                  # the service stopped during this job
            save(root, task | {"state": "failed", "note": "interrompue : le service s'est arrêté",
                               "finished_at": now().isoformat(timespec="seconds")})
    while not stop.is_set():
        try:
            task = next_job(root, now())
        except (OSError, ValueError, KeyError):       # a job file being written or damaged: the next turn reads it again
            task = None
        if task:
            carry_out(root, task, conf, now, run, which)
        else:
            stop.wait(pause)
