"""Smoke tests for AC-001.1 (create a task) and AC-001.3 (list in creation order).

They reach the service only through SMOKE_BASE_URL and create `smoke-<uuid>` tasks.
"""

from __future__ import annotations

import json
import urllib.request
import uuid
from typing import Any

import pytest


def _request(url: str, method: str = "GET", payload: Any = None) -> tuple[int, Any]:
    data = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(
        url, data=data, method=method, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        return response.status, json.load(response)


@pytest.mark.smoke
@pytest.mark.writes
def test_create_and_list_tasks(smoke_base_url: str) -> None:  # AC-001.1, AC-001.3
    first_title = f"smoke-{uuid.uuid4()}"
    second_title = f"smoke-{uuid.uuid4()}"
    status, first = _request(
        smoke_base_url + "/tasks", "POST", {"title": first_title, "due_date": "2027-01-15"}
    )
    assert status == 201
    assert isinstance(first["id"], str)
    assert first["id"]
    assert first["title"] == first_title
    assert first["due_date"] == "2027-01-15"
    status, second = _request(smoke_base_url + "/tasks", "POST", {"title": second_title})
    assert status == 201
    status, listed = _request(smoke_base_url + "/tasks")
    assert status == 200
    ids = [task["id"] for task in listed]
    assert first in listed
    assert second in listed
    assert ids.index(first["id"]) < ids.index(second["id"])


@pytest.mark.smoke
def test_list_tasks_answers_with_an_array(smoke_base_url: str) -> None:  # AC-001.3 (read-only)
    status, listed = _request(smoke_base_url + "/tasks")
    assert status == 200
    assert isinstance(listed, list)
