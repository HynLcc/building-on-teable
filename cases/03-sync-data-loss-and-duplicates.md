# Case 03: Sync Data Loss, Empty-Source Wipes & Duplicate Writes

**English** | [简体中文](zh-CN/03-sync-data-loss-and-duplicates.md)

## 1. The Problem

Production sync jobs intermittently exhibit three severe failure modes:
- A table suddenly becomes **completely empty** overnight.
- Half of the records disappear after a transient network error.
- Records appear **2x–3x duplicated** after an API timeout.

## 2. Why It Happens

1. **Empty upstream treated as "delete everything"**: when an upstream scraper, RPA page, or SQL query fails silently and returns `0` rows, the sync interprets the diff as "all remote rows were removed" and deletes the entire table.
2. **Deleting before creating (`Delete → Create`) or ignoring partial write failures**: if old rows are deleted first and `POST` subsequently fails, live data is gone. Even in `Create → Update → Delete`, proceeding to `DELETE` after a failed write batch leaves data inconsistent.
3. **Blindly retrying `POST` timeouts**: `POST /api/table/{tableId}/record` is **not idempotent**. When a request times out, the server may have already committed that batch; auto-retrying inserts a second identical copy.
4. **Unbounded retry / pagination loops**: resetting loop counters inside a pagination loop or swallowing failures without a circuit breaker turns a slow endpoint into a runaway delete/write storm.

## 3. How to Solve It

1. **Empty-source guard (default ON)**
   Require `allow_empty_source_delete = false` by default. If valid source rows == `0`, log a warning and exit immediately with 0 writes/deletes.
2. **Strict `Create → Update → Delete` with write-failure block**
   Always execute in order: `POST` (new) → `PATCH` (changed) → `DELETE` (removed). If **any** `Create` or `Update` batch fails, **skip `DELETE` completely** for that run and alert.
3. **Smart retry matrix + HTTP connection reuse**
   Reuse Keep-Alive connection pools across batches and apply this retry rule:

   | Failure | `GET` / `PATCH` / `DELETE` | `POST` (Create) |
   | --- | --- | --- |
   | `429`, `500`, `502`, `503`, `504` | Exponential backoff (respect `Retry-After`, max 2 retries) | Exponential backoff (server rejected before commit) |
   | `400`, `401`, `403`, `404`, `414` | **Do not retry** | **Do not retry** |
   | Read / request timeout | Retry with backoff (idempotent) | **NEVER auto-retry** (risk of duplicate inserts) |

4. **Circuit breaker on batch loops**
   Track consecutive failed batches; trip and abort after **3 consecutive failures**. Never mutate pagination loop bounds inside the loop body.

### How to Verify
- Passing `[]` (empty source) performs **0 HTTP write/delete calls**.
- Injecting a single `POST` error causes `DELETE` to be skipped (`0` rows deleted).
- Injecting a `POST` timeout issues exactly **1** request (no retry); injecting `503` on `GET`/`PATCH` retries and recovers.
