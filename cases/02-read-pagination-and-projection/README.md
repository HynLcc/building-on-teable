# Case 02：大表分页读取、`projection` 减负、视图与服务端筛选

## 适用场景

需要从 Teable 读取几百到几万行记录做数据同步、导出或统计。

## 核心要点

1. **分页上限**：`GET /api/table/{tableId}/record` 的 `take` 上限为 `1000`（建议 `200~500`）；深分页优先复用响应里的 `nextCursor`（游标翻页），避免 `skip` 越来越慢。
2. **传 `projection[]` 减负**：只拉业务需要的列，跳过无关的长文本、附件与复杂公式列，可大幅降低传输体积与服务端查询压力。
   - **坑点**：把表里**不存在的列名**传进 `projection[]` 会直接返回 `404`；必须先通过 `GET /api/table/{tableId}/field` 校验字段存在后再组装 `projection`。
3. **视图 `viewId` 约定**：传 `viewId` 会继承视图的筛选与排序；如需按整表拉取，不传 `viewId`（或显式传 `ignoreViewQuery=true`）。
4. **服务端筛选**：优先用 `filter` 参数在服务端过滤，不要把全表拉回本地再 `if` 筛选。

## 运行方式

```bash
# 离线 Mock 运行
python3 cases/02-read-pagination-and-projection/run.py

# 连接真实 Teable 测试表（只读）
export TEABLE_BASE_URL="https://app.teable.ai"
export TEABLE_TOKEN="teable_pat_xxx"
export TEABLE_TABLE_ID="tblXXXXXXXXXXXXXX"
python3 cases/02-read-pagination-and-projection/run.py --live
```
