"""Task repository protocol, in-memory store (spec 001 test double) and the process-wide store."""

import os
import threading
import uuid
from typing import Protocol

from taskboard53_api.task_models import Task, TaskCreate


class TaskRepository(Protocol):
    def add(self, data: TaskCreate) -> Task: ...

    def list(self) -> list[Task]: ...

    def ping(self) -> None: ...


class TaskStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tasks: list[Task] = []

    def add(self, data: TaskCreate) -> Task:
        task = Task(id=uuid.uuid4().hex, title=data.title, due_date=data.due_date)
        with self._lock:
            self._tasks.append(task)
        return task

    def list(self) -> list[Task]:
        with self._lock:
            return list(self._tasks)

    def ping(self) -> None:
        pass


_store: TaskRepository | None = None
_store_lock = threading.Lock()


def get_task_store() -> TaskRepository:
    global _store
    with _store_lock:
        if _store is None:
            from taskboard53_api.task_db import PostgresTaskStore

            _store = PostgresTaskStore(os.environ.get("DATABASE_URL"))
        return _store
