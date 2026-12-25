from typing import Any

import pytest
from pydantic import ValidationError

from taskboard53_api.task_models import TaskCreate


@pytest.mark.parametrize("title", ["a", "x" * 200, "  padded  "])
def test_valid_titles(title: str) -> None:
    assert TaskCreate(title=title).title == title


@pytest.mark.parametrize("title", [123, "", "   ", "x" * 201, None])
def test_invalid_titles(title: Any) -> None:
    with pytest.raises(ValidationError) as exc:
        TaskCreate(title=title)
    assert exc.value.errors()[0]["loc"] == ("title",)


def test_missing_title() -> None:
    with pytest.raises(ValidationError) as exc:
        TaskCreate.model_validate({})
    assert exc.value.errors()[0]["loc"] == ("title",)


@pytest.mark.parametrize("due", ["2020-01-01", None])
def test_valid_due_dates(due: str | None) -> None:
    assert TaskCreate(title="t", due_date=due).due_date == due


@pytest.mark.parametrize(
    "due",
    ["tomorrow", "15.01.2027", "2027-02-30", 20270115, "2027-01-15T00:00:00"],
)
def test_invalid_due_dates(due: Any) -> None:
    with pytest.raises(ValidationError) as exc:
        TaskCreate(title="t", due_date=due)
    assert exc.value.errors()[0]["loc"] == ("due_date",)
