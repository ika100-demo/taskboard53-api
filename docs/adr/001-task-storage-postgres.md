# ADR-001: Task storage postgres

**Status:** Proposed (2026-12-25)

## Context

<!-- why a decision is needed: the forces and constraints -->

## Decision

Tasks are stored in Postgres through psycopg 3 with a short-lived connection per request; the service creates its schema idempotently

## Consequences

<!-- what becomes easier or harder, what a later change must keep -->
