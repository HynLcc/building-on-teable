# AGENTS.md — Progressive-Disclosure Rules for Teable Integrations

Language-agnostic rules for AI agents building apps, dashboards, sync pipelines, or automations on Teable's REST API. Read the guardrails below first, then open **only** the specific case file(s) matching your current task.

## Always-On Guardrails

- **Reads / Apps**: read only what is on screen (`take`, `filter`, `projection[]`); cache shared auth/config once; run independent reads with bounded concurrency (~6, no fixed `sleep()` queues); refresh only the changed row after saving.
- **Sync / Writes**: never schedule delete-all + re-insert; use diff-sync (`Create → Update → Delete`) and skip `Delete` on any write failure; default `allow_empty_source_delete = false`; cap `DELETE` at `100` IDs/batch (max `200`) with a 3-batch circuit breaker.
- **Retries & Schema**: reuse HTTP connection pools; never retry `4xx` (except `429`) or `POST` timeouts; preflight `GET /api/table/{tableId}/field` (graceful fallback on `403`) to strip unknown/computed columns and build safe `projection[]`; sanitize `""`/`NaN` to `null`.

## Open on Demand

| Task You Are Working On | Read This Case |
| --- | --- |
| Building or speeding up a web app / ERP / dashboard on Teable | [`cases/01-slow-app-initial-load.md`](cases/01-slow-app-initial-load.md) |
| Writing scheduled sync (unique key, duplicate keys, no PK, or single-row summary) | [`cases/02-trash-and-disk-bloat-on-sync.md`](cases/02-trash-and-disk-bloat-on-sync.md) |
| Designing error handling, retries, circuit breakers, or delete safety | [`cases/03-sync-data-loss-and-duplicates.md`](cases/03-sync-data-loss-and-duplicates.md) |
| Handling schema changes, formula columns, timezones, or dirty input data | [`cases/04-schema-drift-and-dirty-writes.md`](cases/04-schema-drift-and-dirty-writes.md) |
| Deep pagination, batch size limits, views, Link fields, or attachment uploads | [`cases/05-large-table-query-and-writes.md`](cases/05-large-table-query-and-writes.md) |
