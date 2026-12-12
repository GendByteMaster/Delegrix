"""Transactional snapshots for one opt-in, coordinator-owned Goal."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path


class Conflict(ValueError):
    """The request cannot safely be applied to the current checkpoint."""


def require(condition, message):
    if not condition:
        raise Conflict(message)


def text(value):
    return isinstance(value, str) and bool(value.strip())


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def _connect(path, mode):
    require(path.is_file() and not path.is_symlink(), "missing or unsafe checkpoint")
    db = sqlite3.connect(f"{path.absolute().as_uri()}?mode={mode}", uri=True, isolation_level=None)
    db.execute("PRAGMA trusted_schema=OFF")
    if mode == "rw":
        db.execute("PRAGMA synchronous=FULL")
    return db


def _read(db):
    row = db.execute(
        "SELECT version, snapshot, checksum FROM checkpoints ORDER BY version DESC LIMIT 1"
    ).fetchone()
    require(row and digest(row[1]) == row[2], "incomplete or corrupt checkpoint")
    state = json.loads(row[1])
    require(state.get("schema") == 1 and state.get("version") == row[0],
            "unknown checkpoint format or version")
    return state


def read(path):
    try:
        with closing(_connect(Path(path), "ro")) as db:
            return _read(db)
    except sqlite3.OperationalError as exc:
        if getattr(exc, "sqlite_errorcode", None) not in (
            sqlite3.SQLITE_READONLY_ROLLBACK, sqlite3.SQLITE_READONLY_RECOVERY
        ):
            raise
    # A process died while SQLite was flushing uncommitted pages. Let SQLite
    # roll back its hot journal. Never delete the journal or create a new DB.
    with closing(_connect(Path(path), "rw")) as db:
        return _read(db)


def create(path, state):
    path = Path(path)
    # No fallback to a new session if the file exists, even after an interrupted init.
    os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    with closing(_connect(path, "rw")) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE checkpoints (
            version INTEGER PRIMARY KEY, event_id TEXT UNIQUE, event TEXT,
            snapshot TEXT NOT NULL, checksum TEXT NOT NULL
        )""")
        data = encode(state)
        db.execute("INSERT INTO checkpoints VALUES (0, NULL, NULL, ?, ?)", (data, digest(data)))
        db.commit()


class Journal:
    """Serialize coordinator decisions, including short, bounded host calls.

    Commit an intent before a side effect. If another coordinator wins the
    intervening lock race, do not issue the call from an obsolete snapshot.
    """

    def __init__(self, db, state, event):
        self.db = db
        self.state = state
        self.event = event
        self.before = encode(state)

    def save(self, *, relock=False):
        if self.event is None and self.before == encode(self.state):
            return
        self.state["version"] += 1
        data = encode(self.state)
        event_id = self.event["id"] if self.event else None
        payload = encode(self.event) if self.event else None
        self.db.execute("INSERT INTO checkpoints VALUES (?, ?, ?, ?, ?)",
                        (self.state["version"], event_id, payload, data, digest(data)))
        self.db.commit()
        self.before, self.event = data, None
        if relock:
            self.db.execute("BEGIN IMMEDIATE")
            require(_read(self.db)["version"] == self.state["version"],
                    "concurrent update after intent, reconcile before continuing")


@contextmanager
def edit(path, event):
    require(isinstance(event, dict) and text(event.get("id")), "event id required")
    with closing(_connect(Path(path), "rw")) as db:
        db.execute("BEGIN IMMEDIATE")
        saved = db.execute("SELECT event FROM checkpoints WHERE event_id=?", (event["id"],)).fetchone()
        if saved:
            require(saved[0] == encode(event), "event id reused with different content")
            yield None  # Exact replay, including after a crash. Never repeat a side effect.
            return
        state = _read(db)
        goal = state["checkpoint"]["goal"]
        require(event.get("goal_id") == goal["id"] and event.get("revision") == goal["revision"],
                "wrong Goal or contract revision")
        require(type(event.get("version")) is int and event["version"] == state["version"],
                "stale checkpoint version, reread before deciding")
        journal = Journal(db, state, event)
        yield journal
        journal.save()
