# Case 02: Trash & Disk Bloat on Scheduled Sync

**English** | [简体中文](zh-CN/02-trash-and-disk-bloat-on-sync.md)

## 1. The Problem

A scheduled sync (RPA, ETL, cron job) runs fine for a few days, then the database disk fills up, `table_trash` and `record_trash` balloon to tens of gigabytes, API calls slow down, and collaborators complain that their record links, comments, or manually edited columns keep disappearing.

## 2. Why It Happens

1. **Periodic "delete all + re-insert"**: every `DELETE` in Teable writes a deletion batch index (`table_trash`) and full record snapshots (`record_trash`), and generates heavy database WAL archive logs. Deleting and reinserting 1,000 rows every 10 minutes generates millions of trash rows per month — even when 99% of rows never changed.
2. **Rebuilding duplicate-key groups**: when `unique_fields` contains legitimate duplicates (`count >= 2`), naive sync scripts delete the entire remote group and re-insert all local rows on every run.
3. **Deleting & recreating single-row summary tables**: KPI/status cards with 1 row get deleted and re-inserted every tick instead of updated in place, constantly generating trash and breaking `recId` references.

## 3. How to Solve It

Adopt **Diff-Sync** so unchanged data results in **0 creates, 0 updates, and 0 deletes**. Choose the strategy by table shape:

| Table Shape | Strategy | Result on Unchanged Rows |
| --- | --- | --- |
| **Unique business key** (e.g., `DeviceCode`, `OrderNo`) | Match by key → `POST` new, in-place `PATCH` changed fields only, `DELETE` removed | 0 calls, `recId` & manual columns preserved |
| **Duplicate business keys** (multiple rows share a key) | 1) Eliminate 1-to-1 exact matches (`unchanged`) → 2) Pair remaining rows by **minimum field diff** for in-place `PATCH` → 3) Only `POST`/`DELETE` true surplus | 0 deletes when only values changed; `recId` & manual columns preserved |
| **No primary key** (exported snapshots / logs) | Compute a deterministic hash of normalized columns with a multiset occurrence suffix (`#1`, `#2`, ...) to track legitimate duplicates; sync only hash diffs (`POST` new, `DELETE` vanished) | 0 creates, 0 deletes, 0 trash |
| **Single-row KPI / status card** | `POST` 1 row only if empty; thereafter always `PATCH /api/table/{tableId}/record/{recordId}` when values change | 0 deletes, 0 trash forever |

Also keep sync intervals reasonable (**30–60 min/run**, never faster than 15 min/run) with a single-instance lock so overlapping runs never collide.

### How to Verify
- Run two consecutive syncs with identical input: the second run reports **`created = 0, updated = 0, deleted = 0`** and `unchanged = 100%`.
- Editing a non-synced manual column on a record survives subsequent sync runs intact.
- Over multiple days, `record_trash` size stays flat.
