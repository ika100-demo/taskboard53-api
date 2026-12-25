"""Postgres task store (psycopg 3, one short-lived connection per call)."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date

import psycopg
import structlog

from taskboard53_api.task_models import Task, TaskCreate

logger = structlog.get_logger()

_SCHEMA_LOCK_ID = 5_302_002_001

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS tasks (
    seq      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id       text   NOT NULL UNIQUE,
    title    text   NOT NULL,
    due_date date   NULL
)
"""


class DatabaseUnavailable(Exception):  # noqa: N818
    """The database cannot be reached (or is not configured)."""


class PostgresTaskStore:
    def __init__(
        self,
        database_url: str | None,
        *,
        connect_timeout_s: int = 3,
        statement_timeout_ms: int = 3000,
    ) -> None:
        self._url = database_url
        self._connect_timeout_s = connect_timeout_s
        self._statement_timeout_ms = statement_timeout_ms
        self._schema_lock = threading.Lock()
        self._schema_ready = False

    @contextmanager
    def _connection(self) -> Iterator[psycopg.Connection]:
        """Open a connection, ensure the schema, map driver errors to DatabaseUnavailable."""
        if not self._url:
            logger.warning("database_unavailable", error="DatabaseUrlNotSet")
            raise DatabaseUnavailable("database unavailable")
        try:
            with psycopg.connect(
                self._url,
                connect_timeout=self._connect_timeout_s,
                options=f"-c statement_timeout={self._statement_timeout_ms}",
                autocommit=False,
            ) as conn:
                self._ensure_schema(conn)
                yield conn
        except (psycopg.OperationalError, psycopg.InterfaceError) as exc:
            logger.warning("database_unavailable", error=type(exc).__name__)
            raise DatabaseUnavailable("database unavailable") from exc

    def _ensure_schema(self, conn: psycopg.Connection) -> None:
        with self._schema_lock:
            if self._schema_ready:
                return
            with conn.transaction():
                conn.execute("SELECT pg_advisory_xact_lock(%s)", (_SCHEMA_LOCK_ID,))
                conn.execute(_CREATE_TABLE.encode())
            self._schema_ready = True

    def add(self, data: TaskCreate) -> Task:
        task_id = uuid.uuid4().hex
        due = date.fromisoformat(data.due_date) if data.due_date is not None else None
        with self._connection() as conn:
            conn.execute(
                "INSERT INTO tasks (id, title, due_date) VALUES (%s, %s, %s)",
                (task_id, data.title, due),
            )
        return Task(id=task_id, title=data.title, due_date=data.due_date)

    def list(self) -> list[Task]:
        with self._connection() as conn:
            rows = conn.execute("SELECT id, title, due_date FROM tasks ORDER BY seq").fetchall()
        return [
            Task(id=r[0], title=r[1], due_date=r[2].isoformat() if r[2] is not None else None)
            for r in rows
        ]

    def ping(self) -> None:
        with self._connection() as conn:
            conn.execute("SELECT 1")
