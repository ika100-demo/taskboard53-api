"""Task request and response models."""

import re
from datetime import date

from pydantic import BaseModel, Field, StrictStr, field_validator

_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


class TaskCreate(BaseModel):
    title: StrictStr = Field(min_length=1, max_length=200)
    due_date: StrictStr | None = None

    @field_validator("title")
    @classmethod
    def _title_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("title must not be blank")
        return v

    @field_validator("due_date")
    @classmethod
    def _due_date_valid(cls, v: str | None) -> str | None:
        if v is None:
            return v
        if not _DATE_RE.fullmatch(v):
            raise ValueError("due_date must be a date in YYYY-MM-DD format")
        try:
            date.fromisoformat(v)
        except ValueError as exc:
            raise ValueError("due_date must be a real calendar date") from exc
        return v


class Task(BaseModel):
    id: str
    title: str
    due_date: str | None
