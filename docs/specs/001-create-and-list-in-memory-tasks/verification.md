# Verification — 001 Create and list in-memory tasks

**Result:** pass
**Commit:** 23e5cba · **Base:** 2b79717 · **Trace:** 7/7 criteria named by tests

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-001.1 | met | `tests/test_tasks_acceptance.py::test_create_task_with_due_date`; smoke `tests/test_smoke_ac_001_1_ac_001_3.py::test_create_and_list_tasks` | `src/taskboard53_api/task_routes.py:13`, `src/taskboard53_api/task_store.py:15`, `src/taskboard53_api/task_models.py:22` | asserts 201, non-empty string id (32 hex), title and due_date as sent |
| AC-001.2 | met | `tests/test_tasks_acceptance.py::test_create_task_without_due_date`, `::test_create_task_with_null_due_date` | `src/taskboard53_api/task_models.py:13`, `src/taskboard53_api/task_models.py:25` | both the omitted and the explicit-null case assert 201, id, title, `due_date` null |
| AC-001.3 | met | `tests/test_tasks_acceptance.py::test_list_returns_created_tasks_in_creation_order`; smoke `tests/test_smoke_ac_001_1_ac_001_3.py::test_create_and_list_tasks` | `src/taskboard53_api/task_routes.py:21`, `src/taskboard53_api/task_store.py:20` | full equality of the list to the creation responses, order checked |
| AC-001.4 | met | `tests/test_tasks_acceptance.py::test_list_is_empty_on_fresh_service` | `src/taskboard53_api/task_store.py:12`, `src/taskboard53_api/task_routes.py:21` | fresh store via dependency override, as design.md specifies; asserts 200 and `[]` |
| AC-001.5 | met | `tests/test_tasks_acceptance.py::test_invalid_title_is_rejected` (missing, int, null, list, empty, whitespace, 201 chars), `::test_title_of_200_chars_is_accepted` | `src/taskboard53_api/task_models.py:12`, `src/taskboard53_api/task_models.py:15` | asserts 422, `loc == ["body","title"]`, and empty list afterwards |
| AC-001.6 | met | `tests/test_tasks_acceptance.py::test_invalid_due_date_is_rejected` (`tomorrow`, `15.01.2027`, `2027-02-30`, `2027-13-01`, `""`, `20270115`, `2027-1-5`) | `src/taskboard53_api/task_models.py:8`, `src/taskboard53_api/task_models.py:22` | asserts 422, `loc == ["body","due_date"]`, no task created |
| AC-001.7 | met | `tests/test_tasks_acceptance.py::test_malformed_json_body_is_rejected`, `::test_non_object_json_body_is_rejected` | `src/taskboard53_api/task_routes.py:14` (FastAPI native body validation of `TaskCreate`) | asserts 422 and no task created for malformed JSON, arrays, string, number |

## Non-goals

No persistence, no cross-instance sharing, no single-task read/update/delete, no filtering/sorting/paging, no authentication added. No template-owned layout or unrelated endpoint changed (`main.py` only imports and includes the router). ✔

## Deviations from the plan

- `tests/test_tasks_acceptance.py` and `tests/test_smoke_ac_001_1_ac_001_3.py` are in no task's `files`: they are the acceptance and smoke tests written from the criteria before the build; acceptable.
- `docs/specs/001-create-and-list-in-memory-tasks/{spec,plan,design}.md` are in no task's `files`: spec artefacts; acceptable.
- Plan task t1 merged into t2 (commit 4020b40); t2 is `done: true`; acceptable.

## Contract

Matches `design.md`: `StrictStr` title 1..200 with blank check, strict `YYYY-MM-DD` due_date string with calendar check, extra fields ignored, `uuid4().hex` id, native FastAPI 422, `get_task_store` dependency with thread-safe ordered store, `task_created` log with `task_id` only. ✔

## Mutation check (report only)

11 of 14 mutants of the changed code were caught by the acceptance tests (79 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `src/taskboard53_api/task_models.py:26 return value → None`
- `src/taskboard53_api/task_models.py:12 1 → 2`
- `src/taskboard53_api/task_store.py:29 return value → None`
