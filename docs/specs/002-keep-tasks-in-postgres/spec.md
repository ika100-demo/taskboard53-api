---
spec_id: 002-keep-tasks-in-postgres
title: Keep tasks in Postgres
status: done
priority: P1
shape: service-python
parent: ika100-demo/taskboard53-gitops:001-persistent-tasks-in-postgres-with-a-web
---

# 002 — Keep tasks in Postgres

## Problem

The Task API of taskboard53 keeps tasks in its memory only: every restart or redeploy loses them, and two running instances each see different tasks. People also have no way to use the system except by calling the API directly; the web UI exists but shows nothing. This spec makes tasks durable in a Postgres database shared by every API instance, and gives people a page in the web UI to see all tasks and create new ones.

## System context

Slice of the system plan `001-persistent-tasks-in-postgres-with-a-web` in `ika100-demo/taskboard53-gitops` for `taskboard53-api` (service-python). The system criteria and the contract below are binding: every criterion of this spec implements one of them and names it: `(system AC-<NNN>.<n>)`.

### System criteria

- **AC-001.1** Given a task created with `POST /tasks` on the Task API, when every instance of the Task API is restarted or redeployed, then `GET /tasks` still contains that task with the same `id`, `title` and `due_date`, in creation order (oldest first).
- **AC-001.2** Given the Task API runs with 2 instances, when a task is created through one request, then every following `GET /tasks`, whichever instance answers it, contains that task.
- **AC-001.3** Given the database is unreachable, when a client sends `POST /tasks` or `GET /tasks`, then the response is 503 with a JSON body holding `"detail": "database unavailable"`, `/ready` answers 503, and once the database is reachable again `GET /tasks` lists exactly the tasks created before the outage.
- **AC-001.5** Given the start page of the web UI, when a person enters a title and optionally picks a due date in the form and presses "Add task", then the new task appears at the end of the list without a manual reload, the form is emptied, and `GET /tasks` on the Task API contains the task with that title and due date.

### Contract

The Task API (`taskboard53-api`) is called only by the web app's server (never by the browser), at the base URL
in `TASK_API_URL` (in-cluster `http://taskboard53-api`, Service port 80). JSON over HTTP, `Content-Type:
application/json`, no authentication (spec non-goal). The paths, fields and 422 answers are unchanged from the
API's spec 001.

**Task** object: `{"id": string (opaque, non-empty), "title": string (1 to 200 characters, not whitespace only, returned exactly as sent), "due_date": string "YYYY-MM-DD" | null}`.

### `GET /tasks`

| Status | Body | Meaning |
|---|---|---|
| 200 | JSON array of Task, oldest first (creation order), no paging | the list; `[]` when there are none |
| 503 | `{"detail": "database unavailable"}` | the database is unreachable |

### `POST /tasks`

Request body: `{"title": string, "due_date": "YYYY-MM-DD" | null}` (`due_date` may be left out; other fields are
ignored). The web sends `due_date: null` when no date is picked.

| Status | Body | Meaning |
|---|---|---|
| 201 | the created Task | stored; it is in every following `GET /tasks`, on any instance |
| 422 | FastAPI validation error (see Errors) | invalid input; nothing stored |
| 503 | `{"detail": "database unavailable"}` | the database is unreachable; nothing stored |

### Probes (platform, not the web)

`/health` answers 200 while the process runs, also during a database outage; `/ready` answers 503 while the
database is unreachable and 200 once it is reachable again.

No events.

### Rules

```yaml
rules:
  - id: title-required
    endpoint: POST /tasks
    field: title
    kind: required
    value: true
    code: missing
    provider: taskboard53-api
    consumers: [taskboard53-web]
  - id: title-min
    endpoint: POST /tasks
    field: title
    kind: min_length
    value: 1
    code: string_too_short
    provider: taskboard53-api
    consumers: [taskboard53-web]
  - id: title-max
    endpoint: POST /tasks
    field: title
    kind: max_length
    value: 200
    code: string_too_long
    provider: taskboard53-api
    consumers: [taskboard53-web]
```

Prose rules no tool checks:

- A title of whitespace only is rejected by the API with 422, `loc: ["body", "title"]`, `type: value_error`; the
  web rejects it before sending (spec A5).
- `due_date` is a real calendar date `YYYY-MM-DD` (past dates accepted) or null; otherwise the API answers 422 at
  `due_date`. The web picks it with a date field, so only valid dates are sent.
- The title is stored and returned exactly as sent (no trimming), on both sides.

### Errors

`service-python` provider:

```yaml
errors:
  status: 422
  body: {list: detail, field: loc, rule: type, message: msg}
  unlisted: {message: "The task could not be saved. Please try again."}
  shown: {taskboard53-web: fixed}
```

The web keeps its own messages (`shown: fixed`): a 422 whose `detail[].loc` ends in `title` shows "Title must be 1
to 200 characters" at the title field. Every other answer to `POST /tasks` the contract does not map to a field
(503, a 422 not naming `title`, any other status, a body that is not JSON, a timeout, a refused connection) shows
"The task could not be saved. Please try again." and keeps the entered values. For `GET /tasks`, anything other
than 200 with a JSON array (503, other status, invalid body, timeout, refused connection) shows "Tasks could not be
loaded. Please try again later." in place of the list, and the page itself still answers 200. The web never shows
the API's `detail` text to the person.

### Timeouts

- Web server -> `GET /tasks`: 5 s total, no retry; on timeout the page renders with the load error above.
- Web server -> `POST /tasks`: 5 s total, never retried (a retry could create the task twice); on timeout the save
  error above is shown.
- Task API -> Postgres: connect timeout 3 s and statement timeout 3 s, so that the API answers 503
  `database unavailable` within 5 s when the database is down or hangs; the API reconnects on the next request
  (no restart needed) and `/ready` turns 200 again by itself.
- When every API instance is not ready (database down), the in-cluster Service has no endpoints and the web sees a
  refused connection or timeout; it treats that like any other failure above.

### Contract rules

Copy: `contract/001-persistent-tasks-in-postgres-with-a-web.json`, from plan `001-persistent-tasks-in-postgres-with-a-web` at `ika100-demo/taskboard53-gitops@3cba190`. The repo's contract check reads it.

| Rule | Endpoint | Field | Kind | Value | Status | Code | Role |
|---|---|---|---|---|---|---|---|
| title-max | POST /tasks | title | max_length | 200 | 422 | string_too_long | provider |
| title-min | POST /tasks | title | min_length | 1 | 422 | string_too_short | provider |
| title-required | POST /tasks | title | required | True | 422 | missing | provider |

Errors: status 422; body `detail[]` of objects with `loc`, `type`, `msg`; the message shown: the provider's message at the field; responses the contract does not list: show "The task could not be saved. Please try again.".

### Provided by the system

The gitops part of this plan wires these for this repo; rely on them, do not ask for them again:

- resource `postgres`: env `DATABASE_URL`, `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`
- replicas `2` in `dev`

### Notes for this repo

DATABASE_URL (and PG*) come from the `postgres` resource (rendered connection Secret). The schema is
created idempotently by the service (on first use or startup) and the service must start even when the
database is down. Creation order is kept by a server-side insertion sequence, not by id.

## Stories

<!-- As a <persona>, I want <goal>, so that <benefit>. -->

## Acceptance criteria

- **AC-002.1** Given tasks created with POST /tasks, when every instance of the service is restarted against the same database (DATABASE_URL), then GET /tasks answers 200 with each task with the same id, title and due_date as returned on creation, in creation order (oldest first) (system AC-001.1)
- **AC-002.2** Given an empty database, when a client sends GET /tasks, then the response is 200 with the empty JSON array [] (system AC-001.1) (replaces AC-001.4)
- **AC-002.3** Given two instances of the service using the same DATABASE_URL, when a task is created with POST /tasks on one of them, then every following GET /tasks on either instance contains that task (system AC-001.2)
- **AC-002.4** Given the database is unreachable, also while the service starts, when a client sends POST /tasks or GET /tasks, then the response is 503 with the JSON body {"detail": "database unavailable"} within 5 seconds, no task is created, /ready answers 503 and /health still answers 200 (system AC-001.3)
- **AC-002.5** Given tasks created before a database outage, when the database is reachable again, then /ready answers 200 and GET /tasks lists exactly those tasks, without any request that failed during the outage (system AC-001.3)
- **AC-002.6** Given a valid POST /tasks with a title and a due_date (or no due_date), when it answers 201, then a following GET /tasks contains a task with that id, title and due_date (null when none was sent), and invalid input still answers 422 as before (system AC-001.5)

## Non-goals

## Assumptions

<!-- Spec 149: decisions taken by default, approved with the spec. One bullet each: - **A1** <the decision> (other option: <…>; affects AC-…). A revised one is struck through (~~…~~), never deleted. -->

## Open questions

<!-- Only what may not be decided by default (spec 149): security or access, money, destroying or migrating data, or a request too ambiguous to build. Approval is refused while any is open. Strike answered ones (~~…~~) and fold the answer into the criteria. -->

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-25 created from the system plan, with its criteria (spec 147)
- 2026-12-25 approved
- 2026-12-25 building
- 2026-12-25 done
