"""Append-only scenarios and decisions, serialized across API writers."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from threading import RLock
from uuid import uuid4

from pydantic import TypeAdapter

from aegis_resolve.ontology.models import AuditEvent, CatalogRow, Revision, Scenario

ROWS = TypeAdapter(tuple[CatalogRow, ...])


class Store:
    def __init__(self, path: str):
        self.lock = RLock()
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=10)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS runs(
          id INTEGER PRIMARY KEY, run_id TEXT UNIQUE NOT NULL,
          config TEXT NOT NULL, records TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS events(
          run_id TEXT NOT NULL REFERENCES runs(run_id),
          revision INTEGER NOT NULL, link_id TEXT NOT NULL, payload TEXT NOT NULL,
          PRIMARY KEY(run_id,revision), UNIQUE(run_id,link_id)
        );
        """)
        for table in ("runs", "events"):
            for action in ("UPDATE", "DELETE"):
                self.db.execute(f"""CREATE TRIGGER IF NOT EXISTS freeze_{table}_{action}
                BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'append only'); END;""")

    @contextmanager
    def transaction(self, *, write: bool = False) -> Iterator[None]:
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield

    def current(self) -> Revision | None:
        row = self.db.execute("""SELECT run_id,(SELECT COUNT(*) FROM events e WHERE e.run_id=r.run_id)
            FROM runs r ORDER BY id DESC LIMIT 1""").fetchone()
        return Revision(run_id=row[0], revision=row[1]) if row else None

    def start(self, scenario: Scenario, rows: tuple[CatalogRow, ...]) -> str:
        run_id = uuid4().hex
        self.db.execute(
            "INSERT INTO runs(run_id,config,records) VALUES(?,?,?)",
            (run_id, scenario.model_dump_json(), ROWS.dump_json(rows)),
        )
        return run_id

    def load(self, run_id: str) -> tuple[Scenario, tuple[CatalogRow, ...]]:
        row = self.db.execute(
            "SELECT config,records FROM runs WHERE run_id=?", (run_id,)
        ).fetchone()
        if row is None:
            raise KeyError(run_id)
        return Scenario.model_validate_json(row[0]), ROWS.validate_json(row[1])

    def history(self, run_id: str) -> tuple[AuditEvent, ...]:
        if self.db.execute("SELECT 1 FROM runs WHERE run_id=?", (run_id,)).fetchone() is None:
            raise KeyError(run_id)
        return tuple(
            AuditEvent.model_validate_json(row[0])
            for row in self.db.execute(
                "SELECT payload FROM events WHERE run_id=? ORDER BY revision", (run_id,)
            )
        )

    def append(self, event: AuditEvent) -> None:
        self.db.execute(
            "INSERT INTO events VALUES(?,?,?,?)",
            (event.run_id, event.revision, event.link_id, event.model_dump_json()),
        )

    def close(self) -> None:
        self.db.close()
