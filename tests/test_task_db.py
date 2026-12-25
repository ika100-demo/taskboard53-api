"""Unit tests of PostgresTaskStore (needs the test Postgres from conftest)."""

from __future__ import annotations

import socket
import time

import pytest

from taskboard53_api.task_db import DatabaseUnavailable, PostgresTaskStore
from taskboard53_api.task_models import TaskCreate


def _closed_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_constructor_does_not_connect() -> None:
    PostgresTaskStore(f"postgresql://postgres@127.0.0.1:{_closed_port()}/postgres")


def test_schema_created_twice_without_error(database_url: str) -> None:
    first = PostgresTaskStore(database_url)
    second = PostgresTaskStore(database_url)
    first.ping()
    second.ping()
    first.ping()
    assert first.list() == []


def test_list_is_ordered_by_creation(database_url: str) -> None:
    store = PostgresTaskStore(database_url)
    titles = ["b", "a", "c", "A"]
    for title in titles:
        store.add(TaskCreate(title=title))
    assert [t.title for t in store.list()] == titles


def test_due_date_round_trip(database_url: str) -> None:
    store = PostgresTaskStore(database_url)
    with_date = store.add(TaskCreate(title=" x ", due_date="2020-02-29"))
    without = store.add(TaskCreate(title="y"))
    tasks = {t.id: t for t in store.list()}
    assert tasks[with_date.id].due_date == "2020-02-29"
    assert tasks[with_date.id].title == " x "
    assert tasks[without.id].due_date is None


@pytest.mark.parametrize("url", [None, ""])
def test_missing_url_raises_database_unavailable(url: str | None) -> None:
    store = PostgresTaskStore(url)
    with pytest.raises(DatabaseUnavailable):
        store.list()
    with pytest.raises(DatabaseUnavailable):
        store.ping()


def test_refused_port_raises_within_five_seconds() -> None:
    store = PostgresTaskStore(f"postgresql://postgres@127.0.0.1:{_closed_port()}/postgres")
    start = time.monotonic()
    with pytest.raises(DatabaseUnavailable):
        store.add(TaskCreate(title="x"))
    assert time.monotonic() - start < 5
