"""Acceptance tests for spec 001: create and list in-memory tasks (AC-001.1 to AC-001.7).

Each test runs against its own empty TaskStore, injected through the app's dependency override.
The task modules are imported inside the fixture, so a missing module fails the tests
and not the collection.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from taskboard53_api.main import app


@pytest.fixture()
def tasks_client() -> Iterator[TestClient]:
    from taskboard53_api.task_store import TaskStore, get_task_store

    store = TaskStore()
    app.dependency_overrides[get_task_store] = lambda: store
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_task_store, None)


def _locs(response: Any) -> list[list[Any]]:
    return [entry["loc"] for entry in response.json()["detail"]]


def test_create_task_with_due_date(tasks_client: TestClient):  # AC-001.1
    response = tasks_client.post("/tasks", json={"title": "Buy milk", "due_date": "2027-01-15"})
    assert response.status_code == 201
    body = response.json()
    assert isinstance(body["id"], str)
    assert re.fullmatch(r"[0-9a-f]{32}", body["id"])
    assert body["title"] == "Buy milk"
    assert body["due_date"] == "2027-01-15"


def test_create_task_without_due_date(tasks_client: TestClient):  # AC-001.2
    response = tasks_client.post("/tasks", json={"title": "Call Anna"})
    assert response.status_code == 201
    body = response.json()
    assert body["id"]
    assert body["title"] == "Call Anna"
    assert body["due_date"] is None


def test_create_task_with_null_due_date(tasks_client: TestClient):  # AC-001.2
    response = tasks_client.post("/tasks", json={"title": "Call Anna", "due_date": None})
    assert response.status_code == 201
    body = response.json()
    assert body["id"]
    assert body["title"] == "Call Anna"
    assert body["due_date"] is None


def test_list_returns_created_tasks_in_creation_order(tasks_client: TestClient):  # AC-001.3
    created = []
    for payload in (
        {"title": "first", "due_date": "2027-01-15"},
        {"title": "second"},
        {"title": "third", "due_date": "2020-05-01"},
    ):
        response = tasks_client.post("/tasks", json=payload)
        assert response.status_code == 201
        created.append(response.json())
    listed = tasks_client.get("/tasks")
    assert listed.status_code == 200
    assert listed.json() == created
    assert [t["title"] for t in listed.json()] == ["first", "second", "third"]


def test_list_is_empty_on_fresh_service(tasks_client: TestClient):  # AC-001.4
    response = tasks_client.get("/tasks")
    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"due_date": "2027-01-15"},
        {"title": 123},
        {"title": None},
        {"title": ["a"]},
        {"title": ""},
        {"title": "   "},
        {"title": "\t\n "},
        {"title": "x" * 201},
    ],
)
def test_invalid_title_is_rejected(tasks_client: TestClient, payload: dict[str, Any]):  # AC-001.5
    response = tasks_client.post("/tasks", json=payload)
    assert response.status_code == 422
    assert ["body", "title"] in _locs(response)
    assert tasks_client.get("/tasks").json() == []


def test_title_of_200_chars_is_accepted(tasks_client: TestClient):  # AC-001.5
    title = "x" * 200
    response = tasks_client.post("/tasks", json={"title": title})
    assert response.status_code == 201
    assert response.json()["title"] == title


@pytest.mark.parametrize(
    "due_date",
    ["tomorrow", "15.01.2027", "2027-02-30", "2027-13-01", "", 20270115, "2027-1-5"],
)
def test_invalid_due_date_is_rejected(tasks_client: TestClient, due_date: Any):  # AC-001.6
    response = tasks_client.post("/tasks", json={"title": "ok", "due_date": due_date})
    assert response.status_code == 422
    assert ["body", "due_date"] in _locs(response)
    assert tasks_client.get("/tasks").json() == []


def test_malformed_json_body_is_rejected(tasks_client: TestClient):  # AC-001.7
    response = tasks_client.post(
        "/tasks", content=b"{not json", headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 422
    assert tasks_client.get("/tasks").json() == []


@pytest.mark.parametrize("body", [[], [{"title": "x"}], "text", 42])
def test_non_object_json_body_is_rejected(tasks_client: TestClient, body: Any):  # AC-001.7
    response = tasks_client.post("/tasks", json=body)
    assert response.status_code == 422
    assert tasks_client.get("/tasks").json() == []
