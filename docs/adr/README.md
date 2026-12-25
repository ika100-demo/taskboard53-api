# Architecture decision records

| ADR | Decision |
|---|---|
| [001](001-task-storage-postgres.md) | Tasks are stored in Postgres through psycopg 3 with a short-lived connection per request; the service creates its schema idempotently |
