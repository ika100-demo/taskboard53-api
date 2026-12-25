"""HTTP routes for tasks."""

import structlog
from fastapi import APIRouter, Depends

from taskboard53_api.task_models import Task, TaskCreate
from taskboard53_api.task_store import TaskRepository, get_task_store

router = APIRouter()
logger = structlog.get_logger()


@router.post("/tasks", status_code=201, response_model=Task)
def create_task(body: TaskCreate, store: TaskRepository = Depends(get_task_store)) -> Task:  # noqa: B008
    """Create a task."""
    task = store.add(body)
    logger.info("task_created", task_id=task.id)
    return task


@router.get("/tasks", response_model=list[Task])
def list_tasks(store: TaskRepository = Depends(get_task_store)) -> list[Task]:  # noqa: B008
    """List tasks, oldest first."""
    return store.list()
