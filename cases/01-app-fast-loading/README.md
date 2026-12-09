# Case 01: Fast App Loading (10–120s → 1–2s)

> **English** · [中文说明](#中文说明)

## Context

When building internal apps (ERP, procurement, operations dashboards) on Teable — especially with AI code generation — teams often hit a counterintuitive slowdown: **underlying tables only have hundreds to thousands of rows and Teable responds in 25–50 ms, yet the initial screen takes 10–120 seconds to load.**

## Anti-Patterns to Avoid

1. **Serializing all requests behind a fixed `sleep()` queue** (e.g., waiting 100 ms+ before every request "to avoid rate limits").
2. **Re-querying shared auth/config tables before every business read** (repeated user, role, settings, and stage lookups).
3. **Loading entire wide tables (50–120+ columns) and archive tables on initial screen**, then filtering and slicing in client memory.
4. **Preloading secondary panels, dialogs, details, and attachments** before the user opens them.
5. **Reloading entire tables/dashboards after saving 1 row** instead of merging the updated record locally.

## Best Practice

1. **Read only what is on screen**: paginate (`take=20–100`) and filter (`filter` / `viewId`) on the server.
2. **Pass `projection[]` on wide sheets**: fetch only visible columns on the list view; load details/archive/settings on demand.
3. **Cache shared metadata once**: fetch signed-in user, roles, settings, and stage definitions once and reuse them.
4. **Use bounded concurrency (~6)**: run independent reads concurrently; back off and retry only when you actually receive HTTP `429`.
5. **Single-row refresh after save**: merge the record returned by `PATCH` instead of re-fetching the whole sheet.

## Run Offline Demo

```bash
python3 cases/01-app-fast-loading/run.py
```

---

## 中文说明

- **痛点**：底层表数据量不大、Teable 单次响应仅 25~50ms，但 AI 生成的应用却因「单队列串行 + 固定 sleep、每读一表重查鉴权、宽表与归档表全量盲拉到前端筛选、改一行重刷整表」把首屏拖成 **10~120 秒**。
- **最佳实践**：有限并发（~6）+ 共享配置/鉴权缓存 + 服务端分页/筛选 + `projection[]` 只拉屏幕可见列 + 按需加载详情/归档/弹窗 + 保存后仅更新单行，可将首屏降至 **1~2 秒**。
