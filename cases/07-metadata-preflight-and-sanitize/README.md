# Case 07：字段元数据预检、403 自动降级与脏数据清洗

## 适用场景

业务同学随时会在表里增删列、改列名，或者在 Excel/上游导出里夹带了只读公式列、`NaN`、空字符串 `""`。直接盲写极易触发 `404 Field not found` 或 `400` 类型报错。

## 正确做法

1. **写入前先查 `GET /api/table/{tableId}/field`**：自动过滤目标表不存在的列和 `isComputed: true`（公式/查找/汇总/自动编号等）只读列，并将过滤掉的列名记入日志（`dropped_columns`）。
2. **仅用确认存在的列组装 `projection[]`**：防止把未知列名塞进 `projection[]` 导致 `GET` 直接报 404。
3. **无字段读权限（403）自动降级**：遇到 `403` 时不中断流程，自动降级为不传 `projection` 继续按原数据同步。
4. **写入前清洗脏值**：统一将 `""`、纯空白字符串、`NaN`、`Inf` 转为 `None`（JSON `null`）。

## 运行方式

```bash
python3 cases/07-metadata-preflight-and-sanitize/run.py
```
