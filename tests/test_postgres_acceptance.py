"""Acceptance tests for spec 002: keep tasks in Postgres (AC-002.1 to AC-002.6).

Each test uses its own database from `database_url`; an app is one instance of the service,
a new app on the same URL is a restart or a second instance. See tests/conftest.py.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from scripts.outage_proxy import OutageProxy

MakeClient = Callable[[str], TestClient]
UNAVAILABLE = {"detail": "database unavailable"}
MAX_SECONDS = 5  # each single request answers within this


def _timed(send: Callable[..., Any], *args: Any, **kwargs: Any) -> tuple[Any, float]:
    started = time.monotonic()
    response = send(*args, **kwargs)
    return response, time.monotonic() - started


def _create(client: TestClient, payload: dict[str, Any]) -> dict[str, Any]:
    response = client.post("/tasks", json=payload)
    assert response.status_code == 201
    body: dict[str, Any] = response.json()
    return body


def test_tasks_survive_restart_in_creation_order(
    make_client: MakeClient, database_url: str
):  # AC-002.1
    first = make_client(database_url)
    created = [
        _create(first, {"title": f"task {i}", "due_date": "2027-01-15" if i % 2 else None})
        for i in range(8)
    ]
    # restart: every old instance is gone, a new one uses the same DATABASE_URL
    first.close()
    restarted = make_client(database_url)
    response = restarted.get("/tasks")
    assert response.status_code == 200
    assert response.json() == created
    assert [t["title"] for t in response.json()] == [f"task {i}" for i in range(8)]


def test_title_is_stored_exactly_as_sent(make_client: MakeClient, database_url: str):  # AC-002.1
    created = _create(make_client(database_url), {"title": "  padded title  "})
    listed = make_client(database_url).get("/tasks").json()
    assert listed == [created]
    assert listed[0]["title"] == "  padded title  "


def test_empty_database_lists_empty_array(client: TestClient):  # AC-002.2
    response = client.get("/tasks")
    assert response.status_code == 200
    assert response.json() == []


def test_task_created_on_one_instance_is_listed_on_both(
    make_client: MakeClient, database_url: str
):  # AC-002.3
    one = make_client(database_url)
    two = make_client(database_url)
    created = _create(one, {"title": "shared", "due_date": "2027-03-01"})
    assert created in one.get("/tasks").json()
    assert created in two.get("/tasks").json()
    other = _create(two, {"title": "from two"})
    assert one.get("/tasks").json() == [created, other]
    assert two.get("/tasks").json() == [created, other]


def test_503_while_database_is_down_at_start(
    make_client: MakeClient, db_proxy: OutageProxy
):  # AC-002.4
    db_proxy.cut()
    client = make_client(db_proxy.url)  # the service starts although the database is down
    post, post_s = _timed(client.post, "/tasks", json={"title": "lost"})
    get, get_s = _timed(client.get, "/tasks")
    ready, ready_s = _timed(client.get, "/ready")
    assert max(post_s, get_s, ready_s) < MAX_SECONDS
    assert post.status_code == 503
    assert post.json() == UNAVAILABLE
    assert get.status_code == 503
    assert get.json() == UNAVAILABLE
    assert ready.status_code == 503
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}


def test_503_when_database_goes_down_later_and_nothing_is_created(
    make_client: MakeClient, db_proxy: OutageProxy
):  # AC-002.4
    client = make_client(db_proxy.url)
    created = _create(client, {"title": "before"})
    db_proxy.cut()
    post, post_s = _timed(client.post, "/tasks", json={"title": "during"})
    get, get_s = _timed(client.get, "/tasks")
    assert max(post_s, get_s) < MAX_SECONDS
    assert (post.status_code, post.json()) == (503, UNAVAILABLE)
    assert (get.status_code, get.json()) == (503, UNAVAILABLE)
    assert client.get("/ready").status_code == 503
    assert client.get("/health").status_code == 200
    db_proxy.restore()
    assert client.get("/tasks").json() == [created]


def test_503_when_database_url_is_unset(make_client: MakeClient):  # AC-002.4
    client = make_client("")
    assert (client.get("/tasks").status_code, client.get("/tasks").json()) == (503, UNAVAILABLE)
    assert client.get("/ready").status_code == 503
    assert client.get("/health").status_code == 200


def test_recovers_after_outage_with_exactly_the_earlier_tasks(
    make_client: MakeClient, db_proxy: OutageProxy
):  # AC-002.5
    client = make_client(db_proxy.url)
    created = [_create(client, {"title": f"kept {i}"}) for i in range(3)]
    db_proxy.cut()
    assert client.post("/tasks", json={"title": "failed"}).status_code == 503
    assert client.get("/ready").status_code == 503
    db_proxy.restore()
    ready = client.get("/ready")
    assert ready.status_code == 200
    assert ready.json() == {"status": "ready"}
    listed = client.get("/tasks")
    assert listed.status_code == 200
    assert listed.json() == created


def test_recovers_when_database_was_down_at_start(
    make_client: MakeClient, db_proxy: OutageProxy
):  # AC-002.5
    db_proxy.cut()
    client = make_client(db_proxy.url)
    assert client.get("/ready").status_code == 503
    db_proxy.restore()
    assert client.get("/ready").status_code == 200
    assert client.get("/tasks").json() == []
    created = _create(client, {"title": "after"})
    assert client.get("/tasks").json() == [created]


@pytest.mark.parametrize("due_date", ["2027-01-15", None, "omitted"])
def test_created_task_is_listed_with_id_title_due_date(
    client: TestClient, due_date: str | None
):  # AC-002.6
    payload: dict[str, Any] = {"title": "Buy milk"}
    if due_date != "omitted":
        payload["due_date"] = due_date
    response = client.post("/tasks", json=payload)
    assert response.status_code == 201
    created = response.json()
    expected_due = due_date if due_date != "omitted" else None
    assert created["due_date"] == expected_due
    listed = client.get("/tasks").json()
    assert {"id": created["id"], "title": "Buy milk", "due_date": expected_due} in listed


@pytest.mark.parametrize(
    "payload, loc, error_type",
    [
        ({}, ["body", "title"], "missing"),
        ({"title": ""}, ["body", "title"], "string_too_short"),
        ({"title": "   "}, ["body", "title"], "value_error"),
        ({"title": "x" * 201}, ["body", "title"], "string_too_long"),
        ({"title": "ok", "due_date": "2027-02-30"}, ["body", "due_date"], None),
    ],
)
def test_invalid_input_still_answers_422_and_stores_nothing(
    client: TestClient, payload: dict[str, Any], loc: list[str], error_type: str | None
):  # AC-002.6
    response = client.post("/tasks", json=payload)
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert loc in [entry["loc"] for entry in detail]
    if error_type is not None:
        assert error_type in [entry["type"] for entry in detail if entry["loc"] == loc]
    assert client.get("/tasks").json() == []


def test_invalid_input_answers_422_without_database(
    make_client: MakeClient, db_proxy: OutageProxy
):  # AC-002.6
    db_proxy.cut()
    client = make_client(db_proxy.url)
    assert client.post("/tasks", json={"title": ""}).status_code == 422
