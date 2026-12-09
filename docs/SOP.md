# Teable External API, App & RPA Integration SOP

**English** | [简体中文](SOP.zh-CN.md)

> Audience: Enterprise application developers, AI-assisted app builders, RPA/ETL teams, and operations engineers integrating with Teable.  
> Runnable reference code lives in `lib/` and `cases/`.

---

## 1. Read & App Performance Rules (Avoid 10–120s Initial Loads)

When underlying tables only have hundreds to tens of thousands of rows and Teable responds in 25–50 ms, a 10–120 second initial load almost always traces back to five client patterns (see `cases/01-app-fast-loading/`):

1. **Read only what is on screen**: paginate (`take`, `cursor`/`skip`) and filter (`filter` / `viewId`) on the server. **Never** load an entire working table or archive table just to filter/slice it in app memory.
2. **Pass `projection[]` on wide sheets and lazy-load details**: on 50–120+ column sheets, fetch only the columns visible on the list screen. Load original details, attachments, settings, and dialogs only when the user opens them.
3. **Load shared data once and reuse it**: fetch signed-in user info, role permissions, settings, and stage/status definitions once and cache them — never re-query auth tables before every business table read.
4. **Use bounded concurrency (~6) instead of artificial sleeps**: run independent reads concurrently with a small cap (~6). Do **not** wrap all requests in a single serial queue with fixed `sleep(100ms+)` delays; back off and retry only when you actually receive HTTP `429`.
5. **Refresh only the changed row after saving**: merge the record returned by `PATCH`/`POST` (or re-read that single record) instead of reloading the entire sheet or dashboard.

---

## 2. Scheduled Sync & Write Rules (Avoid Trash & Disk Bloat)

In Teable, every `DELETE /api/table/{tableId}/record` writes deletion snapshots into `table_trash` and `record_trash`, amplifies PostgreSQL WAL logs, and destroys original `recId` references and manually maintained columns.

### Strategy Selection by Table Shape

| Table Shape | Anti-Pattern | Recommended Strategy | Reference Case |
| --- | --- | --- | --- |
| Unique business key (device code, order ID) | Delete all + re-insert | Unique-key diff-sync (`Create → PATCH → Delete`) | `cases/03-diff-sync-by-unique-key/` |
| Duplicate business keys allowed | Delete & rebuild the whole duplicate group | 1-to-1 exact-match elimination + minimal-diff in-place `PATCH` + surplus create/delete | `cases/04-rpa-no-pk-and-dup-key-sync/` |
| No business primary key (exported snapshots) | Delete all + re-insert | Multiset `_row_hash` (`#1/#2`) diff-sync (0 writes/deletes when unchanged) | `cases/04-rpa-no-pk-and-dup-key-sync/` |
| Single-row KPI / status summary card | Delete old row + insert new row | Always in-place `PATCH` on the existing row | `cases/05-single-row-summary-update/` |

---

## 3. Standard Endpoints & Hard Limits

| Operation | Endpoint | Recommended Batch / Limit | Key Notes |
| --- | --- | --- | --- |
| List fields | `GET /api/table/{tableId}/field` | Full schema | Filter unknown & `isComputed` cols before writing; degrade gracefully on `403` |
| List records | `GET /api/table/{tableId}/record` | `take <= 1000` (UI: 20–100, Sync: 200–500) | Only pass verified field names in `projection[]` (unknown name returns `404`); prefer `nextCursor` |
| Batch create | `POST /api/table/{tableId}/record` | 100–200 rows/batch | **Never auto-retry timeouts** (prevents duplicate inserts) |
| Batch update | `PATCH /api/table/{tableId}/record` | 100–200 rows/batch | In-place update, 0 trash growth |
| Single update | `PATCH /api/table/{tableId}/record/{recordId}` | 1 row | Single-row KPI cards / detail form saves |
| Batch delete | `DELETE /api/table/{tableId}/record?recordIds[]=...` | **100 rows/batch** (hard max 200) | Query-string parameter; >200 risks **HTTP 414 URI Too Long** |
| Upload attachment | `POST /api/table/{tableId}/record/{recordId}/{fieldId}/uploadAttachment` | Single file (`multipart/form-data`) | Create/locate `recordId` first, then append attachment |

---

## 4. Production Sign-Off Checklist

1. **Execution order & write-failure guard**: always run **`Create → Update → Delete`**; skip `Delete` completely if ANY `Create` or `Update` batch fails.
2. **Empty-source protection**: default `allow_empty_source_delete = False` so upstream collection outages never wipe live tables.
3. **Connection reuse & smart retry matrix**: reuse HTTP Keep-Alive connection pools across batches (regardless of language/runtime); retry only `429/500/502/503/504`, connection errors, and `GET`/`PATCH`/`DELETE` timeouts; **never retry `4xx` (except `429`) or `POST` timeouts**.
4. **Circuit breaker**: stop after **3 consecutive batch failures**; never reset pagination counters inside a loop.
5. **Preflight & sanitization**: strip unknown and `isComputed` columns before writing; convert `""`, whitespace-only strings, `NaN`, and `Inf` to `null`.
6. **Comparison normalization**: align UTC ISO timestamps vs. local dates/datetimes, trim whitespace, normalize `\r\n -> \n`, numeric strings, and Link/User `title` values so repeated identical runs execute **0 creates / 0 updates / 0 deletes**.
7. **Scheduling cadence**: target **30–60 min/run** (no faster than 15 min/run, with single-instance locking), and verify steady-state `unchanged` ratio and flat `record_trash` growth after deployment.
