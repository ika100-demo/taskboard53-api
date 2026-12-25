---
spec_id: 002-keep-tasks-in-postgres
shape: service-python
spec_hash: ed2dcdd10c60
summary: Tasks stored in a shared Postgres table via psycopg 3, 503 on outage, /ready checks the database
tasks:
  - id: t1
    title: Add psycopg and the test Postgres (devbox package)
    files: [pyproject.toml, uv.lock, devbox.json, devbox.lock]
    covers: []
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Postgres task store, 503 on outage, ready probe and app factory
    files: [src/taskboard53_api/task_db.py, src/taskboard53_api/task_store.py, src/taskboard53_api/task_routes.py, src/taskboard53_api/main.py, tests/test_task_db.py, docs/env-vars.md, docs/project-notes.md]
    covers: [AC-002.1, AC-002.2, AC-002.3, AC-002.4, AC-002.5, AC-002.6]
    parallel_safe: true
    depends_on: [t1]
    done: true
---

# Plan — 002 Keep tasks in Postgres

Design and contract: [design.md](design.md). No gitops task: the system plan's gitops part already wires the `postgres` resource (`DATABASE_URL`, `PG*`) and 2 replicas in dev (spec "Provided by the system").

## t1 — Add psycopg and the test Postgres (devbox package)

**Files:** pyproject.toml, uv.lock, devbox.json, devbox.lock
**Covers:** none (dependencies only)
**Goal:** the driver and a local Postgres server binary are installed before the acceptance tests that use them are written.

**Implementation notes:**
- `pyproject.toml` `dependencies`: add `"psycopg[binary]>=3.2"`. Do not add a pool package (design: one connection per request).
- Regenerate `uv.lock` with `uv lock` through devbox (`devbox run -- uv lock`), never `pip`/`uv add`.
- `devbox.json` `packages`: add `"postgresql@16"` (provides `initdb`/`pg_ctl` for the test fixture); refresh `devbox.lock` (`devbox install`). Leave every recipe unchanged.
- `devbox run audit` must stay green with the new package.

**Done when:** `devbox run -- python -c "import psycopg"` and `devbox run -- initdb --version` succeed, `devbox run ci` is as green as before.

## t2 — Postgres task store, 503 on outage, ready probe and app factory

**Files:** src/taskboard53_api/task_db.py, src/taskboard53_api/task_store.py, src/taskboard53_api/task_routes.py, src/taskboard53_api/main.py, tests/test_task_db.py, docs/env-vars.md, docs/project-notes.md
**Covers:** AC-002.1, AC-002.2, AC-002.3, AC-002.4, AC-002.5, AC-002.6
**Goal:** every instance reads and writes tasks in the shared Postgres table, answers 503 `database unavailable` while it is unreachable (also from startup) and recovers by itself.

**Implementation notes:**
- `task_db.py`: `DatabaseUnavailable` and `PostgresTaskStore` with the signatures in design.md. Each call opens `psycopg.connect(url, connect_timeout=3, options="-c statement_timeout=3000")` in a `with` block. Never connect in `__init__`.
- Schema: on the first successful connection per store, in one transaction, run `SELECT pg_advisory_xact_lock(<constant>)` and then the `CREATE TABLE IF NOT EXISTS tasks (...)` from design.md. Set a lock-guarded `_schema_ready` flag afterwards.
- `add`: `INSERT INTO tasks (id, title, due_date) VALUES (%s, %s, %s)` with `uuid.uuid4().hex`, the title exactly as sent and `date.fromisoformat(due_date)` or `None`. `list`: `ORDER BY seq`, `due_date.isoformat()` or `None`. Parameters only, no string-built SQL.
- Map an empty or `None` `database_url`, `psycopg.OperationalError` and `psycopg.InterfaceError` to `DatabaseUnavailable`, logging `database_unavailable` with `error=<class name>` and never the URL.
- `task_store.py`: add the `TaskRepository` protocol, give `TaskStore` a no-op `ping()` and keep its behaviour. `get_task_store() -> TaskRepository` returns a lock-guarded lazy singleton `PostgresTaskStore(os.environ.get("DATABASE_URL"))`.
- `task_routes.py`: annotate the store as `TaskRepository`; route behaviour and logs stay unchanged. The 422 checks still run before the store is called.
- `main.py`: add `create_app()` (router, `MetricsMiddleware`, optional instrumentation, probes, `/ping`, `/metrics`, and the `DatabaseUnavailable` handler returning `JSONResponse(503, {"detail": "database unavailable"})`), then `app = create_app()`. `configure_logging`/`configure_tracing` stay module-level. `/ready` takes `Depends(get_task_store)` and calls `store.ping()`. `/health` never touches the store.
- `tests/test_task_db.py` (unit, with the `postgres_url`/`database_url` fixtures from conftest): schema created twice without error, order by `seq`, `due_date` round trip, `None` URL and a refused port raise `DatabaseUnavailable` within 5 s, constructor does not connect.
- `docs/env-vars.md`: a `Database` section for `DATABASE_URL` (no credentials in the example). `docs/project-notes.md`: the `postgresql@16` devbox package exists for the test database, and the in-memory `TaskStore` is kept as the spec 001 test double.

**Done when:** the acceptance tests for AC-002.1 to AC-002.6 pass, the spec 001 acceptance tests, `test_health.py`, `test_task_store.py` and the contract check still pass, and `devbox run ci` is green.
