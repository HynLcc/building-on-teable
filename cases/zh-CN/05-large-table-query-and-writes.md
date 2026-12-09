# Case 05：大表查询、批次上限与富字段（关联 / 附件）写入

[English](../05-large-table-query-and-writes.md) | **简体中文**

## 1. 问题现象

- 几万行的大表越翻页越慢，或者查询直接报 `400` / `404`。
- 批量删除记录时触发 **HTTP `414 URI Too Long`**。
- 写入关联字段（Link）或上传本地文件到附件列时格式不对导致失败。

## 2. 问题原因

1. **触碰接口上限**：`GET /record` 单页 `take` 上限为 `1000`；深分页继续用 `skip` 会越翻越慢；`DELETE /record` 把 `recordIds[]` 拼在 URL Query 上，单次超过 200 条极易触发 URL 超长（414）并推高服务端内存峰值。
2. **视图筛选范围漂移**：传了 `viewId` 会继承该视图的筛选条件——如果业务同事后续改了视图筛选，同步任务会漏拉存量记录并误判重复新增。
3. **富字段结构不匹配**：直接把本地路径写进附件列，或在存在重名记录时仅靠文本匹配关联列，容易写入失败或挂错行。

## 3. 解答思路（我们要怎么做）

### 标准接口与安全上限速查

| 操作 | 接口 | 推荐批次 / 上限 |
| --- | --- | --- |
| 查询字段元数据 | `GET /api/table/{tableId}/field` | 全表 |
| 分页查询记录 | `GET /api/table/{tableId}/record` | `take <= 1000`（UI：`20–100`，同步：`200–500`），优先用 `nextCursor` 翻页 |
| 批量新增 | `POST /api/table/{tableId}/record` | `100–200` 条/批 |
| 批量更新 | `PATCH /api/table/{tableId}/record` | `100–200` 条/批 |
| 单行更新 | `PATCH /api/table/{tableId}/record/{recordId}` | `1` 条 |
| 批量删除 | `DELETE /api/table/{tableId}/record?recordIds[]=...` | **推荐 `100` 条/批**（硬上限 `200`） |
| 上传附件 | `POST /api/table/{tableId}/record/{recordId}/{fieldId}/uploadAttachment` | `1` 文件（`multipart/form-data`，字段名 `file`） |

### 关键做法

1. **游标翻页 + `projection[]` + 明确 `viewId` 边界**
   - 翻页时将上页返回的 `nextCursor` 作为 `cursor=...` 传入，替代大 `skip`。
   - 传已校验的 `projection[]`，避免拉回无关的长文本和附件字段。
   - 需要整表全量语义时不传 `viewId`（或传 `ignoreViewQuery=true`）；若刻意按 `viewId` 限定范围，需约定该视图筛选条件不得随意改动。
2. **写入关联字段（Link）**
   优先查询目标表记录拿到 `recId`，按 `{"id": "recXXXX"}`（单关联）或 `[{"id": "rec1"}, {"id": "rec2"}]`（多关联）写入，避免重名记录匹配歧义。
3. **上传本地附件**
   先建行或定位记录拿到 `recordId`，再直接上传到目标附件字段 ID（`fld...`）：
   ```http
   POST /api/table/{tableId}/record/{recordId}/{fieldId}/uploadAttachment
   Content-Type: multipart/form-data

   file=@report.pdf
   ```

### 验收标准
- 大表通过 `nextCursor` 完整翻页无漏行、无重行。
- 单次批量删除不超过 `100` 条，不出现 `414`。
- 关联字段准确绑定目标 `recId`；附件上传返回的新记录中包含附件元数据。
