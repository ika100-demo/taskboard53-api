# Design — 002 Keep tasks in Postgres

## Decisions

- Tasks live in one Postgres table shared by every instance, reached with **psycopg 3** (`psycopg[binary]`, sync API, matching the sync FastAPI endpoints). ADR to create (this agent had no shell): `cplat adr add task-storage-postgres --decision "Tasks are stored in Postgres through psycopg 3 with a short-lived connection per request; the service creates its schema idempotently"`.
- **One connection per request, no pool.** `psycopg.connect(DATABASE_URL, connect_timeout=3, options="-c statement_timeout=3000", autocommit=False)` in a `with` block per store call. Why: a pool keeps connections an outage has broken and needs health checks and reconnect tuning before AC-002.5 holds. A fresh connection gets past an outage by itself on the next request, with no restart (AC-002.4, AC-002.5). With 2 replicas and this load, the connect cost (a few ms in-cluster) does not matter. Add a pool later, in its own spec, if latency calls for it.
- **The service starts without a database.** The store never connects in its constructor or at import. `DATABASE_URL` is read lazily, the first time `get_task_store()` runs. An unset `DATABASE_URL` behaves like an unreachable database (503, `/ready` 503), so the app never falls back to libpq's `PG*` defaults by accident (AC-002.4).
- **Schema created on first use**, idempotently and race-free between the two instances: `pg_advisory_xact_lock(<constant>)` followed by `CREATE TABLE IF NOT EXISTS` in one transaction. Two parallel `CREATE TABLE IF NOT EXISTS` can otherwise fail on `pg_type`. A per-store flag (guarded by a `threading.Lock`) skips the step once it has worked. This follows the note "schema created idempotently by the service (on first use or startup)" by using the first-use option.
- **Creation order** comes from a server-side identity column `seq`, never from `id`. This follows the note. `id` stays `uuid.uuid4().hex`, as in spec 001.
- **Database errors map to one exception.** `psycopg.OperationalError` (refused, timeout, `QueryCanceled` from the statement timeout, lost connection) and `psycopg.InterfaceError` are raised as `DatabaseUnavailable`. One app-level exception handler turns it into `503 {"detail": "database unavailable"}`. It logs a structlog warning `database_unavailable` with `error=<exception class name>` and never the URL, because the URL holds credentials.
- **The in-memory `TaskStore` stays** as a second implementation of the `TaskRepository` protocol. The spec 001 acceptance tests construct `TaskStore()` and override `get_task_store` with it; those tests are the spec in code and stay unchanged. Production always uses `PostgresTaskStore`. `TaskStore` gains a no-op `ping()`.
- **App factory.** `main.create_app() -> FastAPI` builds a fresh app (router, middleware, exception handler, probes), and `app = create_app()` keeps the uvicorn entry point `taskboard53_api.main:app`. Tests run "two instances" and "a restart" as two or more apps, each with its own `dependency_overrides[get_task_store]` set to a separate `PostgresTaskStore(url)` (AC-002.1, AC-002.3).
- **Test Postgres** comes from the devbox package `postgresql@16` (`initdb`/`pg_ctl` in a temporary directory). It needs no Docker, so it runs the same on macOS, CI and self-hosted runners. `TEST_DATABASE_URL` points the tests at an existing server instead. When neither is available the tests fail and do not skip, so CI cannot pass without a database.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `src/taskboard53_api/task_db.py` | `DatabaseUnavailable`, `PostgresTaskStore` (schema, add, list, ping) | new |
| `src/taskboard53_api/task_store.py` | `TaskRepository` protocol, in-memory `TaskStore` (+ `ping`), `get_task_store()` returning the lazy process-wide `PostgresTaskStore` | changed |
| `src/taskboard53_api/task_routes.py` | type hints `TaskRepository`; behaviour unchanged | changed |
| `src/taskboard53_api/main.py` | `create_app()`, `DatabaseUnavailable` → 503 handler, `/ready` checks the store | changed |

Interfaces (signatures, not code):

```python
# task_db.py
class DatabaseUnavailable(Exception): ...

class PostgresTaskStore:
    def __init__(self, database_url: str | None, *, connect_timeout_s: int = 3,
                 statement_timeout_ms: int = 3000) -> None: ...   # never connects here
    def add(self, data: TaskCreate) -> Task: ...    # INSERT (id=uuid4().hex, title as sent, due_date) in one transaction
    def list(self) -> list[Task]: ...               # SELECT id, title, due_date FROM tasks ORDER BY seq
    def ping(self) -> None: ...                     # connect, ensure schema, SELECT 1; raises DatabaseUnavailable
    # every method: database_url None/"" or psycopg.OperationalError/InterfaceError -> raise DatabaseUnavailable

# task_store.py
class TaskRepository(Protocol):
    def add(self, data: TaskCreate) -> Task: ...
    def list(self) -> list[Task]: ...
    def ping(self) -> None: ...

class TaskStore: ...                                # unchanged in-memory store + def ping(self) -> None: pass

def get_task_store() -> TaskRepository: ...         # first call: PostgresTaskStore(os.environ.get("DATABASE_URL")),
                                                    # then the same object (lock-guarded lazy singleton)

# main.py
def create_app() -> FastAPI: ...                    # logging/tracing configuration stays module-level, once
app = create_app()

@app.get("/ready")
def ready(store: TaskRepository = Depends(get_task_store)) -> HealthResponse  # store.ping(); DatabaseUnavailable -> 503 via handler
```

`due_date` is read back as a `datetime.date` and returned as `date.isoformat()` (the same `YYYY-MM-DD` string that was validated on input).

## Contract

Paths, request fields, the 201 body and every 422 answer are unchanged from spec 001's design (`../001-create-and-list-in-memory-tasks/design.md`). The contract rules `title-required`, `title-min` and `title-max` still answer with FastAPI's native 422. New answers:

| Endpoint | Status | Body | When |
|---|---|---|---|
| `POST /tasks` | 201 | `{"id": "<32 hex>", "title": "<as sent>", "due_date": "YYYY-MM-DD" \| null}` | stored durably; in every following `GET /tasks` on any instance (AC-002.1, AC-002.3, AC-002.6) |
| `POST /tasks` | 422 | FastAPI native `{"detail": [{"type", "loc", "msg", ...}]}` | invalid input; checked before any database access, so a 422 never needs the database (AC-002.6) |
| `POST /tasks` | 503 | `{"detail": "database unavailable"}` | database unreachable or `DATABASE_URL` unset; nothing stored; answered within 5 s (AC-002.4) |
| `GET /tasks` | 200 | JSON array of Task, ordered by `seq` (oldest first); `[]` on an empty database | (AC-002.1, AC-002.2) |
| `GET /tasks` | 503 | `{"detail": "database unavailable"}` | as above (AC-002.4) |
| `GET /health` | 200 | `{"status": "ok"}` | always while the process runs, also during an outage; never touches the database (AC-002.4) |
| `GET /ready` | 200 | `{"status": "ready"}` | the database answers and the schema exists (AC-002.5) |
| `GET /ready` | 503 | `{"detail": "database unavailable"}` | the database is unreachable (AC-002.4) |

Time budget (AC-002.4): connect timeout 3 s plus statement timeout 3 s on the server side. A refused or reset connection fails at once. A store call makes exactly one connection attempt and never retries.

Configuration (environment only):

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | unset (service starts, not ready, tasks 503) | libpq URL, e.g. `postgresql://<host>:5432/<db>`; provided by the system's `postgres` resource |

### Testing notes (fixtures the acceptance tests define in `tests/conftest.py`)

- `postgres_url` (session): `TEST_DATABASE_URL` when set. Otherwise `initdb -D <tmp>/data -U postgres --auth=trust -E UTF8`, then `pg_ctl -D <tmp>/data -w -o "-p <free port> -k <tmp> -c listen_addresses=127.0.0.1 -c fsync=off" start`, yielding `postgresql://postgres@127.0.0.1:<port>/postgres` and running `pg_ctl ... stop -m immediate` on teardown. No password appears in a URL (secrets scan). Not autouse, so `devbox run smoke` never starts a database.
- `database_url` (function): `CREATE DATABASE t_<uuid hex>` on an autocommit connection to `postgres_url`. It yields that database's URL and on teardown runs `DROP DATABASE ... WITH (FORCE)` in a `finally`. Every acceptance test that asserts an exact list (AC-002.2, AC-002.5) uses its own database.
- `make_client` (function, factory): `url -> TestClient` over a fresh `create_app()` whose `dependency_overrides[get_task_store]` returns a new `PostgresTaskStore(url)`. Two calls with the same URL are two instances (AC-002.3). Dropping one client and making a new one is a restart (AC-002.1).
- `db_proxy` (function): `OutageProxy.for_url(database_url)` from `scripts/outage_proxy.py`; the app gets `db_proxy.url`. `cut()` before the client is built covers "also while the service starts" (AC-002.4); `restore()` covers recovery (AC-002.5).
- Overrides of existing fixtures, so that existing tests keep passing with a database: `client` returns `make_client(database_url)` (so `test_health.py`'s `/ready` 200 holds), and `contract_send` sends through `make_client(database_url)` (valid boundary values answer 201, not 503).
- The modules (`task_db`, `create_app`) are imported inside the fixtures, so a missing module fails the tests, not their collection.

## Data

```sql
-- run in one transaction on first use: SELECT pg_advisory_xact_lock(<constant bigint>); then
CREATE TABLE IF NOT EXISTS tasks (
    seq      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,  -- creation order
    id       text   NOT NULL UNIQUE,                           -- uuid4 hex, opaque to clients
    title    text   NOT NULL,                                  -- exactly as sent (1..200 chars)
    due_date date   NULL
);
```

No migration tool. The table is new, so no existing data is migrated: tasks held in memory by the old version are lost on the switch, as they were on every restart before.
