"""State of one automatic edition: run folder, resumable stages, exclusive lock.

A run lives in ``<runs>/<edition>/<run>/``. ``state.json`` records every stage with its status, its
times and the SHA-256 of its artefacts, and is rewritten atomically. An edition is finished only when
its last stage succeeded. A run that stopped is resumed at its first unfinished stage; a stage whose
artefact changed on disk is done again. Nothing is deleted: ``--force`` opens a new run beside the old one.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import time
from pathlib import Path

if os.name == "nt":
    import msvcrt
else:
    import fcntl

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


def strict(value):
    """The same data with NaN and infinities as None: what another application reads must be strict JSON."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: strict(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [strict(item) for item in value]
    return value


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
        try:
            state = RunState(existing[-1], edition, now)
        except ValueError:                                    # unreadable state: a new run beside it
            state = None
        if state is not None and state.outcome != FAILED:
            return state, True
    number = max((int(path.name[4:]) for path in existing if path.name[4:].isdigit()), default=0) + 1
    folder = edition_dir / ("run-%02d" % number)
    folder.mkdir(parents=True)
    state = RunState(folder, edition, now)
    state.save()
    return state, False


if os.name == "nt":
    def _lock(handle, hold):
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK if hold else msvcrt.LK_UNLCK, 1)
else:
    def _lock(handle, hold):
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB if hold else fcntl.LOCK_UN)


class EditionLock:
    """Exclusive lock of a folder, held by the system on an open file: a killed process leaves none.
    ``wait``: until it is free, for a write of a few milliseconds."""

    def __init__(self, folder, wait=False):
        self.path, self.wait, self._handle = Path(folder) / LOCK, wait, None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = self.path.open("ab")
        while True:
            try:
                _lock(self._handle, True)
                return self
            except OSError:
                if not self.wait:
                    self._handle.close()
                    raise EditionLocked("une exécution est déjà en cours (" + self.path.name + ")") from None
                time.sleep(0.005)

    def __exit__(self, *exc):
        _lock(self._handle, False)
        self._handle.close()
        return False
