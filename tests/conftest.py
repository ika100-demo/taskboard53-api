"""Shared pytest fixtures.

The Postgres fixtures follow the testing notes of docs/specs/002-keep-tasks-in-postgres/design.md.
`task_db` and `create_app` are imported inside the fixtures, so a missing module fails the tests
and not their collection.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import tempfile
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import pytest
from fastapi.testclient import TestClient

from scripts.outage_proxy import OutageProxy


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="session")
def postgres_url() -> Iterator[str]:
    """URL of a Postgres server: TEST_DATABASE_URL, else a throwaway server from devbox."""
    external = os.environ.get("TEST_DATABASE_URL")
    if external:
        yield external
        return
    root = Path(tempfile.mkdtemp(prefix="pgt"))
    data = root / "data"
    port = _free_port()
    subprocess.run(
        ["initdb", "-D", str(data), "-U", "postgres", "--auth=trust", "-E", "UTF8"],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            "pg_ctl",
            "-D",
            str(data),
            "-w",
            "-o",
            f"-p {port} -k {root} -c listen_addresses=127.0.0.1 -c fsync=off",
            "-l",
            str(root / "pg.log"),
            "start",
        ],
        check=True,
        capture_output=True,
    )
    try:
        yield f"postgresql://postgres@127.0.0.1:{port}/postgres"
    finally:
        subprocess.run(
            ["pg_ctl", "-D", str(data), "-m", "immediate", "stop"],
            check=False,
            capture_output=True,
        )
        shutil.rmtree(root, ignore_errors=True)


@pytest.fixture()
def database_url(postgres_url: str) -> Iterator[str]:
    """URL of a new, empty database, dropped on teardown."""
    import psycopg

    name = f"t_{uuid.uuid4().hex}"
    with psycopg.connect(postgres_url, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
    parts = urlsplit(postgres_url)
    try:
        yield urlunsplit(parts._replace(path=f"/{name}"))
    finally:
        with psycopg.connect(postgres_url, autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture()
def make_client() -> Iterator[Callable[[str], TestClient]]:
    """Factory: url -> TestClient over a fresh app with its own PostgresTaskStore(url)."""
    from taskboard53_api.task_db import PostgresTaskStore  # noqa: I001

    from taskboard53_api.main import create_app
    from taskboard53_api.task_store import get_task_store

    clients: list[TestClient] = []

    def factory(url: str) -> TestClient:
        app = create_app()
        store = PostgresTaskStore(url)
        app.dependency_overrides[get_task_store] = lambda: store
        client = TestClient(app)
        clients.append(client)
        return client

    try:
        yield factory
    finally:
        for client in clients:
            client.close()


@pytest.fixture()
def db_proxy(database_url: str) -> Iterator[OutageProxy]:
    """A cuttable TCP proxy in front of the test database; the app gets `db_proxy.url`."""
    with OutageProxy.for_url(database_url) as proxy:
        yield proxy


@pytest.fixture()
def client(make_client: Callable[[str], TestClient], database_url: str) -> TestClient:
    """A TestClient over the app with its own empty test database."""
    return make_client(database_url)


@pytest.fixture()
def contract_send(
    make_client: Callable[[str], TestClient], database_url: str
) -> Callable[[str, dict[str, Any]], tuple[int, Any]]:
    """(endpoint, body) -> (status, json or text), through an app with a test database."""
    test_client = make_client(database_url)

    def send(endpoint: str, body: dict[str, Any]) -> tuple[int, Any]:
        method, path = endpoint.split(" ", 1)
        response = test_client.request(method, path, json=body)
        try:
            return response.status_code, response.json()
        except ValueError:
            return response.status_code, response.text

    return send
