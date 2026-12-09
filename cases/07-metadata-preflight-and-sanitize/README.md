# Case 07: Schema Preflight, `403` Fallback & Dirty-Data Sanitization

> **English** · [中文说明](#中文说明)

## The Problem

Collaborators frequently rename/delete columns or add formula/rollup columns, while upstream exports (Excel, CSV, ERP) contain `""`, whitespace-only strings, or `NaN`. Writing blindly causes `404 Field not found` or `400` validation errors.

## Best Practice

1. **Preflight `GET /api/table/{tableId}/field`** before syncing: strip columns that do not exist or have `isComputed: true`, and log dropped column names.
2. **Build `projection[]` only from verified columns**: unknown names in `projection[]` trigger HTTP `404`.
3. **Graceful `403` fallback**: if the token lacks field-read scope, skip `projection[]` and continue syncing rather than crashing.
4. **Sanitize write payloads**: convert `""`, whitespace-only strings, `NaN`, and `Inf` to `null` before `POST`/`PATCH`.

## Run Offline Demo

```bash
python3 cases/07-metadata-preflight-and-sanitize/run.py
```

---

## 中文说明

- **核心要点**：写入前预读 `GET /field` 过滤不存在列与 `isComputed` 只读计算列（403 无权限时自动降级），仅用确认存在的列拼装 `projection[]` 防 404，并把 `""`、纯空白、`NaN` 统一清洗为 `null`。
