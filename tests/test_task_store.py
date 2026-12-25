from taskboard53_api.task_models import TaskCreate
from taskboard53_api.task_store import TaskStore, get_task_store


def test_fresh_store_empty() -> None:
    assert TaskStore().list() == []


def test_order_and_fields() -> None:
    store = TaskStore()
    a = store.add(TaskCreate(title="a", due_date="2027-01-15"))
    b = store.add(TaskCreate(title="b"))
    assert store.list() == [a, b]
    assert (a.title, a.due_date) == ("a", "2027-01-15")
    assert b.due_date is None


def test_distinct_ids() -> None:
    store = TaskStore()
    ids = {store.add(TaskCreate(title="t")).id for _ in range(10)}
    assert len(ids) == 10


def test_list_returns_copy() -> None:
    store = TaskStore()
    store.add(TaskCreate(title="t"))
    store.list().clear()
    assert len(store.list()) == 1


def test_get_task_store_is_singleton() -> None:
    assert get_task_store() is get_task_store()
