# AGENTS.md — Teable API & App Development Rules for AI Agents

> Human guides: [README.md](README.md) (EN) · [README.zh-CN.md](README.zh-CN.md) (中文) · [SOP (EN)](docs/SOP.md) · [SOP (中文)](docs/SOP.zh-CN.md)

Read this before generating any Teable REST API script, RPA sync task, or web app backed by Teable.

## A. Reading & App Performance (Avoid 10–120s Slow Loads)

Reference: `cases/01-app-fast-loading/run.py`, `cases/02-read-pagination-and-projection/run.py`.

1. **Read only what is on screen**: paginate (`take <= 1000`, typically 20–100 for UI) and filter (`filter` / `viewId`) on the server. **Never** fetch an entire table (or archive table) into memory just to filter/paginate on the client.
2. **Fetch only visible fields via `projection[]`**: on wide sheets (50–120+ columns), pass `projection[]` with only the columns rendered on screen. Load detail panels, attachments, dialogs, and settings **on demand** when opened.
3. **Never serialize independent reads with artificial sleeps**: do NOT put all requests behind a single global queue with fixed `sleep(100ms+)` delays. Run independent reads concurrently with a **small concurrency cap (~6)**, and only back off and retry when you actually receive HTTP `429`.
4. **Load shared metadata once and cache it**: fetch signed-in user, permissions, settings, and stage/status definitions once per session/request context — never re-query auth/config tables before every business table read.
5. **Refresh only the changed row after a save**: after `PATCH`/`POST`, merge the returned record or re-read that single record instead of reloading every table/dashboard.

## B. Writing & Scheduled Sync (Avoid Trash Bloat, Data Loss, and Duplicates)

Reference: `cases/03-diff-sync-by-unique-key/` through `cases/08-http-session-and-smart-retry/`.

6. **Never write scheduled "delete-all + re-insert" sync jobs**:
   - Has unique business key → `sync_by_unique_key` (`cases/03-diff-sync-by-unique-key/`).
   - Has duplicate business keys → 1-to-1 exact-match elimination + minimal-diff in-place `PATCH` + surplus create/delete (`cases/04-rpa-no-pk-and-dup-key-sync/`). Never delete-and-recreate the whole group.
   - No primary key → `_row_hash` multiset diff-sync with `#1/#2` occurrence suffix (`cases/04-rpa-no-pk-and-dup-key-sync/`).
   - Single-row summary/KPI card → always `PATCH` row 0 in place (`cases/05-single-row-summary-update/`).
7. **Always run `Create -> Update -> Delete` with a write-failure guard**: if ANY `POST` or `PATCH` batch fails, **skip `DELETE`** completely in that run.
8. **Default `allow_empty_source_delete = False`**: when upstream returns 0 valid rows, log a warning and skip writes/deletes.
9. **Batch limits & circuit breaker**: `POST`/`PATCH <= 200`, `DELETE = 100` (hard max 200 to prevent HTTP 414 URI Too Long). Stop after **3 consecutive batch failures**. Never reset loop counters inside a pagination loop.
10. **Smart HTTP retry + connection reuse**: reuse HTTP Keep-Alive connection pools across calls (in JS/TS, Python, Go, etc.). Retry only `429/500/502/503/504`, connection errors, and `GET`/`PATCH`/`DELETE` timeouts. **Never retry `4xx` (except `429`)** and **never retry `POST` timeouts** (prevents duplicate inserts).
11. **Preflight field metadata & sanitize writes**: call `GET /api/table/{tableId}/field` (graceful fallback on `403`), strip unknown and `isComputed` columns before writing, only pass verified columns in `projection[]` (unknown column in `projection` returns 404), and normalize `""` / whitespace / `NaN` / `Inf` to `None`.
12. **Normalize before diffing**: align UTC ISO timestamps vs local date/datetime strings (including when a date column is in `unique_fields`), trim whitespace, normalize `\r\n -> \n`, numeric strings (`"100.0" == "100"`), and Link/User objects (`title`).
