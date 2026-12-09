# Case 04: Zero-Trash-Bloat Sync for No-PK Tables & Duplicate Keys

> **English** · [中文说明](#中文说明)

## The Real-World Problem

Many scheduled RPA / ETL tables either:
1. **Have no unique business primary key** (and may legitimately contain duplicate rows), or
2. **Allow duplicate values under `unique_fields`**.

The naive shortcut — deleting the entire table (or deleting & recreating every duplicate-key group) on every schedule tick — writes massive snapshots into `table_trash` and `record_trash`, bloats PostgreSQL WAL archives, and destroys `recId` references and manual columns.

## Best Practice

### Part A: No-PK Tables → Multiset `_row_hash` Diff-Sync
- Compute a deterministic MD5 hash across normalized columns and append `#1`, `#2`, ... occurrence indices to accurately track legitimate duplicate rows.
- Unchanged rows trigger **0 creates, 0 deletes, and 0 trash growth**; falls back to in-memory full-column hashing if `_row_hash` column is absent.

### Part B: Duplicate `unique_fields` Groups → Minimal-Diff In-Place `PATCH`
1. Eliminate 1-to-1 exact matches → `unchanged` (0 API calls).
2. Pair remaining local & remote rows by minimum field diff → **in-place `PATCH`** (0 deletes, preserves `recId` & manual columns).
3. Only genuine surplus rows go to `POST` or `DELETE`.

## Run Offline Demo

```bash
python3 cases/04-rpa-no-pk-and-dup-key-sync/run.py
```

---

## 中文说明

- **真实痛点**：无主键表或存在重复 `unique_fields` 的定时同步任务，若每轮“全表删插”或“重复分组整组删插”，会持续打爆 `table_trash` / `record_trash` 与数据库 WAL 归档。
- **最佳实践**：无主键表用 `_row_hash` 多重集（`#1/#2`）差量同步；重复唯一键分组先 1 对 1 剔除一致行，再做最小差异原地 `PATCH` 更新，仅增删多余行，实现几乎零回收站膨胀。
