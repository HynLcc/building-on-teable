# Case 05: Single-Row Summary / KPI Card In-Place `PATCH`

> **English** · [中文说明](#中文说明)

## Anti-Pattern vs. Best Practice

- **Anti-Pattern**: deleting the single KPI/summary row and inserting a brand new row on every tick → creates thousands of trash entries over time and breaks any dashboard/reference pointing to that `recId`.
- **Best Practice**: `POST` 1 row only when the table is empty; thereafter always **`PATCH` the existing row in place** (and skip the `PATCH` completely when values are unchanged). **0 deletes, 0 trash growth.**

## Run Offline Demo

```bash
python3 cases/05-single-row-summary-update/run.py
```

---

## 中文说明

- **核心要点**：汇总指标/状态看板等永远只有 1 行的表，严禁删旧插新；表空时建 1 行，后续永远原地 `PATCH` 更新（无变化则 0 请求、0 删除、0 回收站增量）。
