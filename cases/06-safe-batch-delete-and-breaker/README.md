# Case 06: Safe Batch Delete & Circuit Breaker

> **English** · [中文说明](#中文说明)

## Common Pitfalls (Any Language)

1. **Passing >200 `recordIds[]` in one `DELETE` call**: Teable's batch delete passes IDs in the URL query string; large batches hit **HTTP 414 URI Too Long** and cause backend trash/memory spikes.
2. **Broken pagination loops / swallowed errors**: resetting a loop counter or ignoring failures turns transient slowness into an infinite high-frequency delete storm.

## Best Practice

- Cap each `DELETE` request at **100 record IDs** (hard max 200).
- Collect target IDs first and iterate over fixed slices (never mutate loop bounds mid-flight).
- Trip a **circuit breaker** after **3 consecutive failed batches** to stop hammering a degraded backend.

## Run Offline Demo

```bash
python3 cases/06-safe-batch-delete-and-breaker/run.py
```

---

## 中文说明

- **核心要点**：批量删除参数在 URL Query 上，单批固定控制在 **100 条**（绝不超过 200 防 HTTP 414）；采用固定切片遍历、禁止循环内重置游标，并内置 **连续 3 批失败熔断** 及时止损。
