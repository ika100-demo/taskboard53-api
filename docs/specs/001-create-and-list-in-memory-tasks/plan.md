---
spec_id: 001-create-and-list-in-memory-tasks
shape: service-python
spec_hash: c7f2978bb0d4
summary: POST /tasks and GET /tasks backed by a thread-safe in-memory store
tasks:
- id: t2
  title: Add POST /tasks and GET /tasks routes and include them in the app
  files: [src/taskboard53_api/task_routes.py, src/taskboard53_api/main.py, src/taskboard53_api/task_models.py, src/taskboard53_api/task_store.py,
    tests/test_task_models.py, tests/test_task_store.py]
  covers: [AC-001.1, AC-001.2, AC-001.3, AC-001.4, AC-001.5, AC-001.6, AC-001.7]
  parallel_safe: true
  depends_on: []
  done: true
---

# Plan — 001 Create and list in-memory tasks

Design and contract: [design.md](design.md). No new dependencies, environment variables or gitops changes; no ADR.

## t2 — Add POST /tasks and GET /tasks routes and include them in the app

**Files:** src/taskboard53_api/task_routes.py, src/taskboard53_api/main.py, src/taskboard53_api/task_models.py, src/taskboard53_api/task_store.py, tests/test_task_models.py, tests/test_task_store.py
**Covers:** AC-001.1, AC-001.2, AC-001.3, AC-001.4, AC-001.5, AC-001.6, AC-001.7
**Goal:** expose the contract over HTTP so every acceptance test of the spec passes.

**Implementation notes:**
- `router = APIRouter()`; `POST /tasks` with `status_code=201`, `response_model=Task`, body `TaskCreate`, store via `Depends(get_task_store)`.
- `GET /tasks` with `response_model=list[Task]` returning `store.list()`.
- Log `task_created` with `task_id` via structlog (`structlog.get_logger()`), no title in the log.
- No custom exception handler: FastAPI's native 422 covers AC-001.5 to AC-001.7 (malformed JSON and non-object bodies included).
- `main.py`: `from .task_routes import router as task_router` and `app.include_router(task_router)` after the middleware setup; leave health, ready, ping and metrics unchanged.

**Done when:** the acceptance tests for AC-001.1 to AC-001.7 pass in-process (with the `get_task_store` override from design.md), the existing tests still pass and `devbox run ci` is green.

**Merged from t1 — Add task models with validation and the in-memory TaskStore** (acceptance tests of t1 criteria go through the t2 routes; t1 alone cannot turn them green):

**Files:** src/taskboard53_api/task_models.py, src/taskboard53_api/task_store.py, tests/test_task_models.py, tests/test_task_store.py
**Covers:** AC-001.3, AC-001.4, AC-001.5, AC-001.6
**Goal:** the request/response models enforce every input rule of the contract, and a thread-safe store keeps tasks in creation order, so the routes in t2 are thin.

**Implementation notes:**
- `TaskCreate`: `title: StrictStr` with `Field(min_length=1, max_length=200)` and a `field_validator` raising `ValueError` when `not title.strip()`; never trim the stored value.
- `due_date: StrictStr | None = None` with a validator: `re.fullmatch(r"\d{4}-\d{2}-\d{2}", v)` and `date.fromisoformat(v)` must both succeed, else `ValueError`; keep the original string.
- Leave `extra` at the pydantic default (ignore).
- `Task(id: str, title: str, due_date: str | None)`.
- `TaskStore` with `add(data: TaskCreate) -> Task` (id `uuid.uuid4().hex`) and `list() -> list[Task]` (a copy, oldest first), both under a `threading.Lock`.
- Module-level `_store = TaskStore()` and `get_task_store() -> TaskStore` returning it.
- Unit tests: each title rule (missing, `123`, `""`, `"   "`, 200 chars ok, 201 chars rejected), each due_date rule (`"tomorrow"`, `"15.01.2027"`, `"2027-02-30"`, `20270115`, `"2027-01-15T00:00:00"` rejected; `"2020-01-01"` and `None` accepted), store order, distinct ids, fresh store empty.

**Done when:** `tests/test_task_models.py` and `tests/test_task_store.py` pass and `devbox run quality` is green.

