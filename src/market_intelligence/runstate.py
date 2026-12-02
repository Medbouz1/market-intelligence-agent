"""State of one automatic edition: run folder, resumable stages, exclusive lock.

A run lives in ``<runs>/<edition>/<run>/``. ``state.json`` records every stage with its status, its
times and the SHA-256 of its artefacts, and is rewritten atomically. An edition is finished only when
its last stage succeeded. A run that stopped is resumed at its first unfinished stage; a stage whose
artefact changed on disk is done again. Nothing is deleted: ``--force`` opens a new run beside the old one.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import socket
from datetime import datetime, timedelta
from pathlib import Path

STATE = "state.json"
LOCK = "edition.lock"
OK, PARTIAL, FAILED, SKIPPED, RUNNING, WAITING = "ok", "partial", "failed", "skipped", "running", "waiting"
DONE = frozenset({OK, PARTIAL, SKIPPED})


class EditionLocked(RuntimeError):
    """Another run of the same edition is in progress."""


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path, data):
    """Write through a temporary file, so that a crash never leaves half a file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


class RunState:
    """Stages of one run, kept in ``state.json``."""

    def __init__(self, folder, edition, now):
        self.folder, self._now = Path(folder), now
        path = self.folder / STATE
        self.data = read_json(path) if path.is_file() else {
            "edition": edition, "run": self.folder.name, "created_at": self._stamp(),
            "outcome": None, "stages": {}}

    def _stamp(self):
        return self._now().isoformat(timespec="seconds")

    def save(self):
        write_json(self.folder / STATE, self.data)

    def stage(self, name):
        return self.data["stages"].get(name)

    def done(self, name):
        """True when the stage finished and every artefact it produced is still the same on disk."""
        entry = self.stage(name)
        if not entry or entry["status"] not in DONE:
            return False
        return all((self.folder / file).is_file() and sha256_file(self.folder / file) == digest
                   for file, digest in entry["artefacts"].items())

    def start(self, name):
        self.data["stages"][name] = {"status": RUNNING, "started_at": self._stamp(),
                                     "ended_at": None, "note": None, "artefacts": {}}
        self.save()

    def end(self, name, status, note=None, artefacts=()):
        self.data["stages"][name].update(
            status=status, ended_at=self._stamp(), note=note,
            artefacts={file: sha256_file(self.folder / file) for file in artefacts})
        self.save()

    def finish(self, outcome):
        self.data["outcome"] = outcome
        self.save()

    @property
    def outcome(self):
        return self.data["outcome"]


def runs_of(edition_dir):
    """Run folders of an edition, oldest first."""
    return sorted(p for p in Path(edition_dir).glob("run-*") if p.is_dir())


def open_run(edition_dir, edition, now, force=False):
    """(state, resumed): the finished or interrupted last run, or a new one (after a failure or ``force``)."""
    edition_dir = Path(edition_dir)
    existing = runs_of(edition_dir)
    if existing and not force:
        state = RunState(existing[-1], edition, now)
        if state.outcome != FAILED:
            return state, True
    folder = edition_dir / ("run-%02d" % (len(existing) + 1))
    folder.mkdir(parents=True)
    state = RunState(folder, edition, now)
    state.save()
    return state, False


class EditionLock:
    """Exclusive lock file of one edition; a lock older than ``max_age`` is stale and replaced."""

    def __init__(self, edition_dir, now, max_age=timedelta(minutes=45)):
        self.path, self._now, self._max_age = Path(edition_dir) / LOCK, now, max_age
        self.stale, self._token = None, secrets.token_hex(8)

    def _create(self):
        descriptor = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump({"pid": os.getpid(), "host": socket.gethostname(), "token": self._token,
                       "started_at": self._now().isoformat(timespec="seconds")}, handle)

    def _ours(self):
        try:
            return read_json(self.path).get("token") == self._token
        except (OSError, ValueError, AttributeError):
            return False

    def _expired(self):
        try:
            started = datetime.fromisoformat(read_json(self.path)["started_at"])
            return self._now() - started > self._max_age
        except (OSError, ValueError, KeyError, TypeError):
            return True

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._create()
        except FileExistsError:
            if not self._expired():
                raise EditionLocked("une exécution de cette édition est déjà en cours ("
                                    + self.path.name + ")") from None
            self.stale = self.path.read_text(encoding="utf-8")
            self.path.unlink()
            self._create()
        return self

    def __exit__(self, *exc):
        if self._ours():
            self.path.unlink(missing_ok=True)
        return False
