# Project notes

- The devbox package `postgresql@16` exists only for the test database: `tests/conftest.py` starts a throwaway server with `initdb`/`pg_ctl` (or uses `TEST_DATABASE_URL`). The service itself does not need it.
- The in-memory `TaskStore` in `task_store.py` is kept as the spec 001 test double (those acceptance tests override `get_task_store` with it). Production uses `PostgresTaskStore`.
