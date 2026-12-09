# Case 02: Pagination, `projection[]`, Views & Server-Side Filters

> **English** · [中文说明](#中文说明)

## Key Practices

1. **Pagination limits**: `GET /api/table/{tableId}/record` caps `take` at `1000` (recommended `200–500` for sync, `20–100` for UI). Prefer keyset `nextCursor` over deep `skip`.
2. **Use `projection[]` to cut payload size**: fetch only needed columns and skip heavy long-text/attachment/formula fields.
   - **Gotcha**: passing a non-existent field name in `projection[]` returns HTTP `404`. Validate field names via `GET /api/table/{tableId}/field` first.
3. **`viewId` scoping**: passing `viewId` inherits that view's filter and sort; omit `viewId` (or pass `ignoreViewQuery=true`) to read the entire table.
4. **Server-side filtering**: pass `filter` in the query instead of downloading the whole table to filter client-side.

## Run Demo

```bash
# Offline mock mode
python3 cases/02-read-pagination-and-projection/run.py

# Read-only live mode against a real Teable table
export TEABLE_BASE_URL="https://app.teable.ai"
export TEABLE_TOKEN="teable_pat_xxx"
export TEABLE_TABLE_ID="tblXXXXXXXXXXXXXX"
python3 cases/02-read-pagination-and-projection/run.py --live
```

---

## 中文说明

- **核心要点**：`take <= 1000`（深分页优先用 `nextCursor`）；先查 `GET /field` 再组装 `projection[]`（传不存在列会报 404）；按需使用 `viewId` 或服务端 `filter`，避免全表全列盲拉。
