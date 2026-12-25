# Design — 001 Create and list in-memory tasks

## Decisions

- Tasks live in one process-local `TaskStore` (a list guarded by a `threading.Lock`, since FastAPI runs sync endpoints in a thread pool). The routes get it through the FastAPI dependency `get_task_store`, so tests swap in a fresh store with `app.dependency_overrides` instead of sharing module state (AC-001.4). No database, no persistence (non-goals).
- `id` is `uuid.uuid4().hex`: an opaque, non-empty string, unique per instance (A2).
- `due_date` is validated as a strict string, not as pydantic `date`: pydantic's lax `date` parsing also accepts integers (Unix timestamps) and datetime strings with a zero time, which A3/AC-001.6 rule out. The validator requires `^\d{4}-\d{2}-\d{2}$` and `date.fromisoformat` to succeed (rejects `2027-02-30`); the value is stored and returned as the same `YYYY-MM-DD` string.
- `title` is `StrictStr` (an integer, list or object is rejected rather than coerced), `min_length=1`, `max_length=200`, plus a validator rejecting whitespace-only values. It is stored exactly as sent, never trimmed (A4).
- Errors use FastAPI's native 422 body (A6); no custom exception handler. Extra request fields are ignored (pydantic default `extra="ignore"`, A7).
- Flat modules next to the existing `metrics.py`/`tracing.py`, routes in an `APIRouter` included by `main.py`, following the repo's current layout.
- No ADR: the in-memory store is feature-local and is replaced when persistence is specified.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `src/taskboard53_api/task_models.py` | `TaskCreate` (request, validation), `Task` (response) | new |
| `src/taskboard53_api/task_store.py` | `TaskStore` (thread-safe, ordered, in memory), `get_task_store()` dependency | new |
| `src/taskboard53_api/task_routes.py` | `router = APIRouter()` with `POST /tasks`, `GET /tasks` | new |
| `src/taskboard53_api/main.py` | `app.include_router(task_routes.router)` | changed |

Interfaces (signatures, not code):

```python
# task_models.py
class TaskCreate(BaseModel):          # extra fields ignored
    title: StrictStr                  # Field(min_length=1, max_length=200); validator: not title.strip() -> ValueError
    due_date: StrictStr | None = None # validator: regex ^\d{4}-\d{2}-\d{2}$ and date.fromisoformat(v) else ValueError

class Task(BaseModel):
    id: str
    title: str
    due_date: str | None

# task_store.py
class TaskStore:
    def add(self, data: TaskCreate) -> Task: ...   # new uuid4().hex id, appended under the lock
    def list(self) -> list[Task]: ...              # copy, creation order (oldest first)

_store = TaskStore()
def get_task_store() -> TaskStore: return _store   # the process-wide instance

# task_routes.py
@router.post("/tasks", status_code=201, response_model=Task)
def create_task(body: TaskCreate, store: TaskStore = Depends(get_task_store)) -> Task
@router.get("/tasks", response_model=list[Task])
def list_tasks(store: TaskStore = Depends(get_task_store)) -> list[Task]
```

`create_task` logs one structlog event `task_created` with `task_id` (not the title).

## Contract

`POST /tasks`, request `Content-Type: application/json`, body a JSON object:

| Field | Type | Rule |
|---|---|---|
| `title` | string, required | 1..200 characters, at least one non-whitespace character; returned exactly as sent |
| `due_date` | string or null, optional (default null) | a real calendar date `YYYY-MM-DD`; past dates allowed |
| any other field | — | ignored |

- `201` body `{"id": "<32 hex chars>", "title": "<as sent>", "due_date": "YYYY-MM-DD" | null}` (AC-001.1, AC-001.2).
- `422` on invalid input, nothing is stored (AC-001.5, AC-001.6, AC-001.7). Body is FastAPI's native format:
  `{"detail": [{"type": str, "loc": [...], "msg": str, "input": any, ...}]}`.
  - title missing/not a string/empty/too long/whitespace-only: an entry with `loc == ["body", "title"]` (types e.g. `missing`, `string_type`, `string_too_short`, `string_too_long`, `value_error`).
  - due_date invalid: an entry with `loc == ["body", "due_date"]` (types `string_type` or `value_error`).
  - body not a JSON object: malformed JSON gives `type: "json_invalid"`, `loc: ["body", <pos>]`; a JSON array, string or number gives `loc: ["body"]` (type `model_attributes_type`). Tests assert only the status 422 and that no task was created.

`GET /tasks` → `200` with a JSON array of `{"id", "title", "due_date"}` objects in creation order, oldest first, no paging; `[]` when none exist (AC-001.3, AC-001.4).

No authentication on either endpoint (non-goals).

### Testing notes

- In-process acceptance tests get an isolated store: `app.dependency_overrides[get_task_store] = lambda: store` with `store = TaskStore()` created per test (and the override removed afterwards). AC-001.4 uses such a fresh store.
- Smoke (AC-001.1, AC-001.3): the create-and-list test creates `smoke-<uuid>` titles and is `@pytest.mark.smoke` + `@pytest.mark.writes`; a read-only smoke test checks `GET /tasks` answers 200 with a JSON array, so staging and prod get a passing check. Against a shared instance the list may hold other tasks: assert the created tasks appear in order relative to each other, not that they are the only ones.

## Data

None persisted. In memory: `list[Task]` per process; lost on restart, not shared between replicas (non-goals).
