"""SQLite connections and sequential, transactional schema migrations."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from time import monotonic, sleep

SCHEMA_VERSION = 4
_INITIALIZATION_TIMEOUT_SECONDS = 10
_INITIALIZATION_RETRY_DELAY_SECONDS = 0.05

_SCHEMA = (
    """
    CREATE TABLE projects (
        id TEXT PRIMARY KEY NOT NULL,
        name TEXT NOT NULL CHECK(length(trim(name)) BETWEEN 1 AND 120),
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE images (
        id TEXT PRIMARY KEY NOT NULL,
        project_id TEXT NOT NULL REFERENCES projects(id),
        sha256 TEXT NOT NULL CHECK(length(sha256) = 64),
        original_name TEXT NOT NULL,
        media_type TEXT NOT NULL CHECK(media_type IN ('image/jpeg', 'image/png')),
        width INTEGER NOT NULL CHECK(width > 0),
        height INTEGER NOT NULL CHECK(height > 0),
        source_split TEXT CHECK(source_split IN ('train', 'val', 'test')),
        created_at TEXT NOT NULL,
        UNIQUE(project_id, sha256)
    )
    """,
    """
    CREATE TABLE annotations (
        image_id TEXT PRIMARY KEY NOT NULL REFERENCES images(id),
        label TEXT NOT NULL CHECK(label IN ('unlabeled', 'good', 'bad')),
        boxes_json TEXT NOT NULL CHECK(json_valid(boxes_json)),
        confirmed INTEGER NOT NULL CHECK(confirmed IN (0, 1)),
        revision INTEGER NOT NULL CHECK(revision >= 0),
        updated_at TEXT NOT NULL,
        CHECK(json_type(boxes_json) = 'array'),
        CHECK(label != 'good' OR json_array_length(boxes_json) = 0),
        CHECK(confirmed = 0 OR (
            label != 'unlabeled' AND
            (label != 'bad' OR json_array_length(boxes_json) > 0)
        ))
    )
    """,
)


_SNAPSHOT_SCHEMA = (
    """CREATE TABLE dataset_versions (
        id TEXT PRIMARY KEY NOT NULL CHECK(length(id) = 64),
        project_id TEXT NOT NULL REFERENCES projects(id),
        created_at TEXT NOT NULL,
        image_count INTEGER NOT NULL CHECK(image_count > 0)
    )""",
    """CREATE TRIGGER dataset_versions_no_update BEFORE UPDATE ON dataset_versions
       BEGIN SELECT RAISE(ABORT, 'Dataset versions are immutable'); END""",
    """CREATE TRIGGER dataset_versions_no_delete BEFORE DELETE ON dataset_versions
       BEGIN SELECT RAISE(ABORT, 'Dataset versions are immutable'); END""",
)


_TRAINING_SCHEMA = (
    """CREATE TABLE training_runs (
        id TEXT PRIMARY KEY NOT NULL,
        project_id TEXT NOT NULL REFERENCES projects(id),
        dataset_id TEXT NOT NULL REFERENCES dataset_versions(id),
        status TEXT NOT NULL CHECK(status IN ('queued','running','cancelling','cancelled','failed','succeeded')),
        parameters_json TEXT NOT NULL CHECK(json_valid(parameters_json)),
        created_at TEXT NOT NULL, started_at TEXT, ended_at TEXT,
        device TEXT, error TEXT,
        metrics_json TEXT NOT NULL CHECK(json_valid(metrics_json)),
        retry_of TEXT REFERENCES training_runs(id)
    )""",
    "CREATE INDEX training_queue ON training_runs(status,created_at)",
    """CREATE TABLE model_versions (
        id TEXT PRIMARY KEY NOT NULL,
        run_id TEXT NOT NULL UNIQUE REFERENCES training_runs(id),
        project_id TEXT NOT NULL REFERENCES projects(id),
        status TEXT NOT NULL CHECK(status IN ('draft','tested','released','archived')),
        weights_sha256 TEXT NOT NULL CHECK(length(weights_sha256)=64),
        created_at TEXT NOT NULL
    )""",
)


_RELEASE_SCHEMA = (
    """CREATE TABLE model_release_reviews (
        model_id TEXT PRIMARY KEY NOT NULL REFERENCES model_versions(id),
        threshold REAL NOT NULL CHECK(threshold >= 0 AND threshold <= 1),
        approved_by TEXT, approved_at TEXT NOT NULL,
        evidence_json TEXT NOT NULL CHECK(json_valid(evidence_json))
    )""",
    """INSERT INTO model_release_reviews
        SELECT m.id, COALESCE(json_extract(r.parameters_json,'$.evaluation_threshold'),0.25),
               NULL, m.created_at, '{"migration":"legacy release; actor not recorded"}'
        FROM model_versions m JOIN training_runs r ON r.id=m.run_id
        WHERE m.status IN ('released','archived')""",
)


class Database:
    """Open one connection per operation so UI and worker never share handles."""

    def __init__(self, path: Path):
        self.path = Path(path).resolve()

    @contextmanager
    def _connection(self, *, timeout: float = 10) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=timeout, isolation_level=None)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute(f"PRAGMA busy_timeout = {int(timeout * 1000)}")
            yield connection
        finally:
            connection.close()

    def initialize(self) -> None:
        """Create the data directory and migrate SQLite atomically on UI/worker startup."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        deadline = monotonic() + _INITIALIZATION_TIMEOUT_SECONDS
        while True:
            try:
                self._initialize_once()
                return
            except sqlite3.OperationalError as exc:
                # A simultaneous first start can lock journal_mode before the
                # migration transaction begins. SQLite may return extended
                # codes such as BUSY_SNAPSHOT; their low byte is the primary code.
                code = getattr(exc, "sqlite_errorcode", None)
                if code is None or code & 0xFF not in (
                    sqlite3.SQLITE_BUSY,
                    sqlite3.SQLITE_LOCKED,
                ):
                    raise
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise
                sleep(min(_INITIALIZATION_RETRY_DELAY_SECONDS, remaining))

    def _initialize_once(self) -> None:
        # Fresh connections release locks and stale snapshots before retrying.
        # No SQLite busy wait here: initialize owns the overall retry deadline.
        with self._connection(timeout=0) as connection:
            # Inspect version before changing journal mode on an unknown newer DB.
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RuntimeError(
                    "Die Vision-Datenbank stammt aus einer neueren Version."
                )
            journal = connection.execute("PRAGMA journal_mode = WAL").fetchone()[0]
            if journal.lower() != "wal":
                raise RuntimeError("SQLite WAL konnte nicht aktiviert werden.")
            connection.execute("BEGIN IMMEDIATE")
            try:
                version = connection.execute("PRAGMA user_version").fetchone()[0]
                if version > SCHEMA_VERSION:
                    raise RuntimeError(
                        "Die Vision-Datenbank stammt aus einer neueren Version."
                    )
                if version == 0:
                    for statement in _SCHEMA:
                        connection.execute(statement)
                    version = 1
                if version == 1:
                    for statement in _SNAPSHOT_SCHEMA:
                        connection.execute(statement)
                    version = 2
                if version == 2:
                    for statement in _TRAINING_SCHEMA:
                        connection.execute(statement)
                    version = 3
                if version == 3:
                    for statement in _RELEASE_SCHEMA:
                        connection.execute(statement)
                connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                connection.commit()
            except BaseException:
                connection.rollback()
                raise

    @contextmanager
    def transaction(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        """Open an independent connection; commit on success and roll back on any failure."""
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                yield connection
                connection.commit()
            except BaseException:
                connection.rollback()
                raise
