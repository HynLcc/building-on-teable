# Case 03: Diff-Sync by Unique Business Key (`Create → Update → Delete`)

> **English** · [中文说明](#中文说明)

## When to Use

Scheduled syncs for tables with a stable business primary key (single or composite, e.g., `DeviceCode`, `OrderNo + Date`).

## Key Practices

1. **In-place `PATCH` updates**: only changed fields are written — **0 trash growth**, while preserving original `recId` links and manually maintained business columns.
2. **Normalize before diffing**: align UTC ISO timestamps vs. local dates (e.g., `2026-06-01T16:00:00.000Z` == `2026-06-02` in UTC+8, including inside `unique_fields`), trim whitespace, normalize `\r\n`, numeric strings (`"42.0"` == `42`), and Link/User objects (`title`).
3. **Safe execution order & failure guard**: always run **`Create → Update → Delete`**; if ANY `Create` or `Update` batch fails, **skip `Delete`** completely.
4. **Empty-source protection**: default `allow_empty_source_delete = False` so upstream failures returning 0 rows never wipe the table.

## Run Offline Demo

```bash
python3 cases/03-diff-sync-by-unique-key/run.py
```

---

## 中文说明

- **核心要点**：有唯一业务键的表采用差量同步，严格按 **新增 → 原地 `PATCH` 更新 → 删除** 顺序执行；写阶段任一批次失败即阻断删除；默认开启空源保护（`allow_empty_source_delete=False`）；比对前做好日期时区、空白符、数值与关联/用户对象归一化，保留 `recId` 与手工维护列。
